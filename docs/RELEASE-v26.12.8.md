# SpotLabs v26.12.8

Beyond streaming.

This consolidation keeps genuine Spotify Desktop as the host. It extends Local Music, makes Spicetify Marketplace available alongside SpotLabs, and adds maintenance tools for the integrated downloader and Linux runtime.

## Changes

- Windows setup prepares a pinned Marketplace package and keeps existing Marketplace files and theme choices. The compatibility test checks the SpotLabs and Marketplace routes together.
- Downloads surfaces saved queues and playlist history. Scoped verification and artwork repair keep existing audio intact. Tool update checks can report availability before installation. An explicit import transfers eligible standalone tracking records for an existing shared saves directory.
- The Control Centre links to audio, downloads and Marketplace. It can pause StarryNight decorations and respects reduced-motion preferences by default. Maintenance reports backend, library and downloader status, and Updates shows local update history.
- Queue advancement skips unavailable local files that are still present in the index.
- Audio Output offers an opt-in for native gapless transitions between compatible queued tracks. Paused sessions keep their selection, position and queue across backend restarts without starting audio automatically.
- Local tag editing includes Ogg Opus and Vorbis. FLAC, MP3 and M4A support replacing embedded artwork, and existing Ogg artwork survives tag edits.
- Control Centre can check the official GitHub repository for stable SpotLabs packages and show release notes and the detected Windows Spotify compatibility status.
- The experimental Linux package installs the native audio backend and shared downloader in per-user XDG paths. It offers repair, rollback, MPRIS playback and an opt-in desktop launcher that attaches SpotLabs and Marketplace to a private copy of the exact Spotify APT package.
- Windows setup or the maintenance command can validate a genuine Spotify installer, back up the per-user installation and recover a failed version replacement. The native Linux APT manager offers an optional package-specific hold and unlock.
- The SpotLabs maintenance tools verify Ed25519 release manifests and the selected platform package, report download progress, and offer safe update, recovery and rollback commands. Publisher key provisioning is required for production updates.

The Windows executable is unsigned. Use the matching checksums to verify the download. Setup needs an internet connection for verified runtime packages. Linux desktop readiness and approved Spotify versions are recorded in the compatibility manifest and verification ledger for the exact release revision.

The files prepared in Part 1 use the `local-acceptance` channel. See the [manual checklist](MANUAL-ACCEPTANCE.md) for physical and account-dependent checks and the [verification ledger](FEATURE-VERIFICATION.md) for remaining implementation work.
