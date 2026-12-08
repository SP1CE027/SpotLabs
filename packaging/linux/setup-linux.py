"""Provision a Debian or Arch desktop, install SpotLabs, and optionally attach Spotify."""

import argparse
import ctypes
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile


PAYLOAD = Path(__file__).resolve().parent


def xdg(name, fallback):
    value = Path(os.getenv(name, ''))
    return value if value.is_absolute() else Path.home() / fallback


DATA = xdg('XDG_DATA_HOME', '.local/share')
APP = DATA / 'spotlabs'
STATE = xdg('XDG_STATE_HOME', '.local/state') / 'spotlabs'


def os_release(path=Path('/etc/os-release')):
    values = {}
    try:
        for line in path.read_text(encoding='utf-8').splitlines():
            key, separator, value = line.partition('=')
            if separator and key in ('ID', 'ID_LIKE', 'VERSION_ID'):
                values[key] = value.strip().strip('"\'')
    except OSError:
        pass
    return values


def package_manager(values=None, available=None):
    values = values or os_release()
    available = available or shutil.which
    family = {values.get('ID', '').casefold(),
              *(item.casefold() for item in values.get('ID_LIKE', '').split())}
    if family & {'arch', 'cachyos', 'manjaro', 'endeavouros', 'garuda'} and available('pacman'):
        return 'pacman'
    if family & {'debian', 'ubuntu'} and available('apt-get'):
        version = tuple(int(part) for part in re.findall(r'\d+', values.get('VERSION_ID', ''))[:2])
        if values.get('ID', '').casefold() == 'debian' and (not version or version[0] < 12):
            raise RuntimeError('Debian 12 or later is required for Python 3.11 and the native audio runtime.')
        if values.get('ID', '').casefold() == 'ubuntu' and (version or (0,)) < (24, 4):
            raise RuntimeError('Ubuntu 24.04 or later is required for Python 3.11 and the native audio runtime.')
        return 'apt'
    raise RuntimeError('Use a Debian/Ubuntu or Arch/CachyOS x86-64 desktop with its native package manager.')


def packages(manager):
    if manager == 'apt':
        return ['python3', 'python3-venv', 'python3-mutagen', 'ffmpeg', 'mpv', 'yt-dlp',
                'aria2', 'libarchive-tools']
    if manager == 'pacman':
        return ['python', 'python-mutagen', 'ffmpeg', 'mpv', 'yt-dlp', 'aria2', 'libarchive']
    raise RuntimeError('Unsupported package manager.')


def dependencies_ready():
    if sys.version_info < (3, 11):
        return False
    if any(not shutil.which(name) for name in ('ffmpeg', 'ffprobe', 'yt-dlp')):
        return False
    if not (shutil.which('dpkg-deb') or shutil.which('bsdtar')):
        return False
    try:
        ctypes.CDLL('libmpv.so.2')
        import mutagen  # noqa: F401
    except (ImportError, OSError):
        return False
    return True


def install_system_packages(manager, accept=False, run=subprocess.run):
    if dependencies_ready():
        print('Native audio and downloader requirements are already installed.')
        return
    choices = packages(manager)
    if manager == 'apt':
        commands = [(['/usr/bin/sudo', '/usr/bin/apt-get', 'update']),
                    ['/usr/bin/sudo', '/usr/bin/apt-get', 'install', '-y', '--no-install-recommends', *choices]]
    else:
        commands = [['/usr/bin/sudo', '/usr/bin/pacman', '-S', '--needed', *(['--noconfirm'] if accept else []), *choices]]
    for command in commands:
        run(command, check=True, timeout=900)


class ReleaseRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, file, code, message, headers, new_url):
        url = urllib.parse.urlsplit(new_url)
        if url.scheme != 'https' or url.netloc not in (
                'api.github.com', 'github.com', 'release-assets.githubusercontent.com',
                'objects.githubusercontent.com'):
            raise RuntimeError('A Deno release download redirected outside the approved HTTPS hosts.')
        return super().redirect_request(request, file, code, message, headers, new_url)


