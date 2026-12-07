import configparser
import ctypes as C
from ctypes import wintypes as W
import json
import os
from pathlib import Path
import queue
import re
import shutil
import signal
import subprocess
import threading
import time
from urllib.parse import parse_qs, urlsplit

from mutagen.flac import Picture
from mutagen.mp4 import MP4, MP4Cover
from mutagen.oggopus import OggOpus
from mutagen.oggvorbis import OggVorbis
from mutagen import MutagenError
from base64 import b64encode

from dependencies import BIN, ROOT, SOURCE_ROOT, WINDOWS, CREATE_FLAGS, tool


PLAYLIST_ID = re.compile(r'[A-Za-z0-9_-]{2,160}\Z')
TRACK_ID = re.compile(r'[A-Za-z0-9_-]{11}\Z')
CODECS = {'opus': 'opus', 'aac': 'm4a', 'alac': 'm4a', 'vorbis': 'ogg',
          'mp3': 'mp3', 'flac': 'flac', 'ac3': 'mka', 'eac3': 'mka'}
CONTAINERS = {'opus': 'ogg', 'ogg': 'ogg', 'm4a': 'm4a', 'mp3': 'mp3',
              'flac': 'flac', 'mka': 'matroska'}
SOURCE_KEYS = ('title', 'track', 'artist', 'album', 'duration', 'format_id', 'ext',
               'music_codec', 'music_source_kbps', 'music_rank_kbps', 'music_rate_basis',
               'music_drc', 'music_quality', 'music_audio_only', 'protocol')


class Failure(Exception):
    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


def parse_playlist(value):
    try:
        url = urlsplit(value.strip().strip('"').strip())
        host = url.hostname
        if (url.scheme not in ('https', 'http') or host not in
                {'music.youtube.com', 'youtube.com', 'www.youtube.com', 'm.youtube.com', 'youtu.be'}
                or url.username or url.password or url.port is not None or '\\' in value):
            raise ValueError
        ids = parse_qs(url.query).get('list', [])
        if len(ids) != 1 or not PLAYLIST_ID.fullmatch(ids[0]):
            raise ValueError
        base = 'music.youtube.com' if host == 'music.youtube.com' else 'www.youtube.com'
        return ids[0], f'https://{base}/playlist?list={ids[0]}'
    except ValueError:
        raise Failure('input', 'Paste a YouTube or YouTube Music playlist URL with a list identifier.') from None


def label(value, fallback='Untitled'):
    clean = ''.join(char for char in str(value or '') if char.isprintable())
    clean = re.sub(r'(?i)https?://\S+|\b(?:authorization|set-cookie|cookie):\s*.*', '[redacted]', clean)
    return clean.strip() or fallback


def firefox_profiles(preferred):
    base = (Path(os.environ['APPDATA']) / 'Mozilla' / 'Firefox' if WINDOWS
            else Path.home() / '.mozilla' / 'firefox')
    ini = configparser.ConfigParser(interpolation=None, strict=False)
    ini.read(base / 'profiles.ini', encoding='utf-8-sig')
    paths = [Path(preferred)] if preferred else []
    paths.extend(base / ini[section]['Default'] for section in ini.sections()
                 if section.startswith('Install') and ini[section].get('Default'))
    sections = [ini[name] for name in ini.sections() if name.startswith('Profile')]
    for profile in sorted(sections, key=lambda item: item.get('Default') != '1'):
        value = profile.get('Path')
        if value:
            paths.append((base if profile.get('IsRelative') == '1' else Path()) / value)
    return list(dict.fromkeys(str(path.resolve()) for path in paths if (path / 'cookies.sqlite').is_file()))


def child_environment(temp):
    env = os.environ.copy()
    for key in ('YTDLP_NO_PLUGINS', 'PYTHONPATH', 'PYTHONHOME', 'MUSIC_ARIA_PATH',
                'MUSIC_QUALITY_MODE', 'MUSIC_QUALITY_BASELINE'):
        env.pop(key, None)
    env.update(PATH=str(BIN) + os.pathsep + env.get('PATH', ''), TEMP=str(temp), TMP=str(temp),
               PYTHONIOENCODING='utf-8', PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1',
               DENO_DIR=str(ROOT / 'cache' / 'deno'))
    return env


