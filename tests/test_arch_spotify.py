"""Test pinned native package replacement with real pacman in an isolated root."""

import argparse
import hashlib
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile


def main(source):
    with tempfile.TemporaryDirectory(prefix='spotlabs-native-pacman-', dir='/var/tmp') as tmp:
        work = Path(tmp)
        payload = work / 'maintainer'
        payload.mkdir()
        for name in ('manage-arch.py', 'manage-spotify.py', 'compatibility.json'):
            shutil.copyfile(source / name, payload / name)
        arch = runpy.run_path(str(payload / 'manage-arch.py'))
        shared = runpy.run_path(str(payload / 'manage-spotify.py'))
        state = work / 'state'
        state.mkdir()
        keys, native, database, cache = (work / name for name in ('keys', 'native', 'database', 'cache'))
        keys.mkdir(mode=0o700)
        for path in (native, database, cache):
            path.mkdir()
        gpg = ['/usr/bin/gpg', '--homedir', str(keys), '--batch']
        subprocess.run([*gpg, '--pinentry-mode', 'loopback', '--passphrase', '', '--quick-generate-key',
                        'SpotLabs fixture <fixture@example.invalid>', 'ed25519', 'sign', '1d'], check=True)
        conf = work / 'pacman.conf'
        conf.write_text('[options]\nArchitecture = x86_64\nLocalFileSigLevel = Required\n')

        def native_run(*args, capture=False, check=True, elevate=False):
            tool = str(args[0])
            if tool.endswith('/pacman-key'):
                command = [*gpg, *args[1:]]
            elif tool.endswith('/pacman-conf'):
                command = [tool, '--config', conf, *args[1:]]
            elif tool.endswith('/pacman'):
                command = ['/usr/bin/fakeroot', tool, '--noconfirm', '--root', native, '--dbpath', database,
                           '--cachedir', cache, '--logfile', work / 'pacman.log', '--gpgdir', keys,
                           '--config', conf, *args[1:]]
            else:
                assert not elevate
                command = args
            return subprocess.run(command, text=True, capture_output=capture, check=check, timeout=60)

        for function in ('installed_version', 'status', 'inspect', 'prepare', 'apply', 'restore', 'change'):
            arch[function].__globals__['run'] = native_run

        def fixture(version):
            content = work / version
            marker = content / 'usr/share/spotlabs-fixture'
            marker.mkdir(parents=True)
            (marker / 'version').write_text(version)
            (content / '.PKGINFO').write_text(f'pkgname = spotify\npkgver = {version}\npkgdesc = Local fixture\n'
                                               'size = 30\narch = x86_64\n')
            package = work / f'spotify-{version}-x86_64.pkg.tar.zst'
            native_run('/usr/bin/bsdtar', '--zstd', '-cf', package, '-C', content, '.PKGINFO', 'usr')
            subprocess.run([*gpg, '--detach-sign', str(package)], check=True)
            return package, {'version': version, 'sha256': hashlib.sha256(package.read_bytes()).hexdigest()}

        first, pin1 = fixture('1.0.1-1')
        second, pin2 = fixture('1.0.2-1')
        policy = {'linuxArchApproved': [pin2['version'], pin1['version']], 'linuxArchInstallers': [pin1, pin2]}
        (payload / 'compatibility.json').write_text(json.dumps(policy))
        assert arch['status']()['version'] is None
        with shared['maintenance_lock'](state):
            arch['change'](argparse.Namespace(action='install', version=pin1['version'], package=first, previous_package=None), state, shared)
            arch['change'](argparse.Namespace(action='install', version=pin2['version'], package=second, previous_package=first), state, shared)
            assert (native / 'usr/share/spotlabs-fixture/version').read_text() == pin2['version']
            arch['change'](argparse.Namespace(action='rollback'), state, shared)
            assert arch['status']()['version'] == pin1['version']
            assert (native / 'usr/share/spotlabs-fixture/version').read_text() == pin1['version']
        shutil.copyfile(first, work / 'wrong.pkg.tar.zst')
        try:
            arch['prepare'](policy, work / 'wrong.pkg.tar.zst', pin1['version'], work / 'prepared.pkg.tar.zst')
        except RuntimeError as error:
            assert 'signature' in str(error)
        else:
            raise AssertionError('The manager accepted an unsigned package.')
        native_run('/usr/bin/pacman', '-R', 'spotify', elevate=True)
        print('Real pacman installed, upgraded and rolled back signed Spotify fixtures in a separate root.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('packaging', type=Path)
    main(parser.parse_args().packaging)
