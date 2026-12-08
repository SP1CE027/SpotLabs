import csv
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import uuid

from dependencies import ROOT, WINDOWS, is_redirected, write_json
from engine import Failure, TRACK_ID, PLAYLIST_ID, label


DEFAULTS = {
    'firefox_profile': '', 'workers': 3, 'max_workers': 4, 'fragments': 4,
    'network_retries': 5, 'fragment_retries': 10, 'cookie_batch_size': 100,
    'cookie_max_minutes': 20, 'track_timeout': 600, 'reserve_mib': 256,
    'aria2': True, 'adaptive': True, 'bandwidth_kib': 0, 'audio_quality': 'best',
    'destination': {},
}
SETTING_RANGES = {'workers': (1, 8), 'max_workers': (1, 8), 'fragments': (1, 8),
                  'network_retries': (1, 10), 'fragment_retries': (1, 20),
                  'cookie_batch_size': (1, 100), 'cookie_max_minutes': (1, 20),
                  'track_timeout': (90, 1800), 'reserve_mib': (64, 32768), 'bandwidth_kib': (0, 1048576)}
SETTINGS = ROOT / 'config' / 'settings.json'
INVALID_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
DEVICE_NAME = re.compile(r'(?i)^(con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³]|conin\$|conout\$)(?:\.|$)')


def timestamp():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def load_settings():
    saved = json.loads(SETTINGS.read_text(encoding='utf-8-sig')) if SETTINGS.is_file() else {}
    result = DEFAULTS | {key: value for key, value in saved.items()
                         if key in DEFAULTS and type(value) is type(DEFAULTS[key])}
    for key, (minimum, maximum) in SETTING_RANGES.items():
        result[key] = min(maximum, max(minimum, result[key]))
    if result['audio_quality'] not in ('best', 'standard'):
        result['audio_quality'] = 'best'
    result['max_workers'] = max(result['workers'], result['max_workers'])
    if not SETTINGS.is_file():
        write_json(SETTINGS, result)
    return result


def units(text):
    return len(str(text).encode('utf-16-le', errors='replace')) // 2


def part_name(name, maximum, suffix=''):
    name = INVALID_NAME.sub('_', label(name)).strip(' .') or 'Untitled'
    if DEVICE_NAME.match(name):
        name = '_' + name
    room = max(8, maximum - units(suffix))
    while units(name) > room:
        name = name[:-1]
    return (name.rstrip(' .') or 'Untitled') + suffix


def safe_child(base, name):
    if (not isinstance(name, str) or name in ('', '.', '..') or INVALID_NAME.search(name)
            or name.rstrip(' .') != name or DEVICE_NAME.match(name)):
        raise Failure('path', 'A state record contains an invalid Windows path component.')
    path = base / name
    if is_redirected(path) or path.resolve().parent != base.resolve():
        raise Failure('path', 'A redirected filesystem entry blocked a library operation.')
    return path


def destination_root(value):
    path = Path(value)
    if not path.is_absolute() or not path.is_dir() or any(is_redirected(item) for item in (path, *path.parents)):
        raise Failure('path', 'The selected library root is unavailable or redirected.')
    return path


def file_identity(path):
    if is_redirected(path):
        return None
    try:
        stat = path.stat()
        if path.is_file():
            return [stat.st_size, stat.st_mtime_ns, stat.st_ino]
    except FileNotFoundError:
        pass
    return None


def owned_file(path, expected):
    identity = file_identity(path)
    return bool(identity and expected and identity[2] and identity[2] == expected[2])


def move_file(source, target):
    if WINDOWS:
        source.rename(target)
    else:
        # Unix rename would overwrite a file created after the existence check.
        os.link(source, target, follow_symlinks=False)
        source.unlink()


def catalog_tracks(entries):
    tracks, duplicate, hidden = {}, 0, 0
    for index, (identifier, title) in enumerate(entries, 1):
        if not identifier or not TRACK_ID.fullmatch(identifier):
            hidden += 1
        elif identifier in tracks:
            duplicate += 1
        else:
            tracks[identifier] = {'id': identifier, 'title': title, 'position': index, 'status': 'pending'}
    return tracks, duplicate, hidden


