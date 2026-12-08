# SpotLabs v26.12.8

**Public prerelease.** This build contains the completed Part 1 implementation. Automated fixture checks are separate from the native desktop, device and account-based acceptance checks in [MANUAL-ACCEPTANCE.md](MANUAL-ACCEPTANCE.md). It is not designated stable.

## Downloads

- Windows all-in-one installer: `SpotLabs-v26.12.8.exe`
- Windows ZIP distribution: `SpotLabs-v26.12.8.zip`
- Linux x64 archive: `SpotLabs-v26.12.8-linux-x64.tar.gz` (experimental)
- Integrity and licensing: `SHA256SUMS.txt`, `release-manifest.json`, `THIRD-PARTY-NOTICES.txt`

Use the files attached to the [v26.12.8 GitHub release](https://github.com/SP1CE027/SpotLabs/releases/tag/v26.12.8). The checksums correspond to those release files. The Windows installer is unsigned. The source tree has no general project license; see the [third-party inventory](../THIRD-PARTY.md) and included notices.

## Included work

- Repaired and extended Local Music alongside Online Spotify, with playlist and library management, favorites, listening statistics, smart playlists, search, tag editing, artwork editing, and multi-folder roots.
- Integrated Spicetify Marketplace setup with preservation of existing Marketplace files and customization. StarryNight supports its Base palette, preserves existing state, and pauses decorative animation when requested or when reduced motion is active.
- Added native queue, lyrics, fullscreen and floating mini-player views, shared playback state, source and decoded format diagnostics, optional gapless transitions for compatible queued tracks, and recovery of paused playback state across backend restarts.
- Completed the graphical downloader destination and settings controls and connected its twelve operations to the integrated interface. Queue history, scoped verification, artwork repair, tool maintenance and standalone tracking import are included.
- Added graphical maintenance and update status, reversible supported Windows and APT Spotify holds, signed-package recovery and installation workflows, and pacman-based Arch/CachyOS version management. Arch `IgnorePkg` configuration remains administrator controlled.
- Added Debian/Ubuntu and Arch/CachyOS x64 Linux setup and version-management infrastructure. The Linux package remains experimental because no Linux Spotify build is approved for this release.
- Added pinned third-party licenses and release notices. The verified update staging implementation requires an Ed25519 publisher key; no production private key is included or provisioned. Automatic production updates are disabled.

## Compatibility and acceptance status

The compatibility manifest lists signed Win32 Spotify `1.3.10.2586` and `1.3.11.2657` as supported Windows builds. `1.3.12.2781` remains an explicit opt-in candidate, not a release approval. Microsoft Store and non-x64 Spotify installations are unsupported. Linux Spotify compatibility is not approved.

The release is marked prerelease while manual checks remain open. These include fresh-machine installation and uninstall, real Spotify Local and Online use, authenticated authorized downloads, physical audio and device behavior, and native Linux desktop acceptance. The verification ledger records automated fixtures and historical evidence separately; it does not infer these manual outcomes.

See the [build guide](BUILD.md), [Linux guide](LINUX.md), [maintenance guide](MAINTENANCE.md), [verification ledger](FEATURE-VERIFICATION.md), and [manual acceptance checklist](MANUAL-ACCEPTANCE.md).
