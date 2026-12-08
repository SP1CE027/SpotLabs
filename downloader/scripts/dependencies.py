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

from processes import CREATE_FLAGS, WINDOWS, capture_process


SOURCE_ROOT = Path(__file__).resolve().parents[1]
ROOT = Path(os.environ.get('SPOTLABS_DOWNLOADER_DATA', SOURCE_ROOT)).resolve()
BIN = ROOT / 'bin'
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


def is_redirected(path):
    return path.is_symlink() or (WINDOWS and path.is_junction())


STATE = ROOT / 'state'
LOG = ROOT / 'logs' / 'updates.log'
CACHE = ROOT / 'cache' / 'releases'
JOURNAL = STATE / 'dependency-update.json'
LAST_UPDATE = STATE / 'dependency-rollback.json'
VERSIONS = STATE / 'dependencies.json'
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
GUI_PACKAGES = (PACKAGES[0], PACKAGES[2])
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
                        '--proto', '=https', '--proto-redir', '=https', '--connect-timeout', '15',
                        '--max-time', '210', '--output', str(target), url],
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
        result = capture_process([path, args], cwd=ROOT, timeout=18,
                                 env=os.environ | {'TEMP': str(ROOT / 'temp'), 'TMP': str(ROOT / 'temp')})
        lines = result.stdout.splitlines()
        if result.returncode == 0 and lines and re.match(pattern, lines[0]):
            return lines[0]
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def installed_versions():
    recorded = json.loads(VERSIONS.read_text(encoding='utf-8')) if VERSIONS.is_file() else {}
    results = {}
    uncached = {}
    for name in TOOLS:
        path = tool(name)
        if not path.is_file():
            results[name] = None
            continue
        record = recorded.get(name, {})
        if record.get('version') and record.get('fingerprint') == fingerprint(path):
            results[name] = record['version']
        else:
            uncached[name] = path
    if uncached:
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(uncached)) as pool:
            results.update(zip(uncached, pool.map(version, uncached.values())))
    return results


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
    args = [tool('yt-dlp'), '--ignore-config', '--no-plugin-dirs', '--plugin-dirs', plugins,
            '--no-js-runtimes', '--js-runtimes', f'deno:{tool("deno")}', '--simulate', '--verbose',
            '--print', 'playlist:MD_AUTH %(title)s', '--', 'music-downloader:firefox']
    env = os.environ.copy()
    env.pop('YTDLP_NO_PLUGINS', None)
    env.update(TEMP=str(ROOT / 'temp'), TMP=str(ROOT / 'temp'))
    result = capture_process(args, cwd=ROOT, timeout=30, env=env)
    output = result.stdout + result.stderr
    if (result.returncode or 'MD_AUTH missing' not in output or 'MusicRankPP' not in output
            or 'yt_dlp_ejs-' not in output or 'JS runtimes: deno-' not in output):
        raise RuntimeError('The updated extractor failed its offline Deno, EJS, or plugin check.')


def latest_release(repo):
    return json.loads(fetch(f'https://api.github.com/repos/{repo}/releases/latest'))


def available_updates():
    installed = installed_versions()
    repos = [package[0] for package in GUI_PACKAGES]
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(repos)) as pool:
        releases = list(pool.map(latest_release, repos))
    updates = {}
    for package, release in zip(GUI_PACKAGES, releases):
        _, asset_pattern, _, (binary,) = package
        offered = re.fullmatch(r'v?(\d+(?:\.\d+){2,3})', release.get('tag_name', ''))
        if not offered or not any(re.fullmatch(asset_pattern, asset.get('name', '')) for asset in release.get('assets', [])):
            raise RuntimeError(f'Official release metadata for {binary} is incomplete.')
        current = re.match(r'(?:deno )?v?(\d+(?:\.\d+){2,3})', installed.get(binary) or '')
        current_version = tuple(map(int, current[1].split('.'))) if current else ()
        remote_version = tuple(map(int, offered[1].split('.')))
        if remote_version > current_version:
            updates[binary] = offered[1]
    return installed, updates


