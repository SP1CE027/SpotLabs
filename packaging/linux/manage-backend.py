"""Install or remove the Linux backend in the current user's XDG paths."""

import argparse
from contextlib import contextmanager
import ctypes
import fcntl
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import subprocess
import sys
import tempfile


PAYLOAD = Path(__file__).resolve().parent
SLOT = re.compile(r'release-[0-9a-f]{20}\Z')


def xdg(variable, fallback):
    requested = Path(os.getenv(variable, ''))
    return requested if requested.is_absolute() else Path.home() / fallback


APP = xdg('XDG_DATA_HOME', '.local/share') / 'spotlabs'
STATE = xdg('XDG_STATE_HOME', '.local/state') / 'spotlabs'
PYTHON = APP / 'python/bin/python'
SERVICE = xdg('XDG_CONFIG_HOME', '.config') / 'systemd/user/spotlabs-backend.service'
UNIT_MARKER = '# Managed by the SpotLabs Linux installer.\n'


def require_directory(path):
    if path.is_symlink() or (path.exists() and not path.is_dir()):
        raise RuntimeError(f'Expected an ordinary directory at {path}.')
    path.mkdir(parents=True, exist_ok=True)


def dependencies():
    if sys.version_info < (3, 11):
        raise RuntimeError('Python 3.11 or later is required.')
    missing = [name for name in ('ffmpeg', 'ffprobe') if not shutil.which(name)]
    if missing:
        raise RuntimeError('Install the system packages providing ' + ', '.join(missing) + '.')
    try:
        ctypes.CDLL('libmpv.so.2')
    except OSError as error:
        raise RuntimeError('Install the system package providing libmpv.so.2.') from error
    import mutagen  # Provided by the distribution Python package.

    missing = [name for name in ('yt-dlp', 'deno') if not shutil.which(name)]
    if missing:
        print('Online downloads require system tools: ' + ', '.join(missing) + '.', file=sys.stderr)


@contextmanager
def backend_stopped():
    require_directory(STATE)
    lock = STATE / 'backend.lock'
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'r+b') as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('Stop the running SpotLabs backend before changing the installation.') from None
        yield


def current_link(name):
    path = APP / name
    if not path.is_symlink():
        if path.exists():
            raise RuntimeError(f'An unrelated file already uses {path}.')
        return None
    destination = path.readlink()
    if not SLOT.fullmatch(str(destination)):
        raise RuntimeError(f'Unexpected SpotLabs release link at {path}.')
    release = APP / destination
    if release.is_symlink() or not release.is_dir():
        raise RuntimeError(f'The SpotLabs release at {release} needs repair.')
    return destination


def set_link(name, target):
    with tempfile.TemporaryDirectory(prefix='.link-', dir=APP) as stage:
        link = Path(stage) / 'link'
        link.symlink_to(target, target_is_directory=True)
        link.replace(APP / name)


def install_python():
    environment = APP / 'python'
    require_directory(environment)
    # Use the reviewed distribution's Mutagen package, with no network or user pip packages.
    subprocess.run([sys.executable, '-I', '-B', '-m', 'venv', '--without-pip',
                    '--system-site-packages', str(environment)], check=True)
    subprocess.run([PYTHON, '-I', '-B', '-c', 'import mutagen, sqlite3, ssl'], check=True)


def release_files():
    scripts = PAYLOAD / 'downloader/scripts'
    backend = PAYLOAD / 'bin/spotlabs-backend'
    if not backend.is_file():
        backend = PAYLOAD / 'spotlabs-backend'
    files = {
        Path('spotlabs-backend'): backend,
        **{Path(name): PAYLOAD / name for name in
           ('compatibility.json', 'dependencies.json', 'build-info.json', 'appearance.json', 'manage-spotify.py', 'manage-arch.py',
            'manage-backend.py', 'run-backend.sh', 'spotlabs-desktop.py', 'update-spotlabs.py', 'desktop-maintenance.py',
            'extension-conflicts.py', 'extension-conflicts-catalog.json', 'setup-linux.py')},
        **{path.relative_to(PAYLOAD): path for path in (PAYLOAD / 'client').iterdir() if path.is_file()},
        **{path.relative_to(PAYLOAD): path for path in scripts.rglob('*.py')},
    }
    if (PAYLOAD / 'update-trust.pub').is_file():
        files[Path('update-trust.pub')] = PAYLOAD / 'update-trust.pub'
    return files


