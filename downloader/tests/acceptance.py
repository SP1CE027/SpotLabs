import csv
import errno
import io
import os
from pathlib import Path
import shutil
import tempfile
from unittest.mock import patch

from mutagen.oggopus import OggOpus

from dependencies import BIN, ROOT, TOOLS, version, write_json, tool
import engine
from engine import Failure, finalize_audio, get_source, parse_playlist, run, ytdlp_args
import library as store
from library import Library, SessionLog, file_identity
import music
from workflow import AuthWindow, Dashboard, process_playlist, report, run_downloads, verify_library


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


def check_linux_firefox_profiles(sandbox):
    home = sandbox / 'fixture-home'
    config = sandbox / 'fixture-config'
    roots = (config / 'mozilla/firefox', home / '.mozilla/firefox',
             home / '.var/app/org.mozilla.firefox/config/mozilla/firefox', home / 'snap/firefox/common/.mozilla/firefox')
    expected = []
    for index, root in enumerate(roots):
        profile = root / f'fixture-profile-{index}'
        profile.mkdir(parents=True)
        (profile / 'cookies.sqlite').touch()
        (root / 'profiles.ini').write_text(f'[InstallFixture]\nDefault={profile.name}\n[Profile0]\n'
                                           f'Path={profile.name}\nIsRelative=1\nDefault=1\n', encoding='utf-8')
        expected.append(str(profile.resolve()))
    with (patch.object(engine, 'WINDOWS', False), patch.object(Path, 'home', return_value=home),
          patch.dict(os.environ, {'XDG_CONFIG_HOME': str(config)})):
        check(engine.firefox_profiles('') == expected, 'Registered Firefox profiles were missing or duplicated.')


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
        check_linux_firefox_profiles(sandbox)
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
            track = library.tracks(pid)[0]
            path = library.track_path(playlist, track)
            staged = library.track_temp(pid, track['id']) / 'recovery.opus'
            shutil.copy2(path, staged)
            with (patch.object(store, 'WINDOWS', False),
                  patch.object(os, 'link', side_effect=OSError(errno.EOPNOTSUPP, 'Fixture filesystem has no links'))):
                try:
                    library.publish(playlist, track, staged, track['source'], track['audio'])
                except OSError as error:
                    check(error.errno == errno.EOPNOTSUPP, 'Unexpected linking error.')
                else:
                    check(False, 'The replacement proceeded on a filesystem that rejected safe moves.')
            check(library.unchanged(playlist, track) and staged.is_file() and not library.recover(),
                  'A failed Linux staging attempt moved the original track or lost its recoverable replacement.')
            scoped = verify_library(library, stop, playlist)
            check(scoped == {'verified': 2, 'missing': 0, 'needsRepair': 0}, 'Scoped file verification failed.')
            track = library.tracks(pid)[0]
            path = library.track_path(playlist, track)
            without_cover = OggOpus(path)
            del without_cover['metadata_block_picture']
            without_cover.save()
            track['audio']['artwork_present'] = False
            track['identity'] = file_identity(path)
            library.put_track(pid, track)
            with patch.object(music, 'get_artwork', lambda _tid, directory, *_: shutil.copy2(cover, directory / 'cover_source.jpg')):
                repaired = music.repair_artwork(library, settings, stop, lambda *_: None, playlist)
            check(repaired == {'repaired': 1, 'total': 1, 'attempted': 1} and library.tracks(pid)[0]['audio']['artwork_present']
                  and packet_hash(path, assets, stop) == packet_hash(opus, assets, stop),
                  'Scoped artwork repair did not restore the cover without changing the audio stream.')
            check(process_playlist(library, pid, url, 'resume', settings, stop, profile_resolver=lambda *_: None,
                                   dashboard_factory=lambda *args: Dashboard(*args, stream=io.StringIO())) == 'complete',
                  'Resuming an already verified playlist was not successful.')
            history, = library.download_history()
            check(history['status'] == 'complete' and history['playlist'] == pid and history['operation'] == 'resume',
                  'The real CLI workflow did not persist its operation result.')
            check(library.clear_completed_downloads() == 1 and not library.download_history() and len(list(folder.iterdir())) == 2,
                  'Removing completed history affected the audio library.')
            auth_pid, auth_url = parse_playlist('https://www.youtube.com/playlist?list=PLAuthFixture')
            auth_playlist = library.plan(auth_pid, auth_url, 'Authentication fixture', [(song_ids[0], 'Fixture')])
            auth_log = SessionLog(auth_playlist['id'], logs)
            auth_dashboard = Dashboard(auth_playlist, (1, 1), 1, 0, auth_log, stream=io.StringIO())
            requests = []

            def require_auth(_directory, track, *_args):
                requests.append(track['id'])
                raise Failure('auth', 'The fixture requires authorised sign-in.')

            _, reason = run_downloads(library, auth_playlist, library.tracks(auth_playlist['id']), None,
                                      settings, stop, auth_log, auth_dashboard, worker=require_auth)
            check(requests == [song_ids[0]] and 'sign-in' in reason and library.tracks(auth_playlist['id'])[0]['status'] == 'pending',
                  'An unauthenticated operation retried an access challenge or lost its pending track.')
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
