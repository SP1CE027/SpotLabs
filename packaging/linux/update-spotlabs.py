"""Stage and install a signed SpotLabs Linux update for the current user."""

import argparse
from contextlib import contextmanager
from datetime import date, datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request


def xdg(variable, default):
    path = Path(os.environ.get(variable, ''))
    return path if path.is_absolute() else Path.home() / default


APP = xdg('XDG_DATA_HOME', '.local/share') / 'spotlabs'
STATE = xdg('XDG_STATE_HOME', '.local/state') / 'spotlabs'
PENDING = STATE / 'update-pending.json'
CURRENT = APP / 'current'
RELEASE = re.compile(r'release-[a-f0-9]{20}\Z')
TAG = re.compile(r'v([0-9]{2})\.([1-9][0-9]?)\.([1-9][0-9]?)\Z')


def read(path):
    if path.is_symlink():
        raise RuntimeError('The update record was redirected.')
    return json.loads(path.read_text(encoding='utf-8-sig'))


def write(path, value):
    with tempfile.TemporaryDirectory(prefix='.update-state-', dir=STATE) as directory:
        pending = Path(directory) / 'pending'
        pending.write_text(json.dumps(value) + '\n', encoding='utf-8')
        pending.replace(path)


def runtime_slot(name, optional=False):
    path = APP / name
    if optional and not path.exists() and not path.is_symlink():
        return None
    if not path.is_symlink() or not RELEASE.fullmatch(str(target := path.readlink())):
        raise RuntimeError(f'No valid SpotLabs {name} slot is installed.')
    return str(target)


