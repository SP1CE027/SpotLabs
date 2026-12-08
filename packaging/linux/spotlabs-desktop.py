"""Attach SpotLabs and Marketplace to a private copy of an exact official Spotify build."""

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import runpy
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.parse
import urllib.request
import uuid
import zipfile


PAYLOAD = Path(__file__).resolve().parent


def xdg(name, fallback):
    path = Path(os.getenv(name, ''))
    return path if path.is_absolute() else Path.home() / fallback


DATA = xdg('XDG_DATA_HOME', '.local/share')
APP = DATA / 'spotlabs'
DESKTOP = APP / 'spotify-desktop'
STATE = xdg('XDG_STATE_HOME', '.local/state') / 'spotlabs'
ENTRY = DATA / 'applications/spotlabs.desktop'
PROFILE = DESKTOP / 'profile'
MARKER = '# Managed by SpotLabs\n'
SLOT = re.compile(r'desktop-[a-f0-9]{32}\Z')


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def run(*command, timeout=180, **kwargs):
    return subprocess.run(command, check=True, timeout=timeout, **kwargs)


class GithubRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urllib.parse.urlsplit(newurl)
        if (url.scheme != 'https' or url.netloc not in
                ('github.com', 'release-assets.githubusercontent.com', 'objects.githubusercontent.com')):
            raise RuntimeError('A dependency download redirected outside GitHub’s release hosts.')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def dependency(pin, local, destination):
    if local:
        if local.is_symlink() or not local.is_file():
            raise RuntimeError('Supply an ordinary dependency archive.')
        source = local.open('rb')
    else:
        url = pin['url']
        if not url.startswith(('https://github.com/spicetify/cli/releases/download/',
                               'https://github.com/spicetify/marketplace/releases/download/')):
            raise RuntimeError('Invalid Spicetify dependency origin.')
        source = urllib.request.build_opener(GithubRedirect()).open(url, timeout=30)
    digest = hashlib.sha256()
    size = 0
    with source, destination.open('xb') as output:
        while block := source.read(1024 * 1024):
            size += len(block)
            if size > 50 * 1024**2:
                raise RuntimeError('The Spicetify archive exceeds 50 MiB.')
            digest.update(block)
            output.write(block)
    if digest.hexdigest() != pin['sha256']:
        raise RuntimeError('The Spicetify archive did not match the pinned SHA-256 digest.')


