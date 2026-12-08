"""Manage Spotify's native APT package and the hold owned by this SpotLabs profile."""

import argparse
from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import urllib.parse
import urllib.request


PACKAGE = 'spotify-client'
VERSION = re.compile(r'(?:[0-9]+:)?[0-9][0-9A-Za-z.+~:-]*\Z')
DIGEST = re.compile(r'[a-f0-9]{64}\Z')
APT = '/usr/bin/apt-get'
MARK = '/usr/bin/apt-mark'
DPKG = '/usr/bin/dpkg-query'
DEB = '/usr/bin/dpkg-deb'
BSDTAR = '/usr/bin/bsdtar'
AUTHENTICATED = ('-o', 'APT::Get::AllowUnauthenticated=false',
                 '-o', 'Acquire::AllowInsecureRepositories=false')


def state_dir():
    state = Path(os.environ.get('XDG_STATE_HOME', ''))
    return (state if state.is_absolute() else Path.home() / '.local/state') / 'spotlabs'


def package_system():
    try:
        release = Path('/etc/os-release').read_text(encoding='utf-8').splitlines()
    except OSError:
        release = []
    values = dict(line.split('=', 1) for line in release if line.startswith(('ID=', 'ID_LIKE=')))
    family = (values.get('ID', '') + ' ' + values.get('ID_LIKE', '')).replace('"', '').replace("'", '').split()
    if set(family) & {'arch', 'cachyos', 'manjaro', 'endeavouros', 'garuda'} and Path('/usr/bin/pacman').is_file():
        return 'pacman'
    if Path(DPKG).is_file() and Path(APT).is_file():
        return 'apt'
    if Path('/usr/bin/pacman').is_file():
        return 'pacman'
    return 'unknown'


@contextmanager
def maintenance_lock(state):
    if state.is_symlink():
        raise RuntimeError('Spotify maintenance requires a private local directory.')
    state.mkdir(parents=True, exist_ok=True)
    fd = os.open(state / 'spotify-apt.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'rb+') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('Another Spotify APT operation is in progress.') from None
        yield


def native(command, *args, elevate=False, capture=False, check=True):
    prefix = ['/usr/bin/sudo'] if elevate and os.geteuid() else []
    return subprocess.run([*prefix, command, *map(str, args)], check=check,
                          stdout=subprocess.PIPE if capture else None, text=True, timeout=300)


def installed_version():
    result = native(DPKG, '-W', '-f=${db:Status-Status}\t${Version}', PACKAGE, capture=True, check=False)
    if result.returncode:
        return None
    status, _, version = result.stdout.strip().partition('\t')
    return version if status == 'installed' and VERSION.fullmatch(version) else None


def saved_json(path):
    if path.is_symlink() or path.parent.is_symlink():
        raise RuntimeError('A redirected Spotify maintenance record was detected.')
    return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else None


def record(path, data):
    if path.is_symlink() or path.parent.is_symlink():
        raise RuntimeError('A redirected Spotify maintenance record was detected.')
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode='w', encoding='utf-8', delete=False) as output:
        pending = Path(output.name)
        try:
            json.dump(data, output)
            output.flush()
            os.fsync(output.fileno())
        except BaseException:
            pending.unlink(missing_ok=True)
            raise
    pending.replace(path)


def held():
    return PACKAGE in native(MARK, 'showhold', capture=True).stdout.splitlines()


def hold_status(marker, version):
    owned = saved_json(marker)
    if not held():
        return 'ineffective' if owned else 'unlocked'
    if not owned:
        return 'held outside SpotLabs'
    return 'locked' if owned['version'] == version else 'installed version changed while held'


def lock_package(marker, version):
    if version is None:
        raise RuntimeError('Install the native Spotify APT package before requesting an update hold.')
    existing = hold_status(marker, version)
    if existing != 'unlocked' and existing != 'ineffective':
        if existing == 'locked':
            return
        raise RuntimeError(f'Spotify hold requires attention: {existing}.')
    record(marker, {'version': version})
    native(MARK, 'hold', PACKAGE, elevate=True)
    if not held():
        raise RuntimeError('APT did not apply the Spotify package hold.')


