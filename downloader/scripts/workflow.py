from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import queue
import shutil
import sys
import threading
import time

from dependencies import ROOT, WINDOWS, write_json
from engine import (Failure, catalog, firefox_profiles, finalize_audio, get_source,
                    inspect_audio, label, read_cookie_status)
from library import SETTINGS, SessionLog, file_identity, owned_file


class AuthWindow:
    def __init__(self, batch_size, max_age_seconds, clock=time.monotonic):
        self.batch_size, self.max_age, self.clock = batch_size, max_age_seconds, clock
        self.started = clock()
        self.dispatched = 0
        self.batch = 1

    def reason(self):
        if self.dispatched == self.batch_size:
            return 'batch boundary'
        if self.age >= self.max_age:
            return 'snapshot age'
        return None

    @property
    def age(self):
        return self.clock() - self.started

    def dispatch(self):
        self.dispatched += 1

    def refresh(self, reason):
        if reason == 'batch boundary' or self.dispatched >= self.batch_size:
            self.batch += 1
            self.dispatched = 0
        self.started = self.clock()


def choose_profile(settings, stop, log):
    candidates = firefox_profiles(settings['firefox_profile'])
    if not candidates:
        raise Failure('auth', 'Firefox has no initialized profile with cookies. Sign in to YouTube Music in Firefox.')
    read_failed = 0
    for profile in candidates:
        try:
            if not read_cookie_status(profile, settings, stop):
                log.write(f'Firefox profile {Path(profile).name} had no YouTube sign-in cookies.', 'authentication.log')
                continue
        except Failure as error:
            if error.code != 'auth':
                raise
            read_failed += 1
            log.write(f'Firefox profile {Path(profile).name} could not be read.', 'authentication.log')
            continue
        if settings['firefox_profile'] != profile:
            settings['firefox_profile'] = profile
            write_json(SETTINGS, settings)
        log.write('Firefox account cookies were present. Premium status is available only from track extraction.',
                  'authentication.log')
        return profile
    if read_failed == len(candidates):
        raise Failure('auth', 'Firefox cookies could not be read. Reopen Firefox and check the YouTube Music session.')
    raise Failure('auth', 'No Firefox profile has YouTube sign-in cookies. Sign in to YouTube Music in Firefox.')


def reproduce_catalog(url, profile, settings, stop, log):
    for attempt in range(2):
        try:
            return catalog(url, profile, settings, stop)
        except Failure as error:
            if attempt or error.code not in ('auth', 'access', 'network', 'throttle'):
                raise
            log.write('Catalog request failed. One retry was scheduled after a delay.', 'errors.log')
            if error.code in ('auth', 'access'):
                log.write('Catalog retry will re-read Firefox cookies in a new yt-dlp process.', 'authentication.log')
            stop.wait(12 if error.code == 'throttle' else 2)