def read_release(files):
    digest = hashlib.sha256()
    for name, path in sorted(files.items()):
        digest.update(os.fsencode(name))
        digest.update(b'\0')
        with path.open('rb') as source:
            digest.update(hashlib.file_digest(source, 'sha256').digest())
    return Path('release-' + digest.hexdigest()[:20])


def install_release(files, name):
    destination = APP / name
    if destination.is_symlink() or (destination.exists() and not destination.is_dir()):
        raise RuntimeError(f'Unexpected release path {destination}.')
    require_directory(destination)
    # Repair altered or missing files in the content-addressed release directory.
    with tempfile.TemporaryDirectory(prefix='.install-', dir=APP) as stage:
        for name, source in files.items():
            staged = Path(stage) / 'file'
            shutil.copyfile(source, staged)
            directory = destination
            for segment in name.parts[:-1]:
                directory /= segment
                require_directory(directory)
            staged.chmod(0o700 if name == Path('spotlabs-backend') else 0o600)
            staged.replace(directory / name.name)


def write_configuration(music, downloads):
    path = STATE / 'config.json'
    if path.is_symlink():
        raise RuntimeError(f'Expected an ordinary configuration file at {path}.')
    default = default_music()
    if path.exists():
        config = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(config, dict) or not Path(config.get('Root', '')).is_absolute():
            raise RuntimeError('The existing SpotLabs configuration needs repair.')
    else:
        config = {'Root': str(default / 'Spotify'), 'Port': 0, 'Token': secrets.token_hex(32)}
    if music:
        config['Root'] = str(music)
    config.setdefault('Downloader', {})
    worker = config['Downloader']
    worker.setdefault('Data', str(STATE / 'downloader'))
    worker.setdefault('Saves', str(default / 'SpotLabs Downloads'))
    worker['Python'] = str(PYTHON)
    worker['Worker'] = str(APP / 'current/downloader/scripts/worker.py')
    if downloads:
        worker['Saves'] = str(downloads)
    for key in ('Data', 'Saves'):
        value = Path(worker[key])
        if not value.is_absolute():
            raise RuntimeError(f'The configured downloader {key.lower()} path must be absolute.')
        require_directory(value)
    Path(config['Root']).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.config-', dir=STATE) as stage:
        pending = Path(stage) / 'config.json'
        pending.write_text(json.dumps(config, indent=2) + '\n', encoding='utf-8')
        pending.replace(path)


def default_music():
    try:
        output = subprocess.run(['xdg-user-dir', 'MUSIC'], capture_output=True, text=True,
                                check=True, timeout=3).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        output = ''
    path = Path(output)
    return path if path.is_absolute() and path != Path.home() else Path.home() / 'Music'


def remove_slot(name):
    target = APP / name
    if SLOT.fullmatch(str(name)) and target.is_dir() and not target.is_symlink():
        shutil.rmtree(target)


def install(music, downloads):
    dependencies()
    with backend_stopped():
        require_directory(APP)
        active = current_link('current')
        previous = current_link('previous')
        files = release_files()
        if Path('downloader/scripts/worker.py') not in files:
            raise RuntimeError('The shared downloader worker is missing from this package.')
        release = read_release(files)
        install_python()
        install_release(files, release)
        launcher = APP / 'run-backend.sh'
        with tempfile.TemporaryDirectory(prefix='.launcher-', dir=APP) as stage:
            pending = Path(stage) / 'run-backend.sh'
            shutil.copyfile(PAYLOAD / 'run-backend.sh', pending)
            pending.chmod(0o700)
            pending.replace(launcher)
        write_configuration(music, downloads)
        if active and active != release:
            set_link('previous', active)
        set_link('current', release)
        if active and active != release and previous and previous != release and not (STATE / 'update-pending.json').exists():
            remove_slot(previous)
        print(f'Backend installed at {launcher}.')


def rollback():
    with backend_stopped():
        active = current_link('current')
        previous = current_link('previous')
        if not active or not previous:
            raise RuntimeError('No previous backend package is available.')
        set_link('previous', active)
        set_link('current', previous)
        print('Previous backend package activated.')


