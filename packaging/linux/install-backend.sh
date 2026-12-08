#!/bin/sh
set -eu
payload=$(CDPATH= cd -- "$(dirname "$0")" && pwd -P)
exec python3 -I -B "$payload/manage-backend.py" "$@"
