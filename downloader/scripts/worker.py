"""Run one structured downloader operation without a terminal menu."""

from contextlib import redirect_stdout
import json
import os
from pathlib import Path
import secrets
import shutil
import sys
import threading
import time

from dependencies import (LAST_UPDATE, ROOT, WINDOWS, available_updates, ensure_dependencies, installed_versions,
                          library_lock, rollback_dependency_update, tool, write_json)
from engine import Failure, catalog, firefox_profiles, label, parse_playlist, read_cookie_status
from library import DEFAULTS, SETTING_RANGES, SETTINGS, destination_root, load_settings, safe_child, units
from migration import import_tracking
from music import QUEUE, SAVES, open_library, open_local, prepare_directories, repair_artwork, run_queue, saved_queue
from workflow import Dashboard, verify_library


STREAM = sys.stdout
MAX_REQUEST = 65536


def emit(event, data):
    print(json.dumps({'event': event, 'data': data}, ensure_ascii=True, allow_nan=False, separators=(',', ':')),
          file=STREAM, flush=True)


def profile_key(path):
    # A stable opaque selector, with neither a browser path nor credentials in IPC.
    import hashlib
    return hashlib.sha256(os.fsencode(path)).hexdigest()[:32]


def profile_for(request):
    selected = request.get('profile')
    if not selected:
        return None
    if request.get('browserConsent') is not True:
        raise Failure('auth', 'Confirm permission to read the selected Firefox session.')
    for candidate in firefox_profiles(''):
        if secrets.compare_digest(profile_key(candidate), selected):
            return candidate
    raise Failure('auth', 'The selected Firefox profile is no longer available.')


def profiles():
    return [{'id': profile_key(path), 'name': Path(path).name} for path in firefox_profiles('')]


class EventDashboard(Dashboard):
    def draw(self, auth, pending, concurrency, backoff=0, force=False):
        now = time.monotonic()
        if not force and now < self.next_draw:
            return
        self.next_draw = now + 0.75
        active = []
        for worker in self.active.values():
            transferred, total, speed = worker.get('progress') or (None, None, None)
            active.append({'title': worker['title'], 'stage': worker.get('stage', 'Extracting'),
                           'bytes': transferred, 'totalBytes': total, 'bytesPerSecond': speed,
                           'codec': worker.get('selection', {}).get('music_codec')})
        emit('progress', {'title': self.title, 'position': self.queue_position[0],
                          'playlists': self.queue_position[1], 'expected': self.expected,
                          'pending': pending, 'verified': self.metrics['saved'],
                          'failed': self.metrics['failed'], 'existing': self.existing, 'active': active})


def queue_state(library):
    queue = saved_queue()
    titles = {item['id']: label(item['title'])[:160] for item in library.playlists()}
    return {'queued': len(queue), 'queue': [{'id': pid, 'title': titles.get(pid)} for pid, _ in queue[:100]]}


def library_state(library):
    return queue_state(library) | {
        'playlists': [{'id': item['id'], 'title': label(item['title'])[:160]} for item in library.playlists()],
        'history': library.download_history(),
    }


def selected_playlist(library, request):
    pid = request.get('playlist')
    if pid:
        playlist = library.playlist(pid)
        if not playlist:
            raise Failure('input', 'The selected playlist is no longer tracked.')
        return playlist
    return None


def verify_destination(value):
    if value is None or value == {} or value == {'root': '', 'mode': '', 'folder': ''}:
        return None
    if (not isinstance(value, dict) or set(value) != {'root', 'mode', 'folder'}
            or any(not isinstance(item, str) for item in value.values())
            or value['mode'] not in ('root', 'existing', 'new')):
        raise Failure('input', 'Invalid download destination.')
    root = value['root']
    allowed = json.loads(os.environ.get('SPOTLABS_DOWNLOADER_ROOTS', 'null'))
    if allowed is not None and root not in allowed:
        raise Failure('path', 'Choose a configured SpotLabs library folder.')
    base = destination_root(root)
    folder = value['folder']
    if value['mode'] == 'root':
        if folder:
            raise Failure('input', 'Choose a folder mode before supplying a playlist folder.')
    else:
        if folder.casefold() in ('.spotlabs-download-stage', '.spotlabs-metadata') or units(folder) > 100:
            raise Failure('path', 'Choose a short playlist name outside SpotLabs service folders.')
        child = safe_child(base, folder)
        if value['mode'] == 'existing' and not child.is_dir():
            raise Failure('path', 'The selected playlist folder is unavailable.')
    return value


