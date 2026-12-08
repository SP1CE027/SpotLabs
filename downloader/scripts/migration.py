"""Copy verified tracking records from an existing standalone downloader."""

from contextlib import closing
import json
import math
from pathlib import Path
import shutil
import sqlite3
import tempfile
import uuid

from dependencies import ROOT, file_digest, is_redirected
from engine import CODECS, PLAYLIST_ID, SOURCE_KEYS, TRACK_ID, Failure, label, parse_playlist
from library import file_identity, timestamp


TRACK_FIELDS = ('position', 'current', 'filename', 'identity', 'completed')
AUDIO_FIELDS = ('output_codec', 'duration', 'sample_rate', 'channels', 'file_size', 'bitrate_kbps',
                'bitrate_method', 'artwork_present', 'verified', 'audio_reencoded', 'artwork_status')
MAX_DATABASE_BYTES = 128 * 1024**2


def standalone_database(library, source):
    database = Path(source)
    if (not database.is_absolute() or database.name != 'library.sqlite3' or database.parent.name.lower() != 'state'
            or is_redirected(database) or is_redirected(database.parent) or not database.is_file()):
        raise Failure('input', 'Select the full path to the standalone downloader state/library.sqlite3 file.')
    if database.samefile(library.database):
        raise Failure('input', 'Select the standalone downloader database.')
    standalone_saves = database.parents[2] / 'saves'
    if not standalone_saves.is_dir() or not standalone_saves.samefile(library.saves):
        raise Failure('input', 'The standalone downloader and SpotLabs must use the same saves folder.')
    return database


def copy_database(database, scratch):
    wal = database.with_name(database.name + '-wal')
    paths = [database, wal]
    before = [file_identity(path) for path in paths]
    if not before[0] or any(is_redirected(path) for path in paths):
        raise Failure('input', 'The standalone downloader database or journal is unavailable.')
    if sum(item[0] for item in before if item) > MAX_DATABASE_BYTES:
        raise Failure('input', 'The standalone downloader database is too large to import.')
    for source, identity in zip(paths, before):
        if identity is None:
            continue
        target = scratch / source.name
        shutil.copyfile(source, target)
        if file_digest(source) != file_digest(target):
            raise Failure('busy', 'Close the standalone downloader and try the import again.')
    if before != [file_identity(path) for path in paths]:
        raise Failure('busy', 'Close the standalone downloader and try the import again.')
    return scratch / database.name


def read_playlist(library, pid, raw):
    try:
        playlist = json.loads(raw)
        if (not PLAYLIST_ID.fullmatch(pid) or playlist['id'] != pid or not isinstance(playlist['url'], str)
                or not isinstance(playlist['title'], str) or not library.folder(playlist).is_dir()):
            return None
        source_id, url = parse_playlist(playlist['url'])
        counts = {key: playlist[key] for key in ('total', 'duplicate', 'hidden')}
        if source_id != pid or any(type(value) is not int or value < 0 for value in counts.values()):
            return None
        return counts | {'id': pid, 'url': url, 'title': label(playlist['title'], pid),
                         'folder': playlist['folder'], 'updated': timestamp()}
    except (Failure, KeyError, TypeError, ValueError):
        return None


