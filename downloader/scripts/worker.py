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

from dependencies import LAST_UPDATE, ROOT, STATE, TOOLS, WINDOWS, ensure_dependencies, library_lock, rollback_dependency_update, tool, version, write_json
from engine import Failure, catalog, firefox_profiles, parse_playlist, read_cookie_status
from library import Library, SETTINGS, SessionLog, load_settings
from music import QUEUE, SAVES, repair_artwork, run_queue, saved_queue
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


def library_state(library):
    return {'playlists': [{'id': item['id'], 'title': item['title']} for item in library.playlists()],
            'queued': len(saved_queue())}


def run_operation(library, request, stop, cancel):
    action = request['action']
    settings = load_settings()
    if action == 'status':
        return library_state(library)
    if action == 'profiles':
        return profiles()
    if action == 'diagnostics':
        return {'tools': {name: version(tool(name)) for name in TOOLS},
                'freeBytes': shutil.disk_usage(SAVES).free, 'canRollback': WINDOWS and LAST_UPDATE.is_file()}
    if action == 'settings':
        return {key: settings[key] for key in ('workers', 'max_workers', 'fragments', 'reserve_mib', 'adaptive')}
    if action == 'save-settings':
        limits = {'workers': (1, 8), 'max_workers': (1, 8), 'fragments': (1, 8), 'reserve_mib': (64, 32768)}
        changes = request.get('settings', {})
        if not isinstance(changes, dict) or changes.keys() - (limits.keys() | {'adaptive'}):
            raise Failure('input', 'Invalid downloader settings.')
        for key, value in changes.items():
            if key == 'adaptive':
                valid = type(value) is bool
            else:
                low, high = limits[key]
                valid = type(value) is int and low <= value <= high
            if not valid:
                raise Failure('input', f'Invalid {key} setting.')
            settings[key] = value
        if settings['max_workers'] < settings['workers']:
            raise Failure('input', 'Maximum workers must be at least the initial worker count.')
        write_json(SETTINGS, settings)
        return {'saved': True}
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
        from music import open_local
        open_local(ROOT / 'logs')
        return {}
    if action == 'open-destination':
        from music import open_local
        open_local(SAVES)
        return {}
    if action == 'verify':
        verify_library(library, stop)
        return library_state(library)
    if action == 'clear-queue':
        write_json(QUEUE, [])
        return library_state(library)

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
        repair_artwork(library, settings, stop, use_profile)
        return library_state(library)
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
    outcomes = run_queue(library, jobs, action, settings, stop, durable=durable,
                         profile_resolver=use_profile, dashboard_factory=EventDashboard, event=emit, cancel=cancel)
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
    from engine import label
    stop, cancel = threading.Event(), threading.Event()
    try:
        line, waiting = read_request()
        request = json.loads(line)
        if (not isinstance(request, dict) or not isinstance(request.get('action'), str)
                or request.keys() - {'action', 'urls', 'playlist', 'profile', 'browserConsent', 'settings'}):
            raise Failure('input', 'Invalid downloader request.')
        if (request.get('profile') is not None and not isinstance(request['profile'], str)
                or request.get('playlist') is not None and not isinstance(request['playlist'], str)):
            raise Failure('input', 'Invalid selection.')
        threading.Thread(target=monitor, args=(stop, cancel, waiting), daemon=True).start()
        for name in ('backups', 'bin', 'cache', 'config', 'logs', 'state', 'temp'):
            (ROOT / name).mkdir(mode=0o700, parents=True, exist_ok=True)
        with library_lock(), redirect_stdout(sys.stderr):
            SAVES.mkdir(mode=0o700, parents=True, exist_ok=True)
            staging = ROOT / 'temp' / 'tracks'
            backups = ROOT / 'backups' / 'audio'
            if SAVES.stat().st_dev != ROOT.stat().st_dev:
                staging = SAVES / '.spotlabs-download-stage' / 'tracks'
                backups = SAVES / '.spotlabs-download-stage' / 'backups'
                if staging.parent.is_symlink() or staging.parent.is_junction():
                    raise Failure('path', 'The download staging directory is redirected.')
            library = Library(STATE, SAVES, staging, backups)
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
