#!/bin/sh
set -eu
umask 077
case "$(uname -s):$(uname -m)" in
    Linux:x86_64) ;;
    *) printf '%s\n' 'This development bundle requires Linux x86-64.' >&2; exit 1 ;;
esac
if [ "$(id -u)" -eq 0 ]; then
    printf '%s\n' 'Run the SpotLabs backend as your desktop user.' >&2
    exit 1
fi
payload=$(CDPATH= cd -- "$(dirname "$0")" && pwd -P)
app="$HOME/.local/share/spotlabs"
data="$HOME/.local/state/spotlabs"
case "${XDG_DATA_HOME:-}" in /*) app="$XDG_DATA_HOME/spotlabs" ;; esac
case "${XDG_STATE_HOME:-}" in /*) data="$XDG_STATE_HOME/spotlabs" ;; esac
if [ "$#" -gt 1 ]; then exit 2; fi

check() {
    for tool in python3 ffmpeg ffprobe; do
        if ! command -v "$tool" >/dev/null; then
            printf '%s\n' "Missing system dependency: $tool" >&2
            return 1
        fi
    done
    if ! python3 -c 'from ctypes import CDLL; CDLL("libmpv.so.2")'; then
        printf '%s\n' 'The native libmpv.so.2 library is required.' >&2
        return 1
    fi
    printf '%s\n' 'Backend requirements found. Spotify integration requires a separately verified build.'
}

case "${1:-check}" in
    check) check ;;
    install)
        check
        mkdir -p "$app" "$data"
        if [ -L "$app" ] || [ -L "$data" ]; then
            printf '%s\n' 'SpotLabs install and state directories must be ordinary directories.' >&2
            exit 1
        fi
        stage=$(mktemp -d "$app/.install-XXXXXXXX")
        trap 'rm -f -- "$stage/spotlabs-backend" "$stage/run-backend.sh"; rmdir -- "$stage" 2>/dev/null || true' EXIT
        install -m 755 "$payload/bin/spotlabs-backend" "$stage/spotlabs-backend"
        install -m 755 "$payload/run-backend.sh" "$stage/run-backend.sh"
        mv -fT -- "$stage/spotlabs-backend" "$app/spotlabs-backend"
        mv -fT -- "$stage/run-backend.sh" "$app/run-backend.sh"
        python3 - "$data" <<'PY'
import json
from pathlib import Path
import secrets
import subprocess
import sys

state = Path(sys.argv[1])
path = state / "config.json"
if not path.exists():
    try:
        root = subprocess.run(["xdg-user-dir", "MUSIC"], check=True, timeout=3,
                              capture_output=True, text=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        root = ""
    music = Path(root) if root and Path(root).is_absolute() else Path.home() / "Music"
    library = music / "Spotify"
    library.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as config:
        json.dump({"Root": str(library), "Port": 0, "Token": secrets.token_hex(32)}, config)
PY
        printf '%s\n' "Backend installed at $app/run-backend.sh"
        ;;
    remove)
        if [ -L "$app" ]; then exit 1; fi
        rm -f -- "$app/run-backend.sh" "$app/spotlabs-backend"
        printf '%s\n' "Backend files removed. State remains at $data."
        ;;
    *) printf '%s\n' 'Usage: install-backend.sh [check|install|remove]' >&2; exit 2 ;;
esac