def fetch(url, maximum, opener=None):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != 'https' or parsed.netloc not in ('api.github.com', 'github.com'):
        raise RuntimeError('The Deno download URL is not an approved HTTPS address.')
    opener = opener or urllib.request.build_opener(ReleaseRedirect())
    request = urllib.request.Request(url, headers={'User-Agent': 'SpotLabs Linux setup'})
    with opener.open(request, timeout=30) as response:
        final = urllib.parse.urlsplit(response.geturl())
        if final.scheme != 'https' or final.netloc not in (
                'api.github.com', 'github.com', 'release-assets.githubusercontent.com',
                'objects.githubusercontent.com'):
            raise RuntimeError('The Deno release download ended at an unapproved host.')
        data = response.read(maximum + 1)
    if len(data) > maximum:
        raise RuntimeError('A Deno release file exceeded its size limit.')
    return data


def deno_release(fetcher=fetch):
    metadata = json.loads(fetcher('https://api.github.com/repos/denoland/deno/releases/latest', 2 * 1024**2))
    version = str(metadata.get('tag_name', ''))
    if not re.fullmatch(r'v2\.\d+\.\d+', version):
        raise RuntimeError('The latest stable Deno release did not have a supported version tag.')
    assets = {item.get('name'): item.get('browser_download_url') for item in metadata.get('assets', [])
              if isinstance(item, dict)}
    archive_name = 'deno-x86_64-unknown-linux-gnu.zip'
    archive_url = assets.get(archive_name)
    checksum_url = assets.get(archive_name + '.sha256sum')
    expected_url = f'https://github.com/denoland/deno/releases/download/{version}/{archive_name}'
    if archive_url != expected_url or checksum_url != expected_url + '.sha256sum':
        raise RuntimeError('The Deno release does not contain the expected signed-host assets.')
    checksum_data = fetcher(checksum_url, 4096).decode('ascii', errors='strict').strip()
    match = re.fullmatch(r'([a-fA-F0-9]{64})(?:\s+\*?deno-x86_64-unknown-linux-gnu\.zip)?', checksum_data)
    if not match:
        raise RuntimeError('The Deno release checksum file is malformed.')
    archive = fetcher(archive_url, 100 * 1024**2)
    if hashlib.sha256(archive).hexdigest() != match.group(1).lower():
        raise RuntimeError('The Deno release archive failed SHA-256 verification.')
    return version, archive, match.group(1).lower()


