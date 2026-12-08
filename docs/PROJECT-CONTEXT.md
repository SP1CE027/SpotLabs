# SpotLabs project context

SpotLabs adds a locally managed music library and native high-fidelity playback to genuine Spotify Desktop. Spotify remains the host and the Online Mode engine. The tagline is **Beyond streaming.** The next intended public release is **v26.12.8** using the `vYY.M.D` convention. The product version, backend version, IPC protocol and downloader tool versions are independently tracked in their manifests.

The development checkout is ahead of the public v1 source. Resume with `git status --short --branch`, compare local and remote heads without overwriting local work, then review the [feature register](FEATURES.md) and [verification ledger](FEATURE-VERIFICATION.md). Neither the presence of a Git tag nor a successful package build establishes desktop compatibility.

## Development history

| Revision | Milestone |
| --- | --- |
| `0cd59fd` and `50f6a5f` | Packaged the original Windows LocalHiFi project as SpotLabs v1 and documented install and playback evidence. |
| `8f09bfc` through `5ccb412` | Refined library controls, native transport icons, system media updates, seek and volume event routing, and background rendering. |
| `e60b638` through `b2a07a8` | Handled loading and unavailable tracks, kept catalogue hover state separate, reduced glow compositing work and retained the Windows media session across tracks. |
| `61d4a66` through `e74219a` | Repaired installer startup and documented the repaired v1 prerelease. |
| `c9b107b` | Added the Go/Python downloader bridge, multiple roots, metadata editing, smart playlists, local statistics, portable data and Linux backend support. |
| `fcc1702` through `cd174ab` | Reproduced compatibility with the complete signed Spotify Windows host fixture and added exact-version opt-in, transactional rollback and silent installer repair. |
| `2498b08` through `df1059a` | Refreshed the pinned downloader, verified replacement and rollback, preserved rollback during same-version reinstall and bounded diagnostics on Windows. |

