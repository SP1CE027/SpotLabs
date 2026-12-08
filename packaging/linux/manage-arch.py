"""Install and roll back a pinned native Spotify package through pacman."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
PACMAN = Path('/usr/bin/pacman')
CONF = Path('/usr/bin/pacman-conf')
VERSION = re.compile(r'(?:[0-9]+:)?[0-9][a-zA-Z0-9.+_~-]*-[0-9][0-9.]*\Z')
NAME = 'spotify'


def run(*args, capture=False, check=True, elevate=False):
    return subprocess.run([*(['/usr/bin/sudo'] if elevate else []), *args], text=True, check=check,
                          stdout=subprocess.PIPE if capture else None, timeout=300)


def installed_version():
    result = run(PACMAN, '-Q', NAME, check=False, capture=True)
    if result.returncode:
        return None
    name, _, version = result.stdout.strip().partition(' ')
    if name != NAME or not VERSION.fullmatch(version):
        raise RuntimeError('The native Spotify package could not be identified.')
    return version


def status():
    version = installed_version()
    pins = run(CONF, 'IgnorePkg', capture=True, check=False).stdout.split() if CONF.is_file() else []
    from fnmatch import fnmatchcase
    return {'type': 'pacman', 'version': version,
            'hold': 'Managed in pacman.conf' if any(fnmatchcase(NAME, item) for item in pins) else 'Unlocked'}


def inspect(package, version):
    info = run('/usr/bin/bsdtar', '-xOf', package, '.PKGINFO', capture=True).stdout
    fields = dict(line.split(' = ', 1) for line in info.splitlines() if ' = ' in line)
    if (fields.get('pkgname'), fields.get('pkgver'), fields.get('arch')) != (NAME, version, 'x86_64'):
        raise RuntimeError('The native package name, version or architecture did not match.')


def prepare(policy, source, version, target):
    if source is None or not source.is_file() or source.is_symlink():
        raise RuntimeError('Provide the retained exact Spotify package and its detached signature.')
    signature = Path(str(source) + '.sig')
    if not signature.is_file() or signature.is_symlink() or signature.stat().st_size > 65536:
        raise RuntimeError('The detached native package signature is missing or invalid.')
    pin = next((pin for pin in policy.get('linuxArchInstallers', []) if pin.get('version') == version), {})
    if source.stat().st_size > 256 * 1024**2 or not re.fullmatch(r'[a-f0-9]{64}', pin.get('sha256', '')):
        raise RuntimeError('The native package has no approved size and digest.')
    shutil.copyfile(source, target)
    with target.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != pin['sha256']:
            raise RuntimeError('The native package did not match the pinned SHA-256 digest.')
    inspect(target, version)
    detached = Path(str(target) + '.sig')
    shutil.copyfile(signature, detached)
    run('/usr/bin/pacman-key', '--verify', detached, target, elevate=True)


def apply(package, version):
    run(PACMAN, '-U', '--', package, elevate=True)
    if installed_version() != version:
        raise RuntimeError('pacman did not install the requested Spotify version.')


def restore(state, policy, record):
    previous = record['previous']
    if previous is None:
        if installed_version():
            run(PACMAN, '-R', '--', NAME, elevate=True)
        return
    if not isinstance(previous, str) or not VERSION.fullmatch(previous):
        raise RuntimeError('The previous native package record is invalid.')
    source = state / 'spotify-pacman-packages' / (previous.replace(':', '_') + '.pkg.tar.zst')
    with tempfile.TemporaryDirectory(prefix='pacman-restore-', dir=state) as work:
        staged = Path(work) / 'spotify.pkg.tar.zst'
        prepare(policy, source, previous, staged)
        apply(staged, previous)


def change(args, state, common):
    policy = json.loads((HERE / 'compatibility.json').read_text(encoding='utf-8-sig'))
    pending, previous = (state / f'spotify-pacman-{stage}.json' for stage in ('pending', 'previous'))
    read = common['saved_json']
    record = common['record']
    if read(pending) and args.action != 'recover':
        raise RuntimeError('Recover the interrupted native Spotify change first.')
    if args.action in ('rollback', 'recover'):
        journal = pending if args.action == 'recover' else previous
        transaction = read(journal)
        if not transaction:
            raise RuntimeError('No native Spotify recovery record is available.')
        restore(state, policy, transaction)
        journal.unlink()
        return
    approved = policy.get('linuxArchApproved', [])
    version = args.version or (approved[0] if approved else '')
    if not VERSION.fullmatch(version) or version not in approved:
        raise RuntimeError('No matching native Arch Spotify package has been approved for this release.')
    current = installed_version()
    if version == current:
        return
    store = state / 'spotify-pacman-packages'
    if store.is_symlink():
        raise RuntimeError('The native Spotify recovery directory was redirected.')
    store.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='pacman-prepare-', dir=state) as work:
        target = Path(work) / 'spotify.pkg.tar.zst'
        prepare(policy, args.package, version, target)
        if current:
            saved = Path(work) / 'previous.pkg.tar.zst'
            prepare(policy, args.previous_package, current, saved)
            path = store / (current.replace(':', '_') + '.pkg.tar.zst')
            saved.replace(path)
            Path(str(saved) + '.sig').replace(Path(str(path) + '.sig'))
        transaction = {'previous': current, 'target': version}
        record(pending, transaction)
        try:
            apply(target, version)
        except (OSError, RuntimeError, subprocess.SubprocessError):
            restore(state, policy, transaction)
            pending.unlink()
            raise
        record(previous, transaction)
        pending.unlink()


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('status', 'install', 'rollback', 'recover'))
    parser.add_argument('--version')
    parser.add_argument('--package', type=Path)
    parser.add_argument('--previous-package', type=Path)
    parser.add_argument('--consent', action='store_true')
    args = parser.parse_args()
    if os.geteuid() == 0:
        parser.error('Run as the desktop user. pacman uses sudo for the selected package operation.')
    try:
        if not PACMAN.is_file():
            raise RuntimeError('This Spotify manager requires native pacman.')
        if args.action == 'status':
            print(json.dumps(status()))
        elif not args.consent:
            parser.error('Native Spotify changes require explicit --consent.')
        else:
            common = runpy.run_path(str(HERE / 'manage-spotify.py'))
            if any(path.name.isdecimal() and running_spotify(path) for path in Path('/proc').iterdir()):
                raise RuntimeError('Close Spotify before changing the native package.')
            state = common['state_dir']()
            with common['maintenance_lock'](state):
                change(args, state, common)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, f'{error}\n')


def running_spotify(path):
    try:
        return (path / 'exe').readlink().name == 'spotify'
    except (FileNotFoundError, PermissionError, ProcessLookupError):
        return False


if __name__ == '__main__':
    main()