def latest_package(package, staging, installed, force):
    repo, asset_pattern, sums_name, binaries = package
    if not force and all(installed_matches(BIN / name, installed) for name in binaries):
        return None
    release = latest_release(repo)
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
    backup_name = journal.get('backup', '')
    if not re.fullmatch(r'dependencies-[0-9-]+', backup_name):
        raise RuntimeError('Invalid dependency backup name.')
    backup = ROOT / 'backups' / backup_name
    if not backup.is_dir() or is_redirected(backup):
        raise RuntimeError('The dependency backup directory is invalid.')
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
    if journal.get('restore_last_update'):
        if (backup / LAST_UPDATE.name).is_file():
            write_json(LAST_UPDATE, json.loads((backup / LAST_UPDATE.name).read_text(encoding='utf-8')))
        else:
            LAST_UPDATE.unlink(missing_ok=True)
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


def commit_dependency_update(staging, installed, records):
    """Replace verified executables with the library lock held by the caller."""
    if not records:
        return
    backup = ROOT / 'backups' / f'dependencies-{datetime.now():%Y%m%d-%H%M%S-%f}'
    backup.mkdir()
    prior = {}
    for name in records:
        prior[name] = (BIN / name).is_file()
        if prior[name]:
            shutil.copy2(BIN / name, backup / name)
    if VERSIONS.is_file():
        shutil.copy2(VERSIONS, backup / VERSIONS.name)
    if LAST_UPDATE.is_file():
        shutil.copy2(LAST_UPDATE, backup / LAST_UPDATE.name)
    old_hashes = {name: file_digest(backup / name) for name, present in prior.items() if present}
    write_json(JOURNAL, {'backup': backup.name, 'binaries': prior, 'restore_last_update': True})
    try:
        for name in records:
            (staging / name).replace(BIN / name)
            if version(BIN / name) != records[name]['version']:
                raise RuntimeError(f'{name} failed its installed version check.')
            records[name]['fingerprint'] = fingerprint(BIN / name)
        check_extractor()
        installed.update(records)
        write_json(VERSIONS, installed)
        if all(prior.values()):
            write_json(LAST_UPDATE, {'backup': backup.name, 'previous': old_hashes,
                                     'current': {name: record['binary_sha256'] for name, record in records.items()}})
        else:
            LAST_UPDATE.unlink(missing_ok=True)
        JOURNAL.unlink()
    except BaseException:
        recover_update()
        raise
    for name, record in records.items():
        log(f'{name}: {record["version"]} ({record["verification"]})')
    for old in sorted((ROOT / 'backups').glob('dependencies-*'), reverse=True)[3:]:
        if not is_redirected(old) and old.resolve().parent == (ROOT / 'backups').resolve():
            shutil.rmtree(old)


def rollback_dependency_update():
    """Undo the last full replacement. Call this with the library lock held."""
    recover_update()
    if not LAST_UPDATE.is_file():
        raise RuntimeError('There is no verified previous downloader update to restore.')
    record = json.loads(LAST_UPDATE.read_text(encoding='utf-8'))
    old = record.get('previous')
    current = record.get('current')
    name = record.get('backup', '')
    if (not isinstance(old, dict) or not old or not isinstance(current, dict) or old.keys() != current.keys()
            or old.keys() - TOOLS.keys() or not re.fullmatch(r'dependencies-[0-9-]+', name)):
        raise RuntimeError('The downloader rollback record is invalid.')
    backup = ROOT / 'backups' / name
    if not backup.is_dir() or is_redirected(backup):
        raise RuntimeError('The prior downloader tools could not be found.')
    # Verify both sides before writing the rollback transaction.
    for tool_name in old:
        if file_digest(backup / tool_name) != old[tool_name] or file_digest(BIN / tool_name) != current[tool_name]:
            raise RuntimeError('The installed or backup tools changed since the last update.')

    installed = json.loads(VERSIONS.read_text(encoding='utf-8')) if VERSIONS.is_file() else {}
    updates = {}
    with tempfile.TemporaryDirectory(prefix='restore-tools-', dir=ROOT / 'temp') as folder:
        staging = Path(folder)
        for tool_name in old:
            staged = staging / tool_name
            shutil.copy2(backup / tool_name, staged)
            found = version(staged)
            if not found:
                raise RuntimeError(f'The previous {tool_name} could not run.')
            updates[tool_name] = {'version': found, 'release_key': old[tool_name],
                                  'binary_sha256': old[tool_name], 'verification': 'verified backup SHA-256'}
        commit_dependency_update(staging, installed, updates)
    return {tool_name: item['version'] for tool_name, item in updates.items()}