def read_track(library, playlist, tid, raw):
    try:
        track = json.loads(raw)
        if (not TRACK_ID.fullmatch(tid) or track['id'] != tid or track['status'] != 'complete'
                or track['verified'] is not True or type(track['position']) is not int or track['position'] < 1
                or type(track['current']) is not bool or not isinstance(track['completed'], str)
                or not isinstance(track['source'], dict) or not isinstance(track['audio'], dict)):
            return None
        path = library.track_path(playlist, track)
        actual = file_identity(path)
        source = {key: track['source'].get(key) for key in SOURCE_KEYS}
        codec = source['music_codec']
        audio = {key: track['audio'][key] for key in AUDIO_FIELDS}
        if any(value is not None and type(value) not in (str, bool, int, float)
               for value in (*source.values(), *audio.values())):
            return None
        if (not actual or not actual[2] or actual != track['identity'] or actual[0] <= 0
                or audio['verified'] is not True or audio['file_size'] != actual[0] or audio['output_codec'] != codec
                or CODECS.get(codec) != path.suffix[1:].lower()):
            return None
        if (not isinstance(track['title'], str) or not isinstance(audio['artwork_status'], str)
                or any(source[key] is not None and (type(source[key]) not in (int, float) or not math.isfinite(source[key]))
                       for key in ('duration', 'music_source_kbps', 'music_rank_kbps'))):
            return None
        saved = {key: track[key] for key in TRACK_FIELDS} | {
            'id': tid, 'title': label(track['title'], tid), 'verified': True, 'status': 'complete',
            'source': source, 'audio': audio,
        }
        return path.name.casefold(), json.dumps(saved, ensure_ascii=False, allow_nan=False)
    except (Failure, KeyError, TypeError, ValueError, OverflowError):
        return None


def import_tracking(library, source):
    database = standalone_database(library, source)
    known = {item['id']: item for item in library.playlists()}
    folders = {item['folder'].casefold() for item in known.values()}
    playlists, tracks, skipped, duplicates = [], [], 0, 0
    with tempfile.TemporaryDirectory(prefix='standalone-tracking-', dir=ROOT / 'temp') as folder:
        snapshot = copy_database(database, Path(folder))
        try:
            with closing(sqlite3.connect(snapshot.as_uri() + '?mode=ro', uri=True)) as original:
                original.execute('PRAGMA trusted_schema=OFF')
                original.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1024**2)
                tables = {name for (name,) in original.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")}
                if (not {'playlists', 'tracks', 'placements'} <= tables
                        or original.execute('PRAGMA user_version').fetchone() != (0,)
                        or original.execute('PRAGMA quick_check(1)').fetchone() != ('ok',)):
                    raise Failure('input', 'This standalone downloader database format is unsupported or damaged.')
                for pid, raw in original.execute('SELECT id, record FROM playlists ORDER BY rowid'):
                    playlist = read_playlist(library, pid, raw)
                    if playlist:
                        name = playlist['folder'].casefold()
                        existing = known.get(pid)
                        if (existing and existing['folder'] != playlist['folder']) or (not existing and name in folders):
                            playlist = None
                    records = original.execute('SELECT id, record FROM tracks WHERE playlist_id = ?', (pid,))
                    existing = library.tracks(pid) if playlist and pid in known else []
                    identifiers = {item['id'] for item in existing}
                    filenames = {item['filename'].casefold() for item in existing if item.get('filename')}
                    before = len(tracks)
                    for tid, record in records:
                        if tid in identifiers:
                            duplicates += 1
                            continue
                        adopted = read_track(library, playlist, tid, record) if playlist else None
                        if adopted:
                            name, record = adopted
                            if name not in filenames:
                                filenames.add(name)
                                tracks.append((pid, tid, record))
                                continue
                        skipped += 1
                    if len(tracks) > before and pid not in known:
                        folders.add(playlist['folder'].casefold())
                        playlists.append((pid, json.dumps(playlist, ensure_ascii=False)))
        except sqlite3.DatabaseError:
            raise Failure('input', 'This standalone downloader database format is unsupported or damaged.') from None
    if tracks:
        backup_dir = ROOT / 'backups'
        if is_redirected(backup_dir):
            raise Failure('path', 'The downloader backup directory is redirected.')
        checkpoint = backup_dir / f'tracking-before-import-{uuid.uuid4().hex}'
        checkpoint.mkdir(mode=0o700)
        with closing(sqlite3.connect(checkpoint / 'library.sqlite3')) as backup:
            library.db.backup(backup)
        with library.db:
            library.db.executemany('INSERT INTO playlists VALUES (?, ?)', playlists)
            library.db.executemany('INSERT INTO tracks VALUES (?, ?, ?)', tracks)
    return {'playlists': len(playlists), 'tracks': len(tracks), 'existing': duplicates, 'skipped': skipped}