def install_deno(fetcher=fetch):
    system_deno = shutil.which('deno')
    if system_deno:
        try:
            current = subprocess.run([system_deno, '--version'], check=True, capture_output=True, text=True, timeout=10)
            first = current.stdout.splitlines()[0]
            match = re.match(r'^deno (2\.\d+\.\d+)(?:\s|$)', first)
            if match and Path(system_deno).resolve() != (APP / 'tools/bin/deno').resolve():
                return {'version': match.group(1), 'source': 'distribution'}
        except (OSError, IndexError, subprocess.SubprocessError):
            pass
    tools = APP / 'tools'
    if APP.is_symlink() or tools.is_symlink():
        raise RuntimeError('The SpotLabs tools directory was redirected.')
    target_dir = APP / 'tools' / 'bin'
    if target_dir.is_symlink():
        raise RuntimeError('The SpotLabs tools directory was redirected.')
    if target_dir.exists() and not target_dir.is_dir():
        raise RuntimeError('The SpotLabs tools directory is not an ordinary directory.')
    target_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    binary = target_dir / 'deno'
    record = target_dir / 'deno.json'
    has_owned_install = False
    if binary.is_file() and not binary.is_symlink() and record.is_file() and not record.is_symlink():
        try:
            installed = json.loads(record.read_text(encoding='utf-8'))
            if (not isinstance(installed, dict) or
                    not re.fullmatch(r'2\.\d+\.\d+', installed.get('version', '')) or
                    not re.fullmatch(r'[a-fA-F0-9]{64}', installed.get('sha256', '')) or
                    not re.fullmatch(r'[a-fA-F0-9]{64}', installed.get('archiveSha256', '')) or
                    hashlib.sha256(binary.read_bytes()).hexdigest() != installed['sha256'].lower()):
                raise RuntimeError('The SpotLabs Deno binary no longer matches its ownership record.')
            has_owned_install = True
            current = subprocess.run([binary, '--version'], check=True, capture_output=True, text=True, timeout=10)
            if current.stdout.splitlines() and current.stdout.splitlines()[0].startswith('deno ' + installed.get('version') + ' '):
                return installed
        except RuntimeError:
            raise
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    elif binary.exists() or binary.is_symlink() or record.exists() or record.is_symlink():
        raise RuntimeError('An unowned Deno file exists in SpotLabs tools; it was left unchanged.')
    version, archive, expected = deno_release(fetcher)
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
            members = [item for item in bundle.infolist() if item.filename == 'deno']
            if len(members) != 1 or members[0].is_dir() or members[0].file_size > 150 * 1024**2:
                raise RuntimeError('The Deno archive has an unexpected layout.')
            data = bundle.read(members[0])
    except (OSError, zipfile.BadZipFile) as error:
        raise RuntimeError('The Deno archive could not be verified.') from error
    if not data.startswith(b'\x7fELF'):
        raise RuntimeError('The Deno archive does not contain a Linux executable.')
    fd, pending_name = tempfile.mkstemp(prefix='.deno-', dir=target_dir)
    record_name = None
    backup_binary = None
    backup_record = None
    old_binary_moved = False
    old_record_moved = False
    binary_installed = False
    record_installed = False
    transaction_complete = False
    rollback_complete = True
    try:
        with os.fdopen(fd, 'wb') as output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        os.chmod(pending_name, 0o700)
        record_fd, record_name = tempfile.mkstemp(prefix='.deno-record-', dir=target_dir)
        with os.fdopen(record_fd, 'w', encoding='utf-8') as pending_record:
            pending_record.write(json.dumps({'version': version.removeprefix('v'),
                                             'sha256': hashlib.sha256(data).hexdigest(),
                                             'archiveSha256': expected}, indent=2) + '\n')
            pending_record.flush()
            os.fsync(pending_record.fileno())
        if has_owned_install:
            for prefix, destination in (('.deno-old-', 'binary'), ('.deno-old-record-', 'record')):
                backup_fd, backup_path = tempfile.mkstemp(prefix=prefix, dir=target_dir)
                os.close(backup_fd)
                os.unlink(backup_path)
                if destination == 'binary':
                    backup_binary = backup_path
                else:
                    backup_record = backup_path
            os.replace(binary, backup_binary)
            old_binary_moved = True
            os.replace(record, backup_record)
            old_record_moved = True
        os.replace(pending_name, binary)
        pending_name = None
        binary_installed = True
        os.replace(record_name, record)
        record_name = None
        record_installed = True
        transaction_complete = True
    except BaseException:
        if binary_installed and binary.exists() and not binary.is_symlink():
            binary.unlink()
        if record_installed and record.exists() and not record.is_symlink():
            record.unlink()
        try:
            if old_binary_moved and backup_binary and os.path.exists(backup_binary):
                os.replace(backup_binary, binary)
            if old_record_moved and backup_record and os.path.exists(backup_record):
                os.replace(backup_record, record)
        except OSError:
            rollback_complete = False
        raise
    finally:
        if pending_name and os.path.exists(pending_name):
            os.unlink(pending_name)
        if record_name and os.path.exists(record_name):
            os.unlink(record_name)
        if (transaction_complete or rollback_complete) and backup_binary and os.path.exists(backup_binary):
            os.unlink(backup_binary)
        if (transaction_complete or rollback_complete) and backup_record and os.path.exists(backup_record):
            os.unlink(backup_record)
    return json.loads(record.read_text(encoding='utf-8'))