def install_addons(slot, tools, config):
    binary = slot / 'spicetify'
    with tarfile.open(tools / 'spicetify.tar.gz', 'r:gz') as archive:
        extracted = 0
        for member in archive:
            path = PurePosixPath(member.name)
            if '..' in path.parts or not member.isfile() or (path.parts not in (('spicetify',), ('css-map.json',)) and path.parts[:1] != ('jsHelper',)):
                continue
            extracted += member.size
            if extracted > 50 * 1024**2:
                raise RuntimeError('The Spicetify tools exceed 50 MiB.')
            target = slot.joinpath(*path.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.extractfile(member) as source, target.open('xb') as output:
                shutil.copyfileobj(source, output)
        if not binary.is_file():
            raise RuntimeError('The pinned archive does not contain the Linux Spicetify CLI.')
    binary.chmod(0o700)
    market = config / 'CustomApps/marketplace'
    with zipfile.ZipFile(tools / 'marketplace.zip') as archive:
        if sum(item.file_size for item in archive.infolist()) > 50 * 1024**2:
            raise RuntimeError('Marketplace contents exceed 50 MiB.')
        for item in archive.infolist():
            path = PurePosixPath(item.filename)
            if '..' in path.parts or path.parts[:1] != ('marketplace-dist',) or item.is_dir() or len(path.parts) < 2:
                continue
            target = market.joinpath(*path.parts[1:])
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(item) as source, target.open('xb') as output:
                shutil.copyfileobj(source, output)
    if not (market / 'manifest.json').is_file():
        raise RuntimeError('The pinned Marketplace custom app is missing.')
    return binary


def settings():
    path = STATE / 'config.json'
    if path.is_symlink():
        raise RuntimeError('The SpotLabs backend settings were redirected.')
    value = read(path)
    if not isinstance(value['Port'], int) or not 1024 <= value['Port'] <= 65535 or not re.fullmatch(r'[a-fA-F0-9]{64}', value['Token']):
        raise RuntimeError('Start the SpotLabs backend once to initialize its local connection.')
    return value


def reconcile_extensions(config, report_stage, backup_root):
    if STATE.is_symlink():
        raise RuntimeError('The SpotLabs extension report directory was redirected.')
    STATE.mkdir(parents=True, exist_ok=True)
    if backup_root.is_symlink():
        raise RuntimeError('The SpotLabs extension backup directory was redirected.')
    backup_root.mkdir(parents=True, exist_ok=True)
    current_report = STATE / 'extension-conflicts.json'
    if current_report.is_symlink():
        raise RuntimeError('The SpotLabs extension report was redirected.')
    if current_report.is_file():
        if current_report.stat().st_size > 1024 * 1024:
            raise RuntimeError('The previous extension report is oversized.')
        shutil.copyfile(current_report, report_stage)
    run('/usr/bin/python3', '-I', '-B', PAYLOAD / 'extension-conflicts.py', 'reconcile',
        '--config', config / 'config-xpui.ini', '--profile-root', config,
        '--backup-root', backup_root, '--report', report_stage,
        '--catalog', PAYLOAD / 'extension-conflicts-catalog.json')


def publish_extension_report(report_stage):
    data = report_stage.read_bytes()
    if len(data) > 1024 * 1024:
        raise RuntimeError('The extension compatibility report is oversized.')
    report = json.loads(data)
    if report.get('schemaVersion') != 1 or not isinstance(report.get('items'), list):
        raise RuntimeError('The extension compatibility report failed validation.')
    target = STATE / 'extension-conflicts.json'
    if target.is_symlink():
        raise RuntimeError('The SpotLabs extension report was redirected.')
    with tempfile.TemporaryDirectory(prefix='.extension-report-', dir=STATE) as folder:
        pending = Path(folder) / target.name
        pending.write_bytes(data)
        pending.replace(target)


def linux_package_manager():
    values = {}
    try:
        for line in Path('/etc/os-release').read_text(encoding='utf-8').splitlines():
            key, separator, value = line.partition('=')
            if separator and key in ('ID', 'ID_LIKE'):
                values[key] = value.strip().strip('"\'')
    except OSError:
        return ''
    family = {values.get('ID', '').casefold(),
              *(item.casefold() for item in values.get('ID_LIKE', '').split())}
    if family & {'arch', 'cachyos', 'manjaro', 'endeavouros', 'garuda'} and Path('/usr/bin/pacman').is_file():
        return 'pacman'
    if Path('/usr/bin/apt-get').is_file() and Path('/usr/bin/dpkg-query').is_file():
        return 'apt'
    return ''


def configure_client(config, policy, version, connection):
    client = PAYLOAD / 'client'
    app = config / 'CustomApps/local-hifi'
    app.mkdir(parents=True)
    for name in ('manifest.json', 'index.js', 'style.css'):
        shutil.copyfile(client / name, app / name)
    build = PAYLOAD / 'build-info.json'
    revision = read(build).get('sourceRevision', '') if build.is_file() else ''
    metadata = {'release': policy['release'], 'preview': version not in policy['linuxApproved'],
                'build': revision[:12], 'marketplace': policy['marketplace'],
                'platform': 'Linux x64', 'spotify': version, 'spotifyType': 'Private vendor package',
                'linuxPackageManager': linux_package_manager(),
                'spotifySupport': 'Exact SpotLabs Linux preview' if version not in policy['linuxApproved'] else 'Approved host',
                'approvedSpotify': ', '.join(policy['linuxApproved']), 'spicetify': policy['spicetify']}
    boot = (client / 'boot.js').read_text().replace('__BRIDGE_PORT__', str(connection['Port'])).replace('__BRIDGE_TOKEN__', connection['Token'])
    shell = (client / 'shell.js').read_text().replace('"__STARRY_NIGHT_LAYOUT__"', json.dumps((client / 'starry-night.css').read_text()))
    (app / 'boot.js').write_text(boot.replace('/* SpotLabs installation metadata */ null', json.dumps(metadata)) + '\n' + shell)


def write_entry():
    if ENTRY.is_symlink() or ENTRY.exists() and not ENTRY.read_text().endswith(MARKER):
        raise RuntimeError('Another application already owns the SpotLabs desktop entry.')
    launcher = str(APP / 'current/spotlabs-desktop.py')
    if any(char in launcher for char in '\\"$`%\n\r'):
        raise RuntimeError('The SpotLabs desktop entry needs a regular XDG data path.')
    ENTRY.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.spotlabs-entry-', dir=ENTRY.parent) as folder:
        pending = Path(folder) / 'spotlabs.desktop'
        pending.write_text('[Desktop Entry]\nType=Application\nName=SpotLabs\n'
                           f'Exec=/usr/bin/python3 -I -B "{launcher}" launch\n'
                           'Icon=multimedia-player\nCategories=AudioVideo;Audio;Player;\nTerminal=false\n' + MARKER)
        pending.chmod(0o644)
        pending.replace(ENTRY)


def managed_appearance(requested):
    if requested != 'preserve':
        return requested
    current = DESKTOP / 'current'
    if current.is_symlink() and SLOT.fullmatch(str(current.readlink())):
        metadata = read(current / 'integration.json')
        if metadata.get('appearance') == 'starrynight':
            return 'starrynight'
    return 'original'


def install_starrynight(config):
    pins = read(PAYLOAD / 'appearance.json')
    revision = pins['revision']
    if not re.fullmatch(r'[a-f0-9]{40}', revision):
        raise RuntimeError('The StarryNight theme revision is invalid.')
    folder = config / 'Themes/SpotLabs-StarryNight'
    folder.mkdir(parents=True)
    for name in ('color.ini', 'theme.js', 'user.css'):
        url = f'https://raw.githubusercontent.com/spicetify/spicetify-themes/{revision}/StarryNight/{name}'
        with urllib.request.urlopen(url, timeout=20) as source:
            if source.geturl() != url:
                raise RuntimeError('The pinned StarryNight theme redirected outside its origin.')
            data = source.read(2 * 1024**2)
        if hashlib.sha256(data).hexdigest() != pins['files'][name].lower():
            raise RuntimeError(f'The StarryNight archive did not match the verified {name} digest.')
        (folder / name).write_bytes(data)


def attach(args, apt, policy):
    version = args.version or (policy['linuxCandidate'] if args.preview else None)
    if version is None and Path(apt['DPKG']).is_file():
        version = apt['installed_version']()
    if version is None or (version not in policy['linuxApproved'] and not (args.preview and version == policy['linuxCandidate'])):
        raise RuntimeError('Select an exact approved vendor Spotify version, or explicitly enable the pinned Linux preview.')
    connection = settings()
    appearance = managed_appearance(args.appearance)
    pins = read(PAYLOAD / 'dependencies.json')
    name = 'desktop-' + uuid.uuid4().hex
    slot = DESKTOP / name
    prefs = PROFILE / 'config/spotify/prefs'
    if PROFILE.is_symlink() or prefs.parent.is_symlink() or prefs.parent.parent.is_symlink():
        raise RuntimeError('The SpotLabs Spotify profile was redirected.')
    prefs.parent.mkdir(parents=True, exist_ok=True)
    if prefs.is_symlink():
        raise RuntimeError('The SpotLabs Spotify profile was redirected.')
    if not prefs.exists():
        prefs.write_text('app.last-launched-version=' + json.dumps(version.split(':', 1)[-1]) + '\n')
    slot.mkdir()
    try:
        with tempfile.TemporaryDirectory(prefix='.desktop-setup-', dir=DESKTOP) as workspace:
            tools = Path(workspace)
            vendor = tools / 'spotify.deb'
            apt['prepare_package'](policy['linuxInstallers'], version, vendor, args.package)
            shutil.move(apt['unpack_private'](vendor, tools / 'vendor'), slot / 'spotify')
            dependency(pins['spicetifyLinux'], args.spicetify, tools / 'spicetify.tar.gz')
            dependency(pins['marketplace'], args.marketplace, tools / 'marketplace.zip')
            config = slot / 'spicetify-config'
            binary = install_addons(slot, tools, config)
            configure_client(config, policy, version, connection)
            if appearance == 'starrynight':
                install_starrynight(config)
            env = dict(os.environ, SPICETIFY_CONFIG=str(config), XDG_CONFIG_HOME=str(PROFILE / 'config'))
            log = STATE / 'spotify-desktop-setup.log'
            if log.is_symlink():
                raise RuntimeError('The SpotLabs desktop diagnostics were redirected.')
            with log.open('w') as output:
                options = dict(env=env, stdout=output, stderr=subprocess.STDOUT)
                run(binary, 'config', 'spotify_path', slot / 'spotify', 'prefs_path', prefs, 'check_spicetify_update', '0',
                    'home_config', '0', 'experimental_features', '0', **options)
                for app in ('local-hifi', 'marketplace'):
                    run(binary, 'config', 'custom_apps', app, **options)
                if appearance == 'starrynight':
                    run(binary, 'config', 'current_theme', 'SpotLabs-StarryNight', 'color_scheme', 'Base',
                        'inject_css', '1', 'replace_colors', '1', 'inject_theme_js', '1', **options)
                conflict_report = tools / 'extension-conflicts-report.json'
                reconcile_extensions(config, conflict_report, STATE / 'extension-conflict-backups')
                run(binary, '-n', 'backup', 'apply', timeout=360, **options)
            for app in ('local-hifi', 'marketplace'):
                if not (slot / f'spotify/Apps/xpui/spicetify-routes-{app}.js').is_file():
                    raise RuntimeError(f'Spicetify did not register {app}.')
            (slot / 'integration.json').write_text(json.dumps({'release': policy['release'], 'spotify': version,
                                                               'port': connection['Port'], 'appearance': appearance}))
            publish_extension_report(conflict_report)
            write_entry()
            link = tools / 'current'
            link.symlink_to(name, target_is_directory=True)
            link.replace(DESKTOP / 'current')
    except BaseException:
        shutil.rmtree(slot)
        raise
    print(f'SpotLabs and Marketplace were attached to private Spotify {version}. Open SpotLabs from the desktop menu.')


def launch(policy):
    current = DESKTOP / 'current'
    if not current.is_symlink() or not SLOT.fullmatch(str(current.readlink())):
        raise RuntimeError('Attach a compatible private Spotify desktop first.')
    metadata = read(current / 'integration.json')
    value = settings()
    if metadata['release'] != policy['release'] or metadata['port'] != value['Port']:
        raise RuntimeError('Reattach SpotLabs to refresh the desktop integration after this update.')
    executable = current / 'spotify/spotify'
    if not executable.is_file():
        raise RuntimeError('The private Spotify desktop needs repair.')
    env = dict(os.environ, XDG_CONFIG_HOME=str(PROFILE / 'config'), XDG_DATA_HOME=str(PROFILE / 'data'),
               XDG_CACHE_HOME=str(PROFILE / 'cache'))
    def stop_launch(_signal, _frame):
        raise KeyboardInterrupt

    backend = None
    spotify = None
    handler = signal.signal(signal.SIGTERM, stop_launch)
    try:
        backend = subprocess.Popen([APP / 'run-backend.sh'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        endpoint = f"http://127.0.0.1:{value['Port']}/v1/health"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        request = urllib.request.Request(endpoint, headers={'Authorization': 'Bearer ' + value['Token'],
                                                            'Origin': 'https://xpui.app.spotify.com'})
        for _ in range(40):
            try:
                with opener.open(request, timeout=1) as response:
                    if json.load(response).get('audio') == 'ready':
                        break
            except (OSError, ValueError):
                time.sleep(0.25)
        else:
            raise RuntimeError('The SpotLabs audio backend did not become ready.')
        spotify = subprocess.Popen([executable], cwd=executable.parent, env=env)
        if code := spotify.wait():
            raise RuntimeError(f'The private Spotify desktop exited with code {code}.')
    finally:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        try:
            for child in (spotify, backend):
                if child is None or child.poll() is not None:
                    continue
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=5)
        finally:
            signal.signal(signal.SIGTERM, handler)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('attach', 'launch', 'detach'))
    parser.add_argument('--consent', action='store_true')
    parser.add_argument('--preview', action='store_true')
    parser.add_argument('--version')
    parser.add_argument('--appearance', choices=('preserve', 'original', 'starrynight'), default='preserve')
    for name in ('package', 'spicetify', 'marketplace'):
        parser.add_argument('--' + name, type=Path)
    args = parser.parse_args()
    if os.geteuid() == 0 or (args.action != 'launch' and not args.consent):
        parser.error('Run as your desktop user and supply --consent to attach or detach.')
    try:
        if APP.is_symlink() or DESKTOP.is_symlink():
            raise RuntimeError('The SpotLabs desktop directory was redirected.')
        policy = read(PAYLOAD / 'compatibility.json')
        if args.action == 'launch':
            launch(policy)
        else:
            updater = runpy.run_path(str(PAYLOAD / 'update-spotlabs.py'))
            with updater['lock']('spotify-desktop.lock'):
                if args.action == 'attach':
                    DESKTOP.mkdir(parents=True, exist_ok=True)
                    attach(args, runpy.run_path(str(PAYLOAD / 'manage-spotify.py')), policy)
                else:
                    if not ENTRY.is_symlink() and ENTRY.is_file() and ENTRY.read_text().endswith(MARKER):
                        ENTRY.unlink()
                    current = DESKTOP / 'current'
                    if current.is_symlink() and SLOT.fullmatch(str(current.readlink())):
                        current.unlink()
                    print('SpotLabs desktop entry removed. The separate Spotify profile and media were retained.')
    except KeyboardInterrupt:
        return
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