class Job:
    # Closing the job kills yt-dlp and its descendants if the terminal closes.
    class Limits(C.Structure):
        _fields_ = [('user_process', C.c_longlong), ('user_job', C.c_longlong),
                    ('flags', W.DWORD), ('min_working', C.c_size_t), ('max_working', C.c_size_t),
                    ('active_limit', W.DWORD), ('affinity', C.c_size_t),
                    ('priority', W.DWORD), ('scheduling', W.DWORD)]

    class IO(C.Structure):
        _fields_ = [(name, C.c_ulonglong) for name in
                    ('operations_read', 'operations_write', 'operations_other',
                     'transfer_read', 'transfer_write', 'transfer_other')]

    if WINDOWS:
        api = C.WinDLL('kernel32', use_last_error=True)
        api.CreateJobObjectW.argtypes = [C.c_void_p, W.LPCWSTR]
        api.CreateJobObjectW.restype = W.HANDLE
        api.SetInformationJobObject.argtypes = [W.HANDLE, C.c_int, C.c_void_p, W.DWORD]
        api.AssignProcessToJobObject.argtypes = [W.HANDLE, W.HANDLE]
        api.CloseHandle.argtypes = [W.HANDLE]

    def __init__(self, process):
        class Extended(C.Structure):
            _fields_ = [('basic', Job.Limits), ('io', Job.IO),
                        ('process_memory', C.c_size_t), ('job_memory', C.c_size_t),
                        ('peak_process', C.c_size_t), ('peak_job', C.c_size_t)]
        self.handle = self.api.CreateJobObjectW(None, None)
        if self.handle:
            limits = Extended()
            limits.basic.flags = 0x2000
            if not (self.api.SetInformationJobObject(self.handle, 9, C.byref(limits), C.sizeof(limits))
                    and self.api.AssignProcessToJobObject(self.handle, int(process._handle))):
                self.close()

    def close(self):
        if self.handle:
            self.api.CloseHandle(self.handle)
            self.handle = None


def run(args, cwd, stop, handler=None, timeout=600, env=None):
    if stop.is_set():
        raise Failure('cancelled', 'Paused by user.')
    try:
        process = subprocess.Popen([str(arg) for arg in args], cwd=cwd, env=env or child_environment(cwd),
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                   encoding='utf-8', errors='replace', creationflags=CREATE_FLAGS, start_new_session=not WINDOWS)
    except OSError:
        raise Failure('dependency', f'Could not start {Path(args[0]).name}.') from None
    job = Job(process) if WINDOWS else None
    messages = queue.Queue(maxsize=256)

    def read_output():
        try:
            for line in process.stdout:
                messages.put(line.rstrip('\r\n'))
        finally:
            messages.put(None)

    reader = threading.Thread(target=read_output, daemon=True)
    reader.start()
    output = []
    deadline = time.monotonic() + timeout
    try:
        while True:
            if stop.is_set():
                raise Failure('cancelled', 'Paused by user.')
            if time.monotonic() > deadline:
                raise Failure('network', 'The request exceeded its time limit.')
            try:
                line = messages.get(timeout=0.15)
            except queue.Empty:
                continue
            if line is None:
                break
            if handler:
                handler(line)
            else:
                output.append(line)
        return process.wait(timeout=4), output
    finally:
        if job:
            if process.poll() is None and not job.handle:
                subprocess.run(['taskkill.exe', '/PID', str(process.pid), '/T', '/F'],
                               capture_output=True, creationflags=CREATE_FLAGS, timeout=8, check=False)
            job.close()
        elif process.poll() is None or reader.is_alive():
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        while reader.is_alive():
            try:
                messages.get(timeout=0.15)
            except queue.Empty:
                break
        process.stdout.close()


def classify(line):
    lower = line.lower()
    if 'no space left' in lower or 'not enough space' in lower or 'disk full' in lower:
        return 'disk', 'Disk space is insufficient.'
    if re.search(r'\b429\b|too many requests|rate.limit', lower):
        return 'throttle', 'YouTube rate-limited the request.'
    if re.search(r'cookies? (?:are )?(?:no longer valid|expired)|failed to (?:load|copy|extract).*cookies|could not find.*cookies|cookie database', lower):
        return 'auth', 'Firefox cookies could not be read or YouTube reported an expired session.'
    if re.search(r"sign in|log in|login required|authentication required|\b401\b|confirm you.re not a bot", lower):
        return 'auth', 'YouTube requested sign-in or additional account verification.'
    if re.search(r'private|members.only|unavailable|removed|copyright|not available|no video formats|requested format', lower):
        return 'unavailable', 'YouTube reported restricted or unavailable media, or supplied no playable format.'
    if re.search(r'\b403\b|forbidden', lower):
        return 'access', 'YouTube refused the media or catalog request.'
    if re.search(r'timed out|connection|network|unable to download|\b50[0-9]\b|retrying|retry attempt', lower):
        return 'network', 'A temporary network or media transfer error occurred.'
    return 'extractor', 'The extractor could not finish the request.'


