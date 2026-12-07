import argparse
import base64
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import urllib.request
import zipfile
from contextlib import contextmanager
from datetime import datetime


SOURCE_ROOT = Path(__file__).resolve().parents[1]
ROOT = Path(os.environ.get('SPOTLABS_DOWNLOADER_DATA', SOURCE_ROOT)).resolve()
BIN = ROOT / 'bin'
WINDOWS = os.name == 'nt'
if WINDOWS:
    import msvcrt
else:
    import fcntl

def tool(name):
    base = name.removesuffix('.exe')
    if WINDOWS:
        return BIN / (base + '.exe')
    candidate = shutil.which(base)
    return Path(candidate).absolute() if candidate else BIN / base

STATE = ROOT / 'state'
LOG = ROOT / 'logs' / 'updates.log'
CACHE = ROOT / 'cache' / 'releases'
JOURNAL = STATE / 'dependency-update.json'
VERSIONS = STATE / 'dependencies.json'
CREATE_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TOOLS = {
    'yt-dlp.exe': ('--version', r'^20\d{2}\.\d'),
    'ffmpeg.exe': ('-version', r'^ffmpeg version'),
    'ffprobe.exe': ('-version', r'^ffprobe version'),
    'deno.exe': ('--version', r'^deno [2-9]\.'),
    'aria2c.exe': ('--version', r'^aria2 version'),
}
PACKAGES = (
    ('yt-dlp/yt-dlp-nightly-builds', 'yt-dlp.exe', 'SHA2-256SUMS', ('yt-dlp.exe',)),
    ('yt-dlp/FFmpeg-Builds', 'ffmpeg-master-latest-win64-gpl.zip', 'checksums.sha256', ('ffmpeg.exe', 'ffprobe.exe')),
    ('denoland/deno', 'deno-x86_64-pc-windows-msvc.zip', 'deno-x86_64-pc-windows-msvc.zip.sha256sum', ('deno.exe',)),
    ('aria2/aria2', r'aria2-[\d.]+-win-64bit-build\d+\.zip', None, ('aria2c.exe',)),
)
PYTHON_VERSION = '3.14.10'
MUTAGEN_VERSION = '1.47.0'


def log(message):
    with LOG.open('a', encoding='utf-8') as file:
        file.write(f'{datetime.now().astimezone().isoformat(timespec="seconds")} {message}\n')


def write_json(path, value):
    pending = path.with_suffix(path.suffix + '.new')
    with pending.open('w', encoding='utf-8') as file:
        json.dump(value, file, ensure_ascii=False, indent=2)
        file.flush()
        os.fsync(file.fileno())
    pending.replace(path)


@contextmanager
def library_lock():
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (STATE / 'library.lock').open('a+b') as file:
        file.seek(0)
        try:
            if WINDOWS:
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError('Another downloader or update is already running.') from None
        try:
            yield
        finally:
            file.seek(0)
            if WINDOWS:
                msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(file, fcntl.LOCK_UN)