@contextmanager
def lock(name):
    if STATE.is_symlink():
        raise RuntimeError('The SpotLabs state directory was redirected.')
    STATE.mkdir(parents=True, exist_ok=True)
    fd = os.open(STATE / name, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w') as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('Stop the running backend or other update before proceeding.') from None
        yield


def extract_release(archive, destination):
    names = set()
    expanded = 0
    with tarfile.open(archive, 'r:gz') as bundle:
        for item in bundle:
            path = PurePosixPath(item.name)
            if path == PurePosixPath('.') and item.isdir():
                continue
            if path.is_absolute() or '..' in path.parts or path in names or not (item.isdir() or item.isfile()):
                raise RuntimeError('The signed archive contains an unsafe or duplicate entry.')
            names.add(path)
            expanded += item.size
            if len(names) > 1000 or expanded > 800 * 1024**2:
                raise RuntimeError('The signed archive exceeds the extraction limit.')
            target = destination.joinpath(*path.parts)
            if item.isdir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with bundle.extractfile(item) as source, target.open('xb') as output:
                    shutil.copyfileobj(source, output)


def read_version(tag):
    if match := TAG.fullmatch(tag):
        try:
            year, month, day = map(int, match.groups())
            return date(2000 + year, month, day)
        except ValueError:
            pass
    raise RuntimeError('Expected a valid date-based SpotLabs version.')


def installed_spotify():
    import runpy
    common = runpy.run_path(str(CURRENT / 'manage-spotify.py'))
    if common['package_system']() == 'pacman':
        arch = runpy.run_path(str(CURRENT / 'manage-arch.py'))
        return arch['installed_version']() or ''
    if not Path('/usr/bin/dpkg-query').is_file():
        return ''
    result = subprocess.run(['/usr/bin/dpkg-query', '-W', '-f=${Version}', 'spotify-client'],
                            capture_output=True, text=True, timeout=5)
    return result.stdout.strip() if result.returncode == 0 else ''


def setup(script, action):
    subprocess.run(['/bin/sh', script, action], check=True, timeout=180)


def check_health(policy):
    backend = subprocess.Popen([APP / 'run-backend.sh'], stdout=subprocess.DEVNULL)
    try:
        settings = read(STATE / 'config.json')
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for _ in range(60):
            if backend.poll() is not None:
                break
            settings = read(STATE / 'config.json')
            port = settings['Port']
            if isinstance(port, int) and 1024 <= port <= 65535:
                request = urllib.request.Request(f'http://127.0.0.1:{port}/v1/health',
                    headers={'Origin': 'https://xpui.app.spotify.com', 'Authorization': 'Bearer ' + settings['Token']})
                try:
                    with opener.open(request, timeout=1) as response:
                        health = json.load(response)
                    if (str(backend.pid) == str(health.get('pid')) and health.get('audio') == 'ready'
                            and health.get('version') == policy['backendVersion']
                            and health.get('protocol') == policy['backendProtocol']):
                        return
                except (OSError, ValueError):
                    pass
            time.sleep(0.2)
        raise RuntimeError('Updated backend did not pass authenticated audio readiness.')
    finally:
        if backend.poll() is None:
            backend.terminate()
            try:
                backend.wait(timeout=5)
            except subprocess.TimeoutExpired:
                backend.kill()
                backend.wait(timeout=5)


def switch_slots(active, previous, settings=None):
    with lock('backend.lock'), tempfile.TemporaryDirectory(prefix='.recover-update-', dir=APP) as work:
        for slot in (active, previous):
            if slot is not None and (not RELEASE.fullmatch(slot) or (APP / slot).is_symlink() or not (APP / slot).is_dir()):
                raise RuntimeError('A Linux rollback slot is missing or invalid.')
        for name, slot in (('previous', previous), ('current', active)):
            if slot is None:
                (APP / name).unlink(missing_ok=True)
                continue
            link = Path(work) / name
            link.symlink_to(slot, target_is_directory=True)
            link.replace(APP / name)
        if settings is not None:
            write(STATE / 'config.json', settings)


def recover(record):
    switch_slots(record['active'], record['previous'], record['settings'])


def history(action, version):
    path = STATE / 'update-history.ndjson'
    if path.is_symlink():
        raise RuntimeError('The update history was redirected.')
    with path.open('a', encoding='utf-8') as output:
        output.write(json.dumps({'at': datetime.now(timezone.utc).isoformat(),
                                 'action': action, 'version': version}) + '\n')


def update(args):
    policy = read(CURRENT / 'compatibility.json')
    if read_version(args.version) < read_version(policy['release']) or (
            args.version == policy['release'] and policy.get('releaseVerified')):
        raise RuntimeError('This SpotLabs release is already installed or older.')
    trust = CURRENT / 'update-trust.pub'
    if not trust.is_file() or trust.is_symlink():
        raise RuntimeError('There is no trusted SpotLabs release signing key in this installation.')
    with tempfile.TemporaryDirectory(prefix='update-', dir=STATE) as directory:
        stage = Path(directory)
        command = [CURRENT / 'spotlabs-backend', '--stage-update',
                   str(args.local_release.resolve(strict=True)) if args.local_release else '',
                   args.version, policy['release'], installed_spotify(), trust, stage]
        with subprocess.Popen(command) as process:
            last = None
            while process.poll() is None:
                progress = stage / 'progress.json'
                if progress.is_file():
                    current = read(progress)
                    if current != last:
                        print(f"Verified download progress: {current['downloaded']} / {current['total']} bytes.", flush=True)
                        last = current
                time.sleep(0.3)
            if process.returncode:
                error = stage / 'error.txt'
                raise RuntimeError(error.read_text() if error.is_file() else 'The updater rejected the package.')
        asset = read(stage / 'verified.json')
        name = f'SpotLabs-{args.version}-linux-x64.tar.gz'
        archive = stage / name
        with archive.open('rb') as stream:
            if asset['name'] != name or hashlib.file_digest(stream, 'sha256').hexdigest() != asset['sha256']:
                raise RuntimeError('The staged package failed its final integrity check.')
        payload = stage / 'payload'
        payload.mkdir()
        extract_release(archive, payload)
        candidate = read(payload / 'compatibility.json')
        if (candidate['release'] != args.version or not candidate['releaseVerified']
                or (payload / 'update-trust.pub').read_bytes().strip() != trust.read_bytes().strip()):
            raise RuntimeError('Release payload metadata or trusted key did not match.')
        if args.action == 'check':
            print(f'SpotLabs {args.version} is compatible and its signed package verified.')
            return
        with lock('backend.lock'):
            record = {'active': runtime_slot('current'), 'previous': runtime_slot('previous', optional=True),
                      'settings': read(STATE / 'config.json'), 'version': args.version}
            write(PENDING, record)
        try:
            setup(payload / 'install-backend.sh', 'install')
            check_health(candidate)
        except Exception:
            recover(record)
            PENDING.unlink()
            history('update-rolled-back', args.version)
            raise
        PENDING.unlink()
        history('installed', args.version)
        print(f'SpotLabs {args.version} installed and authenticated audio readiness passed.')


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('check', 'install', 'recover', 'rollback', 'history'))
    parser.add_argument('--version')
    parser.add_argument('--local-release', type=Path)
    parser.add_argument('--consent', action='store_true')
    args = parser.parse_args()
    if os.geteuid() == 0:
        parser.error('Run as the current SpotLabs desktop user.')
    if args.action not in ('check', 'history') and not args.consent:
        parser.error('Installing or restoring an update requires explicit --consent.')
    try:
        with lock('update.lock'):
            if args.action == 'history':
                path = STATE / 'update-history.ndjson'
                if path.is_file() and not path.is_symlink():
                    print('\n'.join(path.read_text().splitlines()[-30:]))
            elif args.action == 'recover':
                interrupted = read(PENDING)
                recover(interrupted)
                PENDING.unlink()
                history('recovered', interrupted['version'])
            elif PENDING.exists():
                raise RuntimeError('Recover the interrupted update first.')
            elif args.action == 'rollback':
                switch_slots(runtime_slot('previous'), runtime_slot('current'))
                history('rollback', read(CURRENT / 'compatibility.json')['release'])
            elif args.version:
                update(args)
            else:
                parser.error('Select an exact release with --version.')
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