def ytdlp_args(profile, options):
    args = [tool('yt-dlp'), '--ignore-config', '--no-plugin-dirs', '--plugin-dirs',
            SOURCE_ROOT / 'scripts' / 'plugins', '--encoding', 'utf-8', '--no-colors',
            '--cache-dir', ROOT / 'cache' / 'yt-dlp', '--ffmpeg-location', tool('ffmpeg').parent,
            '--no-js-runtimes', '--js-runtimes', f'deno:{tool("deno")}',
            '--socket-timeout', '18', '--extractor-retries', '3',
            '--retries', str(options['network_retries']), '--fragment-retries', str(options['fragment_retries']),
            '--retry-sleep', 'http:exp=1:16', '--retry-sleep', 'fragment:exp=1:12',
            '--retry-sleep', 'extractor:exp=1:12', '--quiet']
    if profile:
        args += ['--cookies-from-browser', f'firefox:{profile}']
    return args


def read_cookie_status(profile, options, stop):
    args = ytdlp_args(profile, options) + ['--print', 'playlist:MD_AUTH %(title)s',
                                         '--', 'music-downloader:firefox']
    rc, lines = run(args, ROOT / 'temp', stop, timeout=35)
    if rc or not any(line in ('MD_AUTH present', 'MD_AUTH missing') for line in lines):
        raise Failure('auth', 'The downloader could not read the Firefox authentication snapshot.')
    return 'MD_AUTH present' in lines


def catalog(url, profile, options, stop, verify=False):
    args = ytdlp_args(profile, options) + ['--flat-playlist', '--ignore-errors', '--dump-single-json']
    if verify:
        args += ['--playlist-items', '1']
    source, issue = None, None

    def collect(line):
        nonlocal source, issue
        if line.startswith('{'):
            try:
                result = json.loads(line)
                entries = result.get('entries')
                if isinstance(entries, list):
                    tracks = [(entry.get('id'), label(entry.get('title'), 'Unavailable track'))
                              if isinstance(entry, dict) else (None, 'Unavailable track') for entry in entries]
                    source = (label(result.get('title'), 'Playlist'), tracks, result.get('playlist_count'))
            except (ValueError, AttributeError):
                pass
        elif line.startswith(('ERROR:', 'WARNING:')):
            found = classify(line)
            if issue is None or found[0] in ('auth', 'throttle', 'disk'):
                issue = found

    rc, _ = run(args + ['--', url], ROOT / 'temp', stop, collect, 230 if not verify else 65)
    if issue and issue[0] in ('auth', 'throttle', 'disk'):
        raise Failure(*issue)
    if rc or source is None:
        raise Failure(*(issue or ('unavailable', 'YouTube did not return the requested playlist.')))
    return source


