"""Check per-playlist destinations and download settings with local fixture audio."""

import json
import os
from pathlib import Path
import sys
import tempfile
import threading
from unittest.mock import patch


SCRIPTS = Path(__file__).resolve().parents[1] / 'downloader/scripts'


def main():
    with tempfile.TemporaryDirectory(prefix='spotlabs-destinations-') as scratch:
        base = Path(scratch)
        saves, root = base / 'Default downloads', base / 'Indexed library'
        os.environ.update(SPOTLABS_DOWNLOADER_DATA=str(base / 'Data'), SPOTLABS_DOWNLOADER_SAVES=str(saves),
                          SPOTLABS_DOWNLOADER_ROOTS=json.dumps([str(root)]))
        (root / 'Existing playlist').mkdir(parents=True)
        sys.path.insert(0, str(SCRIPTS))
        import music
        import worker
        from engine import Failure

        music.prepare_directories()
        lib = music.open_library()
        try:
            stop, cancel = threading.Event(), threading.Event()
            existing = {'root': str(root), 'mode': 'existing', 'folder': 'Existing playlist'}
            new = {'root': str(root), 'mode': 'new', 'folder': 'New playlist'}
            settings = dict(bandwidth_kib=384, audio_quality='standard', fragments=2, workers=2, max_workers=4)
            worker.run_operation(lib, dict(action='save-settings', settings=settings, destination=existing), stop, cancel)
            result = worker.run_operation(lib, dict(action='settings'), stop, cancel)
            assert result['destination'] == existing and all(result[key] == value for key, value in settings.items())
            for invalid in ({**existing, 'folder': '../elsewhere'}, {**existing, 'root': str(base)},
                            {**existing, 'folder': '.spotlabs-download-stage'}, {**existing, 'folder': 'Missing'}):
                try:
                    worker.verify_destination(invalid)
                except Failure:
                    pass
                else:
                    raise AssertionError('An invalid or unavailable destination was accepted')
            first = 'https://www.youtube.com/playlist?list=PLFirst'
            second = 'https://www.youtube.com/playlist?list=PLSecond'
            def pause(*_args, **_options):
                return 'paused'
            with patch.object(music, 'process_playlist', pause):
                music.run_queue(lib, [('PLFirst', first)], 'download', settings, stop, durable=True, destination=new)
                assert music.queue_records() == [{'url': first, 'destination': new}]

            def finish(library, pid, url, _mode, _settings, _stop, *_args, destination=None, **_options):
                if pid == 'PLSecond':
                    assert destination == existing
                else:
                    assert destination == new
                tid = 'example0001'
                playlist = library.plan(pid, url, pid, [(tid, 'Fixture')], destination=destination)
                track = library.tracks(pid)[0]
                stage = library.track_temp(pid, tid) / 'track.opus'
                stage.write_bytes(b'fixture encoded audio')
                updated = library.publish(playlist, track, stage, {'title': 'Fixture'}, {'verified': True})
                assert library.track_path(playlist, updated).read_bytes() == b'fixture encoded audio'
                library.cleanup(pid, tid)
                return 'complete'

            with patch.object(music, 'process_playlist', finish):
                music.run_queue(lib, [('PLSecond', second)], 'download', settings, stop, durable=True, destination=existing)
                assert music.queue_records() == []
            assert (root / 'New playlist' / 'Fixture.opus').is_file()
            assert (root / 'Existing playlist' / 'Fixture.opus').is_file()
            assert not list(saves.glob('*/Fixture.opus'))
            worker.run_operation(lib, dict(action='reset-profile'), stop, cancel)
            from library import load_settings
            assert load_settings()['firefox_profile'] == ''
            print('Download destinations, durable queue, safe placement, settings and Firefox reset passed.')
        finally:
            lib.close()


if __name__ == '__main__':
    main()
