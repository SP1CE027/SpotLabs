import json
import math
import os
import re

from yt_dlp.postprocessor.common import PostProcessor


def codec_name(value):
    codec = str(value or '').lower()
    if codec.startswith(('mp4a', 'aac')):
        return 'aac'
    if codec in ('ac-3', 'ec-3'):
        return {'ac-3': 'ac3', 'ec-3': 'eac3'}[codec]
    return codec.split('.')[0]


def positive(value):
    try:
        number = float(value)
        return number if math.isfinite(number) and number > 0 else 0
    except (TypeError, ValueError):
        return 0


def rank_formats(formats, duration):
    candidates = []
    for item in formats:
        codec = codec_name(item.get('acodec'))
        note = item.get('format_note') or ''
        if codec in ('', 'none') or item.get('has_drm') or re.search(r'\b(?:DAMAGED|MISSING POT)\b', note, re.I):
            continue
        audio_only = item.get('vcodec') == 'none'
        identifier = str(item.get('format_id') or '')
        itag = identifier.split('-')[0]
        drc = bool(item.get('is_drc') or re.search(r'\bdrc\b', identifier + ' ' + note, re.I))
        reported = positive(item.get('abr'))
        basis = 'reported audio bitrate'
        if not reported and audio_only:
            reported = positive(item.get('tbr'))
            basis = 'reported audio-only stream bitrate'
        estimate = reported
        if not estimate and audio_only and duration:
            estimate = positive(item.get('filesize') or item.get('filesize_approx')) * 8 / duration / 1000
            basis = 'estimated from duration and source size'
        if not estimate and audio_only:
            estimate = {'139': 48, '140': 128, '141': 256, '249': 50, '250': 70,
                        '251': 160, '774': 256}.get(itag, 0)
            basis = 'estimated from known format characteristics'
        if not estimate:
            basis = 'unavailable'
        premium = audio_only and (bool(re.search(r'\bpremium\b', note, re.I)) or
                                 (itag, codec) in {('141', 'aac'), ('774', 'opus')})
        standard = (itag, codec) in {('139', 'aac'), ('140', 'aac'), ('249', 'opus'),
                                    ('250', 'opus'), ('251', 'opus')}
        item.update(music_codec=codec, music_source_kbps=round(reported, 2) if reported else None,
                    music_rank_kbps=round(estimate, 2) if estimate else None, music_rate_basis=basis,
                    music_drc=drc, music_quality='premium' if premium else 'standard' if standard else 'unknown',
                    music_audio_only=audio_only)
        candidates.append(((audio_only, not drc, estimate, codec == 'opus'), item))
    originals = [item for _, item in candidates if re.search(r'\boriginal\b', item.get('format_note') or '', re.I)]
    original_languages = {item['language'] for item in originals if item.get('language')}
    if originals:
        candidates = [(score, item) for score, item in candidates
                      if item in originals or item.get('language') in original_languages
                      or not item.get('language') and not re.search(r'\b(?:dubbed|descriptive)\b',
                                                                  item.get('format_note') or '', re.I)]
    return [item for _, item in sorted(candidates, key=lambda candidate: candidate[0])]


def permitted(best, baseline, mode):
    if not baseline:
        return True
    new = best.get('music_rank_kbps') or 0
    old = baseline.get('music_rank_kbps') or 0
    if baseline.get('music_audio_only') and not best.get('music_audio_only'):
        return False
    if not baseline.get('music_drc') and best.get('music_drc'):
        return False
    if mode == 'retry':
        if best.get('format_id') == baseline.get('format_id') and best['music_codec'] == baseline.get('music_codec'):
            return True
        return bool(old and new >= old)
    if not new or not old or new < old:
        return False
    if baseline.get('music_drc') and not best.get('music_drc'):
        return True
    if new == old:
        return best['music_codec'] == 'opus' and baseline.get('music_codec') == 'aac'
    return new - old >= max(8, old * 0.05)


class MusicRankPP(PostProcessor):
    def run(self, info):
        candidates = rank_formats(info.get('formats') or [dict(info)], positive(info.get('duration')))
        if not candidates:
            return [], info
        if os.environ.get('MUSIC_AUDIO_QUALITY') == 'standard':
            candidates = [item for item in candidates if item.get('music_quality') == 'standard'] or candidates
        info['formats'] = candidates
        best = candidates[-1]
        mode = os.environ.get('MUSIC_QUALITY_MODE')
        baseline = json.loads(os.environ.get('MUSIC_QUALITY_BASELINE', '{}'))
        if mode and not permitted(best, baseline, mode):
            info['music_permitted'] = 0
            self._downloader.to_stdout('MD_QUALITY_GUARD')
        else:
            info['music_permitted'] = 1
        aria = os.environ.get('MUSIC_ARIA_PATH')
        size = positive(best.get('filesize') or best.get('filesize_approx'))
        if aria and size >= 24 * 1024 * 1024 and best.get('protocol') in ('http', 'https'):
            self._downloader.params['external_downloader'] = {'http': aria, 'https': aria}
            self._downloader.to_stdout('MD_ARIA')
        return [], info
