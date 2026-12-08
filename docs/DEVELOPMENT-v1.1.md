# SpotLabs v1.1 development status

The Windows v1.1 development installer and ZIP are unsigned. The Linux x64 development bundle installs the backend only. The compatibility manifest keeps v1.1 release approval off while platform testing is incomplete.

## Compatibility

Windows Spotify 1.3.12.2781 was present and its Spotify AB signature validated. An initial isolated copy omitted Spotify.dll and the V8 snapshot and gave a false version mismatch. With the full required host files, Spicetify 2.46.7 extracted the snapshot and generated the SpotLabs route without a version-mismatch error. Run tests/Test-SpotifyHost.ps1 to repeat the static check. Setup treats a reported custom-app mismatch as a failure even if the command exits successfully. The Windows development installer offers a preview for this exact signed build. On **System check**, select **Enable the SpotLabs preview for this Spotify version** to proceed. Setup runs the isolated custom app check again before applying changes. Consent is saved for this build only. The inherited v1 compatibility list governs the stable path while the candidate awaits Local and Online mode testing. A trusted exact Spotify replacement package is required before offering a managed downgrade or upgrade.

The Linux backend uses libmpv through its system shared library, uses the audio driver reported by libmpv, and provides basic MPRIS transport. The x64 binary cross-compiled on Windows. Installation on a Linux desktop, system audio, MPRIS, and the Spotify integration require native testing. The bundle makes no distribution or desktop environment approval claims.

## Install the Windows preview

Use the rebuilt development installer. On **System check**, select the preview option for Spotify 1.3.12.2781. Choose **Repair or reconfigure** on an existing SpotLabs installation, then choose your music and download folders. Open SpotLabs from Start after setup. The Local Music view includes **Downloads**, **Control Centre**, **Smart playlists**, and **Listening statistics**.

For an extracted Windows ZIP, the equivalent PowerShell entry point is:

    ./packaging/Install-SpotLabs.ps1 -Action Install -PreviewSpotifyVersion 1.3.12.2781 -MusicRoot <music> -DownloadRoot <downloads>

The EXE also supports an explicit /PreviewSpotifyVersion=1.3.12.2781 option for command-line setup. The packaged installer script passed an isolated installation and restored the prior profile after an induced file collision.

The Windows preview uses stock Spotify on unrecognized versions. The setup manager checks the signature and exact version again before changing the live integration.

## Working development features

- Multiple local roots, with v1 primary playlist IDs preserved. An unavailable folder remains configured while disconnected.
- One Python process per downloader operation through authenticated loopback IPC. The standalone CLI and Spotify interface reuse the same Python workflow and database implementation. Download settings and state are private. The development installer configures a separate downloader data directory and saves folder. Migration of the pre-existing standalone database and flexible destination selection remain open.
- Listening statistics record actual forward playback samples. A play counts after 30 seconds or half the track, whichever is shorter, with a one-second minimum. Historical v1 play counts stay available in the original Recently Played view.
- Smart playlists support a single rule based on artist, album, genre, codec, sample rate, favorites, listening history, or lossless format.
- Portable export and merge preserve favorites, history, rules and general playback preferences. Exports reference library root order and relative paths. Set up the target roots in matching order before import. A missing track is reported and skipped. Browser credentials, absolute root paths and IPC credentials are excluded.
- FLAC, MP3 and M4A tag editing compares hashes of the encoded audio before replacement and saves an original copy in a hidden folder beside the track. Existing playlist cover editing is separate. Embedded artwork editing and batch tag changes remain open.

The downloader uses authorized public access by default. Firefox profile selection and consent stay local. Live authenticated downloads and subscription-dependent formats need manual verification with authorized fixture content.

## Downloader executable maintenance

The Windows build pins yt-dlp 2026.12.07.232651. Setup verifies the archive digest and executable version, acquires the downloader's shared maintenance lock, and replaces tools as a transaction. A failed version or extractor check restores the original executables. The Downloads page can show the installed versions and restore a prior verified update.

To refresh only the extractor without reinstalling Spotify or SpotLabs, run:

    ./packaging/Update-Downloader.ps1 -Scope Installed

Use -Scope Standalone and -StandaloneRoot with the folder containing an existing standalone downloader. The update keeps the queue database, user settings, and downloaded audio. Close active download jobs before running it.

## Quarterly compatibility maintenance

1. Identify the current signed Spotify Win32 build and trusted native Linux packages. Pin the exact artifacts and their integrity information where upstream distribution supports that.
2. Pair each target with a tested Spicetify version, confirm the custom app route, then verify both playback modes and normal account behavior on actual desktops.
3. Test new install, upgrade, repair, uninstall, rollback, and state migration using isolated user profiles and separate clean machines. Record distribution, host version, architecture, install type and evidence in the compatibility manifest.
4. Review separate runtime and downloader updates. Update pinned sources and re-run Windows and Linux fixture checks. Verify public download hashes against the exact tested revision.
5. Approve only verified platforms. Critical security or dependency failures can drive an update before the next quarterly compatibility check.

Managed Spotify replacement and version locking, secure application updates, true gapless transitions, the full Windows/Linux install matrix, and full-app resource measurements remain release work. Verify the taskbar thumbnail separately from Windows system media controls. Neither a successful package build nor Spicetify's exit status alone is a compatibility result.


## Verification on the development PC

Windows Go tests and the eight frontend transport tests passed. Five isolated startup runs passed after replacing the timestamp-derived session ID with randomness. The generated Windows playback suite exercised Shared and Exclusive WASAPI, seek, transport, queue, metadata, artwork, codec diagnostics, and file watching. The standalone downloader acceptance fixture passed original Opus/AAC packet checks and recovery. The compiled IPC fixture covered permission and input rejection, downloader settings, additional-library indexing, and FLAC metadata packet preservation.

A single five-second sample per stage on Windows compared the rebuilt v1 and then-current v1.1 backends with the same generated library. Private memory was 67.9 to 68.6 MiB at idle and 69.7 to 70.5 MiB during muted playback. Working-set samples differed substantially while private memory was almost unchanged. Those samples cannot establish a memory reduction. Full Spotify CPU, GPU, working-set comparisons and prolonged use were outside this run.
