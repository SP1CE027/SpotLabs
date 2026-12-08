"""Exercise a signed SpotLabs update, failed health check and rollback under Linux."""

import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request


def run(*command, **kwargs):
    return subprocess.run(command, check=True, text=True, timeout=160, **kwargs)


def main(archive):
    with tempfile.TemporaryDirectory(prefix='spotlabs-signed-update-') as tmp:
        work = Path(tmp)
        env = dict(os.environ, XDG_CONFIG_HOME=str(work / 'config'), XDG_DATA_HOME=str(work / 'data'),
                   XDG_STATE_HOME=str(work / 'state'), XDG_CACHE_HOME=str(work / 'cache'))
        state = work / 'state/spotlabs'
        app = work / 'data/spotlabs'
        base = work / 'base'
        base.mkdir()
        run('tar', '-xzf', str(archive), '-C', str(base))
        key = work / 'fixture-ed25519.pem'
        public = work / 'public.der'
        run('openssl', 'genpkey', '-algorithm', 'ED25519', '-out', str(key))
        run('openssl', 'pkey', '-in', str(key), '-pubout', '-outform', 'DER', '-out', str(public))
        (base / 'update-trust.pub').write_bytes(base64.b64encode(public.read_bytes()[-32:]) + b'\n')
        run('sh', str(base / 'install-backend.sh'), 'install', '--music', str(work / 'Music'),
            '--downloads', str(work / 'Downloads'), env=env)
        original = (app / 'current').readlink()
        track = work / 'Music/original.wav'
        track.write_bytes(b'fixture outside the signed update')
        settings = json.loads((state / 'config.json').read_text())
        spotify = run('dpkg-query', '-W', '-f=${Version}', 'spotify-client', capture_output=True).stdout
        assert spotify

        def signed_release(tag, backend_version=None):
            release = work / tag
            release.mkdir()
            payload = release / 'payload'
            shutil.copytree(base, payload)
            policy = json.loads((payload / 'compatibility.json').read_text())
            policy.update(release=tag, releaseVerified=True, linuxApproved=[spotify])
            if backend_version:
                policy['backendVersion'] = backend_version
            (payload / 'compatibility.json').write_text(json.dumps(policy))
            asset = release / f'SpotLabs-{tag}-linux-x64.tar.gz'
            run('tar', '-czf', str(asset), '-C', str(payload), '.')
            with asset.open('rb') as source:
                sha256 = hashlib.file_digest(source, 'sha256').hexdigest()
            manifest = release / 'release-manifest.json'
            manifest.write_text(json.dumps(dict(product='SpotLabs', version=tag, architecture='linux-x64',
                releaseVerified=True, sourceRevision='0' * 40, sourceDirty=False, approvedSpotify=[spotify],
                artifact=dict(name=asset.name, bytes=asset.stat().st_size, sha256=sha256))))
            signature = release / 'fixture.sig'
            run('openssl', 'pkeyutl', '-sign', '-rawin', '-inkey', str(key), '-in', str(manifest), '-out', str(signature))
            (release / 'release-manifest.sig').write_bytes(base64.b64encode(signature.read_bytes()) + b'\n')
            return release

        def command(action, *args):
            return [sys.executable, '-I', '-B', str(app / 'current/update-spotlabs.py'), action, *args]

        good = signed_release('v26.12.9')
        args = ['--version', good.name, '--local-release', str(good)]
        run(*command('check', *args), env=env)
        assert (app / 'current').readlink() == original
        run(*command('install', *args, '--consent'), env=env)
        updated = (app / 'current').readlink()
        assert updated != original and (app / 'previous').readlink() == original
        bad = signed_release('v26.12.10', backend_version='0.0.0')
        result = subprocess.run(command('install', '--version', bad.name, '--local-release', str(bad), '--consent'),
                                env=env, text=True, capture_output=True, timeout=160)
        assert result.returncode and 'did not pass authenticated audio readiness' in result.stderr, result.stderr
        assert (app / 'current').readlink() == updated and (app / 'previous').readlink() == original
        assert not (state / 'update-pending.json').exists()
        run(*command('rollback', '--consent'), env=env)
        assert (app / 'current').readlink() == original and (app / 'previous').readlink() == updated
        assert json.loads((state / 'config.json').read_text())['Token'] == settings['Token']
        assert track.read_bytes() == b'fixture outside the signed update'
        history = run(*command('history'), env=env, capture_output=True).stdout
        assert [json.loads(line)['action'] for line in history.splitlines()] == ['installed', 'update-rolled-back', 'rollback']
        with subprocess.Popen([app / 'run-backend.sh'], env=env) as backend:
            try:
                for _ in range(60):
                    try:
                        port = json.loads((state / 'config.json').read_text())['Port']
                        request = urllib.request.Request(f'http://127.0.0.1:{port}/v1/update-history',
                            headers={'Origin': 'https://xpui.app.spotify.com', 'Authorization': 'Bearer ' + settings['Token']})
                        with urllib.request.urlopen(request, timeout=1) as response:
                            entries = json.load(response)
                        break
                    except urllib.error.URLError:
                        time.sleep(0.1)
                else:
                    raise RuntimeError('The backend did not serve update history.')
                assert [entry['action'] for entry in entries] == ['rollback', 'update-rolled-back', 'installed']
            finally:
                backend.terminate()
        print('Signed Linux update, real audio health check, automatic recovery, history and rollback passed.')


if __name__ == '__main__':
    main(Path(sys.argv[1]).resolve(strict=True))