def install_prepared_windows_tools(prepared):
    if not WINDOWS:
        raise RuntimeError('Prepared Windows executables cannot be installed on this platform.')
    allowed = ('yt-dlp.exe', 'deno.exe', 'ffmpeg.exe', 'ffprobe.exe')
    manifest = json.loads((prepared / 'verified-tools.json').read_text(encoding='utf-8-sig'))
    if not isinstance(manifest, dict) or not manifest or manifest.keys() - set(allowed):
        raise RuntimeError('Unexpected package manifest.')
    for name in ('temp', 'logs', 'backups', 'bin'):
        (ROOT / name).mkdir(mode=0o700, parents=True, exist_ok=True)

    with library_lock(), tempfile.TemporaryDirectory(prefix='pinned-', dir=ROOT / 'temp') as folder:
        recover_update()
        staging = Path(folder)
        installed = json.loads(VERSIONS.read_text(encoding='utf-8')) if VERSIONS.is_file() else {}
        records = {}
        retained = {}
        for name, pin in manifest.items():
            archive = prepared / name
            expected = pin.get('sha256', '')
            if not re.fullmatch(r'[0-9a-f]{64}', expected) or file_digest(archive) != expected:
                raise RuntimeError(f'Verification failed for prepared {name}.')
            target = BIN / name
            previous = installed.get(name, {})
            identical = target.is_file() and file_digest(target) == expected
            if (identical and previous.get('release_key') == expected
                    and previous.get('binary_sha256') == expected):
                continue
            staged = target if identical else staging / name
            if not identical:
                shutil.copy2(archive, staged)
            actual_version = version(staged)
            if not actual_version or (pin.get('version') and actual_version != pin['version']):
                raise RuntimeError(f'The installed version of {name} did not match its pin.')
            record = {
                'version': actual_version, 'tag': pin.get('version', ''),
                'release_key': expected, 'binary_sha256': expected,
                'verification': 'SpotLabs package SHA-256',
            }
            if identical:
                record['fingerprint'] = fingerprint(target)
                retained[name] = record
            else:
                records[name] = record
        installed.update(retained)
        if records:
            commit_dependency_update(staging, installed, records)
        elif retained:
            write_json(VERSIONS, installed)
        return {name: item['version'] for name, item in installed.items() if name in allowed}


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
            packages = PACKAGES if with_firefox else GUI_PACKAGES
            futures = [pool.submit(latest_package, package, staging, installed, force) for package in packages]
            runtime_future = pool.submit(install_runtime, staging) if bootstrap else None
            for future in futures:
                result = future.result()
                if result:
                    records.update(result)
            if runtime_future:
                runtime_future.result()
        commit_dependency_update(staging, installed, records)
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
    parser.add_argument('--install-prepared', type=Path)
    options = parser.parse_args()
    try:
        if options.install_prepared:
            print(json.dumps(install_prepared_windows_tools(options.install_prepared.resolve())))
        else:
            with library_lock():
                for name, record in ensure_dependencies(options.update, options.bootstrap).items():
                    print(f'{name}  {record["version"]}')
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, StopIteration, KeyError) as error:
        parser.exit(1, f'Dependency maintenance failed: {error}\n')
