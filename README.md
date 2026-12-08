<p align="center"><img src="assets/banner.png" alt="SpotLabs. Beyond streaming."></p>

# SpotLabs

### Beyond streaming.

**Current build: v26.12.8 prerelease.** Manual desktop acceptance is still open, so this release is explicitly a prerelease. The Windows installer is unsigned, and production self-updates are disabled until a publisher signing key is provisioned. The download links below point directly to this release; they do not redirect to the historical v1 packages.

## Download v26.12.8

- [Windows all-in-one installer](https://github.com/SP1CE027/SpotLabs/releases/download/v26.12.8/SpotLabs-v26.12.8.exe)
- [Windows ZIP distribution](https://github.com/SP1CE027/SpotLabs/releases/download/v26.12.8/SpotLabs-v26.12.8.zip)
- [Linux x64 installation archive](https://github.com/SP1CE027/SpotLabs/releases/download/v26.12.8/SpotLabs-v26.12.8-linux-x64.tar.gz)
- [SHA-256 checksums](https://github.com/SP1CE027/SpotLabs/releases/download/v26.12.8/SHA256SUMS.txt) · [Release manifest](https://github.com/SP1CE027/SpotLabs/releases/download/v26.12.8/release-manifest.json) · [Third-party notices](https://github.com/SP1CE027/SpotLabs/releases/download/v26.12.8/THIRD-PARTY-NOTICES.txt)
- [Release page and complete acceptance status](https://github.com/SP1CE027/SpotLabs/releases/tag/v26.12.8)

Compare the downloaded file with `SHA256SUMS.txt` before running it. The checksum detects download corruption; it does not replace a publisher signature. This is an unofficial Spotify integration. Spotify Desktop is installed separately and is not bundled.

## What SpotLabs adds

SpotLabs adds a native local music library to genuine Spotify Desktop and keeps the Online catalogue available. The Windows all-in-one installer prepares the app and its verified dependencies. The ZIP supports a terminal-based install. Linux provides an experimental x64 backend and setup flow for Debian, Ubuntu, Arch and CachyOS.

The app includes Local and Online modes, a native playback queue, lyrics, a floating mini-player, fullscreen playback, library search and management, multiple library folders, favorites, listening statistics, smart playlists, tag and cover editing, and a graphical Control Centre. Its Downloads area integrates all twelve standalone downloader operations with queue, destination, settings, maintenance and history controls.

## Native audio and playback

Local audio is decoded by libmpv in the SpotLabs Go backend. Windows output uses WASAPI Shared or Exclusive; Linux uses the system audio stack. The source and decoded formats are shown in playback diagnostics. Gapless transition support is an opt-in for compatible consecutive tracks. Playback state, queue, position, volume and mute intent survive supported backend restarts without automatically resuming audio.

Lyrics, the mini-player, fullscreen view, keyboard and system transport controls use the same playback state. Spotify's taskbar thumbnail remains Spotify-owned on Windows. Linux MPRIS controls depend on the desktop session.

## Spotify, Spicetify and Marketplace

The installer integrates SpotLabs with Spicetify while preserving the Spotify installation and existing Marketplace files. The Marketplace route provides themes, extensions and snippets. Setup offers StarryNight, the original Spotify appearance, or preservation of an existing customization. Marketplace content and other community extensions are third-party code; review them before installing.

The Local screen provides playlists, albums, artists, favorites, Recently Played, Liked Songs, search, metadata editing and artwork editing. Online returns to Spotify's catalogue. Playlist suggestions and smart playlists use the local library and its listening history.

## Downloads and library management

The graphical Downloads area supports the standalone tool's twelve menu operations, including queueing and resuming playlists, retrying failures, refreshing tracked playlists, checking source quality, verifying and repairing files, viewing logs, checking Firefox authentication, updating tools, displaying versions and disk space, and configuring settings. GUI settings include destination selection, quality, workers, fragments, per-track bandwidth and Firefox profile selection. Use downloads only for media you are authorized to save.

Choose configured library roots, an existing playlist, or a new folder as the destination. Queued work retains its selected placement. SpotLabs can import eligible records from the standalone downloader's tracking database while preserving its source database and audio files. Library indexing and metadata refresh make completed downloads available to Local Music.

## Appearance, audio profiles and extension conflicts

StarryNight includes the Base palette and can suspend decorative animation; reduced-motion preferences are respected. **Normal Mode** keeps the regular output settings. **IEM Mode** starts with conservative volume and non-exclusive output preferences, with independent settings for each mode.

Automatic KZ selection works only when the active output exposes a stable endpoint identifier that matches the endpoint the user associated with the KZ profile. Many analog earphones identify only as the same headphone jack or DAC. SpotLabs cannot identify the physical earphone in that case; choose IEM Mode manually. Switching profiles does not raise the current volume.

Extension-conflict management detects duplicate registrations and applies only reviewed, fingerprint-matched rules. The reviewed catalog is currently empty because no specific third-party conflict has been confirmed. The tool reports findings and can restore changes it made; it does not claim to automatically remove every incompatible extension.

## Install and compatibility

**Windows:** use the all-in-one installer, or extract the ZIP and run `packaging/Install-SpotLabs.ps1` from PowerShell. Setup validates pinned downloads and checks the generated Local Music and Marketplace routes before applying them. It requires an internet connection for dependencies. The supported host is signed x64 Win32 Spotify Desktop. The compatibility manifest lists supported Spotify builds and labels the current candidate as opt-in preview; unsupported builds launch Spotify without a new SpotLabs patch. Microsoft Store Spotify and non-x64 installations are unsupported.

**Linux:** extract the archive and run `sh install-backend.sh setup` as a regular user. The setup flow supports Debian 12+, Ubuntu 24.04+, Arch and CachyOS x64 and asks before installing system dependencies. The Linux package remains experimental: no Linux Spotify host build is approved in the compatibility manifest. Its optional private Spotify integration is separate from the system installation. Arch and CachyOS version management uses retained signed packages and pacman; no package is fetched from an unverified source.

## Spotify update locking and maintenance

Windows can reversibly hold updates only for the supported signed per-user Spotify layout. Debian and Ubuntu can manage the package-specific APT hold. On Arch and CachyOS, SpotLabs reports the administrator's pacman `IgnorePkg` rule but does not edit system-wide configuration. A hold can delay Spotify security and compatibility updates; unlock it before installing a genuine replacement. See [maintenance and recovery](docs/MAINTENANCE.md).

The updater can check for public stable releases, but **automatic production update installation is disabled** because this release has no provisioned publisher signing key. The downloadable prerelease is unsigned. Update staging code requires a trusted Ed25519 signature and an approved exact platform manifest before installation.

## Quarterly maintenance policy

At least quarterly, review upstream dependency pins, supported signed Spotify builds, Marketplace and theme compatibility, Linux distribution packages, installer recovery, dependency licenses, CI results and artifact checksums. Publish only the exact revision and packages that pass automated checks; label builds prerelease while essential manual desktop checks remain open. Record native desktop, account, audio-device and distribution checks separately in the [verification ledger](docs/FEATURE-VERIFICATION.md) and [manual checklist](docs/MANUAL-ACCEPTANCE.md).

## Project and release information

- [Feature register](docs/FEATURES.md) · [Verification ledger](docs/FEATURE-VERIFICATION.md) · [Manual acceptance checklist](docs/MANUAL-ACCEPTANCE.md)
- [Build guide](docs/BUILD.md) · [Linux guide](docs/LINUX.md) · [Maintenance guide](docs/MAINTENANCE.md) · [v26.12.8 release notes](docs/RELEASE-v26.12.8.md)
- [Compatibility manifest](compatibility.json) · [Third-party components and licenses](THIRD-PARTY.md)

SpotLabs' original project source has no general public license. The third-party components retain their own licenses, listed in [THIRD-PARTY.md](THIRD-PARTY.md) and the release notices.
