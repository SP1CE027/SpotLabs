"""Exercise the verified extractor update and persistent download queue."""

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import subprocess
import time
import tempfile
import threading
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'downloader' / 'scripts'
sys.path.insert(0, str(SCRIPTS))


def run(prior, fresh):
    with tempfile.TemporaryDirectory(prefix='SpotLabs update fixtures ') as scratch:
        root = Path(scratch)
        os.environ['SPOTLABS_DOWNLOADER_DATA'] = str(root / 'runtime')
        os.environ['SPOTLABS_DOWNLOADER_SAVES'] = str(root / 'generated library')
        import dependencies as deps
        import music
        from processes import capture_process

        start = time.monotonic()
        try:
            capture_process([sys.executable, '-B', '-c', 'import time; time.sleep(60)'],
                            cwd=root, env=os.environ, timeout=1)
        except subprocess.TimeoutExpired:
            assert time.monotonic() - start < 12
        else:
            raise AssertionError('A diagnostic process exceeded its deadline')

        prepared = root / 'prepared'
        prepared.mkdir()
        deps.BIN.mkdir(parents=True)
        old = deps.BIN / 'yt-dlp.exe'
        shutil.copy2(prior, old)
        for tool in ('deno.exe', 'ffmpeg.exe', 'ffprobe.exe'):
            shutil.copy2(fresh / tool, deps.BIN / tool)
        source = fresh / 'yt-dlp.exe'
        old_sha = deps.file_digest(old)
        new_sha = deps.file_digest(source)
        assert old_sha != new_sha
        assert deps.version(old) and deps.version(source)

        def stage(checksum, version):
            shutil.copy2(source, prepared / source.name)
            (prepared / 'verified-tools.json').write_text(json.dumps({
                source.name: {'sha256':checksum, 'version':version}
            }), encoding='utf-8')

        def broken():
            raise RuntimeError('induced test verification error')

        stage(new_sha, deps.version(source))
        with patch.object(deps, 'check_extractor', broken):
            try:
                deps.install_prepared_windows_tools(prepared)
            except RuntimeError as error:
                assert str(error) == 'induced test verification error'
            else:
                raise AssertionError('Expected rollback when the staged runtime probe failed')
        assert deps.file_digest(old) == old_sha and not deps.JOURNAL.exists()

        try:
            with deps.library_lock():
                deps.install_prepared_windows_tools(prepared)
        except RuntimeError as error:
            assert 'already running' in str(error)
        else:
            raise AssertionError('Simultaneous maintenance was accepted')

        result = deps.install_prepared_windows_tools(prepared)
        assert result[source.name] == deps.version(source) and deps.file_digest(old) == new_sha
        assert deps.LAST_UPDATE.is_file()
        last = deps.LAST_UPDATE.read_bytes()
        assert deps.install_prepared_windows_tools(prepared) == result
        assert deps.LAST_UPDATE.read_bytes() == last
        for tool in ('deno.exe', 'ffmpeg.exe', 'ffprobe.exe'):
            shutil.copy2(fresh / tool, prepared / tool)
        manifest_path = prepared / 'verified-tools.json'
        all_tools = json.loads(manifest_path.read_text(encoding='utf-8'))
        all_tools.update({name: {'sha256':deps.file_digest(prepared / name)}
                          for name in ('deno.exe', 'ffmpeg.exe', 'ffprobe.exe')})
        manifest_path.write_text(json.dumps(all_tools), encoding='utf-8')
        deps.install_prepared_windows_tools(prepared)
        assert deps.LAST_UPDATE.read_bytes() == last
        with patch.object(deps, 'version', side_effect=AssertionError('A pinned version should be cached')):
            assert deps.installed_versions()[source.name] == result[source.name]

        def upstream(repo):
            if repo == 'denoland/deno':
                return {'tag_name': 'v2.90.1', 'assets': [{'name': 'deno-x86_64-pc-windows-msvc.zip'}]}
            return {'tag_name': '2025.01.01', 'assets': [{'name': 'yt-dlp.exe'}]}

        with (patch.object(deps, 'latest_release', side_effect=upstream),
              patch.object(deps, 'package_file', side_effect=AssertionError('Availability must not download a binary'))):
            present, available = deps.available_updates()
        assert present['yt-dlp.exe'] == result[source.name] and available == {'deno.exe': '2.90.1'}
        assert deps.file_digest(old) == new_sha and deps.LAST_UPDATE.read_bytes() == last

        stage('0'*64, deps.version(source))
        try:
            deps.install_prepared_windows_tools(prepared)
        except RuntimeError as error:
            assert 'Verification failed' in str(error)
        else:
            raise AssertionError('The wrong executable checksum was accepted')
        assert deps.file_digest(old) == new_sha

        with deps.library_lock():
            deps.rollback_dependency_update()
        assert deps.file_digest(old) == old_sha and not deps.JOURNAL.exists()
        assert not deps.dependencies_need_repair()

        jobs = [('PLFirst','https://www.youtube.com/playlist?list=PLFirst'),
                ('PLSecond','https://www.youtube.com/playlist?list=PLSecond')]
        stop, cancel = threading.Event(), threading.Event()

        def interrupt(*_args, **_kwargs):
            stop.set()
            cancel.set()
            return 'paused'

        with patch.object(music, 'process_playlist', interrupt):
            music.run_queue(None, jobs, 'download', {}, stop, durable=True, cancel=cancel)
        assert music.saved_queue() == jobs[1:]
        print('Extractor upgrade, idempotency, read-only update availability, hash rejection, concurrent lock, rollback and retained queue passed.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('prior', type=Path)
    parser.add_argument('runtime_bin', type=Path)
    args = parser.parse_args()
    run(args.prior.resolve(), args.runtime_bin.resolve())
