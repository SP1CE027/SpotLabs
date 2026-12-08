#!/bin/sh
set -eu
payload=$(CDPATH= cd -- "$(dirname "$0")" && pwd -P)
action=${1:-setup}
if [ "$action" = setup ]; then
    if [ "$#" -gt 0 ]; then shift; fi
    exec python3 -I -B "$payload/setup-linux.py" "$@"
fi
exec python3 -I -B "$payload/manage-backend.py" "$@"