def fetch(url, target=None):
    if target is not None:
        curl = Path(os.environ['SystemRoot']) / 'System32' / 'curl.exe'
        subprocess.run([str(curl), '--fail', '--silent', '--show-error', '--location', '--retry', '2',
                        '--connect-timeout', '15', '--max-time', '210', '--output', str(target), url],
                       check=True, timeout=460, creationflags=CREATE_FLAGS)
        return None
    request = urllib.request.Request(url, headers={'User-Agent': 'MusicDownloader/1.0'})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=35) as response:
                return response.read()
        except (OSError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def file_digest(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def package_file(url, name, expected, size=None):
    archive = CACHE / f'{expected[:16] if expected else size}-{name}'
    if archive.is_file() and (file_digest(archive) == expected if expected else archive.stat().st_size == size):
        return archive
    pending = archive.with_suffix(archive.suffix + '.part')
    fetch(url, pending)
    if expected and file_digest(pending) != expected:
        pending.unlink(missing_ok=True)
        raise RuntimeError(f'Checksum verification failed for {name}.')
    if size is not None and pending.stat().st_size != size:
        raise RuntimeError(f'Release size verification failed for {name}.')
    pending.replace(archive)
    return archive


def version(path):
    name = path.name if path.name.endswith(".exe") else path.name + ".exe"
    args, pattern = TOOLS[name]
    if not path.is_file():
        return None
    try:
        result = subprocess.run([str(path), args], cwd=ROOT, capture_output=True, text=True,
                                encoding='utf-8', errors='replace', timeout=18, creationflags=CREATE_FLAGS,
                                env=os.environ | {'TEMP': str(ROOT / 'temp'), 'TMP': str(ROOT / 'temp')})
        lines = result.stdout.splitlines()
        if result.returncode == 0 and lines and re.match(pattern, lines[0]):
            return lines[0]
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def fingerprint(path):
    status = path.stat()
    return [status.st_size, status.st_mtime_ns]


def dependencies_need_repair():
    if not WINDOWS:
        return any(not tool(name).is_file() for name in TOOLS if name != 'aria2c.exe')
    if JOURNAL.is_file() or not VERSIONS.is_file() or any(not (BIN / name).is_file() for name in TOOLS if name != 'aria2c.exe'):
        return True
    try:
        installed = json.loads(VERSIONS.read_text(encoding='utf-8'))
        changes = [(name, fingerprint(BIN / name)) for name in TOOLS if (BIN / name).is_file()
                   and installed.get(name, {}).get('fingerprint') != fingerprint(BIN / name)]
        for name, measured in changes:
            record = installed.get(name, {})
            if record.get('binary_sha256') and file_digest(BIN / name) != record['binary_sha256']:
                return True
            if not version(BIN / name):
                return True
            record['fingerprint'] = measured
            installed[name] = record
        if changes:
            write_json(VERSIONS, installed)
        return False
    except (OSError, ValueError, KeyError):
        return True


def installed_matches(path, installed):
    record = installed.get(path.name, {})
    if not version(path):
        return False
    return not record.get('binary_sha256') or file_digest(path) == record['binary_sha256']


def check_extractor():
    plugins = SOURCE_ROOT / 'scripts' / 'plugins'
    if not plugins.is_dir():
        return
    args = [BIN / 'yt-dlp.exe', '--ignore-config', '--no-plugin-dirs', '--plugin-dirs', plugins,
            '--no-js-runtimes', '--js-runtimes', f'deno:{BIN / "deno.exe"}', '--simulate', '--verbose',
            '--print', 'playlist:MD_AUTH %(title)s', '--', 'music-downloader:firefox']
    env = os.environ.copy()
    env.pop('YTDLP_NO_PLUGINS', None)
    env.update(TEMP=str(ROOT / 'temp'), TMP=str(ROOT / 'temp'))
    result = subprocess.run([str(arg) for arg in args], cwd=ROOT, capture_output=True, timeout=30,
                            encoding='utf-8', errors='replace', env=env, creationflags=CREATE_FLAGS)
    output = result.stdout + result.stderr
    if (result.returncode or 'MD_AUTH missing' not in output or 'MusicRankPP' not in output
            or 'yt_dlp_ejs-' not in output or 'JS runtimes: deno-' not in output):
        raise RuntimeError('The updated extractor failed its offline Deno, EJS, or plugin check.')


def latest_package(package, staging, installed, force):
    repo, asset_pattern, sums_name, binaries = package
    if not force and all(installed_matches(BIN / name, installed) for name in binaries):
        return None
    release = json.loads(fetch(f'https://api.github.com/repos/{repo}/releases/latest'))
    assets = {asset['name']: asset for asset in release['assets']}
    name = next(name for name in assets if re.fullmatch(asset_pattern, name))
    asset = assets[name]
    digest = (asset.get('digest') or '').removeprefix('sha256:') or None
    if sums_name and sums_name in assets:
        checksum_data = fetch(assets[sums_name]['browser_download_url']).decode('utf-8-sig')
        match = re.search(rf'^([a-fA-F0-9]{{64}})\s+\*?(?:\./)?{re.escape(name)}\s*$', checksum_data, re.M)
        if match is None and sums_name == f'{name}.sha256sum':
            if re.search(rf'^Path\s*:\s+.*[\\/]{re.escape(name)}\s*$', checksum_data, re.M):
                match = re.search(r'^Hash\s*:\s+([a-fA-F0-9]{64})\s*$', checksum_data, re.M)
        if match is None or digest and digest != match[1].lower():
            raise RuntimeError(f'Published checksums disagree or are missing for {name}.')
        digest = match[1].lower()
    if not digest:
        raise RuntimeError(f'No official checksum was available for {name}.')
    key = digest or f'{release["tag_name"]}/{asset["id"]}'
    if all(installed.get(binary, {}).get('release_key') == key
           and installed_matches(BIN / binary, installed) for binary in binaries):
        return None
    archive = package_file(asset['browser_download_url'], name, digest, asset['size'])
    if name.endswith('.zip'):
        with zipfile.ZipFile(archive) as source:
            for binary in binaries:
                member, = (item for item in source.infolist() if Path(item.filename).name == binary)
                with source.open(member) as contents, (staging / binary).open('wb') as output:
                    shutil.copyfileobj(contents, output, 1024 * 1024)
    else:
        shutil.copy2(archive, staging / name)
    records = {}
    for binary in binaries:
        detected = version(staging / binary)
        if not detected:
            raise RuntimeError(f'Staged {binary} failed its version check.')
        records[binary] = {'version': detected, 'source': f'https://github.com/{repo}/releases',
                           'tag': release['tag_name'], 'release_key': key,
                           'asset_sha256': digest, 'binary_sha256': file_digest(staging / binary),
                           'verification': 'official SHA-256' if digest else 'official TLS, asset size and ZIP CRC'}
    return records


def install_runtime(staging):
    runtime = BIN / 'python'
    if (runtime / 'python.exe').is_file():
        return
    base = f'https://www.python.org/ftp/python/{PYTHON_VERSION}'
    name = f'python-{PYTHON_VERSION}-embed-amd64.zip'
    bundle = json.loads(fetch(f'{base}/{name}.sigstore'))
    checksum = bundle['messageSignature']['messageDigest']
    if checksum['algorithm'] != 'SHA2_256':
        raise RuntimeError('Unexpected checksum algorithm for Python.')
    digest = base64.b64decode(checksum['digest'], validate=True).hex()
    portable = package_file(f'{base}/{name}', name, digest)
    wheel_metadata = json.loads(fetch(f'https://pypi.org/pypi/mutagen/{MUTAGEN_VERSION}/json'))
    wheel = next(item for item in wheel_metadata['urls'] if item['filename'].endswith('.whl'))
    wheel_file = package_file(wheel['url'], wheel['filename'], wheel['digests']['sha256'], wheel['size'])
    dest = staging / 'python'
    dest.mkdir()
    with zipfile.ZipFile(portable) as files:
        for member in files.infolist():
            if Path(member.filename).name != member.filename:
                raise RuntimeError('Unexpected portable Python archive layout.')
            files.extract(member, dest)
    with zipfile.ZipFile(wheel_file) as files:
        for member in files.infolist():
            parts = member.filename.split('/')
            if parts[0] == 'mutagen' or parts[0].endswith('.dist-info'):
                if all(part not in ('', '.', '..') and ':' not in part and '\\' not in part for part in parts):
                    files.extract(member, dest / 'packages')
    pth, = dest.glob('python*._pth')
    pth.write_text(pth.read_text().rstrip() + '\npackages\n..\\..\\scripts\n', encoding='ascii')
    subprocess.run([str(dest / 'python.exe'), '-B', '-c', 'import ssl, sqlite3, mutagen'],
                   check=True, cwd=ROOT, timeout=20, creationflags=CREATE_FLAGS)
    dest.rename(runtime)
    log(f'Installed portable Python {PYTHON_VERSION} and Mutagen {MUTAGEN_VERSION} using official SHA-256.')


def recover_update():
    if not JOURNAL.is_file():
        return
    journal = json.loads(JOURNAL.read_text(encoding='utf-8'))
    backup = ROOT / 'backups' / Path(journal['backup']).name
    for name, present in journal['binaries'].items():
        if name not in TOOLS:
            raise RuntimeError('Invalid dependency recovery record.')
        if present:
            restore = BIN / f'{name}.restore'
            shutil.copy2(backup / name, restore)
            restore.replace(BIN / name)
        else:
            (BIN / name).unlink(missing_ok=True)
    if (backup / VERSIONS.name).is_file():
        write_json(VERSIONS, json.loads((backup / VERSIONS.name).read_text(encoding='utf-8')))
    else:
        VERSIONS.unlink(missing_ok=True)
    JOURNAL.unlink()
    log('Restored the prior dependency versions.')


def firefox_installed():
    if not WINDOWS:
        return bool(shutil.which('firefox'))
    candidates = [Path(os.environ[key]) / 'Mozilla Firefox' / 'firefox.exe'
                  for key in ('ProgramFiles', 'ProgramFiles(x86)') if os.environ.get(key)]
    candidates.append(Path(os.environ['LOCALAPPDATA']) / 'Mozilla Firefox' / 'firefox.exe')
    if any(path.is_file() for path in candidates) or shutil.which('firefox'):
        return True
    import winreg
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, r'SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\firefox.exe') as key:
                if Path(winreg.QueryValue(key, None)).is_file():
                    return True
        except OSError:
            continue
    return False


def install_firefox():
    if firefox_installed():
        return
    winget = shutil.which('winget.exe')
    if not winget:
        raise RuntimeError('Firefox is missing and Windows Package Manager is unavailable.')
    print('Installing Mozilla Firefox using Windows Package Manager.', flush=True)
    result = subprocess.run([winget, 'install', '--id', 'Mozilla.Firefox', '--exact', '--source', 'winget',
                             '--scope', 'user', '--silent', '--accept-package-agreements',
                             '--accept-source-agreements', '--disable-interactivity'], timeout=300)
    if result.returncode or not firefox_installed():
        raise RuntimeError('Windows Package Manager could not install Firefox for this user.')
    log('Installed Mozilla Firefox using its Windows Package Manager distribution.')


def ensure_dependencies(force=False, bootstrap=False, with_firefox=True):
    if not WINDOWS:
        if dependencies_need_repair():
            raise RuntimeError('Install yt-dlp, Deno and FFmpeg using the supported system packages.')
        return {name: {'version': version(tool(name))} for name in TOOLS}
    for name in ('temp', 'logs', 'backups', 'bin', 'config'):
        (ROOT / name).mkdir(mode=0o700, parents=True, exist_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    recover_update()
    installed = json.loads(VERSIONS.read_text(encoding='utf-8')) if VERSIONS.is_file() else {}
    records = {}
    with tempfile.TemporaryDirectory(prefix='update-', dir=ROOT / 'temp') as folder:
        staging = Path(folder)
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            futures = [pool.submit(latest_package, package, staging, installed, force) for package in PACKAGES
                       if with_firefox or package[0] in ('yt-dlp/yt-dlp-nightly-builds', 'denoland/deno')]
            runtime_future = pool.submit(install_runtime, staging) if bootstrap else None
            for future in futures:
                result = future.result()
                if result:
                    records.update(result)
            if runtime_future:
                runtime_future.result()
        if records:
            backup = ROOT / 'backups' / f'dependencies-{datetime.now():%Y%m%d-%H%M%S-%f}'
            backup.mkdir()
            prior = {}
            for name in records:
                prior[name] = (BIN / name).is_file()
                if prior[name]:
                    shutil.copy2(BIN / name, backup / name)
            if VERSIONS.is_file():
                shutil.copy2(VERSIONS, backup / VERSIONS.name)
            write_json(JOURNAL, {'backup': backup.name, 'binaries': prior})
            try:
                for name in records:
                    (staging / name).replace(BIN / name)
                    if version(BIN / name) != records[name]['version']:
                        raise RuntimeError(f'{name} failed its installed version check.')
                    records[name]['fingerprint'] = fingerprint(BIN / name)
                check_extractor()
                installed.update(records)
                write_json(VERSIONS, installed)
                JOURNAL.unlink()
            except BaseException:
                recover_update()
                raise
            for name, record in records.items():
                log(f'{name}: {record["version"]} ({record["verification"]})')
            for old in sorted((ROOT / 'backups').glob('dependencies-*'), reverse=True)[3:]:
                if not old.is_symlink() and not old.is_junction() and old.resolve().parent == (ROOT / 'backups').resolve():
                    shutil.rmtree(old)
        for name in TOOLS:
            if name not in installed and (BIN / name).is_file():
                installed[name] = {'version': version(BIN / name), 'verification': 'existing executable',
                                   'fingerprint': fingerprint(BIN / name)}
        if not VERSIONS.is_file() or records:
            write_json(VERSIONS, installed)
    if with_firefox:
        install_firefox()
    return installed


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--update', action='store_true')
    parser.add_argument('--bootstrap', action='store_true')
    options = parser.parse_args()
    try:
        with library_lock():
            for name, record in ensure_dependencies(options.update, options.bootstrap).items():
                print(f'{name}  {record["version"]}')
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, StopIteration, KeyError) as error:
        log(f'Dependency maintenance failed: {error}')
        raise SystemExit(f'Dependency maintenance failed: {error}') from None