def unlock_package(marker):
    if not saved_json(marker):
        return
    if held():
        native(MARK, 'unhold', PACKAGE, elevate=True)
        if held():
            raise RuntimeError('APT did not clear the SpotLabs package hold.')
    marker.unlink()


def vendor_url(value):
    parsed = urllib.parse.urlsplit(value)
    return (parsed.scheme == 'https' and parsed.netloc == 'repository.spotify.com'
            and parsed.path.startswith('/pool/') and not parsed.query and not parsed.fragment)


class SpotifyRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not vendor_url(newurl):
            raise RuntimeError('Spotify package redirect left the official repository.')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def prepare_package(catalog, version, target, local=None):
    pin = next((entry for entry in catalog if entry.get('version') == version), None)
    if not pin or not DIGEST.fullmatch(pin.get('sha256', '')):
        raise RuntimeError(f'No trusted Spotify package digest is recorded for {version}.')
    maximum = 256 * 1024**2
    if local:
        if local.is_symlink():
            raise RuntimeError('The supplied APT package must be an ordinary file.')
        source = local.open('rb')
    else:
        if not vendor_url(pin.get('url', '')):
            raise RuntimeError('No approved package address is recorded in Spotify’s repository.')
        source = urllib.request.build_opener(SpotifyRedirect()).open(pin['url'], timeout=25)
    with source, target.open('xb') as output:
        digest = hashlib.sha256()
        total = 0
        while block := source.read(1024 * 1024):
            total += len(block)
            if total > maximum:
                raise RuntimeError('The Spotify package exceeds the maximum supported size.')
            digest.update(block)
            output.write(block)
    if digest.hexdigest() != pin['sha256']:
        raise RuntimeError('The Spotify package did not match its trusted SHA-256 digest.')
    fields = {'Package': PACKAGE, 'Version': version, 'Architecture': 'amd64'}
    if Path(DEB).is_file():
        metadata = {field: native(DEB, '-f', target, field, capture=True).stdout.strip() for field in fields}
    else:
        with tempfile.TemporaryDirectory(prefix='spotify-deb-control-', dir=target.parent) as scratch:
            data = deb_member(target, 'control.tar', Path(scratch))
            control = native(BSDTAR, '-xOf', data, './control', capture=True).stdout
            metadata = {key: value.strip() for key, _, value in (line.partition(':') for line in control.splitlines())}
    for field, value in fields.items():
        if metadata.get(field) != value:
            raise RuntimeError(f'The Spotify package has an unexpected {field.lower()}.')


def deb_member(package, name, workspace):
    archive = native(BSDTAR, '-tf', package, capture=True).stdout.splitlines()
    matches = [item for item in archive if item in (name, name + '.xz', name + '.gz', name + '.zst')]
    if len(matches) != 1:
        raise RuntimeError('The pinned Spotify archive has an unexpected Debian package layout.')
    native(BSDTAR, '-xf', package, '-C', workspace, matches[0])
    return workspace / matches[0]


def unpack_private(package, workspace):
    if Path(DEB).is_file():
        native(DEB, '-x', package, workspace)
    else:
        workspace.mkdir()
        data = deb_member(package, 'data.tar', workspace)
        native(BSDTAR, '-xf', data, '-C', workspace)
    return workspace / 'usr/share/spotify'


def apply_package(file, version, marker):
    keep_held = bool(saved_json(marker))
    if held() and not keep_held:
        raise RuntimeError('An existing Spotify hold must be managed outside SpotLabs.')
    flags = ('--allow-change-held-packages',) if keep_held else ()
    native(APT, *AUTHENTICATED, '-y', 'install', '--allow-downgrades', *flags, file, elevate=True)
    if installed_version() != version:
        raise RuntimeError('APT did not install the requested Spotify version.')
    if keep_held:
        native(MARK, 'hold', PACKAGE, elevate=True)
        if not held():
            raise RuntimeError('APT did not reinstate the Spotify hold.')
        record(marker, {'version': version})


