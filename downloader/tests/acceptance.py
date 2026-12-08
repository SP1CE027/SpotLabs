import csv
import io
from pathlib import Path
import shutil
import tempfile

from dependencies import BIN, ROOT, TOOLS, version, write_json, tool
from engine import Failure, finalize_audio, get_source, parse_playlist, run, ytdlp_args
from library import Library, SessionLog
from workflow import AuthWindow, Dashboard, report, run_downloads


def check(condition, message):
    if not condition:
        raise RuntimeError(f'Acceptance failed. {message}')


def ffmpeg(args, directory, stop):
    rc, lines = run([tool('ffmpeg'), '-v', 'error', '-nostdin', '-y', *args], directory, stop, timeout=25)
    check(rc == 0, 'FFmpeg fixture generation or packet hashing failed.')
    return lines


def packet_hash(path, directory, stop):
    return ffmpeg(['-i', path, '-map', '0:a:0', '-c:a', 'copy', '-f', 'hash', '-hash', 'sha256', '-'],
                  directory, stop)


def media_format(path, identifier, codec, kbps, note=''):
    return {'url': path.as_uri(), 'protocol': 'file', 'format_id': identifier, 'abr': kbps,
            'ext': path.suffix[1:], 'acodec': codec, 'vcodec': 'none', 'format_note': note}