def get_source(track_id, directory, profile, options, stop, notify, prior=None, upgrade=False, fixture=None):
    source = None
    issue = None
    ready = None
    guarded = False
    mode = 'upgrade' if upgrade else 'retry' if prior else None
    env = child_environment(directory)
    if mode:
        env.update(MUSIC_QUALITY_MODE=mode, MUSIC_QUALITY_BASELINE=json.dumps(prior or {}))
    if options['aria2'] and (tool('aria2c')).is_file():
        env['MUSIC_ARIA_PATH'] = str(tool('aria2c'))
    fields = '%(.{' + ','.join(SOURCE_KEYS) + '})j'
    args = ytdlp_args(profile, options) + [
        '--no-playlist', '--no-simulate', '--no-check-formats', '--format', 'best*',
        '--use-postprocessor', 'MusicRank:when=pre_process', '--continue', '--no-overwrites',
        '--fixup', 'never', '--write-thumbnail', '--output', str(directory / 'source.%(format_id)s.%(ext)s'),
        '--output', 'thumbnail:' + str(directory / 'cover_source.%(ext)s'),
        '--concurrent-fragments', str(options['fragments']),
        '--abort-on-unavailable-fragments', '--downloader-args', 'aria2c:-x4 -s4 -k2M --max-tries=5 --retry-wait=2',
        '--newline', '--progress', '--progress-delta', '0.5',
        '--progress-template', 'download:MD_PROGRESS %(progress.downloaded_bytes)s %(progress.total_bytes,progress.total_bytes_estimate)s %(progress.speed)s',
        '--print', 'before_dl:MD_SOURCE ' + fields, '--print', 'after_move:MD_READY %(filepath)j',
    ]
    if mode:
        args += ['--match-filter', 'music_permitted = 1']

    def collect(line):
        nonlocal source, issue, ready, guarded
        if line.startswith('MD_SOURCE '):
            source = json.loads(line[10:])
            source = {key: source.get(key) for key in SOURCE_KEYS}
            for key in ('title', 'track', 'artist', 'album'):
                if source.get(key):
                    source[key] = label(source[key])
            notify('selected', source)
        elif line.startswith('MD_READY '):
            ready = json.loads(line[9:])
        elif line == 'MD_QUALITY_GUARD':
            guarded = True
        elif line == 'MD_ARIA':
            notify('engine', 'aria2')
        elif line.startswith('MD_PROGRESS '):
            parts = line[12:].split()
            if len(parts) == 3:
                numbers = [float(value) if re.fullmatch(r'[0-9]+(?:\.[0-9]+)?', value) else None for value in parts]
                notify('progress', numbers)
        elif line.startswith(('ERROR:', 'WARNING:')) or 'Retrying' in line:
            found = classify(line)
            if issue is None or found[0] in ('auth', 'access', 'throttle', 'disk') or line.startswith('ERROR:'):
                issue = found
            if 'retry' in line.lower() or found[0] == 'throttle':
                notify('throttle' if found[0] == 'throttle' else 'retry', found[1])

    source_input = (['--enable-file-urls', '--load-info-json', fixture] if fixture else
                    ['--', f'https://music.youtube.com/watch?v={track_id}'])
    try:
        rc, _ = run(args + source_input, directory,
                    stop, collect, options['track_timeout'], env)
    except Failure as error:
        error.source = source
        raise
    if guarded and upgrade:
        return None
    if guarded:
        raise Failure('quality', 'The previously selected quality is unavailable. The existing partial was retained.')
    if issue and issue[0] == 'auth':
        error = Failure(*issue)
        error.source = source
        raise error
    if rc or not source or not ready:
        error = Failure(*(issue or ('extractor', 'yt-dlp did not finish the selected stream.')))
        error.source = source
        raise error
    path = Path(ready)
    if path.parent.resolve() != directory.resolve() or not path.name.startswith('source.') or not path.is_file():
        raise Failure('extractor', 'The extractor did not return a safe source file.')
    return path, source


def get_artwork(track_id, directory, profile, options, stop):
    args = ytdlp_args(profile, options) + ['--no-playlist', '--skip-download', '--write-thumbnail',
             '--output', 'thumbnail:' + str(directory / 'cover_source.%(ext)s'),
             '--', f'https://music.youtube.com/watch?v={track_id}']
    result, lines = run(args, directory, stop, timeout=100)
    if result:
        reason = next((classify(line) for line in reversed(lines) if line.startswith('ERROR:')), None)
        raise Failure(*(reason or ('artwork', 'The source thumbnail could not be retrieved.')))