def run_operation(library, request, stop, cancel):
    action = request['action']
    settings = load_settings()
    if action == 'status':
        return library_state(library)
    if action == 'profiles':
        return profiles()
    if action == 'diagnostics':
        return {'tools': installed_versions(),
                'freeBytes': shutil.disk_usage(SAVES).free, 'canRollback': WINDOWS and LAST_UPDATE.is_file()}
    if action == 'check-updates':
        if not WINDOWS:
            raise Failure('dependency', 'Check system package updates with your package manager.')
        try:
            installed, updates = available_updates()
        except (OSError, ValueError, RuntimeError):
            raise Failure('dependency', 'Could not check the official downloader releases.') from None
        return {'tools': installed, 'availableUpdates': updates, 'freeBytes': shutil.disk_usage(SAVES).free,
                'canRollback': LAST_UPDATE.is_file()}
    if action == 'settings':
        return {key: settings[key] for key in DEFAULTS if key != 'firefox_profile'}
    if action == 'save-settings':
        changes = request.get('settings', {})
        editable = SETTING_RANGES.keys() | {'adaptive', 'aria2', 'audio_quality'}
        if not isinstance(changes, dict) or changes.keys() - editable:
            raise Failure('input', 'Invalid downloader settings.')
        for key, value in changes.items():
            if key in ('adaptive', 'aria2'):
                valid = type(value) is bool
            elif key == 'audio_quality':
                valid = value in ('best', 'standard')
            else:
                low, high = SETTING_RANGES[key]
                valid = type(value) is int and low <= value <= high
            if not valid:
                raise Failure('input', f'Invalid {key} setting.')
            settings[key] = value
        if settings['max_workers'] < settings['workers']:
            raise Failure('input', 'Maximum workers must be at least the initial worker count.')
        if 'destination' in request and request['destination'] is not None:
            destination = verify_destination(request['destination'])
            if destination and destination['mode'] == 'new':
                raise Failure('input', 'Choose a reusable library root or existing playlist as the default.')
            settings['destination'] = destination or {}
        write_json(SETTINGS, settings)
        return {'saved': True}
    if action == 'reset-profile':
        settings['firefox_profile'] = ''
        write_json(SETTINGS, settings)
        return {'reset': True}
    if action == 'update':
        if not WINDOWS:
            raise Failure('dependency', 'Update these dependencies using your system package manager.')
        installed = ensure_dependencies(force=True, with_firefox=False)
        return {'tools': {name: item.get('version') for name, item in installed.items()},
                'canRollback': LAST_UPDATE.is_file()}
    if action == 'rollback-update':
        if not WINDOWS:
            raise Failure('dependency', 'Restore system-managed dependencies with your package manager.')
        return {'tools': rollback_dependency_update(), 'canRollback': LAST_UPDATE.is_file()}
    if action == 'open-logs':
        open_local(ROOT / 'logs')
        return {}
    if action == 'open-destination':
        playlist = selected_playlist(library, request)
        destination = library.folder(playlist) if playlist else SAVES
        if not destination.is_dir():
            raise Failure('path', 'The download destination is currently unavailable.')
        open_local(destination)
        return {}
    if action == 'verify':
        report = verify_library(library, stop, selected_playlist(library, request))
        return library_state(library) | {'verification': report, 'paused': stop.is_set()}
    if action == 'clear-queue':
        write_json(QUEUE, [])
        return library_state(library)
    if action == 'clear-completed-history':
        removed = library.clear_completed_downloads()
        return library_state(library) | {'historyRemoved': removed}
    if action == 'import-tracking':
        source = (request.get('sourceDatabase') or '').strip().strip('"')
        imported = import_tracking(library, source)
        return library_state(library) | {'imported': imported}

    profile = profile_for(request)
    urls = request.get('urls', [])
    if not isinstance(urls, list) or len(urls) > 100 or any(not isinstance(url, str) for url in urls):
        raise Failure('input', 'Supply at most 100 playlist URLs.')
    jobs = [parse_playlist(url) for url in urls]
    required = ('yt-dlp', 'ffprobe', 'ffmpeg', 'deno')
    if any(not tool(name).is_file() for name in required):
        raise Failure('dependency', 'Downloader dependencies are missing or need repair.')

    def use_profile(_settings, _stop, _log):
        return profile

    if action == 'auth':
        if not profile:
            raise Failure('auth', 'Choose a Firefox profile and confirm permission first.')
        present = read_cookie_status(profile, settings, stop)
        if present:
            catalog('https://www.youtube.com/playlist?list=LL', profile, settings, stop, verify=True)
        return {'signedIn': present}
    if action == 'preview':
        if len(jobs) != 1:
            raise Failure('input', 'Enter one playlist URL for preview.')
        title, entries, total = catalog(jobs[0][1], profile, settings, stop)
        return {'title': title, 'accessible': sum(bool(entry[0]) for entry in entries), 'total': total}
    if action == 'repair-artwork':
        report = repair_artwork(library, settings, stop, use_profile, selected_playlist(library, request))
        return library_state(library) | {'artwork': report, 'paused': stop.is_set()}
    if action not in ('download', 'resume', 'retry', 'sync', 'upgrade'):
        raise Failure('input', 'Unknown downloader operation.')
    durable = action == 'download'
    if not jobs and action == 'resume' and not request.get('playlist'):
        jobs = saved_queue()
        durable = bool(jobs)
    if not jobs and action != 'download':
        chosen = request.get('playlist')
        jobs = [(item['id'], item['url']) for item in library.playlists()
                if not chosen or chosen == item['id']]
    if not jobs:
        raise Failure('input', 'There is no playlist selected for this operation.')
    destination = None
    if action == 'download':
        destination = verify_destination(request.get('destination', settings['destination']))
        if destination and destination['mode'] == 'new' and len(jobs) > 1:
            raise Failure('input', 'Use a library root or existing playlist for a batch of source playlists.')
    outcomes = run_queue(library, jobs, action, settings, stop, durable=durable,
                         profile_resolver=use_profile, dashboard_factory=EventDashboard, event=emit, cancel=cancel,
                         destination=destination, queue_changed=lambda: emit('queue', queue_state(library)))
    return library_state(library) | {'outcomes': outcomes, 'paused': stop.is_set(), 'cancelled': cancel.is_set()}


