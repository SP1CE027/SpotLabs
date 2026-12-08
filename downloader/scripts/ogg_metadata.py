"""Update comments in a staged Ogg audio file while retaining its artwork."""

import json
import sys

from mutagen import File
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
    media.save()


if __name__ == '__main__':
    main()
