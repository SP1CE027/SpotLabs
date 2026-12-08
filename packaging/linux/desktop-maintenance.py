"""Run the selected SpotLabs maintenance operation in a native terminal."""

import argparse
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys


HERE = Path(__file__).resolve().parent


def invoke(script, action, *options):
    subprocess.run(['/usr/bin/python3', '-I', '-B', HERE / script, action, *options], check=True)


def spotify(action):
    common = runpy.run_path(str(HERE / 'manage-spotify.py'))
    arch = common['package_system']() == 'pacman'
    script = 'manage-arch.py' if arch else 'manage-spotify.py'
    if arch and action in ('lock', 'unlock'):
        raise RuntimeError('The native package hold is administrated through pacman.conf. Spotify status reports the current IgnorePkg policy.')
    options = []
    if action == 'install':
        for flag, label in (('version', 'Exact approved package version'), ('package', 'Retained vendor package'),
                            ('previous-package', 'Retained rollback package')):
            if value := input(label + ' (Enter for default): ').strip():
                options.append(f'--{flag}={value}')
    if action != 'status':
        options.append('--consent')
    invoke(script, action, *options)


def spotlabs(action):
    options = []
    if action in ('check', 'install'):
        options.append('--version=' + input('Exact SpotLabs release (for example v26.12.8): ').strip())
        if source := input('Local signed release directory (Enter for GitHub): ').strip():
            options.append('--local-release=' + source)
    if action != 'check':
        options.append('--consent')
    invoke('update-spotlabs.py', action, *options)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('spotify-status', 'spotify-lock', 'spotify-unlock', 'spotify-install',
                                           'spotify-rollback', 'spotify-recover', 'update-check', 'update-install',
                                           'update-rollback', 'update-recover', 'appearance', 'repair', 'reset-index', 'logs'))
    action = parser.parse_args().action
    if os.geteuid() == 0:
        parser.error('Run maintenance as the SpotLabs desktop user.')
    try:
        if action not in ('spotify-status', 'update-check', 'logs'):
            print('Close the private Spotify desktop and stop the optional SpotLabs backend service before continuing.')
            if input(f'Type YES to confirm {action}: ') != 'YES':
                return
        if action.startswith('spotify-'):
            spotify(action[8:])
        elif action.startswith('update-'):
            spotlabs(action[7:])
        elif action == 'repair':
            invoke('manage-backend.py', 'repair')
        elif action == 'appearance':
            appearance = input('Choose StarryNight, Original or Preserve: ').strip().lower()
            if appearance not in ('starrynight', 'original', 'preserve'):
                raise RuntimeError('Choose an appearance from the list.')
            desktop = HERE.parent / 'spotify-desktop/current/integration.json'
            version = json.loads(desktop.read_text())['spotify']
            invoke('spotlabs-desktop.py', 'attach', '--preview', '--consent', f'--version={version}', f'--appearance={appearance}')
        else:
            manager = runpy.run_path(str(HERE / 'manage-backend.py'))
            state = manager['STATE']
            if action == 'logs':
                print(f'SpotLabs logs and diagnostics are in {state}.')
                subprocess.run(['/usr/bin/xdg-open', state], check=True)
            else:
                with manager['backend_stopped']():
                    index = state / 'library.json'
                    if index.is_symlink():
                        raise RuntimeError('The library index was redirected.')
                    index.unlink(missing_ok=True)
                print('The library index will be rebuilt at the next launch.')
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(error, file=sys.stderr)
    except (EOFError, KeyboardInterrupt):
        return
    finally:
        if sys.stdin.isatty():
            try:
                input('Press Enter to close.')
            except (EOFError, KeyboardInterrupt):
                pass


if __name__ == '__main__':
    main()
