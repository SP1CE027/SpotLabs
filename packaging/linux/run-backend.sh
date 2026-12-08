#!/bin/sh
set -eu
umask 077
payload=$(CDPATH= cd -- "$(dirname "$0")" && pwd -P)
data="$HOME/.local/state/spotlabs"
case "${XDG_STATE_HOME:-}" in /*) data="$XDG_STATE_HOME/spotlabs" ;; esac
exec "$payload/spotlabs-backend" --data "$data"
