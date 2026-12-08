#!/bin/sh
set -eu
umask 077
payload=$(CDPATH= cd -- "$(dirname "$0")" && pwd -P)
data="$HOME/.local/state/spotlabs"
case "${XDG_STATE_HOME:-}" in /*) data="$XDG_STATE_HOME/spotlabs" ;; esac
if [ -x "$payload/current/spotlabs-backend" ]; then
    PATH="$payload/python/bin:$payload/tools/bin:$PATH"
    export PATH
    exec "$payload/current/spotlabs-backend" --data "$data"
fi
PATH="$payload/python/bin:$payload/tools/bin:$PATH"
export PATH
exec "$payload/spotlabs-backend" --data "$data"