def monitor(stop, cancel, waiting):
    while True:
        while b'\n' in waiting:
            line, waiting = waiting.split(b'\n', 1)
            if line == b'pause':
                stop.set()
            if line == b'cancel':
                cancel.set()
                stop.set()
        chunk = os.read(0, 256)
        if not chunk or len(waiting) > 512:
            stop.set()
            return
        waiting += chunk

def read_request():
    waiting = b''
    while b'\n' not in waiting:
        chunk = os.read(0, 4096)
        if not chunk or len(waiting) + len(chunk) > MAX_REQUEST:
            raise Failure('input', 'Invalid downloader request size.')
        waiting += chunk
    return waiting.split(b'\n', 1)


def main():
    stop, cancel = threading.Event(), threading.Event()
    try:
        line, waiting = read_request()
        request = json.loads(line)
        if (not isinstance(request, dict) or not isinstance(request.get('action'), str)
                or request.keys() - {'action', 'urls', 'playlist', 'profile', 'browserConsent', 'settings', 'sourceDatabase', 'destination'}):
            raise Failure('input', 'Invalid downloader request.')
        if (request.get('profile') is not None and not isinstance(request['profile'], str)
                or request.get('playlist') is not None and not isinstance(request['playlist'], str)
                or request.get('sourceDatabase') is not None and not isinstance(request['sourceDatabase'], str)):
            raise Failure('input', 'Invalid selection.')
        threading.Thread(target=monitor, args=(stop, cancel, waiting), daemon=True).start()
        prepare_directories()
        with library_lock(), redirect_stdout(sys.stderr):
            library = open_library()
            try:
                for _ in library.recover():
                    pass
                result = run_operation(library, request, stop, cancel)
            finally:
                library.close()
        emit('result', result)
        return 0
    except Failure as error:
        emit('error', {'code': error.code, 'message': label(str(error), 'Downloader operation failed.')})
    except (OSError, ValueError, RuntimeError):
        emit('error', {'code': 'operation', 'message': 'The download operation could not be completed. Check local diagnostics.'})
    return 1


if __name__ == '__main__':
    sys.exit(main())