def replace_package(state, policy, target, local, rollback_local):
    if target not in policy.get('linuxApproved', []):
        raise RuntimeError('That exact Linux Spotify version is outside the approved compatibility list.')
    current = installed_version()
    if current == target:
        return
    journal = state / 'spotify-apt-pending.json'
    if saved_json(journal):
        raise RuntimeError('Recover the interrupted Spotify package operation first.')
    marker = state / 'spotify-apt-hold.json'
    if held() and not saved_json(marker):
        raise RuntimeError('An existing Spotify hold must be managed outside SpotLabs.')
    # Detect a live vendor application without relying on a shell command line.
    for proc in Path('/proc').iterdir():
        if proc.name.isdecimal():
            try:
                if (proc / 'exe').readlink().name == 'spotify':
                    raise RuntimeError('Close Spotify before changing its native package.')
            except (FileNotFoundError, PermissionError, ProcessLookupError):
                continue
    store = state / 'spotify-apt-packages'
    if state.is_symlink() or store.is_symlink():
        raise RuntimeError('Spotify recovery requires a private local directory.')
    store.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='prepare-', dir=store) as root:
        root = Path(root)
        catalog = policy.get('linuxInstallers', [])
        candidate = root / 'candidate.deb'
        prepare_package(catalog, target, candidate, local)
        if current:
            prepared = root / 'previous.deb'
            prepare_package(catalog, current, prepared, rollback_local)
            package = store / f'{current}.deb'
            prepared.replace(package)
        transaction = {'previous': current, 'target': target}
        record(journal, transaction)
        try:
            apply_package(candidate, target, marker)
        except Exception:
            restore_package(state, policy, transaction)
            journal.unlink()
            raise
        record(state / 'spotify-apt-previous.json', transaction)
        journal.unlink()


def restore_package(state, policy, transaction):
    previous = transaction['previous']
    if previous is None:
        if installed_version() is not None:
            native(APT, *AUTHENTICATED, '-y', 'remove', PACKAGE, elevate=True)
        return
    if not VERSION.fullmatch(previous):
        raise RuntimeError('The Spotify rollback version is invalid.')
    source = state / 'spotify-apt-packages' / f'{previous}.deb'
    if source.parent.is_symlink():
        raise RuntimeError('The Spotify package backup was redirected.')
    with tempfile.TemporaryDirectory(prefix='rollback-', dir=state) as root:
        verified = Path(root) / 'verified.deb'
        prepare_package(policy.get('linuxInstallers', []), previous, verified, source)
        apply_package(verified, previous, state / 'spotify-apt-hold.json')


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('status', 'lock', 'unlock', 'install', 'rollback', 'recover'))
    parser.add_argument('--consent', action='store_true')
    parser.add_argument('--version')
    parser.add_argument('--package', type=Path)
    parser.add_argument('--previous-package', type=Path)
    args = parser.parse_args()
    if os.geteuid() == 0:
        parser.error('Run this manager as the desktop user. It invokes sudo only for APT operations.')
    state = state_dir()
    marker = state / 'spotify-apt-hold.json'
    try:
        if not all(Path(tool).is_file() for tool in (APT, MARK, DPKG, DEB)):
            raise RuntimeError('This manager requires the native Debian or Ubuntu Spotify APT package.')
        version = installed_version()
        if args.action == 'status':
            print(json.dumps({'type': 'APT', 'version': version, 'hold': hold_status(marker, version)}))
        elif not args.consent:
            parser.error('Spotify version and package hold changes require explicit --consent.')
        else:
            with maintenance_lock(state):
                if args.action == 'lock':
                    lock_package(marker, installed_version())
                elif args.action == 'unlock':
                    unlock_package(marker)
                else:
                    package_change(args, state)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, f'{error}\n')


def package_change(args, state):
    policy = json.loads(Path(__file__).with_name('compatibility.json').read_text(encoding='utf-8-sig'))
    if args.action == 'install':
        target = args.version or next(iter(policy.get('linuxApproved', [])), '')
        if not VERSION.fullmatch(target):
            raise RuntimeError('No exact Linux Spotify build is approved.')
        replace_package(state, policy, target, args.package, args.previous_package)
        return
    pending = state / 'spotify-apt-pending.json'
    source = pending if args.action == 'recover' else state / 'spotify-apt-previous.json'
    if args.action == 'rollback' and pending.exists():
        raise RuntimeError('Recover the interrupted operation first.')
    transaction = saved_json(source)
    if not transaction:
        raise RuntimeError('No Spotify package rollback is recorded.')
    restore_package(state, policy, transaction)
    source.unlink()


if __name__ == '__main__':
    main()
