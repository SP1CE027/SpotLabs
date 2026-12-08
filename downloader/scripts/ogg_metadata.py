"""Update comments in a staged Ogg audio file while retaining its artwork."""

import base64
import json
from pathlib import Path
import struct
import sys

from mutagen import File
from mutagen.flac import Picture
from mutagen.oggopus import OggOpus
from mutagen.oggvorbis import OggVorbis


def main():
    media = File(sys.argv[1])
    if not isinstance(media, (OggOpus, OggVorbis)):
        raise ValueError('Expected Ogg Opus or Ogg Vorbis audio.')
    changes = json.load(sys.stdin)
    for key, value in changes.items():
        if value:
            media[key] = [value]
        elif key in media:
            del media[key]
    if len(sys.argv) > 2 and sys.argv[2]:
        artwork = Path(sys.argv[2]).read_bytes()
        picture = Picture()
        picture.data = artwork
        picture.mime = 'image/png'
        picture.type = 3
        picture.desc = 'Front cover'
        picture.width, picture.height = struct.unpack('>II', artwork[16:24])
        retained = []
        for value in media.get('metadata_block_picture', []):
            try:
                if Picture(base64.b64decode(value, validate=True)).type != 3:
                    retained.append(value)
            except ValueError:
                retained.append(value)
        media['metadata_block_picture'] = [base64.b64encode(picture.write()).decode('ascii'), *retained]
        for key in ('coverart', 'coverartmime'):
            if key in media:
                del media[key]
    media.save()


if __name__ == '__main__':
    main()