def inspect_audio(path, expected, stop):
    args = [tool('ffprobe'), '-v', 'error', '-show_streams', '-show_format', '-of', 'json', path]
    result, lines = run(args, path.parent, stop, timeout=24)
    try:
        if result or not path.is_file() or path.stat().st_size <= 0:
            raise ValueError
        data = json.loads('\n'.join(lines))
        streams = data['streams']
        audio, = (stream for stream in streams if stream['codec_type'] == 'audio')
        attached = any(stream.get('disposition', {}).get('attached_pic') == 1 for stream in streams)
        if any(stream['codec_type'] == 'video' and not stream.get('disposition', {}).get('attached_pic')
               for stream in streams):
            raise ValueError
        if audio['codec_name'] != expected['music_codec']:
            raise ValueError
        container = data['format']['format_name'].split(',')
        if CONTAINERS[path.suffix.lstrip('.').lower()] not in container:
            raise ValueError
        tags = {key.lower(): value for tags in (data['format'].get('tags', {}), audio.get('tags', {}))
                for key, value in tags.items()}
        duration = float(audio.get('duration') or data['format']['duration'])
        original = expected.get('duration') or 0
        sample_rate, channels = int(audio['sample_rate']), int(audio['channels'])
        if not tags.get('title', '').strip() or duration <= 0 or sample_rate <= 0 or channels <= 0:
            raise ValueError
        if original and abs(duration - original) > max(2.5, original * 0.035):
            raise ValueError
        rate = float(audio.get('bit_rate') or 0) / 1000
        estimated = expected.get('music_rank_kbps')
        return {'output_codec': audio['codec_name'], 'duration': round(duration, 3),
                'sample_rate': sample_rate, 'channels': channels, 'file_size': path.stat().st_size,
                'bitrate_kbps': round(rate, 2) if rate else estimated,
                'bitrate_method': 'ffprobe audio-stream bitrate' if rate else
                'source bitrate estimate' if estimated else 'unavailable',
                'artwork_present': attached or 'metadata_block_picture' in tags, 'verified': True,
                'audio_reencoded': False}
    except (ValueError, KeyError, TypeError, OSError):
        raise Failure('verification', 'The completed file did not pass the codec, container, duration, or title check.') from None


def set_cover(path, image):
    binary = image.read_bytes()
    suffix = path.suffix.lower()
    if suffix == '.m4a':
        media = MP4(path)
        media['covr'] = [MP4Cover(binary, imageformat=MP4Cover.FORMAT_JPEG)]
    elif suffix in ('.opus', '.ogg'):
        media = OggOpus(path) if suffix == '.opus' else OggVorbis(path)
        picture = Picture()
        picture.type, picture.mime, picture.data = 3, 'image/jpeg', binary
        media['metadata_block_picture'] = [b64encode(picture.write()).decode('ascii')]
    else:
        return False
    media.save()
    return True


def finalize_audio(path, source, stop):
    directory = path.parent
    extension = CODECS.get(source.get('music_codec'), 'mka')
    target = directory / f'completed.{extension}'
    title = label(source.get('track') or source.get('title'), 'Untitled track')
    metadata = ['-metadata', f'title={title}']
    for key in ('artist', 'album'):
        if source.get(key):
            metadata += ['-metadata', f'{key}={label(source[key])}']
    ffmpeg = [tool('ffmpeg'), '-hide_banner', '-loglevel', 'error', '-nostdin', '-y']
    plain = directory / f'plain.{extension}'
    args = ffmpeg + ['-i', path, '-map', '0:a:0', '-map_metadata', '-1', '-map_chapters', '-1',
                     '-vn', '-c:a', 'copy', *metadata, plain]
    if run(args, directory, stop, timeout=105)[0]:
        raise Failure('remux', 'FFmpeg could not stream-copy the source audio. Original audio was retained.')
    picture = next((item for item in directory.glob('cover_source.*')
                    if item.suffix.lower() in ('.webp', '.png', '.jpg', '.jpeg', '.avif') and item.is_file()), None)
    cover = directory / 'cover.jpg'
    artwork = 'source artwork unavailable'
    if picture:
        artwork = 'embedding failed'
        image_args = ffmpeg + ['-i', picture, '-frames:v', '1', '-vf', 'scale=min(1200\\,iw):-2',
                              '-q:v', '3', '-update', '1', cover]
        try:
            if run(image_args, directory, stop, timeout=35)[0] == 0:
                shutil.copy2(plain, target)
                if set_cover(target, cover):
                    artwork = 'embedded'
        except Failure as error:
            if error.code in ('cancelled', 'disk'):
                raise
        except (OSError, ValueError, MutagenError):
            pass
    if artwork != 'embedded':
        plain.replace(target)
    try:
        verified = inspect_audio(target, source, stop)
    except Failure as error:
        if artwork != 'embedded' or error.code != 'verification':
            raise
        artwork = 'embedding failed verification'
        plain.replace(target)
        verified = inspect_audio(target, source, stop)
    if artwork == 'embedded' and not verified['artwork_present']:
        artwork = 'artwork not detected by FFprobe'
    verified['artwork_status'] = artwork
    return target, verified
