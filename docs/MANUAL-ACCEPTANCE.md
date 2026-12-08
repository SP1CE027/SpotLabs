# SpotLabs v26.12.8 manual acceptance

Download the three public prerelease packages from the [v26.12.8 release](https://github.com/SP1CE027/SpotLabs/releases/tag/v26.12.8). Verify each hash against the attached `SHA256SUMS.txt`. Copy irreplaceable media or use a temporary test library. Record the SpotLabs revision, OS and desktop, exact Spotify build, Spicetify version and audio device with each result. Keep credentials, cookies, bridge tokens and personal file paths out of shared logs.

## Windows setup and Spotify

- Run the EXE as a regular user on Windows x64 with genuine Spotify Desktop `1.3.12.2781`. Confirm that setup identifies that exact build and enables Next after you select the preview checkbox. Complete setup and launch SpotLabs from the Start menu. System logs are in `%LOCALAPPDATA%\SpotifyLocalHiFi\installer.log` and `backend.log`.
- Repeat setup with your existing library and downloads folders. Repair should preserve both folders, preferences, history and existing Spicetify custom apps. Open Marketplace and select a theme, then rerun setup with the original appearance choice. Check that both the SpotLabs and Marketplace routes still load. Check the StarryNight animation switch with the OS reduced-motion setting.
- Switch from Local Music to Online and back while signed in. Play a local track, then an online track. The active audio source, now-playing bar, queue, seek and volume controls should follow the current mode. Check Windows media keys, the current media session and the Spotify taskbar controls separately.
- With Spotify closed, use the managed-version status and prepare commands in the maintenance guide. If a retained genuine historical installer is available, test replacement and rollback in a disposable profile. The installed product version and signature should match the selected build, and rollback should restore the prior program and preferences. With an unavailable build, expect a precise error before any existing installation is moved.
- Uninstall SpotLabs in a disposable profile. Genuine Spotify should still launch, and the music and downloads should remain. Verify installer and backend logs before deleting the test profile.

## Physical audio and playback

- Play known FLAC, MP3, AAC, Opus and Vorbis fixtures. In Audio Output, record the source properties, decoded PCM, selected device and negotiated output in shared and exclusive modes on Windows and the active audio server on Linux. Physically listen for interruptions when seeking, changing volume, changing format and switching devices.
- Use a continuous recording split across two compatible tracks. Enable gapless playback and listen through the boundary on a physical device. Repeat with incompatible formats and confirm the next track starts correctly. Restart while paused and verify the recovered track and position remain paused.
- Check Previous, Next, repeat modes, shuffle, lyrics, full-screen and floating views, the queue and keyboard shortcuts. Verify that playlist changes and missing tracks behave sensibly with a library large enough to reflect your use.

## Live authorized downloads

- Use your own Firefox browser profile and authorized, redistributable media. Download one track and one playlist through SpotLabs. Check queue progress, resulting audio and artwork, immediate library visibility, verification and history. Browser cookies should remain in the local browser profile.
- Pause and resume an active queue job, restart SpotLabs with a pending job and check retry behavior. Run repair and verification on a disposable download. Confirm that source and present files agree after a cross-volume save. Review downloader diagnostics under `%LOCALAPPDATA%\SpotifyLocalHiFi\downloads\downloader` on Windows or the configured downloader state directory in the Linux backend settings.
- Confirm the other downloader actions from the approved feature register against a copied history database. Record any action that still requires the standalone tool or fails in the integrated interface.

## Linux desktop

- Follow the Linux guide in a disposable Debian or Ubuntu x64 profile. Launch the private Spotify desktop from the menu. Sign into that private profile, switch between the local and online surfaces, open Marketplace and test the playlist and media controls. The stock APT Spotify installation and its profile should still open independently.
- On a disposable native APT installation, explicitly hold Spotify, check `apt-mark showhold spotify-client`, then unlock. Verify only the SpotLabs-owned Spotify hold is removed. Repeat removal with the hold active. Leave regular software and security updates enabled.
- On a disposable Arch or CachyOS installation, run the single `setup` entry point and verify it lists the pacman dependency set, waits for explicit system-package consent and performs no writes before that consent. Run Spotify status and confirm an existing `IgnorePkg` rule is reported without being changed. The application does not offer pacman lock/unlock buttons because those rules modify system-wide administrator configuration.
- Check MPRIS transport and audio device changes on the actual desktop. Retest on Wayland and any target distributions you intend to publish support for. Backend logs and maintenance records are in `${XDG_STATE_HOME:-$HOME/.local/state}/spotlabs`.

## Acceptance and known gaps

The public `v26.12.8` packages use the `prerelease` channel and the Windows EXE is unsigned. Download each package from the [GitHub prerelease](https://github.com/SP1CE027/SpotLabs/releases/tag/v26.12.8) and verify it against the attached `SHA256SUMS.txt`. The Windows SpotLabs update installation needs an installed release trust key and a signed production release; production self-updates remain disabled. For the Windows Spotify hold, confirm ordinary launch and browsing with the hold active, then unlock and confirm that a genuine offered Spotify update can complete. The Windows permission fixture covers staging writes, folder replacement and restoration. SpotLabs changes native Spotify holds only for supported Windows and APT layouts; pacman `IgnorePkg` policy is detected and left under administrator control. Use [the feature-verification ledger](FEATURE-VERIFICATION.md) for implementation status and earlier test evidence. A manual pass should update only the rows exercised.
