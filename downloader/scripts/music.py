import argparse
import json
import os
from pathlib import Path
import shutil
import signal
import sys
import threading

from dependencies import (BIN, ROOT, STATE, TOOLS, VERSIONS, dependencies_need_repair,
                          ensure_dependencies, firefox_installed, is_redirected, library_lock,
                          version, write_json, WINDOWS, tool)
from engine import Failure, catalog, finalize_audio, get_artwork, parse_playlist
from library import Library, SETTINGS, SessionLog, load_settings
from workflow import choose_profile, fmt_size, process_playlist, verify_library


SAVES = Path(os.environ.get('SPOTLABS_DOWNLOADER_SAVES', ROOT.parent / 'saves')).resolve()
QUEUE = STATE / 'queue.json'
MENU = """
MUSIC DOWNLOADER
Original audio | YouTube Music | Firefox

  01  Download a playlist          07  Verify music library
  02  Download multiple playlists  08  View download logs
  03  Resume interrupted downloads 09  Test Firefox authentication
  04  Retry failed downloads       10  Update dependencies
  05  Sync existing playlists      11  Diagnostics
  06  Upgrade existing audio       12  Settings
  00  Exit
"""


def prepare_directories():
    for name in ('backups', 'bin', 'cache', 'config', 'logs', 'state', 'temp'):
        path = ROOT / name
        if is_redirected(path):
            raise Failure('path', 'A downloader service directory is redirected.')
        path.mkdir(mode=0o700, parents=True, exist_ok=True)


def saved_queue():
    return [parse_playlist(item['url'] if isinstance(item, dict) else item) for item in queue_records()]


def queue_records():
    if not QUEUE.is_file():
        return []
    return json.loads(QUEUE.read_text(encoding='utf-8'))


def open_library():
    SAVES.mkdir(mode=0o700, parents=True, exist_ok=True)
    staging, backups = ROOT / 'temp' / 'tracks', ROOT / 'backups' / 'audio'
    if SAVES.stat().st_dev != ROOT.stat().st_dev:
        work = SAVES / '.spotlabs-download-stage'
        if is_redirected(work):
            raise Failure('path', 'The download staging directory is redirected.')
        work.mkdir(mode=0o700, exist_ok=True)
        staging, backups = work / 'tracks', work / 'backups'
    return Library(STATE, SAVES, staging, backups)


def run_queue(library, jobs, mode, settings, stop, durable=False, cancel=None,
              queue_changed=None, destination=None, **workflow_options):
    unique = dict(jobs)
    destinations = {}
    if durable:
        for record in queue_records():
            pid, url = parse_playlist(record['url'] if isinstance(record, dict) else record)
            unique.setdefault(pid, url)
            if isinstance(record, dict):
                destinations[pid] = record['destination']
        if destination:
            for pid, _ in jobs:
                destinations[pid] = destination
        records = [{'url': url, 'destination': destinations[pid]} if pid in destinations else url
                   for pid, url in unique.items()]
        write_json(QUEUE, records)
        if queue_changed:
            queue_changed()
    outcomes = []
    for index, (pid, url) in enumerate(unique.items(), 1):
        if stop.is_set():
            break
        outcome = process_playlist(library, pid, url, mode, settings, stop, (index, len(unique)),
                                   destination=destinations.get(pid), **workflow_options)
        outcomes.append(outcome)
        if durable and (outcome != 'paused' and not stop.is_set() or cancel and cancel.is_set()):
            write_json(QUEUE, records[index:])
            if queue_changed:
                queue_changed()
        if outcome == 'paused' or stop.is_set():
            break
    return outcomes


def select_playlists(library):
    known = library.playlists()
    if not known:
        print('There are no playlists in the download state yet.')
        return []
    for index, item in enumerate(known, 1):
        print(f'  {index:2}  {item["title"]}')
    option = input('Playlist number, A for all, or Enter to return  ').strip().lower()
    if option == 'a':
        return [(item['id'], item['url']) for item in known]
    if option.isdecimal() and 1 <= int(option) <= len(known):
        item = known[int(option) - 1]
        return [(item['id'], item['url'])]
    return []


def test_authentication(settings, stop):
    log = SessionLog('Firefox-authentication')
    try:
        profile = choose_profile(settings, stop, log)
        catalog('https://www.youtube.com/playlist?list=LL', profile, settings, stop, verify=True)
        result = 'Firefox cookies were read, and YouTube returned the signed-in Liked videos playlist.'
        log.write(result, 'authentication.log')
        log.summary({'status': 'verified sign-in'})
        print(result)
        print('Premium stream availability is checked during track extraction.')
        return True
    except Failure as error:
        print(error)
        log.write(str(error), 'authentication.log')
        log.summary({'status': 'unverified', 'reason': str(error)})
        return False


def diagnostics():
    print(f'Downloader directory  {ROOT}\nMusic destination    {SAVES}')
    print(f'Portable Python      {sys.version.split()[0]}')
    print(f'Free disk space      {fmt_size(shutil.disk_usage(SAVES).free)}')
    for name in TOOLS:
        print(f'{name:20} {version(tool(name)) or "unavailable"}')
    if VERSIONS.is_file():
        print(f'Dependency records    {VERSIONS}')


