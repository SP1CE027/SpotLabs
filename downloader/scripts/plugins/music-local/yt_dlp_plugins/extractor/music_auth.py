from yt_dlp.extractor.common import InfoExtractor


class MusicAuthIE(InfoExtractor):
    _VALID_URL = r'music-downloader:firefox$'

    def _real_extract(self, url):
        cookies = self._get_cookies('https://www.youtube.com/')
        present = 'LOGIN_INFO' in cookies and any(
            name in cookies for name in ('SAPISID', '__Secure-1PAPISID', '__Secure-3PAPISID'))
        return self.playlist_result([], 'firefox', 'present' if present else 'missing')