class Library:
    def __init__(self, state_dir, saves, temp, backups):
        self.saves, self.temp, self.backups = saves, temp, backups
        for directory in (state_dir, saves, temp, backups):
            if is_redirected(directory):
                raise Failure('path', 'The library and service directories must be local directories.')
            directory.mkdir(parents=True, exist_ok=True)
        self.database = state_dir / 'library.sqlite3'
        self.db = sqlite3.connect(self.database)
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            PRAGMA synchronous=FULL;
            CREATE TABLE IF NOT EXISTS playlists (id TEXT PRIMARY KEY, record TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS tracks (
                playlist_id TEXT NOT NULL, id TEXT NOT NULL, record TEXT NOT NULL,
                PRIMARY KEY (playlist_id, id)
            );
            CREATE TABLE IF NOT EXISTS placements (
                playlist_id TEXT NOT NULL, id TEXT NOT NULL, record TEXT NOT NULL,
                PRIMARY KEY (playlist_id, id)
            );
            CREATE TABLE IF NOT EXISTS download_history (
                id INTEGER PRIMARY KEY,
                playlist_id TEXT NOT NULL,
                title TEXT NOT NULL,
                operation TEXT NOT NULL,
                status TEXT NOT NULL,
                verified INTEGER NOT NULL,
                failed INTEGER NOT NULL,
                pending INTEGER NOT NULL,
                finished TEXT NOT NULL
            );
        """)

    def close(self):
        self.db.close()

    def playlists(self):
        rows = self.db.execute('SELECT record FROM playlists ORDER BY rowid')
        return [json.loads(item[0]) for item in rows]

    def tracks(self, pid):
        rows = self.db.execute('SELECT record FROM tracks WHERE playlist_id = ?', (pid,))
        return sorted((json.loads(item[0]) for item in rows), key=lambda track: track['position'])

    def playlist(self, pid):
        row = self.db.execute('SELECT record FROM playlists WHERE id = ?', (pid,)).fetchone()
        return json.loads(row[0]) if row else None

    def save_download_result(self, playlist_id, title, operation, status, verified=0, failed=0, pending=0):
        with self.db:
            self.db.execute('''INSERT INTO download_history
                (playlist_id, title, operation, status, verified, failed, pending, finished)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
                            (playlist_id, label(title, playlist_id)[:160], operation, status,
                             verified, failed, pending, timestamp()))

    def download_history(self):
        rows = self.db.execute('''SELECT id, playlist_id AS playlist, title, operation, status,
                verified, failed, pending, finished FROM download_history ORDER BY id DESC LIMIT 30''')
        columns = [column[0] for column in rows.description]
        return [dict(zip(columns, row)) for row in rows]

    def clear_completed_downloads(self):
        with self.db:
            return self.db.execute("DELETE FROM download_history WHERE status = 'complete'").rowcount

    def folder(self, playlist):
        base = destination_root(playlist['root']) if playlist.get('root') else self.saves
        return safe_child(base, playlist['folder'])

    def storage(self, playlist):
        folder = self.folder(playlist)
        if folder.stat().st_dev == self.temp.stat().st_dev:
            return self.temp, self.backups
        work = safe_child(folder.parent, '.spotlabs-download-stage')
        work.mkdir(mode=0o700, exist_ok=True)
        paths = [safe_child(work, name) for name in ('tracks', 'backups')]
        for path in paths:
            path.mkdir(mode=0o700, exist_ok=True)
        return paths

    def track_path(self, playlist, track):
        return safe_child(self.folder(playlist), track['filename'])

    def track_temp(self, pid, tid):
        if not PLAYLIST_ID.fullmatch(pid) or not TRACK_ID.fullmatch(tid):
            raise Failure('path', 'Invalid source identifier.')
        playlist = self.playlist(pid)
        temp = self.storage(playlist)[0] if playlist else self.temp
        parent = safe_child(temp, pid)
        parent.mkdir(exist_ok=True)
        directory = safe_child(parent, tid)
        directory.mkdir(exist_ok=True)
        return directory

    def put_track(self, pid, track):
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO tracks VALUES (?, ?, ?)',
                            (pid, track['id'], json.dumps(track, ensure_ascii=False)))

    def plan(self, pid, url, title, entries, reported_total=None, destination=None):
        existing = self.playlist(pid)
        tracks, duplicates, hidden = catalog_tracks(entries)
        additional = max(0, reported_total - len(entries)) if isinstance(reported_total, int) else 0
        hidden += additional
        if existing:
            folder = existing['folder']
            root = existing.get('root')
            if destination and (root != destination['root'] or destination.get('folder') not in ('', folder)):
                raise Failure('path', 'This source is tracked in another folder. Use its recorded destination to resume or update it.')
        else:
            root = destination['root'] if destination else None
            base = destination_root(root) if root else self.saves
            folder = destination.get('folder') if destination else None
            if folder:
                target = safe_child(base, folder)
                if destination['mode'] == 'existing' and not target.is_dir():
                    raise Failure('path', 'The selected playlist folder is unavailable.')
                if destination['mode'] == 'new' and target.exists():
                    raise Failure('path', 'A directory already uses the new playlist name. Select it as an existing playlist.')
            else:
                used = {path.name.casefold() for path in base.iterdir()}
                folder = part_name(title, 76)
                counter = 1
                while folder.casefold() in used:
                    suffix = f' [{pid[:24]}]' if counter == 1 else f' [{pid[:24]}-{counter}]'
                    folder = part_name(title, 76, suffix)
                    counter += 1
        playlist = {'id': pid, 'url': url, 'title': title, 'folder': folder,
                    'total': len(entries) + additional,
                    'duplicate': duplicates, 'hidden': hidden, 'updated': timestamp()}
        if root:
            playlist['root'] = root
        stored = {track['id']: track for track in self.tracks(pid)}
        for tid, track in stored.items():
            track['current'] = tid in tracks
        for tid, incoming in tracks.items():
            old = stored.get(tid, incoming)
            old['position'] = incoming['position']
            old['current'] = True
            if not old.get('filename'):
                old['title'] = incoming['title']
            stored[tid] = old
        self.folder(playlist).mkdir(exist_ok=True)
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO playlists VALUES (?, ?)',
                            (pid, json.dumps(playlist, ensure_ascii=False)))
            self.db.executemany('INSERT OR REPLACE INTO tracks VALUES (?, ?, ?)',
                                [(pid, item['id'], json.dumps(item, ensure_ascii=False)) for item in stored.values()])
        return playlist

    def unchanged(self, playlist, track):
        return bool(track.get('verified') and track.get('filename') and
                    file_identity(self.track_path(playlist, track)) == track.get('identity'))

    def available_name(self, playlist, track, extension, old_path):
        folder = self.folder(playlist)
        maximum = min(145, 235 - units(folder) - 1 - units(extension))
        stem = track.get('title') or track['id']
        if old_path:
            stem = old_path.stem
        name = part_name(stem, maximum) + extension
        reserved = {item['filename'].casefold() for item in self.tracks(playlist['id'])
                    if item['id'] != track['id'] and item.get('filename')}
        counter = 0
        while True:
            path = safe_child(folder, name)
            if name.casefold() not in reserved and (not path.exists() or path == old_path):
                return path
            counter += 1
            suffix = f' [{track["id"]}]' if counter == 1 else f' [{track["id"]}-{counter}]'
            name = part_name(stem, maximum, suffix) + extension

    def publish(self, playlist, track, staged, source, probe):
        previous = self.track_path(playlist, track) if track.get('filename') else None
        expected_identity = track.get('identity')
        if not previous or not expected_identity or file_identity(previous) != expected_identity:
            previous = None
        updated = track | {'title': label(source.get('track') or source.get('title'), track['title']),
                           'source': source, 'audio': probe, 'verified': True, 'status': 'complete',
                           'failure': None, 'failure_code': None, 'completed': timestamp()}
        updated.pop('last_selection', None)
        updated.pop('staging_file', None)
        target = self.available_name(playlist, updated, staged.suffix, previous)
        if staged.stat().st_dev != target.parent.stat().st_dev:
            raise Failure('path', 'Staging and the music library must be on the same filesystem.')
        with staged.open('r+b') as file:
            os.fsync(file.fileno())
        updated.update(filename=target.name, identity=file_identity(staged))
        record = {'updated': updated, 'staged': staged.name,
                  'backup': uuid.uuid4().hex + '.backup', 'previous': previous.name if previous else None,
                  'previous_identity': expected_identity if previous else None}
        pid, tid = playlist['id'], track['id']
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO placements VALUES (?, ?, ?)',
                            (pid, tid, json.dumps(record, ensure_ascii=False)))
        return self.finish_placement(playlist, tid, record)

    def finish_placement(self, playlist, tid, record):
        pid = playlist['id']
        updated = record['updated']
        target = self.track_path(playlist, updated)
        staged = safe_child(self.track_temp(pid, tid), record['staged'])
        backup = safe_child(self.storage(playlist)[1], record['backup'])
        before = record.get('previous')
        previous = safe_child(self.folder(playlist), before) if before else None
        if file_identity(target) != updated['identity']:
            if file_identity(staged) != updated['identity'] or (
                    target.exists() and (target != previous or file_identity(target) != record['previous_identity'])):
                if backup.is_file() and previous and not previous.exists():
                    move_file(backup, previous)
                with self.db:
                    self.db.execute('DELETE FROM placements WHERE playlist_id = ? AND id = ?', (pid, tid))
                raise Failure('placement', 'A staged file or destination changed. The track remains queued.')
            if previous and previous.exists():
                if file_identity(previous) != record['previous_identity']:
                    raise Failure('placement', 'The previous audio file changed while the replacement was being saved.')
                if not backup.exists():
                    move_file(previous, backup)
                elif not WINDOWS and previous.samefile(backup):
                    # Recover a crash after linking the backup and before removing the original name.
                    previous.unlink()
            try:
                move_file(staged, target)
            except OSError:
                if file_identity(target) != updated['identity']:
                    if backup.is_file() and previous and not previous.exists():
                        move_file(backup, previous)
                    raise
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO tracks VALUES (?, ?, ?)',
                            (pid, tid, json.dumps(updated, ensure_ascii=False)))
            self.db.execute('DELETE FROM placements WHERE playlist_id = ? AND id = ?', (pid, tid))
        try:
            backup.unlink(missing_ok=True)
        except OSError:
            pass
        return updated

    def recover(self):
        problems = []
        placements = self.db.execute('SELECT playlist_id, id, record FROM placements').fetchall()
        for pid, tid, raw in placements:
            try:
                track = self.finish_placement(self.playlist(pid), tid, json.loads(raw))
                self.cleanup(pid, track['id'])
            except (Failure, OSError):
                problems.append(f'Could not reconcile {pid}/{tid}. Existing files were preserved.')
        return problems

    def cleanup(self, pid, tid):
        directory = self.track_temp(pid, tid)
        try:
            shutil.rmtree(directory)
        except OSError:
            pass


QUALITY_FIELDS = (
    'playlist', 'playlist_id', 'track', 'track_id', 'format_id', 'source_codec', 'output_codec',
    'source_bitrate_kbps', 'rank_bitrate_kbps', 'source_bitrate_method', 'bitrate_kbps',
    'bitrate_method', 'sample_rate', 'channels', 'duration', 'file_size', 'quality',
    'audio_reencoded', 'artwork_status', 'verified', 'file', 'completed',
)


def csv_safe(value):
    return "'" + value if isinstance(value, str) and value.startswith(('=', '+', '-', '@')) else value


class SessionLog:
    def __init__(self, playlist_id, root=ROOT / 'logs'):
        self.path = root / part_name(playlist_id, 81) / datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        self.path.mkdir(parents=True)
        for name in ('session.log', 'errors.log', 'authentication.log', 'failed.txt'):
            (self.path / name).touch()
        with (self.path / 'quality.csv').open('w', encoding='utf-8-sig', newline='') as file:
            csv.writer(file).writerow(QUALITY_FIELDS)
        older = sorted(self.path.parent.glob('????????-??????-*'), reverse=True)[30:]
        for directory in older:
            if directory.is_dir() and not is_redirected(directory):
                for filename in ('debug.log',):
                    (directory / filename).unlink(missing_ok=True)

    def write(self, message, stream='session.log'):
        with (self.path / stream).open('a', encoding='utf-8') as file:
            file.write(f'{timestamp()} {label(message)}\n')

    def failure(self, track, reason):
        self.write(f'{track["id"]} {track["title"]} | {reason}', 'errors.log')
        with (self.path / 'failed.txt').open('a', encoding='utf-8') as file:
            file.write(f'{track["id"]}\t{label(track["title"])}\t{label(reason)}\n')

    def quality(self, playlist, track, path):
        source, audio = track['source'], track['audio']
        values = {'playlist': playlist['title'], 'playlist_id': playlist['id'], 'track': track['title'],
                  'track_id': track['id'], 'format_id': source.get('format_id'), 'file': str(path),
                  'source_codec': source.get('music_codec'), 'source_bitrate_kbps': source.get('music_source_kbps'),
                  'rank_bitrate_kbps': source.get('music_rank_kbps'), 'source_bitrate_method': source.get('music_rate_basis'),
                  'quality': source.get('music_quality'), 'completed': track['completed'], **audio}
        with (self.path / 'quality.csv').open('a', encoding='utf-8', newline='') as file:
            csv.writer(file).writerow(csv_safe(values.get(key)) for key in QUALITY_FIELDS)

    def summary(self, data):
        write_json(self.path / 'summary.json', data)