def systemctl(*args):
    subprocess.run(['systemctl', '--user', *args], check=True, timeout=30)


def unit_quote(value):
    return json.dumps(str(value).replace('%', '%%'), ensure_ascii=False)


def verify_service_file():
    if SERVICE.is_symlink() or (SERVICE.exists() and
                               not SERVICE.read_text(encoding='utf-8').startswith(UNIT_MARKER)):
        raise RuntimeError(f'An unrelated unit already uses {SERVICE}.')


def enable_service():
    launcher = APP / 'run-backend.sh'
    if not launcher.is_file():
        raise RuntimeError('Install the SpotLabs backend before enabling its user service.')
    subprocess.run(['systemctl', '--user', 'show-environment'],
                   stdout=subprocess.DEVNULL, check=True, timeout=10)
    verify_service_file()
    SERVICE.parent.mkdir(parents=True, exist_ok=True)
    command = unit_quote(str(launcher).replace('$', '$$'))
    unit = (UNIT_MARKER + '[Unit]\nDescription=SpotLabs local audio backend\n\n[Service]\n'
            f'Environment={unit_quote("XDG_STATE_HOME=" + str(STATE.parent))}\n'
            f'ExecStart={command}\nRestart=on-failure\nRestartSec=3\n\n'
            '[Install]\nWantedBy=default.target\n')
    with tempfile.TemporaryDirectory(prefix='.spotlabs-', dir=SERVICE.parent) as stage:
        pending = Path(stage) / SERVICE.name
        pending.write_text(unit, encoding='utf-8')
        pending.replace(SERVICE)
    systemctl('enable', '--now', str(SERVICE))


def disable_service():
    verify_service_file()
    if SERVICE.is_file():
        systemctl('disable', '--now', SERVICE.name)
        SERVICE.unlink()
        systemctl('daemon-reload')


def remove():
    if (STATE / 'spotify-apt-hold.json').is_file():
        subprocess.run([sys.executable, '-I', '-B', str(PAYLOAD / 'manage-spotify.py'),
                        'unlock', '--consent'], check=True)
    disable_service()
    with backend_stopped():
        if (APP / 'spotify-desktop/current').is_symlink():
            subprocess.run([sys.executable, '-I', '-B', str(PAYLOAD / 'spotlabs-desktop.py'),
                            'detach', '--consent'], check=True)
        active = current_link('current')
        previous = current_link('previous')
        for entry in ('current', 'previous', 'spotlabs-backend', 'run-backend.sh'):
            (APP / entry).unlink(missing_ok=True)
        for slot in {active, previous} - {None}:
            remove_slot(slot)
        environment = APP / 'python'
        if environment.is_dir() and not environment.is_symlink() and (environment / 'pyvenv.cfg').is_file():
            shutil.rmtree(environment)
        print(f'Backend files removed. State remains at {STATE}.')


def absolute(value):
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise argparse.ArgumentTypeError('Choose an absolute directory.')
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', nargs='?', default='check',
                        choices=('check', 'install', 'repair', 'rollback', 'enable-service', 'disable-service', 'remove'))
    parser.add_argument('--music', type=absolute)
    parser.add_argument('--downloads', type=absolute)
    args = parser.parse_args()
    if platform.system() != 'Linux' or platform.machine() != 'x86_64':
        parser.error('This backend bundle requires Linux x86-64.')
    if os.getuid() == 0:
        parser.error('Run this installer as your desktop user.')
    if args.action not in ('install', 'repair') and (args.music or args.downloads):
        parser.error('Directory options are valid during install or repair.')
    try:
        if args.action == 'check':
            dependencies()
            print('Backend requirements found. Spotify Desktop integration requires a separately verified build.')
        elif args.action in ('install', 'repair'):
            install(args.music, args.downloads)
        elif args.action == 'rollback':
            rollback()
        elif args.action == 'enable-service':
            enable_service()
        elif args.action == 'disable-service':
            disable_service()
        else:
            remove()
    except ImportError:
        parser.exit(1, 'Install the distribution package providing Python Mutagen.\n')
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    os.umask(0o077)
    main()
