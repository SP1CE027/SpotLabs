# SpotLabs v26.12.8

Beyond streaming.

This consolidation keeps genuine Spotify Desktop as the host. It extends Local Music, makes Spicetify Marketplace available alongside SpotLabs, and adds maintenance tools for the integrated downloader and Linux runtime.

## Changes

- Windows setup prepares a pinned Marketplace package and keeps existing Marketplace files and theme choices. The compatibility test checks the SpotLabs and Marketplace routes together.
- Downloads surfaces saved queues and playlist history. Scoped verification and artwork repair keep existing audio intact. Tool update checks can report availability before installation. An explicit import transfers eligible standalone tracking records for an existing shared saves directory.
- The Control Centre links to audio, downloads and Marketplace. It can pause StarryNight decorations and respects reduced-motion preferences by default.
- Queue advancement skips unavailable local files that are still present in the index.
- The experimental Linux package installs the native audio backend and shared downloader into per-user XDG paths. It supports repair, rollback and MPRIS playback state and artwork.

The Windows executable is unsigned. Use the matching checksums to verify the download. Setup needs an internet connection for verified runtime packages. Linux desktop readiness and approved Spotify versions are recorded in the compatibility manifest and verification ledger for the exact release revision.