def acceptance(settings, stop):
    versions = {name: version(tool(name)) for name in TOOLS}
    check(all(versions.values()), 'An installed binary did not run.')
    args = ytdlp_args(None, settings) + ['--verbose', '--simulate', '--print', 'playlist:MD_AUTH %(title)s',
                                         '--', 'music-downloader:firefox']
    rc, lines = run(args, ROOT / 'temp', stop, timeout=30)
    check(rc == 0 and any('yt_dlp_ejs-' in line for line in lines) and
          any('JS runtimes: deno-' in line for line in lines), 'yt-dlp did not report EJS and Deno.')
    pid, url = parse_playlist('https://music.youtube.com/watch?v=opus_test01&list=PLFixture2026')
    check(pid == 'PLFixture2026', 'Playlist parsing did not canonicalize an ordinary Music URL.')
    try:
        parse_playlist('https://youtube.com.example.net/playlist?list=PLFixture2026')
    except Failure:
        pass
    else:
        check(False, 'A non-YouTube URL passed validation.')
    now = [0]
    window = AuthWindow(100, 1200, lambda: now[0])
    for _ in range(100):
        check(not window.reason(), 'A refresh happened before track 100.')
        window.dispatch()
    check(window.reason() == 'batch boundary', 'Track 101 was not blocked by the batch boundary.')
    window.refresh('batch boundary')
    check(window.batch == 2 and not window.reason(), 'A new batch did not reset the track count.')
    window.dispatch()
    now[0] = 1200
    check(window.reason() == 'snapshot age', 'The 20-minute refresh failed.')
    window.refresh('snapshot age')
    check(window.dispatched == 1 and not window.reason(), 'The age refresh lost the batch position.')
    logs = ROOT / 'tests' / 'acceptance-logs'
    with tempfile.TemporaryDirectory(prefix='acceptance-', dir=ROOT / 'temp') as folder:
        sandbox = Path(folder)
        assets = sandbox / 'assets'
        assets.mkdir()
        opus, aac, cover = assets / 'tone.opus', assets / 'tone.m4a', assets / 'cover.jpg'
        ffmpeg(['-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000', '-t', '1.5',
                '-c:a', 'libopus', '-b:a', '128k', opus], assets, stop)
        ffmpeg(['-f', 'lavfi', '-i', 'sine=frequency=523:sample_rate=44100', '-t', '1.5',
                '-c:a', 'aac', '-b:a', '160k', aac], assets, stop)
        ffmpeg(['-f', 'lavfi', '-i', 'color=blue:size=64x64', '-frames:v', '1',
                '-update', '1', cover], assets, stop)
        fixture_paths = {}
        song_ids = ('opus_test01', 'aac__test01')
        formats = [
            [media_format(opus, '774', 'opus', 290, 'Premium'),
             media_format(aac, '141', 'mp4a.40.2', 256, 'Premium'),
             media_format(aac, '555-drc', 'mp4a.40.2', 400, 'DRC')],
            [media_format(opus, '251', 'opus', 160),
             media_format(aac, '141', 'mp4a.40.2', 256, 'Premium')],
        ]
        for tid, streams in zip(song_ids, formats):
            fixture = assets / f'{tid}.json'
            write_json(fixture, {'id': tid, 'title': '同じ曲名', 'duration': 1.5, 'ext': 'm4a',
                                 'formats': streams, 'webpage_url': f'https://www.youtube.com/watch?v={tid}',
                                 'thumbnail': cover.as_uri(), 'thumbnails': [{'url': cover.as_uri(), 'id': 'cover'}]})
            fixture_paths[tid] = fixture
        settings = settings | {'workers': 2, 'aria2': False}
        library = Library(sandbox / 'state', sandbox / 'saves', sandbox / 'tracks', sandbox / 'backups')
        try:
            entries = [(tid, '同じ曲名') for tid in (*song_ids, song_ids[0])]
            playlist = library.plan(pid, url, 'MeLoPhilia テスト', entries)
            rows = library.tracks(pid)
            check(len(rows) == 2 and playlist['duplicate'] == 1, 'Playlist deduplication failed.')
            log = SessionLog(pid, logs)
            dashboard_output = io.StringIO()
            dashboard = Dashboard(playlist, (1, 1), len(rows), 0, log, dashboard_output)

            # The normal worker loop handles fixture downloads, placement, progress and durable logs.
            def worker(directory, track, _profile, options, event, update, upgrade):
                source_path, source = get_source(track['id'], directory, None, options, event, update,
                                                 fixture=fixture_paths[track['id']])
                completed, verification = finalize_audio(source_path, source, event)
                return completed, source, verification

            refreshes, pause = run_downloads(library, playlist, rows, None, settings, stop, log, dashboard, worker=worker)
            summary = report(library, playlist, dashboard, log, refreshes, pause, False)
            check(summary['new_files'] == 2 and summary['status'] == 'complete',
                  f'Fixture downloads did not complete. See {log.path}')
            saved = {row['id']: row for row in library.tracks(pid)}
            check(saved[song_ids[0]]['source']['format_id'] == '774' and
                  saved[song_ids[1]]['source']['format_id'] == '141', 'Bitrate or DRC selection failed.')
            check(summary['artwork_embedded'] == 2 and all(library.unchanged(playlist, row) for row in saved.values()),
                  'Artwork, verification or repeat-skip state failed.')
            folder = library.folder(playlist)
            check(folder.name == 'MeLoPhilia テスト' and {path.suffix for path in folder.iterdir()} == {'.opus', '.m4a'},
                  'Playlist naming or music-only output separation failed.')
            for tid, original in zip(song_ids, (opus, aac)):
                path = library.track_path(playlist, saved[tid])
                check(packet_hash(path, assets, stop) == packet_hash(original, assets, stop),
                      f'{path.suffix} audio packets changed during stream copy.')
            with (log.path / 'quality.csv').open(encoding='utf-8-sig', newline='') as handle:
                check(len(list(csv.DictReader(handle))) == 2, 'Permanent quality logging failed.')
            rendered = dashboard_output.getvalue()
            check('Workers' in rendered and 'Complete' in rendered and 'Duplicates 1' in rendered, 'Progress output failed.')
            stable = library.plan(pid, url, 'Renamed fixture', entries)
            check(stable['folder'] == playlist['folder'] and len(library.tracks(pid)) == 2,
                  'Playlist identity was lost on rename.')
            limited = library.track_temp(pid, song_ids[1])
            gate = get_source(song_ids[1], limited, None, settings, stop, lambda *_: None,
                              prior=saved[song_ids[1]]['source'], upgrade=True, fixture=fixture_paths[song_ids[1]])
            check(gate is None and not list(limited.glob('source.*')), 'Upgrade gate downloaded an equal-ranked source.')
            library.cleanup(pid, song_ids[1])
            track = saved[song_ids[0]]
            stage = library.track_temp(pid, track['id']) / 'completed.opus'
            shutil.copy2(library.track_path(playlist, track), stage)
            finish = library.finish_placement

            def interrupt_before_commit(current, tid, tx):
                library.track_path(current, track).rename(library.backups / tx['backup'])
                stage.rename(library.track_path(current, tx['updated']))
                raise Failure('fixture', 'Simulated crash between the file move and the state commit.')

            library.finish_placement = interrupt_before_commit
            try:
                library.publish(playlist, track, stage, track['source'], track['audio'])
            except Failure as error:
                check(error.code == 'fixture', 'Unexpected failure during journal test.')
            finally:
                library.finish_placement = finish
            check(not library.recover() and len(list(folder.iterdir())) == 2 and
                  all(library.unchanged(playlist, row) for row in library.tracks(pid)),
                  'Publication journal recovery failed.')
            diagnostics = {'status': 'passed', 'dependencies': versions, 'authorization': 'local generated audio',
                           'verified_files': 2, 'identical_audio_packet_hashes': True, 'embedded_artwork': 2,
                           'deduplication': True, 'resume_after_file_move': True, 'upgrade_guard': True,
                           'refresh_boundaries': {'songs': 100, 'minutes': 20}, 'session_logs': str(log.path)}
            write_json(ROOT / 'tests' / 'acceptance-result.json', diagnostics)
        finally:
            library.close()
    print('Acceptance passed. The launcher, installed engine, Opus and AAC packet preservation, artwork,')
    print('playlist paths, progress, logs, duplicate skips, upgrade guard, and crash recovery were verified.')
    print(f'Cookie refresh boundaries passed at 100 tracks and 20 minutes. Test logs  {log.path}')
    return 0