def download_track(directory, track, profile, settings, stop, emit, upgrade):
    if stop.is_set():
        raise Failure('cancelled', 'Paused by user.')
    if shutil.disk_usage(directory).free < settings['reserve_mib'] * 1024 ** 2:
        raise Failure('disk', 'The download volume is below the configured free-space reserve.')
    ready = directory / 'ready-source.json'
    selection_record = directory / 'active-selection.json'
    baseline = track.get('source') if upgrade else track.get('last_selection')
    if not upgrade and not baseline and selection_record.is_file():
        try:
            baseline = json.loads(selection_record.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            pass
    recovered = None
    if ready.is_file():
        try:
            checkpoint = json.loads(ready.read_text(encoding='utf-8'))
            path = directory / Path(checkpoint['file']).name
            if file_identity(path) == checkpoint['identity'] and checkpoint['upgrade'] == upgrade:
                recovered = (path, checkpoint['source'])
        except (OSError, ValueError, KeyError, TypeError):
            pass
    if recovered:
        path, source = recovered
        emit('selected', source)
        emit('stage', 'Recovered source audio')
    else:
        def capture(event, value):
            if event == 'selected' and not upgrade:
                write_json(selection_record, value)
            emit(event, value)

        response = get_source(track['id'], directory, profile, settings, stop, capture, baseline, upgrade)
        if response is None:
            return None
        path, source = response
        write_json(ready, {'file': path.name, 'identity': file_identity(path), 'source': source, 'upgrade': upgrade})
    emit('stage', 'Stream-copy and verification')
    staged, probe = finalize_audio(path, source, stop)
    return staged, source, probe


def fmt_time(seconds):
    if seconds is None:
        return 'unknown'
    minutes, seconds = divmod(max(0, int(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    return f'{hours}h {minutes:02}m' if hours else f'{minutes}m {seconds:02}s'


def fmt_size(size):
    if size is None:
        return 'unknown'
    for unit, divisor in (('GiB', 1024 ** 3), ('MiB', 1024 ** 2), ('KiB', 1024)):
        if size >= divisor:
            return f'{size / divisor:.1f} {unit}'
    return f'{int(size)} B'


class Dashboard:
    def __init__(self, playlist, queue_position, total, existing, log, stream=None):
        self.title = playlist['title']
        self.stream = stream or sys.stdout
        self.queue_position = queue_position
        self.expected = total
        self.existing = existing
        self.duplicates = playlist['duplicate']
        self.hidden = playlist['hidden']
        self.log = log
        self.active = {}
        self.recent = None
        self.metrics = Counter()
        self.drawn = 0
        self.started = time.monotonic()
        self.next_draw = 0
        self.bytes = 0
        self.tty = self.stream.isatty() and self.activate_ansi()

    @staticmethod
    def activate_ansi():
        if not WINDOWS:
            return True
        import ctypes
        kernel = ctypes.windll.kernel32
        mode = ctypes.c_ulong()
        console = kernel.GetStdHandle(-11)
        return bool(kernel.GetConsoleMode(console, ctypes.byref(mode)) and kernel.SetConsoleMode(console, mode.value | 4))

    def event(self, tid, event, payload):
        if tid not in self.active:
            return
        worker = self.active[tid]
        if event == 'selected':
            worker.update(selection=payload, stage='Downloading')
        elif event == 'progress':
            worker['progress'] = payload
        elif event == 'stage':
            worker['stage'] = payload
            if worker.get('progress'):
                worker['progress'][2] = None
        elif event == 'engine':
            worker['engine'] = payload
        elif event in ('retry', 'throttle'):
            self.metrics['retried'] += 1
            self.log.write(f'{tid} retry | {payload}', 'errors.log')

    def completed(self, track):
        self.metrics['saved'] += 1
        audio, source = track['audio'], track['source']
        self.metrics[audio['output_codec']] += 1
        self.metrics[source.get('music_quality') or 'unknown'] += 1
        self.metrics['artwork_ok' if audio['artwork_present'] else 'artwork_missing'] += 1
        self.metrics['storage'] += audio['file_size']
        rate = audio['bitrate_kbps']
        bitrate = f'{rate:g} kbps ({audio["bitrate_method"]})' if rate else 'audio bitrate unknown'
        self.recent = f'Last verified  {track["title"]} | {audio["output_codec"]} | {bitrate}'

    def draw(self, auth, pending, concurrency, backoff=0, force=False):
        now = time.monotonic()
        if not force and now < self.next_draw:
            return
        self.next_draw = now + (0.65 if self.tty else 5)
        elapsed = now - self.started
        finished = self.metrics['saved'] + self.metrics['failed'] + self.metrics['unchanged']
        total = self.expected + self.existing + self.hidden
        resolved = finished + self.existing + self.hidden
        pct = (100 * resolved / total) if total else 100
        slots = min(26, int(pct / 100 * 26))
        rate = sum((worker.get('progress') or [None, None, None])[2] or 0 for worker in self.active.values())
        downloaded = self.bytes + sum((worker.get('progress') or [None])[0] or 0 for worker in self.active.values())
        eta = elapsed / finished * max(0, self.expected - finished) if finished else None
        queue_item, queue_total = self.queue_position
        refresh = min(auth.batch_size - auth.dispatched, self.expected) if auth else None
        lines = [f'{self.title}  |  Playlist {queue_item}/{queue_total}',
                 f'[{"#" * slots}{"-" * (26 - slots)}] {pct:5.1f}%  |  {resolved}/{total} handled  |  {pending} remaining',
                 f'{fmt_size(rate) + "/s" if rate else "Speed unknown"}  |  Data {fmt_size(downloaded)}  |  '
                 f'Elapsed {fmt_time(elapsed)}  |  ETA {fmt_time(eta)}',
                 f'Saved {self.metrics["saved"]}  Existing {self.existing}  Duplicates {self.duplicates}  '
                 f'Failed {self.metrics["failed"] + self.hidden}  Retries {self.metrics["retried"]}',
                 f'Premium {self.metrics["premium"]}  Standard {self.metrics["standard"]}  Unknown {self.metrics["unknown"]}  '
                 f'Workers {len(self.active)}/{concurrency}']
        if auth:
            lines.append(f'{getattr(self, "auth_label", "Firefox cookies present")}  |  Batch {auth.batch}  |  Window age {fmt_time(auth.age)}  |  '
                         f'Next boundary within {refresh} tracks or {fmt_time(auth.max_age - auth.age)}')
        if backoff > now:
            lines.append(f'Throttling backoff {fmt_time(backoff - now)}')
        if self.recent:
            lines.append(self.recent)
        for worker in self.active.values():
            source = worker.get('selection', {})
            number, total_size, speed = worker.get('progress') or (None, None, None)
            progress = f'{100 * number / total_size:.0f}%' if number is not None and total_size else 'progress unknown'
            codec = source.get('music_codec') or 'codec unknown'
            bitrate = source.get('music_source_kbps')
            quality = f'{bitrate:g} kbps' if bitrate else 'source bitrate unknown'
            transfer = f'{fmt_size(speed)}/s' if speed else 'speed unknown'
            lines.append(f'  {worker["title"]} | {worker.get("stage", "Extracting")} | {codec} | '
                         f'{source.get("format_id") or "format unknown"} | {quality} | {progress} | {transfer}')
        if self.tty:
            width = shutil.get_terminal_size((104, 25)).columns - 1
            lines = [line[:max(32, width)] for line in lines]
            output = ('\x1b[' + str(self.drawn) + 'F') if self.drawn else ''
            padded = lines + [''] * max(0, self.drawn - len(lines))
            self.stream.write(output + ''.join('\x1b[2K' + line + '\n' for line in padded))
            self.drawn = len(padded)
        else:
            self.stream.write('\n'.join(lines) + '\n')
        self.stream.flush()


def run_downloads(library, playlist, tasks, profile, settings, stop, log, dashboard, upgrade=False,
                  worker=download_track):
    waiting = deque((track, False) for track in tasks)
    active = {}
    refresh = AuthWindow(settings['cookie_batch_size'], settings['cookie_max_minutes'] * 60)
    events = queue.SimpleQueue()
    concurrency = settings['workers']
    successes, network_errors, throttle_count = 0, 0, 0
    backoff = 0
    needs_auth_refresh = False
    throttle_seen = set()
    pause = None
    refreshes = 0
    dashboard.auth_label = 'Firefox session selected' if profile else 'No browser authentication'
    log.write('Batch 1 opened. Every dispatched yt-dlp process reads its own Firefox cookies.' if profile
              else 'Browser cookies were not loaded.', 'authentication.log')
    log.summary({'playlist': playlist['title'], 'state': 'running', 'queued': len(waiting), 'started': True})
    with ThreadPoolExecutor(max_workers=settings['max_workers']) as pool:
        while waiting or active:
            while not events.empty():
                tid, event, payload = events.get()
                dashboard.event(tid, event, payload)
                if event == 'throttle' and tid not in throttle_seen:
                    throttle_seen.add(tid)
                    successes = 0
                    if settings['adaptive']:
                        concurrency = max(1, concurrency - 1)
                    backoff = max(backoff, time.monotonic() + 12)
            for future, (track, retried) in list(active.items()):
                if not future.done():
                    continue
                tid = track['id']
                details = dashboard.active.pop(tid, {})
                dashboard.bytes += (details.get('progress') or [None])[0] or 0
                del active[future]
                try:
                    result = future.result()
                    if result is None:
                        dashboard.metrics['unchanged'] += 1
                        library.cleanup(playlist['id'], tid)
                        continue
                    committed = library.publish(playlist, track, *result)
                    dashboard.completed(committed)
                    log.quality(playlist, committed, library.track_path(playlist, committed))
                    probe = committed['audio']
                    rate = probe['bitrate_kbps']
                    log.write(f'{tid} saved and verified | {probe["output_codec"]} | '
                              f'{rate if rate is not None else "unknown"} kbps | {probe["bitrate_method"]}')
                    if not probe['artwork_present']:
                        log.write(f'{tid} artwork | {probe["artwork_status"]}', 'errors.log')
                    library.cleanup(playlist['id'], tid)
                    successes += 1
                    network_errors = max(0, network_errors - 1)
                    if settings['adaptive'] and successes >= 20 and not throttle_count and concurrency < settings['max_workers']:
                        concurrency += 1
                        successes = 0
                        log.write(f'Worker limit increased to {concurrency} after successful transfers.')
                    continue
                except OSError as error:
                    problem = Failure('disk' if error.errno == 28 or getattr(error, 'winerror', 0) in (39, 112) else 'storage',
                                      'The filesystem could not save or commit the completed track.')
                except Failure as error:
                    problem = error
                except (ValueError, KeyError, TypeError):
                    problem = Failure('extractor', 'An unexpected extractor result prevented this track from being saved.')
                code, reason = problem.code, str(problem)
                selection = getattr(problem, 'source', None) or details.get('selection')
                if selection and not upgrade:
                    track['last_selection'] = selection
                if code in ('auth', 'access') and profile and not retried:
                    if not upgrade:
                        track['status'] = 'pending'
                        library.put_track(playlist['id'], track)
                    waiting.appendleft((track, True))
                    needs_auth_refresh = True
                    dashboard.metrics['retried'] += 1
                    log.write(f'{tid} scheduled for one retry after a Firefox cookie re-read.', 'authentication.log')
                    continue
                if code in ('auth', 'access', 'disk', 'cancelled', 'storage', 'placement'):
                    pause = reason
                    if code == 'disk':
                        pause += f' Free space is {fmt_size(shutil.disk_usage(library.folder(playlist)).free)}.'
                    track['status'] = 'pending'
                else:
                    track['status'] = 'failed'
                if not upgrade:
                    track['failure'], track['failure_code'] = reason, code
                    track['staging_file'] = f'{playlist["id"]}/{tid}'
                    library.put_track(playlist['id'], track)
                if not pause:
                    dashboard.metrics['failed'] += 1
                log.failure(track, reason)
                if code in ('throttle', 'network'):
                    network_errors += 1
                    successes = 0
                    if settings['adaptive'] and (code == 'throttle' or network_errors >= 3):
                        concurrency = max(1, concurrency - 1)
                    if code == 'throttle':
                        throttle_count += 1
                        backoff = max(backoff, time.monotonic() + min(80, 10 * 2 ** min(throttle_count, 3)))
                        if throttle_count >= 3:
                            pause = 'YouTube repeatedly rate-limited this playlist. Saved progress was preserved.'
                    elif network_errors >= 3:
                        backoff = max(backoff, time.monotonic() + 8)
            if stop.is_set():
                pause = 'Paused by user.'
            if pause and not active:
                break
            reason = 'credential retry' if needs_auth_refresh else refresh.reason()
            if waiting and reason and not active and not pause:
                if needs_auth_refresh and profile:
                    try:
                        if not read_cookie_status(profile, settings, stop):
                            raise Failure('auth', 'Firefox no longer has YouTube sign-in cookies. Sign in and resume.')
                    except Failure as error:
                        pause = str(error)
                        continue
                refresh.refresh(reason)
                refreshes += 1
                needs_auth_refresh = False
                log.write(f'{reason.capitalize()}. New workers read current Firefox cookies in batch {refresh.batch}.'
                          if profile else f'{reason.capitalize()}. Fixture batch {refresh.batch}.', 'authentication.log')
            while (waiting and len(active) < concurrency and not pause and not needs_auth_refresh
                   and not refresh.reason() and time.monotonic() >= backoff):
                track, retried = waiting.popleft()
                tid = track['id']
                directory = library.track_temp(playlist['id'], tid)
                dashboard.active[tid] = {'title': track['title'], 'stage': 'Extracting'}
                worker_options = settings | {'aria2': settings['aria2'] and not throttle_seen and not throttle_count}
                future = pool.submit(worker, directory, track, profile, worker_options, stop,
                                     lambda event, value, key=tid: events.put((key, event, value)), upgrade)
                active[future] = (track, retried)
                refresh.dispatch()
            dashboard.draw(refresh, max(0, dashboard.expected - sum(dashboard.metrics[key]
                           for key in ('saved', 'failed', 'unchanged'))), concurrency, backoff)
            if waiting or active:
                time.sleep(0.12)
    dashboard.draw(refresh, max(0, dashboard.expected - sum(dashboard.metrics[key]
                   for key in ('saved', 'failed', 'unchanged'))), concurrency, force=True)
    return refreshes, pause


def report(library, playlist, dashboard, log, refreshes, paused, upgrade):
    counts = dashboard.metrics
    elapsed = time.monotonic() - dashboard.started
    pending = max(0, dashboard.expected - counts['saved'] - counts['failed'] - counts['unchanged'])
    failed = counts['failed'] + playlist['hidden']
    folder = library.folder(playlist)
    summary = {'playlist': playlist['title'], 'playlist_id': playlist['id'], 'folder': str(folder),
               'status': 'partial' if paused or pending or failed else 'complete',
               'total_entries': playlist['total'], 'unique_tracks': len(
                   [track for track in library.tracks(playlist['id']) if track.get('current')]),
               'duplicate_entries': playlist['duplicate'], 'new_files': counts['saved'],
               'previous_files': dashboard.existing, 'unchanged_upgrades': counts['unchanged'],
               'failed_or_unavailable': failed, 'pending': pending, 'opus': counts['opus'],
               'aac': counts['aac'], 'premium': counts['premium'], 'standard': counts['standard'],
               'unknown': counts['unknown'], 'artwork_embedded': counts['artwork_ok'],
               'artwork_missing': counts['artwork_missing'], 'verified': counts['saved'],
               'reencoded': 0, 'bytes_saved': counts['storage'], 'seconds': round(elapsed, 2),
               'average_download_bytes_per_second': round(dashboard.bytes / elapsed, 2) if dashboard.bytes and elapsed else None,
               'authentication_window_refreshes': refreshes, 'pause_reason': paused,
               'mode': 'upgrade' if upgrade else 'download'}
    log.summary(summary)
    log.write(f'Playlist result | {summary["status"]} | {counts["saved"]} saved, {failed} failed, {pending} pending.')
    out = dashboard.stream
    print(f'\n{playlist["title"]}  |  {"Partial completion" if summary["status"] == "partial" else "Complete"}',
          f'Folder  {folder}', f'Entries {playlist["total"]} | Unique {summary["unique_tracks"]} | '
          f'Duplicates {playlist["duplicate"]} | Previously saved {dashboard.existing}',
          f'Saved {counts["saved"]} | Verified {counts["saved"]} | Failed or unavailable {failed} | Pending {pending}',
          f'Opus {counts["opus"]} | AAC {counts["aac"]} | Premium {counts["premium"]} | '
          f'Standard {counts["standard"]} | Unknown {counts["unknown"]} | Re-encoded 0',
          f'Artwork embedded {counts["artwork_ok"]} | Artwork missing {counts["artwork_missing"]} | '
          f'Storage added {fmt_size(counts["storage"])} | Duration {fmt_time(elapsed)}',
          f'Mean transfer throughput {fmt_size(summary["average_download_bytes_per_second"]) + "/s" if summary["average_download_bytes_per_second"] else "unknown"} | '
          f'Cookie window refreshes {refreshes}', f'Logs  {log.path}', sep='\n', file=out)
    if upgrade:
        print(f'Already at the selected quality {counts["unchanged"]}', file=out)
    if paused:
        print(paused, file=out)
    return summary


def process_playlist(library, pid, url, mode, settings, stop, queue_position=(1, 1),
                     *, profile_resolver=choose_profile, dashboard_factory=Dashboard, event=None, destination=None):
    log = SessionLog(pid)
    log.write(f'Session started | {mode}')
    try:
        profile = profile_resolver(settings, stop, log)
        playlist = library.playlist(pid)
        if mode in ('download', 'sync') or not playlist:
            title, entries, total = reproduce_catalog(url, profile, settings, stop, log)
            playlist = library.plan(pid, url, title, entries, total, destination)
        tracks = [track for track in library.tracks(pid) if track.get('current') or mode == 'upgrade']
        existing, tasks = 0, []
        for track in tracks:
            good = library.unchanged(playlist, track)
            if mode == 'upgrade':
                if good:
                    tasks.append(track)
            elif good:
                existing += 1
            elif mode != 'retry' or track['status'] == 'failed' or track.get('failure_code'):
                tasks.append(track)
        dashboard = dashboard_factory(playlist, queue_position, len(tasks), existing, log)
        refreshes, paused = run_downloads(library, playlist, tasks, profile, settings, stop, log,
                                         dashboard, mode == 'upgrade')
        if mode == 'retry':
            other_pending = sum(1 for track in tracks if not library.unchanged(playlist, track)
                                and track not in tasks)
            dashboard.expected += other_pending
        summary = report(library, playlist, dashboard, log, refreshes, paused, mode == 'upgrade')
        library.save_download_result(pid, playlist['title'], mode, 'paused' if paused else summary['status'],
                                     summary['verified'], summary['failed_or_unavailable'], summary['pending'])
        if event:
            event('playlist-result', {'id': pid, 'status': summary['status'], 'message': paused or ''})
        return 'paused' if paused else summary['status']
    except Failure as error:
        log.write(str(error), 'errors.log')
        log.summary({'playlist_id': pid, 'status': 'paused', 'reason': str(error)})
        playlist = library.playlist(pid)
        library.save_download_result(pid, playlist['title'] if playlist else pid, mode,
                                     'paused' if error.code == 'cancelled' else 'error')
        print(f'\n{error}\nLogs  {log.path}')
        if event:
            event('playlist-result', {'id': pid, 'status': 'error', 'message': str(error)})
        return 'partial' if error.code == 'unavailable' else 'paused'


def verify_library(library, stop, playlist=None):
    good, missing, repairs, unavailable = 0, 0, 0, 0
    print('Verifying tracked audio files.')
    for playlist in (playlist,) if playlist else library.playlists():
        if stop.is_set():
            break
        try:
            if not library.folder(playlist).parent.is_dir():
                raise Failure('path', 'The playlist root is unavailable.')
        except (Failure, OSError):
            unavailable += 1
            continue
        for track in library.tracks(playlist['id']):
            if stop.is_set():
                break
            if not track.get('filename'):
                continue
            try:
                path = library.track_path(playlist, track)
                if not owned_file(path, track.get('identity')):
                    raise Failure('verification', 'Tracked boundary or file identity changed.')
                track['audio'] = inspect_audio(path, track['source'], stop) | {
                    'artwork_status': track['audio']['artwork_status']}
                track.update(identity=file_identity(path), verified=True, status='complete',
                             failure=None, failure_code=None)
                good += 1
            except Failure as error:
                if error.code == 'cancelled':
                    break
                if error.code == 'path':
                    unavailable += 1
                    continue
                track.update(verified=False, status='failed', failure_code='verification', failure=str(error))
                missing += not path.exists()
                repairs += 1
                print(f'{playlist["title"]} / {track["title"]} | Queued for repair')
            library.put_track(playlist['id'], track)
    print(f'Verified {good} | Missing {missing} | Queued for repair {repairs}')
    result = {'verified': good, 'missing': missing, 'needsRepair': repairs}
    if unavailable:
        result['unavailable'] = unavailable
    return result
