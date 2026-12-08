"""Exercise a Linux bundle in a private XDG profile and D-Bus session."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.error
import urllib.request


def wait_for(operation, name):
    for _ in range(80):
        try:
            result = operation()
        except (OSError, subprocess.CalledProcessError):
            result = None
        if result:
            return result
        time.sleep(0.2)
    raise AssertionError(f'Timed out waiting for {name}.')


def test(bundle):
    with tempfile.TemporaryDirectory(prefix='SpotLabs Linux smoke ') as folder:
        root = Path(folder)
        payload = root / 'payload'
        payload.mkdir()
        subprocess.run(['tar', '-xzf', bundle, '-C', payload], check=True)
        environment = dict(os.environ, HOME=str(root), XDG_CONFIG_HOME=str(root / 'config'),
                           XDG_DATA_HOME=str(root / 'data'), XDG_STATE_HOME=str(root / 'state'))
        app = root / 'data/spotlabs'
        state = root / 'state/spotlabs'
        music = root / 'Music Library'
        downloads = root / 'Finished Audio'
        (root / '.asoundrc').write_text('pcm.!default { type null }\n', encoding='utf-8')

        def setup(*options, check=True):
            return subprocess.run(['sh', payload / 'install-backend.sh', *options], env=environment, check=check)

        def config():
            return json.loads((state / 'config.json').read_text(encoding='utf-8'))

        def request(path, body=None, invalid=False, json_response=True):
            settings = config()
            if not settings['Port']:
                raise ConnectionRefusedError()
            key = 'invalid' if invalid else settings['Token']
            request = urllib.request.Request(f"http://127.0.0.1:{settings['Port']}/v1/{path}",
                                             None if body is None else json.dumps(body).encode(),
                                             headers={'Authorization': f'Bearer {key}',
                                                      'Origin': 'https://xpui.app.spotify.com',
                                                      'Content-Type': 'application/json'})
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=3) as response:
                return json.load(response) if json_response else response.read()

        def bus(action, member):
            return subprocess.check_output(['busctl', '--address', os.environ['DBUS_SESSION_BUS_ADDRESS'],
                                            action, 'org.mpris.MediaPlayer2.spotlabs', '/org/mpris/MediaPlayer2',
                                            'org.mpris.MediaPlayer2.Player', member], stderr=subprocess.DEVNULL,
                                           timeout=3, text=True).strip()

        setup('check')
        setup('install', '--music', str(music), '--downloads', str(downloads))
        first = (app / 'current').readlink()
        original_token = config()['Token']
        assert not (app / 'previous').exists()
        assert config()['Downloader']['Saves'] == str(downloads) and config()['Root'] == str(music)

        worker = payload / 'downloader/scripts/worker.py'
        worker.write_bytes(worker.read_bytes() + b'\n# Isolated upgrade fixture\n')
        setup('install')
        second = (app / 'current').readlink()
        assert second != first and (app / 'previous').readlink() == first
        setup('repair')
        assert (app / 'previous').readlink() == first
        setup('rollback')
        assert (app / 'current').readlink() == first
        assert config()['Token'] == original_token and config()['Root'] == str(music)
        assert config()['Downloader']['Saves'] == str(downloads)

        album = music / 'Fixture Album'
        album.mkdir()
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i',
                        'sine=frequency=440:duration=60', '-metadata', 'title=SpotLabs Linux fixture',
                        '-metadata', 'artist=Generated Test', '-c:a', 'flac', album / 'fixture.flac'], check=True)
        subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-f', 'lavfi', '-i', 'color=red:size=64x64',
                        '-frames:v', '1', '-threads', '1', album / 'cover.png'], check=True)

        backend = subprocess.Popen([app / 'run-backend.sh'], env=environment)
        try:
            health = wait_for(lambda: request('health'), 'authenticated backend readiness')
            assert health['audio'] == 'ready', health
            try:
                request('downloads', invalid=True)
                raise AssertionError('Accepted invalid bearer token.')
            except urllib.error.HTTPError as error:
                assert error.code == 401
            assert request('downloads')['available']
            request('downloads', {'action': 'status'})
            events = wait_for(lambda: request('downloads').get('events'), 'shared Python worker response')
            assert events[-1]['event'] == 'result', events
            assert setup('repair', check=False).returncode != 0

            tracks = wait_for(lambda: request('library').get('tracks'), 'FLAC fixture indexing')
            assert len(tracks) == 1 and tracks[0]['title'] == 'SpotLabs Linux fixture', tracks
            assert tracks[0]['art'], tracks[0]
            request('command', {'action': 'output', 'text': 'auto'})
            request('command', {'action': 'play', 'id': tracks[0]['id']})
            wait_for(lambda: request('state')['playing'], 'native playback')
            playing = request('state')
            assert playing['diagnostics']['outputRate'] > 0, playing['diagnostics']
            wait_for(lambda: 'Playing' in bus('get-property', 'PlaybackStatus'), 'MPRIS play status')
            bus('call', 'Pause')
            wait_for(lambda: 'Paused' in bus('get-property', 'PlaybackStatus'), 'MPRIS pause control')
            assert not request('state')['playing']
            metadata = wait_for(lambda: (response if 'mpris:artUrl' in
                                        (response := bus('get-property', 'Metadata')) else None), 'MPRIS artwork')
            assert 'SpotLabs Linux fixture' in metadata and 'file://' in metadata, metadata
            assert request(f"art/{tracks[0]['id']}/{tracks[0]['art']}", json_response=False).startswith(b'\xff\xd8')
            print('Verified native output', playing['diagnostics']['outputRate'], playing['diagnostics']['output'])
        finally:
            backend.terminate()
            backend.wait(timeout=5)
        setup('remove')
        assert not (app / 'current').exists() and (album / 'fixture.flac').is_file()
        assert downloads.is_dir() and config()['Token'] == original_token
        print('Linux package install, upgrade, repair, rollback, worker, playback, MPRIS and removal passed.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle', type=lambda value: Path(value).resolve(strict=True))
    test(parser.parse_args().bundle)