def repair_artwork(library, settings, stop, profile_resolver=choose_profile, playlist=None):
    playlists = (playlist,) if playlist else library.playlists()
    todo = [(playlist, track) for playlist in playlists
            for track in library.tracks(playlist['id']) if track.get('filename')
            and not track.get('audio', {}).get('artwork_present') and library.unchanged(playlist, track)]
    if not todo:
        print('There are no verified tracks queued for artwork repair.')
        return {'repaired': 0, 'total': 0, 'attempted': 0}
    log = SessionLog('artwork-repair')
    profile = profile_resolver(settings, stop, log)
    success, attempted = 0, 0
    for playlist, track in todo:
        if stop.is_set():
            break
        attempted += 1
        directory = library.track_temp(playlist['id'], track['id'])
        try:
            get_artwork(track['id'], directory, profile, settings, stop)
            current = library.track_path(playlist, track)
            local_copy = directory / f'repair-audio{current.suffix}'
            shutil.copy2(current, local_copy)
            target, probe = finalize_audio(local_copy, track['source'], stop)
            if probe['artwork_present']:
                updated = library.publish(playlist, track, target, track['source'], probe)
                log.quality(playlist, updated, library.track_path(playlist, updated))
                success += 1
            else:
                log.failure(track, probe['artwork_status'])
            library.cleanup(playlist['id'], track['id'])
        except Failure as error:
            log.failure(track, str(error))
            if error.code in ('cancelled', 'auth', 'access', 'throttle', 'disk'):
                break
    print(f'Artwork repaired for {success} of {len(todo)} tracked files.\nLogs  {log.path}')
    return {'repaired': success, 'total': len(todo), 'attempted': attempted}


def open_local(path):
    if WINDOWS:
        os.startfile(str(path))
    else:
        import subprocess
        subprocess.Popen(['xdg-open', str(path)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)


def settings_menu(settings):
    print(f'Workers {settings["workers"]} | Adaptive {"on" if settings["adaptive"] else "off"} | '
          f'aria2 auto selection {"on" if settings["aria2"] else "off"}')
    print(f'Authentication refresh at {settings["cookie_batch_size"]} tracks or {settings["cookie_max_minutes"]} minutes')
    option = input('E to open settings.json, R to reset Firefox profile selection, Enter to return  ').strip().lower()
    if option == 'e':
        open_local(SETTINGS)
        print('Changes take effect when the next operation starts.')
    elif option == 'r':
        settings['firefox_profile'] = ''
        write_json(SETTINGS, settings)
        print('Firefox profile selection will be detected again on the next operation.')


def launch_menu(library, stop):
    while True:
        stop.clear()
        settings = load_settings()
        destination = settings['destination'] or None
        print(MENU)
        try:
            value = input('Enter an option or paste a playlist URL  ').strip()
            if value in ('00', '0', 'exit', 'quit'):
                return
            if value.startswith(('https://', 'http://', '"https://', '"http://')):
                run_queue(library, [parse_playlist(value)], 'download', settings, stop, durable=True, destination=destination)
            elif value in ('01', '1'):
                run_queue(library, [parse_playlist(input('Playlist URL  '))], 'download', settings, stop, durable=True, destination=destination)
            elif value in ('02', '2'):
                jobs = []
                print('Paste one playlist URL per line. Press Enter on a blank line to start.')
                while line := input('Playlist URL  ').strip():
                    try:
                        jobs.append(parse_playlist(line))
                    except Failure as error:
                        print(error)
                if jobs:
                    run_queue(library, jobs, 'download', settings, stop, durable=True, destination=destination)
            elif value in ('03', '3'):
                queued = saved_queue()
                if queued:
                    run_queue(library, queued, 'resume', settings, stop, durable=True)
                else:
                    run_queue(library, select_playlists(library), 'resume', settings, stop)
            elif value in ('04', '4', '05', '5', '06', '6'):
                mode = {'4': 'retry', '5': 'sync', '6': 'upgrade'}[value[-1]]
                run_queue(library, select_playlists(library), mode, settings, stop)
            elif value in ('07', '7'):
                if input('Enter to verify tracked audio or R to repair missing artwork  ').strip().lower() == 'r':
                    repair_artwork(library, settings, stop)
                else:
                    verify_library(library, stop)
            elif value in ('08', '8'):
                open_local(ROOT / 'logs')
            elif value in ('09', '9'):
                test_authentication(settings, stop)
            elif value == '10':
                print('Checking official releases for updates.')
                for name, item in ensure_dependencies(force=True).items():
                    print(f'{name}  {item["version"]}')
            elif value == '11':
                diagnostics()
            elif value == '12':
                settings_menu(settings)
            elif value:
                print('Enter a menu number or a valid YouTube playlist URL.')
        except EOFError:
            return
        except (Failure, OSError, RuntimeError, ValueError) as error:
            print(f'Operation paused. {error}')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--acceptance', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--diagnostics', action='store_true')
    parser.add_argument('--test-authentication', action='store_true')
    args = parser.parse_args()
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    if hasattr(signal, 'SIGBREAK'):
        signal.signal(signal.SIGBREAK, lambda *_: stop.set())
    try:
        prepare_directories()
        with library_lock():
            if dependencies_need_repair() or (WINDOWS and not firefox_installed()):
                print('Repairing downloader dependencies.')
                ensure_dependencies()
            settings = load_settings()
            library = open_library()
            try:
                for message in library.recover():
                    print(message)
                if args.acceptance:
                    (ROOT / 'tests').mkdir(parents=True, exist_ok=True)
                    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tests'))
                    from acceptance import acceptance
                    return acceptance(settings, stop)
                if args.diagnostics:
                    diagnostics()
                elif args.test_authentication:
                    return 0 if test_authentication(settings, stop) else 2
                else:
                    launch_menu(library, stop)
            finally:
                library.close()
    except (Failure, OSError, RuntimeError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