def config():
    path = STATE / 'config.json'
    if path.is_symlink() or not path.is_file():
        raise RuntimeError('SpotLabs did not create its local backend settings.')
    value = json.loads(path.read_text(encoding='utf-8'))
    if not re.fullmatch(r'[a-fA-F0-9]{64}', value.get('Token', '')):
        raise RuntimeError('The local backend authentication settings are invalid.')
    return value


def backend_health(timeout=18):
    launcher = APP / 'run-backend.sh'
    if not launcher.is_file() or launcher.is_symlink():
        raise RuntimeError('Install the SpotLabs backend before checking audio readiness.')
    child = subprocess.Popen([launcher], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if child.poll() is not None:
                raise RuntimeError('The SpotLabs backend stopped before health verification.')
            try:
                value = config()
                if isinstance(value.get('Port'), int) and value['Port']:
                    request = urllib.request.Request(f"http://127.0.0.1:{value['Port']}/v1/health",
                        headers={'Authorization': 'Bearer ' + value['Token'],
                                 'Origin': 'https://xpui.app.spotify.com'})
                    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                    with opener.open(request, timeout=1) as response:
                        if json.load(response).get('audio') == 'ready':
                            return value
            except (OSError, ValueError, urllib.error.URLError):
                pass
            time.sleep(0.2)
        raise RuntimeError('The SpotLabs backend did not pass its authenticated loopback health check.')
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=5)


def confirm(prompt, accepted=False):
    if accepted:
        return True
    if not sys.stdin.isatty():
        raise RuntimeError('This setup action needs a terminal; rerun with --yes or omit the optional action.')
    return input(prompt + ' [type YES]: ').strip() == 'YES'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--music', type=Path)
    parser.add_argument('--downloads', type=Path)
    parser.add_argument('--yes', action='store_true', help='Confirm native package provisioning and private Spotify attachment.')
    parser.add_argument('--without-spotify', action='store_true', help='Install and verify the backend without the private Spotify copy.')
    args = parser.parse_args()
    if platform.system() != 'Linux' or platform.machine() != 'x86_64' or os.getuid() == 0:
        parser.error('Run as a non-root Linux x86-64 desktop user.')
    for path in (args.music, args.downloads):
        if path and not path.is_absolute():
            parser.error('Music and downloads paths must be absolute.')
    try:
        manager = package_manager()
        print('SpotLabs will use the official ' + ('APT' if manager == 'apt' else 'pacman') + ' repositories for native dependencies.')
        print('Packages: ' + ', '.join(packages(manager)))
        if not confirm('Install these native dependencies with sudo?', args.yes):
            raise RuntimeError('Native dependency setup was cancelled.')
        install_system_packages(manager, args.yes)
        subprocess.run([sys.executable, '-I', '-B', PAYLOAD / 'manage-backend.py',
                        'install', *(['--music', args.music] if args.music else []),
                        *(['--downloads', args.downloads] if args.downloads else [])], check=True)
        record = install_deno()
        print('Verified Deno ' + record['version'] + ' from the upstream SHA-256 manifest.')
        backend_health()
        print('Authenticated SpotLabs backend and local audio engine are ready.')
        attach = not args.without_spotify and confirm(
            'Download the pinned official Spotify desktop package and attach it to a private profile?', args.yes)
        if attach:
            policy = json.loads((PAYLOAD / 'compatibility.json').read_text(encoding='utf-8-sig'))
            candidate = policy.get('linuxCandidate')
            if not isinstance(candidate, str) or candidate not in {item.get('version') for item in policy.get('linuxInstallers', [])}:
                raise RuntimeError('This release has no checksum-pinned Linux Spotify preview package.')
            subprocess.run([sys.executable, '-I', '-B', PAYLOAD / 'spotlabs-desktop.py', 'attach',
                            '--preview', '--consent', '--version=' + candidate], check=True)
            print('Private Spotify and Marketplace integration are ready. Open SpotLabs from your desktop menu to sign in.')
        else:
            print('Backend setup is complete. Attach a private Spotify profile later with spotlabs-desktop.py attach --preview --consent.')
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    os.umask(0o077)
    main()
