#!/bin/sh
set -eu
archive=$1
package=$2
spicetify=$3
marketplace=$4
appearance=${5:-original}
workspace=$(mktemp -d -t spotlabs-desktop.XXXXXXXXXX)
finished=0
backend=''
cleanup() {
    if [ -n "$backend" ]; then kill "$backend" 2>/dev/null || :; wait "$backend" || :; fi
    if [ "$finished" = 1 ]; then rm -rf -- "$workspace"; else echo "Fixture logs remain at $workspace"; fi
}
trap cleanup EXIT
export XDG_DATA_HOME="$workspace/data" XDG_CONFIG_HOME="$workspace/config" XDG_STATE_HOME="$workspace/state" XDG_CACHE_HOME="$workspace/cache"
mkdir "$workspace/payload"
tar -xzf "$archive" -C "$workspace/payload"
sh "$workspace/payload/install-backend.sh" install --music "$workspace/Music" --downloads "$workspace/Downloads"
app="$XDG_DATA_HOME/spotlabs"
"$app/run-backend.sh" >"$workspace/backend.log" 2>&1 &
backend=$!
for attempt in $(seq 1 30); do
    if grep -qs 'ready on loopback' "$XDG_STATE_HOME/spotlabs/backend.log"; then break; fi
    sleep 1
done
grep -q 'ready on loopback' "$XDG_STATE_HOME/spotlabs/backend.log"
kill "$backend"
wait "$backend" || :
backend=''
python3 -I -B "$app/current/spotlabs-desktop.py" attach --consent --preview --package "$package" --spicetify "$spicetify" --marketplace "$marketplace" --appearance "$appearance"
test -f "$XDG_DATA_HOME/applications/spotlabs.desktop"
test -f "$app/spotify-desktop/current/spotify/Apps/xpui/spicetify-routes-local-hifi.js"
test -f "$app/spotify-desktop/current/spotify/Apps/xpui/spicetify-routes-marketplace.js"
if [ "$appearance" = starrynight ]; then
    test -f "$app/spotify-desktop/current/spicetify-config/Themes/SpotLabs-StarryNight/user.css"
    grep -qi '^current_theme[[:space:]]*=[[:space:]]*SpotLabs-StarryNight' "$app/spotify-desktop/current/spicetify-config/config-xpui.ini"
fi
export SPOTLABS_FIXTURE_APP="$app" SPOTLABS_FIXTURE_DIR="$workspace"
timeout -k 3 45 xvfb-run -a -s '-screen 0 1440x900x24' dbus-run-session -- sh -c '
  python3 -I -B "$SPOTLABS_FIXTURE_APP/current/spotlabs-desktop.py" launch >"$SPOTLABS_FIXTURE_DIR/window.log" 2>&1 &
  launcher=$!
  trap "kill -TERM $launcher 2>/dev/null || :; wait $launcher || :" EXIT
  for i in $(seq 1 34); do
    if xdotool search --onlyvisible --name Spotify >/dev/null 2>&1; then
      echo "The packaged launcher opened its private Spotify X11 window."
      exit 0
    fi
    if ! kill -0 "$launcher" 2>/dev/null; then break; fi
    sleep 1
  done
  tail -n 15 "$SPOTLABS_FIXTURE_DIR/window.log"; exit 1'
flock -n "$XDG_STATE_HOME/spotlabs/backend.lock" true
python3 -I -B "$app/current/spotlabs-desktop.py" detach --consent
test ! -e "$XDG_DATA_HOME/applications/spotlabs.desktop"
test -d "$app/spotify-desktop/profile/config/spotify"
test -z "$(dpkg -V spotify-client)"
finished=1
echo 'Spotify vendor files and separate profile passed the install and detachment checks.'