At consolidation intake, public `main` was `e74219a`, public `spotlabs-v1.1` was `5daaa29` and the local checkpoint was `df1059a`. The existing v1 prerelease is retained at its original tag. The v26.12.8 tag was absent during the intake read. [Public repository](https://github.com/SP1CE027/SpotLabs) · [Historical repaired v1 release](https://github.com/SP1CE027/SpotLabs/releases/tag/v1-build-61d4a66)

## Architecture

- **Host and appearance.** Spicetify exposes the custom Local Music route, Spotify navigation and shared UI components. `client/shell.js` adapts the top bar, main library, menus, mini-player and playback surfaces. `client/boot.js` manages loopback IPC and keeps Local Mode transport authoritative. The top-bar note changes modes. The StarryNight Base preset and its existing layout adjustments are optional alongside existing user customizations and original Spotify appearance.
- **Native audio.** The Go backend controls libmpv. Windows offers WASAPI Shared and Exclusive and publishes system media state. The Linux adapter loads the system libmpv shared library and exposes basic MPRIS transport over D-Bus. FFprobe indexes and describes media, while the Audio Output inspector distinguishes source metadata, decoded audio and negotiated device information. Preserve encoded audio during playback and metadata-only writes.
- **Library.** The filesystem remains authoritative. The shared index uses file notifications, a persistent cache and source metadata. Immediate folders become playlists, generated collections are grouped under Quick Access, and the visible sort order informs playback. Additional roots can include the downloader output. Settings and portable state preserve user choices separately from actual music.
- **Downloader.** Python and SQLite are authoritative for playlist identities, queue and completed records. The standalone terminal menu and integrated worker call the same workflow. The worker is on demand and uses structured events over authenticated local IPC. yt-dlp and its format-ranking plugin choose authorized source audio, and the worker uses stream copying and FFprobe before committing output. Profile consent is explicit and stays local. SpotLabs uses its own downloader data directory. An explicit import can add verified standalone tracking records when both installations share the same saves folder. The import preserves original files and leaves authentication and queue state in their existing profiles.
- **Setup.** Windows uses Inno Setup and a PowerShell installer for the current user. The launcher is under `%LOCALAPPDATA%/SpotLabs`. The existing runtime location `%LOCALAPPDATA%/SpotifyLocalHiFi` holds the backend, private settings, logs and recovery snapshots. Windows setup tests the signed Spotify build, checks the route in an isolated profile for preview installs, backs up the current profile and verifies backend process identity, authenticated readiness and protocol before reporting success. Linux has a development backend bundle and uses XDG data and state paths.

## Original downloader menu

Downloads and the Downloads section in Control Centre use the same worker. The table maps each standalone entry to its graphical operation. On Linux, the distribution owns system dependency updates.

On Windows, run `"Music Downloader.cmd" --spotlabs-profile` to open the integrated queue, settings and database from the terminal. That terminal and the graphical worker use the same lock. Exit the terminal menu before starting a graphical download. The default standalone launch continues to use its own profile.

| Option | Downloads control |
| --- | --- |
| 01 | Enter one authorized playlist URL, choose a destination, and select **Download**. |
| 02 | Enter multiple playlist URLs and select **Download**. |
| 03 | **Resume** the saved queue or a selected tracked playlist. |
| 04 | **Retry failed tracks**. |
| 05 | **Sync playlist** to retrieve new or missing tracks. |
| 06 | **Check quality upgrades**. |
| 07 | **Verify files** or **Repair artwork**. |
| 08 | **Open logs**. |
| 09 | Select and authorize a Firefox profile, then use **Check sign-in**. |
| 10 | **Check for downloader updates**, **Update downloader tools** and **Restore previous tools** for the Windows-managed runtime. Linux dependencies follow the distribution's update policy. |
| 11 | **Check dependency versions** displays components and available disk space. |
| 12 | **Load settings**, **Save settings**, **Detect Firefox profiles** and **Reset Firefox selection**. |

See DL01–DL15 in the [feature register](FEATURES.md) for the individual CLI and GUI acceptance checks.

## Compatibility and current gaps

The v1 approvals were Windows x64 signed Win32 Spotify `1.3.10.2586` and `1.3.11.2657`, with `1.3.11.2657` recorded as tested. The next candidate at intake was signed Windows Spotify `1.3.12.2781` with Spicetify `2.46.7`. The inspected profile had an installed Spicetify binary and generated SpotLabs route. Its Marketplace application and generated route were absent. Supported builds, candidate gates and approval status belong in `compatibility.json`. Treat Linux desktop support as experimental until applicable native tests pass.

The baseline pinned Windows yt-dlp `2026.12.07.232651`. Windows Python, FFmpeg, Deno and the JavaScript component pins are in `packaging/downloader-windows.json`. Build and native runtime pins are in `dependencies.json`, Go versions in `backend/go.mod` and the StarryNight revision in `packaging/appearance.json`. Reapply verified pins deliberately when upgrading. Keep platform package origins, identity evidence and version pins distinct.

Historical defects include coupled volume and seek events, stale playback icons, unavailable current tracks, media session transitions, native Spotify taskbar buttons, playlist row hit targets, generated Quick Access collections, long-duration labels, installer startup identity, update failures and background animations. B01–B20 have explicit regression checks in the [feature register](FEATURES.md). Open release work at intake included Marketplace restoration, genuine online and local mode verification, native Linux desktop installation, downloader authentication and migration, measured gapless transitions, management of trusted Spotify packages, optional version locking and comparative performance tests.

## Build and verify

Run from the checkout with PowerShell on Windows.

```powershell
./packaging/Test-Source.ps1
./packaging/Get-Compiler.ps1
./packaging/Build-Release.ps1
./packaging/Build-Linux.ps1
```

Use [the build guide](BUILD.md) for the startup and native audio suites and [the development record](DEVELOPMENT-v1.1.md) for the historical preview test procedure. Github Actions run Windows and Linux checks. Release packaging must use the same source revision that passed the applicable verification gates. Test checked-in code, packaged files, native desktop behavior and actual public downloads separately.

## Quarterly maintenance

1. Identify a current eligible signed Windows Spotify build and trustworthy Linux distribution packages. Record an exact source and the platform and installation type for each package.
2. Pair each build with verified Spicetify, Marketplace and theme packages. Verify the isolated route generation, then verify real Local and Online playback, account behavior, appearance and media controls.
3. Run clean installation, upgrade, repair, uninstall and failure-injected rollback on the applicable native platforms. Check user-state migration using generated data.
4. Verify independent dependencies, format preservation, downloader authentication and no private data leakage. Repeat the historical regression checks and record comparative performance measurements.
5. Approve only the supported and verified combinations. Build from the verified revision, compare manifests and artifact hashes, inspect the tracked tree and history, and check licenses and screenshots for publication.
6. Publish the exact approved artifacts on the existing repository without moving historical tags. Download the assets without authentication, compare their hashes and record the real public URLs.

Address critical regressions, service incompatibilities and serious security issues as they arise. Preserve user data and normal Spotify behavior when an approved replacement package is unavailable. Include unfinished work and the evidence behind it in the next checkpoint.
## v26.12.8 local acceptance additions

Windows version management and signed SpotLabs update staging are packaged as maintenance tools. Windows uses a per-user installation mutex and a directory snapshot for Spotify replacement. Linux uses per-user XDG release slots, a reversible native APT hold, and a separately attached signed-package Spotify desktop with a private profile. The native backend validates an Ed25519 release manifest and the selected artifact's exact size and SHA-256 before either platform applies it. Playback state and downloader files remain outside the Linux release slots. See the [maintenance guide](MAINTENANCE.md), [verification ledger](FEATURE-VERIFICATION.md) and [manual acceptance](MANUAL-ACCEPTANCE.md).
