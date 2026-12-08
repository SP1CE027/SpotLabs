# SpotLabs v26.12.8 verification ledger

The [feature register](FEATURES.md) is the per-feature intake report. It contains the acceptance condition, Windows and Linux status, implementation reference, evidence key and remaining limitation for each named feature. This file records what those evidence keys cover and the release checks that cannot be inferred from individual components.

**Release status: v26.12.8 public prerelease.** Part 1 implementation closure and automated fixture evidence are recorded below. Manual acceptance remains open for graphical Local and Online playback, authorized authenticated downloads, physical devices, clean installations and native Linux desktop use. This prerelease does not claim those checks passed or designate the build stable.

## Baseline counts

The counts cover 902 supplied feature IDs, 74 Control Centre checks and 17 exclusions at the historical intake checkpoint. They are not current release totals: `FEATURES.md` records that intake state, while the newer evidence rows below describe work and verification completed since intake. Scoped historical results are not counted as candidate verification.

| Status | Windows | Linux |
| --- | ---: | ---: |
| Verified working | 0 | 0 |
| Implemented but not verified | 566 | 215 |
| Partially implemented | 228 | 277 |
| Missing | 75 | 122 |
| Broken | 5 | 0 |
| Blocked | 27 | 296 |
| Not applicable | 75 | 66 |
| Explicitly excluded | 17 | 17 |

## Baseline evidence

| Key | Recorded evidence | Limits |
| --- | --- | --- |
| Code | Source references were inspected against the intake checkpoint. | Source inspection describes implementation only. |
| Gap | The corresponding requirement was absent or incomplete at intake. | Carry the published acceptance check across to the new candidate. |
| Scope | §73 excludes these items. | Check source, package and documentation for scope compliance. |
| Transport | `node --test tests/client-transport.test.cjs` passed 8 of 8 on the intake revision. Assertions cover stale state, pending commands, playback clock polling, independent duration formats and isolated seek versus volume routing. | Synthetic frontend harness. Test actual Spotify modes, themes and alternate controls separately. |
| Go | The earlier development build reported passing Windows Go tests, including file identity, embedded and sidecar lyrics, multiple-root identity, listening seek behavior and rule validation. Linux CI had passed on an earlier published development tree. | These focused backend tests establish only their assertions. |
| Host | The earlier Windows preview recorded valid signed Spotify 1.3.12.2781, Spicetify 2.46.7 and a generated custom-app route. The inspected profile still has the bundled CLI and Local Music route. The historical isolated setup and collision rollback script is `tests/Test-PreviewInstall.ps1`. | Source-level and route checks leave account, playback, appearance and clean machine portability open. |
| Marketplace | At intake the actual Spicetify profile had Local Music configured and available. Marketplace files and the injected Marketplace route were absent. The installer contained an appearance path that removed the Marketplace registration. | Theme precedence and the full Marketplace store experience require graphical testing after repair. |
| Audio | The historical Windows generated fixture suite exercised WASAPI Shared and Exclusive, native transport, queue and codec diagnostics. Entry points are `tests/Test-Backend.ps1` and `tests/Test-LibraryPlayback.ps1`. | Retest against the exact candidate and record real device negotiation, protected catalogue playback separately, and every advertised format. |
| Startup | The historical Windows development check reported five isolated startup runs and authenticated readiness. Entry point is `tests/Test-Startup.ps1`. | Genuinely clean installation, managed replacement and uninstall still need their own checks. |
| Downloader | The historical acceptance fixture generated Opus/AAC inputs, verified packet preservation and quality guards, and exercised queue recovery. Entry point is `downloader/tests/acceptance.py`. | Test live authorized playlists and all GUI operations separately. |
| Bridge | The historical compiled IPC fixture covered authorization, input rejection, multiple-root indexing, FLAC packet preservation and portable favorites. Entry point is `tests/test_downloader_bridge.py`. | No native graphical coverage is implied. |
| Tools | The earlier local integrated and standalone Windows installs used the pinned extractor `2026.12.07.232651`. `tests/test_downloader_update.py` covers bounded checks, invalid hashes, contention, cancellation and rollback. | Live authenticated downloads and a platform-specific Linux dependency audit need separate coverage. |
| Auth | The earlier attempt at an unauthenticated live test met provider sign-in or availability restrictions. | Use an authorized test playlist and explicit browser-profile consent for the authenticated matrix. |
| Desktop | Cross-platform installation, audio and host controls need a suitable native desktop and authorized test account where required. | Never infer these outcomes from a static UI route, executable build or headless test. |
| Linux | Historical x64 development backend cross-build and earlier CI checks succeeded. The baseline installer deploys backend files only. | Clean graphical distro installation, Linux audio, D-Bus behavior, Spotify desktop and authenticated downloader need native coverage. |
| Measurements | A historical Windows five-second comparison using a generated library measured private memory at 67.9 to 68.6 MiB idle and 69.7 to 70.5 MiB during muted playback between rebuilt v1 and development backends. | One short sample. No conclusion about full-app or sustained resource reduction. |

## Recent evidence protocol

Append a row whenever a check changes status. Use the exact tested source revision or artifact digest. Record platform, host install type, Spotify and Spicetify versions, filename or test command, individual acceptance result and remaining limitation. Store generated inputs and privacy-reviewed outputs in the repo only when they are appropriate for public distribution. Preserve previous evidence when retesting.

| Revision and build | Feature IDs | Platform and host | Test and result | Remaining limitation |
| --- | --- | --- | --- | --- |
| `df1059a` intake | B01, B02, B11, M21, PF07 | Windows development machine using the Node frontend harness | Transport passed all eight tests. | Mode, real input devices and graphical behavior remain open. |
| Windows fixture ZIP `ee8676f731d17a5ba282b14180c990253a9140e5e90fbd3f793fcdec2f8202b1` | S11, S12, T01–T02, T15–T17, IW10–IW11, IW23–IW27, IW36–IW39 | Windows 11 Pro, isolated signed Win32 Spotify `1.3.12.2781`, Spicetify `2.46.7`, Marketplace `1.0.12` | `Test-PreviewInstall.ps1` installed both routes and the Marketplace extension. StarryNight preserved existing files. Marketplace preset repaired an intentionally missing stylesheet. Original cleared the settings. Removal retained Marketplace and removed SpotLabs registration. | The isolated profile uses the development computer. Graphical use of Marketplace and its third-party themes, extensions and snippets remains open. |
| v26.12.8 native backend checkpoint | P30 and queue regression | Windows development machine, generated audio and WASAPI | Native tests passed Shared, Exclusive, device fallback, and transport. The queue test verified that the next unavailable file is skipped with each repeat mode. The 24-bit 96 kHz fixture decoded to an identical PCM hash. | The next entry is still loaded after an EOF event is observed. A prefetched queue and measured gapless device output remain open. |
| v26.12.8 frontend checkpoint | B01, B02, B11, B19, T25, PF07 | Node frontend test harness on Windows | All nine tests passed. The added test verified the OS reduced-motion default, saved preference, and pause/resume behavior on visibility changes. | Real Spotify rendering and CPU/GPU effects remain open. |
| v26.12.8 downloader checkpoint | DG16, DG33–DG36, DG41 | Windows compiled bridge and generated media | IPC fixture exercised queue labels, scoped verification, unauthorized-request rejection and history cleanup retaining audio. Generated audio preserved Opus/AAC packets, including artwork repair. Update fixture tested metadata-only availability and verified rollback. | Signed-in playlist and interactive Spotify acceptance remain open. |
| v26.12.8 downloader tracking import | DI04, DI15–DI18 | Windows compiled bridge with generated audio and a temporary standalone database with an active WAL | Import used a private snapshot, copied eligible tracking rows, skipped invalid or duplicate records, backed up SpotLabs state, and preserved the source database, its journal, and audio bytes. | This is an explicit migration for a shared saves folder. The two apps can still maintain separate queues and private settings. |
| Linux fixture archive `0d370cfab7ee2735253791bd090191e152eef0511350f8e5f3f996d486046fba` | LX12, LX14–LX15, Linux package and maintenance | Debian 13 x86-64 guest, private XDG and D-Bus session | Nonroot install, reapply, rollback, authenticated IPC, worker startup, FLAC to ALSA null, MPRIS playback state, JPEG artwork and D-Bus pause passed. User service enable, readiness, and removal preserved state and media. | Physical audio, desktop media keys, other distributions, and account-dependent UI remain open. |
| Signed Spotify Linux package `1:1.3.4.258.gc60b10b0946a` | S11, S22, Linux host verification | Debian 13 guest, Spotify's signed APT repository, Spicetify `2.46.7`, Marketplace `1.0.12` | Both routes registered in a user-private copy. Genuine Spotify opened an unauthenticated X11 window. APT package integrity remained unchanged. | The experimental installer remains backend-only. An approved Linux Spotify installation and both modes remain open. |
| v26.12.8 packaging checkpoint | Publication privacy and artifact verification | Local Windows and Linux archives | The verifier matched artifact sizes and digests, checked required source files, and rejected preview promotion to stable. The tracked-history filename and known-secret-signature scans found no matches. `actionlint` validated both workflows. | The scans are targeted. Complete the privacy and licensing review of the exact public revision and any new screenshots before publication. |
| Completion pass | Playback recovery and audio inspection | Windows 11 development host, generated library | `Test-Backend.ps1` stopped the backend immediately after a paused seek. The restarted service kept the track, timestamp, queue order, context, repeat, shuffle, volume and mute. Playback resumed only after an explicit command. Source PCM hash, decoded PCM diagnostics, WASAPI Shared, Exclusive and output fallback passed. | Full graphical Spotify session recovery and hardware output error scenarios still need coverage. |
| Completion pass | P30, native gapless transitions | Windows WASAPI and Debian 13 ALSA capture | Windows navigated two native transitions after reordering the prepared queue while paused. Debian captured 352,800 consecutive 44.1 kHz stereo frames exactly matching the fixture across a track boundary. Queue, current track and history followed the native track entries. | The opt-in targets compatible consecutive tracks. Unprioritized shuffle and Repeat One use the original playback path. Physical Windows output and mixed formats remain unmeasured. |
| Completion pass | Offline Local playback | Debian 13 guest, network namespace with only the loopback interface | The packaged backend passed indexing, artwork retrieval, native playback, automatic queue progression, capture of a continuous track boundary, and MPRIS control with no external network interface. | Spotify Desktop's own offline startup and Local screen behavior remain unverified. |
| Completion pass | Metadata, embedded artwork and automatic indexing | Authenticated Windows bridge with generated files | Verified all eight editable tags in FLAC, MP3, M4A, Ogg Opus and Ogg Vorbis. Original audio packet hashes survived. Existing Ogg artwork survived tag edits. FLAC, MP3 and M4A accepted new embedded covers and replacements, and rejected invalid file uploads without changing the audio files. | Artwork replacement for Ogg and batch metadata editing remain open. |
| Completion pass | Installed version detection and read-only update discovery | Signed Windows Spotify and simulated GitHub API responses | Installed Spotify reported x64 Win32 `1.3.12.2781` with a valid Spotify AB signature. The official installer download was a signed 1,037,800-byte executable reporting the `1.3.12.2781` build family. Release lookup checked date tags, same-version preview transitions, platform asset names and absent stable releases. GitHub returned 404 for the current public stable-release endpoint. | No exact, trusted old package was verified for a managed downgrade. Automatic update installation, publisher signing-key provisioning, and safe version locking remain open. |
| Consolidation working tree | P20–P22, LIB08, LIB10 | Windows Go backend with generated file fixtures | `TestNextDiscardsUnavailableIndexedTracks` reproduced the failure with repeat Off, One and All. All three passed after the fix, as did `go test -count=1 ./...`. | The regression exercises the interval before filesystem reconciliation and verifies persisted queue state. Native output timing remains a separate check. |
| Consolidation working tree | AU01–AU11, AU24, AD01–AD02, AD15, P01–P08, P11, P13, P20, LIB03–LIB09, LIB28, ART01, ART06, ART08 | Windows development machine using a freshly compiled backend and generated media | `tests/Test-Backend.ps1` passed. The 24-bit/96 kHz FLAC decoded fixture matched its reference across 2,112,000 samples per channel. The test exercised manual transport, repeat-one and shuffle state, watched library changes, actual WASAPI Shared and Exclusive, and output fallback. | The device negotiated 48 kHz float in Shared and 44.1 kHz signed 16-bit in the Exclusive case. The reference comparison precedes hardware output, and no Spotify host UI or gapless waveform was measured. |
| Consolidation working tree | DL07–DL08, DL11, DL25, DL39, DL46–DL50, DL61, DL75, DL84–DL86, DG16–DG18, DG33–DG37, DU09, DU11–DU14 | Windows with generated media, synthetic Firefox profiles and isolated runtime fixtures | The fresh compiled bridge fixture verified authorized IPC, queue titles, scoped verification and clearing completed history while retaining partial entries. Generated downloader acceptance verified Opus and AAC packet preservation, native artwork repair, profile-discovery fixture layouts and recovery when a destination filesystem rejects links. The updater fixture verified an availability check without asset fetch, digest rejection and rollback. | No real Firefox data or authenticated live download was used. The simulated unsupported-link result is separate from native Linux end-to-end verification. |
| Consolidation working tree | LX01–LX03, LX05, LX11–LX12, LX14–LX18, LX28, LX33–LX34, LX36–LX39, LX41, LX43–LX45, IL01–IL09, IL13, IL15–IL18, IL21–IL25 | Debian 13 x86-64 QEMU fixture with system libmpv 0.40.0, isolated D-Bus and generated FLAC | `tests/test_linux_bundle.py` exercised nonroot XDG setup, same-version reapplication, simulated upgrade and rollback, authenticated readiness and status, actual ALSA null-device playback, MPRIS transport and artwork, and state-preserving removal. A separate systemd-user run checked service registration and live readiness. Signed Spotify package `1:1.3.4.258.gc60b10b0946a`, Spicetify 2.46.7 and Marketplace 1.0.12 registered both routes in a private copy. The patched host opened an X11 window in Xvfb. | No signed-in graphical playback, physical audio output, PipeWire, detailed Marketplace actions or CachyOS verification. The graphical Linux integration remains experimental. [Linux details](LINUX.md) |

### Gapless status

P30 remains partial. The native queue prefetches the next compatible ordered track, and an ALSA capture matched the fixture across the boundary. Unprioritized shuffle, Repeat One, physical Windows output and mixed formats have separate acceptance checks. [mpv gapless and playlist documentation](https://mpv.io/manual/master/)

### Part 1 maintenance and desktop checks

| Feature IDs | New evidence | Remaining work |
| --- | --- | --- |
| V06–V10, V13–V17, V32–V33 | The official Windows preview bootstrap passed the exact x64 version and Spotify AB signature check. Windows filesystem fixtures exercised successful replacement, failed validation and explicit rollback, preserving preferences and media. Linux validates native APT package names, versions, architectures and pinned SHA-256 digests. | A genuine older signed Windows installer for a real downgrade and Linux stable approval are still unavailable. |
| V24–V31 | The Windows Spotify update hold is reversible for the signed per-user install with the verified staging layout. The isolated ACL fixture denied new writes, overwrites and folder replacement, then verified sibling writes and unlock. Debian APT detects and removes only the SpotLabs-owned Spotify hold. Pacman reports existing `IgnorePkg` policy without editing the machine-wide pacman configuration. | Test the Windows hold against an actual offered Spotify update. On Arch/CachyOS, system-wide `IgnorePkg` changes remain administrator-managed; Spotify install/upgrade/rollback is available only for an exact approved signed package. Flatpak remains unsupported. |
| V39–V40, V44–V48, V50–V54, LX42, IL20 | Go fixtures rejected altered signatures, wrong digests, missing keys, incompatible hosts and downgrades. The Windows CLI verified a signed EXE fixture and rejected its altered manifest. Windows recovery-journal fixtures passed. A signed Linux fixture installed an update using the packaged launcher, passed authenticated audio readiness, recovered from a later signed update with a failing health check, and rolled back manually. | A full Windows signed update through Inno Setup and production key provisioning remain open. Update installation and rollback run through maintenance commands. |
| LX17–LX18, LX40, IL05–IL07, IL19 | The packaged Linux tool attached both routes to a verified private Spotify DEB on Debian, registered a desktop entry, opened the patched Spotify window with X11 under Xvfb, detached the entry, and left distribution Spotify files unchanged. | Signed-in mode switches, Marketplace theme behavior, Wayland, Arch/CachyOS, Flatpak and native distro packages remain open. |

Control Centre now reads backend, library and downloader status and authenticated update history. Its maintenance and update buttons invoke the platform maintenance commands. Downloader destinations, downloader settings and all twelve registered downloader operations have graphical routes. Track signed-in provider behavior and physical desktop checks separately in the [manual acceptance checklist](MANUAL-ACCEPTANCE.md).

### Closure pass after `80363c6`

| Area | Implemented and checked locally | Remaining evidence or implementation |
| --- | --- | --- |
| Downloads and destinations | Downloads selects the configured folder, a library root, an existing playlist, or a new playlist folder. Queue records preserve the choice across pause and resume. Fixtures exercised new and existing playlist placement, safe path boundaries, persistence, settings and Firefox reset. Quality selection, optional per-track bandwidth, worker and fragment limits are applied by the worker. The Windows terminal downloader can explicitly select the installed SpotLabs profile, including its authoritative queue and database. | Sign-in and real provider behavior still require the authorized account test. Independent profiles retain separate data. Use tracking import to copy eligible records between them. |
| Graphical maintenance | Control Centre dispatches a fixed set of actions to the native maintenance commands. Native confirmation is required for changes. Windows and Linux offer repair, updates, recovery, rollback, log access and index rebuild. | The full signed Windows installer transaction and interactive desktop acceptance remain open. A production updater needs the publisher's trust key. |
| Windows update hold | The isolated staging fixture denied creating, overwriting and renaming update files or folders. Sibling cache writes and unlock passed. | Verify a genuine offered Spotify update in the supported per-user desktop layout. Store-managed and custom layouts are excluded. |
| Arch and CachyOS | Added private vendor extraction through libarchive and native pacman management. Real pacman installed, upgraded and rolled back locally signed Spotify-named fixtures in an isolated root without changing the guest's system packages. | A genuine approved Arch Spotify package, an actual Arch or CachyOS desktop run and native system configuration for pacman holds are separate. |
| Playback UI and audio | Frontend regressions cover stale playback updates, seek and volume independence, and automatic animation suspension when hidden. Backend fixtures cover queue handling and embedded and sidecar lyrics. Mini-player and fullscreen controls and layouts are implemented. | Actual Spotify taskbar and SMTC, mini-player and fullscreen rendering, live lyrics-provider behavior, and physical audio remain desktop acceptance items. Whole-desktop performance improvement is not established. |
| Library and metadata | Local Home shows favourite albums and artists and recommends existing local playlists based on plays and track favourites. Recent additions are available as a Smart Playlist rule. Generated files verified artwork replacement across FLAC, MP3, M4A, Ogg Opus and Ogg Vorbis while preserving encoded audio. | Verify the new controls and recommendations inside Spotify with a populated library. |
| Appearance and settings | Control Centre offers gapless directly, local panel opacity, bounded artwork caching and native appearance selection. Linux can attach the pinned StarryNight files in the private profile and preserves the managed preset on reattach. Both platforms expose their build and pinned Marketplace version when available. | Confirm appearance across signed-in desktops and third-party themes. |

| Downloader register IDs | Graphical route | Worker operation | Automated coverage |
| --- | --- | --- | --- |
| DL01–DL02 | Playlist URL entry and **Download**; accepts one or multiple URLs. | `download` | UI route assertion; generated destination, placement and bridge fixtures. |
| DL03 | **Resume** saved queue or selected playlist. | `resume` | UI route assertion; queue persistence fixture. |
| DL04 | **Retry failed tracks**. | `retry` | UI route assertion; downloader workflow and recovery fixtures. |
| DL05 | **Sync playlist** for new or missing tracks. | `sync` | UI route assertion; worker operation validation. |
| DL06 | **Check quality upgrades**. | `upgrade` | UI route assertion; source ranking and upgrade guard fixtures. |
| DL07 | **Verify files** with optional tracked-playlist scope. | `verify` | UI route assertion; authenticated bridge and scoped verification fixture. |
| DL08 | **Repair artwork**. | `repair-artwork` | UI route assertion; generated artwork repair fixture. |
| DL09 | **Open logs**. | `open-logs` | UI route assertion; native folder opener. |
| DL10 | Detect Firefox profiles, explicitly grant session access, then **Check sign-in** or use the profile for an operation. | `profiles`, `auth`, profile-scoped worker calls | UI route assertion; consent and unauthenticated challenge fixtures. Real signed-in provider behavior remains manual. |
| DL11 | **Check for downloader updates**, **Update downloader tools**, and restore the previous verified tools when available. Linux directs dependency updates to its native package manager. | `check-updates`, `update`, `rollback-update` | UI route assertion; updater digest, failure and rollback fixtures. |
| DL12 | **Check dependency versions** and show installed components and free disk space. | `diagnostics` | UI route assertion; bridge diagnostics fixture. |

The UI sends downloader requests through the authenticated bridge. The bridge starts the shared Python worker, streams progress and terminal events, and forwards pause/cancel signals. `tests/test_downloader_ui.py` checks all twelve register routes plus progress, cancellation, multi-playlist input, settings and destination controls. This source-level route check does not claim a signed-in provider run.

The playlist and album editor can save shared tags for up to 50 supported files and retry failures independently. Each file uses the existing backup and audio preservation checks. Desktop acceptance for the batch editor remains open.

### Historical playback fixes and verification boundary

| Area | Current evidence | Manual confirmation still needed |
| --- | --- | --- |
| Playback controls | The 11-test frontend transport suite checks command ordering, stale poll protection, playback clock updates, seek and volume routing, and independent track and collection durations. Backend Go tests cover queue and playback state. | Run the controls in both actual Spotify surfaces, including Windows media keys, taskbar and SMTC. |
| Lyrics | Go fixtures verify embedded timed lyrics, embedded plain-text fallback, and a local sidecar. The authenticated lyrics route and UI are present. | Confirm live provider responses, rate limits and display inside the signed-in Spotify renderer. |
| Mini-player and fullscreen | Both views and their shared playback-state bindings are present in the frontend and stylesheet. | Verify rendering, resizing and transport synchronization in Spotify Desktop. |
| Animation suspension | The frontend test verifies the saved decoration preference, document visibility suspension and reduced-motion changes. | Measure whole-desktop CPU and GPU impact on a live Spotify host; no performance gain is claimed from the unit test. |
| Performance | The scoped backend comparison and its limitations are recorded in the performance section below. | Full Spotify process-group, downloader, foreground/background, GPU, long-run and large-library measurements remain manual. |

The remaining release limitations are genuine external or native-host checks: production update signing keys, an approved current Spotify Linux package, a verified catalogue of third-party extension conflicts, Arch/CachyOS hardware/desktop verification, signed-in provider behavior, physical output measurement, and interactive Spotify rendering. The supported Windows update hold is scoped to its verified per-user layout. Pacman status is read-only so SpotLabs does not rewrite system-wide package policy. These are not represented as passed installation or graphical acceptance tests.

### Final Part 1 static audit

The closure regression run passed `go test ./...` from `backend`, all 10 Python unit tests, `packaging/Test-Source.ps1` including all 11 frontend transport tests, `tests/Test-VersionMaintenance.ps1`, `tests/Test-PreviewPolicy.ps1`, and `tests/Test-Startup.ps1` against the compiled Windows bundle. The Go vet scan still exits with seven `possible misuse of unsafe.Pointer` diagnostics at `backend/mpv_common.go:53,84,89` and `backend/mpv_windows.go:122,159,165,169`. Those conversions read libmpv-owned string, `mpv_node`, and event memory across the `syscall.Proc.Call` boundary; the callers copy data before `mpv_free`, `mpv_free_node_contents`, or the next `mpv_wait_event`. Comments now record these borrowed-pointer lifetimes. The diagnostics were not suppressed. Linux package compilation and archive inspection are performed during the final package build; physical output remains in the manual checklist.

## Release matrix

Run these process and integration checks in addition to the per-feature acceptance conditions. Each line is separately tracked. `Open` means the complete check still needs release-candidate evidence. `Baseline` means the earlier evidence establishes part of the requirement and must be repeated on the candidate. Stable designation remains gated until its release prerequisites are met; this v26.12.8 prerelease publishes the work with the open checks clearly recorded.

### §48 Quarterly release policy

| Check | Area | Acceptance | Status |
| --- | --- | --- | --- |
| R48.01 | General | Identify the latest suitable Spotify build. | Baseline |
| R48.02 | General | Identify a matching verified Spicetify release. | Baseline |
| R48.03 | General | Review Marketplace and theme compatibility. | Baseline |
| R48.04 | General | Update compatibility adapters. | Baseline |
| R48.05 | General | Review independent dependencies. | Baseline |
| R48.06 | General | Run the complete affected regression matrix. | Baseline |
| R48.07 | General | Verify installation. | Baseline |
| R48.08 | General | Update the approved compatibility manifest. | Baseline |
| R48.09 | General | Build verified Windows and Linux packages. | Baseline |
| R48.10 | General | Publish the new date-based SpotLabs release. | Baseline |

### §53 Investigate the original installer failure

| Check | Area | Acceptance | Status |
| --- | --- | --- | --- |
| R53.01 | General | Dynamically assigned loopback ports. | Baseline |
| R53.02 | General | Backend startup under the installing user. | Baseline |
| R53.03 | General | Process identity verification. | Baseline |
| R53.04 | General | Audio readiness. | Baseline |
| R53.05 | General | Native dependency validation. | Baseline |
| R53.06 | General | Configuration validation. | Baseline |
| R53.07 | General | Port-conflict handling. | Baseline |
| R53.08 | General | Duplicate-process prevention. | Baseline |
| R53.09 | General | Native DLL loading. | Baseline |
| R53.10 | General | Shared-library loading on Linux. | Baseline |
| R53.11 | General | Missing transitive dependencies. | Baseline |
| R53.12 | General | Architecture mismatches. | Baseline |
| R53.13 | General | Incorrect working directories. | Baseline |
| R53.14 | General | Hardcoded usernames. | Baseline |
| R53.15 | General | Hardcoded paths. | Baseline |
| R53.16 | General | Development-only PATH dependencies. | Baseline |
| R53.17 | General | Startup sequencing. | Baseline |
| R53.18 | General | IPC authentication. | Baseline |
| R53.19 | General | Process exit codes. | Baseline |
| R53.20 | General | Backend readiness. | Baseline |
| R53.21 | General | Partial installations. | Baseline |
| R53.22 | General | Incorrect packaged executables. | Baseline |

### §56 Upgrade, migration, repair and uninstallation

| Check | Area | Acceptance | Status |
| --- | --- | --- | --- |
| R56.01 | General | Original music. | Baseline |
| R56.02 | General | Existing playlist folders. | Baseline |
| R56.03 | General | Playlist covers. | Baseline |
| R56.04 | General | Embedded artwork. | Baseline |
| R56.05 | General | Favourites. | Baseline |
| R56.06 | General | Listening history. | Baseline |
| R56.07 | General | Existing queue where practical. | Baseline |
| R56.08 | General | Existing playback preferences. | Baseline |
| R56.09 | General | Appearance preferences. | Baseline |
| R56.10 | General | Downloader settings. | Baseline |
| R56.11 | General | Completed downloads. | Baseline |
| R56.12 | General | Recoverable partial downloads. | Baseline |
| R56.13 | General | Downloader database. | Baseline |
| R56.14 | General | Smart playlists. | Baseline |
| R56.15 | General | Portable settings. | Baseline |
| R56.16 | General | Remove project-owned integration. | Baseline |
| R56.17 | General | Stop project-owned background processes. | Baseline |
| R56.18 | General | Remove project-owned startup entries. | Baseline |
| R56.19 | General | Remove project-owned shortcuts. | Baseline |
| R56.20 | General | Restore compatible Spotify resources. | Baseline |
| R56.21 | General | Restore normal Spotify updates. | Baseline |
| R56.22 | General | Remove optional version locks. | Baseline |
| R56.23 | General | Preserve music. | Baseline |
| R56.24 | General | Preserve unrelated user customisations where practical. | Baseline |
| R56.25 | General | Offer explicit choices concerning removal of generated settings. | Baseline |

### §57 Inspect the entire codebase

| Check | Area | Acceptance | Status |
| --- | --- | --- | --- |
| R57.01 | General | Go backend. | Open |
| R57.02 | General | JavaScript frontend. | Open |
| R57.03 | General | CSS. | Open |
| R57.04 | General | Python downloader. | Open |
| R57.05 | General | Spotify adapters. | Open |
| R57.06 | General | Windows adapters. | Open |
| R57.07 | General | Linux adapters. | Open |
| R57.08 | General | Playback. | Open |
| R57.09 | General | Library indexing. | Open |
| R57.10 | General | Metadata. | Open |
| R57.11 | General | Artwork. | Open |
| R57.12 | General | Lyrics. | Open |
| R57.13 | General | Queue. | Open |
| R57.14 | General | History. | Open |
| R57.15 | General | Statistics. | Open |
| R57.16 | General | Smart playlists. | Open |
| R57.17 | General | Settings. | Open |
| R57.18 | General | Authentication. | Open |
| R57.19 | General | IPC. | Open |
| R57.20 | General | Process management. | Open |
| R57.21 | General | Installer. | Open |
| R57.22 | General | Launcher. | Open |
| R57.23 | General | Updates. | Open |
| R57.24 | General | Repair. | Open |
| R57.25 | General | Rollback. | Open |
| R57.26 | General | Migration. | Open |
| R57.27 | General | Uninstallation. | Open |
| R57.28 | General | Tests. | Open |
| R57.29 | General | GitHub Actions. | Open |
| R57.30 | General | Race conditions. | Open |
| R57.31 | General | Deadlocks. | Open |
| R57.32 | General | Resource leaks. | Open |
| R57.33 | General | Incorrect error handling. | Open |
| R57.34 | General | Duplicate processes. | Open |
| R57.35 | General | Duplicate event handlers. | Open |
| R57.36 | General | Stale subscriptions. | Open |
| R57.37 | General | Unreleased resources. | Open |
| R57.38 | General | Unsafe filesystem operations. | Open |
| R57.39 | General | Unbounded caches. | Open |
| R57.40 | General | Incorrect cancellation. | Open |
| R57.41 | General | Incomplete writes. | Open |
| R57.42 | General | State corruption. | Open |
| R57.43 | General | Invalid assumptions. | Open |
| R57.44 | General | Machine-specific paths. | Open |
| R57.45 | General | Dependency conflicts. | Open |
| R57.46 | General | Security defects. | Open |

### §58 Security requirements

| Check | Area | Acceptance | Status |
| --- | --- | --- | --- |
| R58.01 | General | Authenticated local IPC. | Open |
| R58.02 | General | Unique per-installation credentials. | Open |
| R58.03 | General | Appropriate loopback binding. | Open |
| R58.04 | General | Process identity checks. | Open |
| R58.05 | General | Origin validation where applicable. | Open |
| R58.06 | General | Input validation. | Open |
| R58.07 | General | Allowed-operation validation. | Open |
| R58.08 | General | Safe filesystem access. | Open |
| R58.09 | General | Safe process argument handling. | Open |
| R58.10 | General | Secure archive extraction. | Open |
| R58.11 | General | Download-integrity verification. | Open |
| R58.12 | General | Update authenticity verification. | Open |
| R58.13 | General | Safe configuration permissions. | Open |
| R58.14 | General | Secret redaction. | Open |
| R58.15 | General | Safe browser-authentication handling. | Open |
| R58.16 | General | Safe metadata modifications. | Open |
| R58.17 | General | Recovery after failed writes. | Open |

### §59 Critical publication privacy audit

| Check | Area | Acceptance | Status |
| --- | --- | --- | --- |
| R59.01 | General | downloader/backups/ | Open |
| R59.02 | General | downloader/bin/ | Open |
| R59.03 | General | downloader/cache/ | Open |
| R59.04 | General | downloader/config/ | Open |
| R59.05 | General | downloader/logs/ | Open |
| R59.06 | General | downloader/state/ | Open |
| R59.07 | General | downloader/temp/ | Open |
| R59.08 | General | Browser cookies. | Open |
| R59.09 | General | Browser credentials. | Open |
| R59.10 | General | Authentication tokens. | Open |
| R59.11 | General | Personal browser-profile paths. | Open |
| R59.12 | General | IPC secrets. | Open |
| R59.13 | General | API keys. | Open |
| R59.14 | General | Private playlists. | Open |
| R59.15 | General | Download history. | Open |
| R59.16 | General | Personal settings. | Open |
| R59.17 | General | Private databases. | Open |
| R59.18 | General | Personal music. | Open |
| R59.19 | General | Temporary downloads. | Open |
| R59.20 | General | Session logs. | Open |
| R59.21 | General | Private backups. | Open |
| R59.22 | General | Development caches. | Open |
| R59.23 | General | Unauthorised binaries. | Open |

### §60 Mandatory feature-by-feature testing

| Check | Area | Acceptance | Status |
| --- | --- | --- | --- |
| R60.01 | General | Locate its implementation. | Baseline |
| R60.02 | General | Determine whether it already exists. | Baseline |
| R60.03 | General | Determine whether it works. | Baseline |
| R60.04 | General | Run an appropriate acceptance test. | Baseline |
| R60.05 | General | Record the result. | Baseline |
| R60.06 | General | Investigate failures. | Baseline |
| R60.07 | General | Fix the root cause. | Baseline |
| R60.08 | General | Repeat the affected test. | Baseline |
| R60.09 | General | Record final evidence. | Baseline |
| R60.10 | General | Verify related regression risks. | Baseline |

### §61 Test matrix

| Check | Area | Acceptance | Status |
| --- | --- | --- | --- |
| R61.01 | Native audio | Every advertised audio format. | Open |
| R61.02 | Native audio | Different sample rates. | Open |
| R61.03 | Native audio | Different meaningful source bit depths. | Open |
| R61.04 | Native audio | Shared and Exclusive output. | Open |
| R61.05 | Native audio | Audio-device changes. | Open |
| R61.06 | Native audio | Invalid audio files. | Open |
| R61.07 | Native audio | Encoded audio preservation. | Open |
| R61.08 | Native audio | Decoded PCM correctness. | Open |
| R61.09 | Native audio | Gapless playback. | Open |
| R61.10 | Native audio | Actual quality reporting. | Open |
| R61.11 | Playback | All playback controls independently. | Open |
| R61.12 | Playback | Rapid repeated commands. | Open |
| R61.13 | Playback | Volume and seek separation. | Open |
| R61.14 | Playback | Mode switching. | Open |
| R61.15 | Playback | Queue progression. | Open |
| R61.16 | Playback | Queue reordering. | Open |
| R61.17 | Playback | Playback recovery. | Open |
| R61.18 | Playback | Mini-player synchronization. | Open |
| R61.19 | Playback | System media synchronization. | Open |
| R61.20 | Library | Every filesystem change type. | Open |
| R61.21 | Library | Nested folders. | Open |
| R61.22 | Library | Multiple roots. | Open |
| R61.23 | Library | Duplicate paths. | Open |
| R61.24 | Library | Identical playlist names. | Open |
| R61.25 | Library | Large libraries. | Open |
| R61.26 | Library | Unicode filenames. | Open |
| R61.27 | Library | Missing metadata. | Open |
| R61.28 | Library | Artwork changes. | Open |
| R61.29 | Library | Disconnected drives. | Open |
| R61.30 | Library | Metadata editing. | Open |
| R61.31 | Library | Smart playlists. | Open |
| R61.32 | Library | History and statistics. | Open |
| R61.33 | Downloader | All twelve original operations. | Open |
| R61.34 | Downloader | GUI integration. | Open |
| R61.35 | Downloader | Playlist identification. | Open |
| R61.36 | Downloader | Duplicate handling. | Open |
| R61.37 | Downloader | Format ranking. | Open |
| R61.38 | Downloader | Opus preservation. | Open |
| R61.39 | Downloader | AAC preservation. | Open |
| R61.40 | Downloader | Metadata. | Open |
| R61.41 | Downloader | Artwork. | Open |
| R61.42 | Downloader | FFprobe verification. | Open |
| R61.43 | Downloader | Recovery. | Open |
| R61.44 | Downloader | Pause and resume. | Open |
| R61.45 | Downloader | Queue persistence. | Open |
| R61.46 | Downloader | Failed-track retries. | Open |
| R61.47 | Downloader | Quality upgrades. | Open |
| R61.48 | Downloader | Safe replacement. | Open |
| R61.49 | Downloader | Dependency updates. | Open |
| R61.50 | Downloader | Dependency rollback. | Open |
| R61.51 | Downloader | Disk-space behaviour. | Open |
| R61.52 | Downloader | Automatic library imports. | Open |
| R61.53 | Downloader | Windows portability. | Open |
| R61.54 | Downloader | Linux portability. | Open |
| R61.55 | Interface | Spicetify. | Open |
| R61.56 | Interface | Marketplace. | Open |
| R61.57 | Interface | StarryNight. | Open |
| R61.58 | Interface | Original appearance. | Open |
| R61.59 | Interface | Preserved user appearance. | Open |
| R61.60 | Interface | Local Home. | Open |
| R61.61 | Interface | Online Home. | Open |
| R61.62 | Interface | Artist pages. | Open |
| R61.63 | Interface | Album pages. | Open |
| R61.64 | Interface | Search. | Open |
| R61.65 | Interface | Navigation. | Open |
| R61.66 | Interface | Sidebar. | Open |
| R61.67 | Interface | Quick Access. | Open |
| R61.68 | Interface | Playlist pages. | Open |
| R61.69 | Interface | Every track-row interaction. | Open |
| R61.70 | Interface | Menus. | Open |
| R61.71 | Interface | Dropdowns. | Open |
| R61.72 | Interface | Settings. | Open |
| R61.73 | Interface | Downloads. | Open |
| R61.74 | Interface | Lyrics. | Open |
| R61.75 | Interface | Mini-player. | Open |
| R61.76 | Interface | Fullscreen. | Open |
| R61.77 | Interface | Window resizing. | Open |
| R61.78 | Interface | Keyboard interactions. | Open |
| R61.79 | Performance | Stock Spotify baseline where available. | Open |
| R61.80 | Performance | Cold startup. | Open |
| R61.81 | Performance | Idle memory. | Open |
| R61.82 | Performance | Active playback memory. | Open |
| R61.83 | Performance | Backend memory. | Open |
| R61.84 | Performance | Idle downloader memory. | Open |
| R61.85 | Performance | Active downloading memory. | Open |
| R61.86 | Performance | Large-library browsing. | Open |
| R61.87 | Performance | Repeated navigation. | Open |
| R61.88 | Performance | Repeated mode switching. | Open |
| R61.89 | Performance | Extended playback. | Open |
| R61.90 | Performance | Background CPU. | Open |
| R61.91 | Performance | Foreground CPU. | Open |
| R61.92 | Performance | GPU usage where measurable. | Open |
| R61.93 | Performance | Minimise and restore behaviour. | Open |
| R61.94 | Performance | Animation suspension. | Open |

### §62 Genuine clean installation tests

| Check | Area | Acceptance | Status |
| --- | --- | --- | --- |
| R62.01 | Windows | Fresh Spotify installation. | Open |
| R62.02 | Windows | Spotify without Spicetify. | Open |
| R62.03 | Windows | Spotify without SpotLabs. | Open |
| R62.04 | Windows | Clean SpotLabs installation. | Open |
| R62.05 | Windows | Different Windows username. | Open |
| R62.06 | Windows | Spaces and Unicode paths. | Open |
| R62.07 | Windows | Custom music folders. | Open |
| R62.08 | Windows | New downloader setup. | Open |
| R62.09 | Windows | Upgrade from v1. | Open |
| R62.10 | Windows | Recovery from a previously failed installation. | Open |
| R62.11 | Windows | Missing native dependency. | Open |
| R62.12 | Windows | Port conflict. | Open |
| R62.13 | Windows | Invalid configuration. | Open |
| R62.14 | Windows | Interrupted installation. | Open |
| R62.15 | Windows | Managed Spotify upgrade. | Open |
| R62.16 | Windows | Managed Spotify downgrade where safely available. | Open |
| R62.17 | Windows | Version locking. | Open |
| R62.18 | Windows | Repair. | Open |
| R62.19 | Windows | Rollback. | Open |
| R62.20 | Windows | Uninstallation. | Open |
| R62.21 | Windows | Reinstallation. | Open |
| R62.22 | Linux | Installation. | Open |
| R62.23 | Linux | Genuine Spotify launch. | Open |
| R62.24 | Linux | Spicetify. | Open |
| R62.25 | Linux | Marketplace. | Open |
| R62.26 | Linux | Local playback. | Open |
| R62.27 | Linux | Linux audio output. | Open |
| R62.28 | Linux | Online Mode where authenticated. | Open |
| R62.29 | Linux | MPRIS. | Open |
| R62.30 | Linux | Downloader. | Open |
| R62.31 | Linux | Metadata. | Open |
| R62.32 | Linux | Multiple library roots. | Open |
| R62.33 | Linux | Themes. | Open |
| R62.34 | Linux | Control Centre. | Open |
| R62.35 | Linux | Repair. | Open |
| R62.36 | Linux | Uninstallation. | Open |

### §63 Final integrated regression pass

| Check | Area | Acceptance | Status |
| --- | --- | --- | --- |
| R63.01 | General | Playing music while downloading. | Open |
| R63.02 | General | Downloading while minimised. | Open |
| R63.03 | General | Switching modes while downloads continue. | Open |
| R63.04 | General | Editing metadata while the library is being monitored. | Open |
| R63.05 | General | Changing audio devices while playing music. | Open |
| R63.06 | General | Opening and closing the mini-player repeatedly. | Open |
| R63.07 | General | Switching appearance presets. | Open |
| R63.08 | General | Using Marketplace alongside SpotLabs. | Open |
| R63.09 | General | Updating components while preserving existing data. | Open |
| R63.10 | General | Restarting the application during interrupted work. | Open |
| R63.11 | General | Reconnecting an external music drive. | Open |
| R63.12 | General | Switching between multiple large playlists. | Open |
| R63.13 | General | Repairing an installation containing existing user data. | Open |

### §65 Production build requirements

| Check | Area | Acceptance | Status |
| --- | --- | --- | --- |
| R65.01 | General | Preserve all relevant work. | Baseline |
| R65.02 | General | Review local and remote Git state. | Baseline |
| R65.03 | General | Identify the exact release source revision. | Baseline |
| R65.04 | General | Verify dependency manifests. | Baseline |
| R65.05 | General | Remove stale generated outputs safely. | Baseline |
| R65.06 | General | Run source validation. | Baseline |
| R65.07 | General | Run automated tests. | Baseline |
| R65.08 | General | Compile the Windows Go backend. | Baseline |
| R65.09 | General | Compile the Linux Go backend. | Baseline |
| R65.10 | General | Prepare the latest frontend. | Baseline |
| R65.11 | General | Prepare the latest Python downloader. | Baseline |
| R65.12 | General | Prepare verified runtime dependencies. | Baseline |
| R65.13 | General | Prepare appearance resources. | Baseline |
| R65.14 | General | Build Windows installer. | Baseline |
| R65.15 | General | Build Windows alternative package. | Baseline |
| R65.16 | General | Build Linux installation bundle. | Baseline |
| R65.17 | General | Build additional verified Linux packages. | Baseline |
| R65.18 | General | Generate compatibility metadata. | Baseline |
| R65.19 | General | Generate release manifests. | Baseline |
| R65.20 | General | Generate SHA-256 checksums. | Baseline |
| R65.21 | General | Generate third-party notices. | Baseline |
| R65.22 | General | Verify final package contents. | Baseline |

### §66 Update the existing github repository

| Check | Area | Acceptance | Status |
| --- | --- | --- | --- |
| R66.01 | General | Shared Go core. | Open |
| R66.02 | General | Windows adapters. | Open |
| R66.03 | General | Linux adapters. | Open |
| R66.04 | General | JavaScript frontend. | Open |
| R66.05 | General | CSS. | Open |
| R66.06 | General | Spicetify integration. | Open |
| R66.07 | General | Marketplace preparation. | Open |
| R66.08 | General | Python downloader source. | Open |
| R66.09 | General | Format-ranking plugin. | Open |
| R66.10 | General | Installer source. | Open |
| R66.11 | General | Launcher source. | Open |
| R66.12 | General | Maintenance scripts. | Open |
| R66.13 | General | Build scripts. | Open |
| R66.14 | General | Dependency manifests. | Open |
| R66.15 | General | Compatibility manifests. | Open |
| R66.16 | General | Configuration templates. | Open |
| R66.17 | General | Tests. | Open |
| R66.18 | General | Documentation. | Open |
| R66.19 | General | Feature register. | Open |
| R66.20 | General | Feature verification reports. | Open |
| R66.21 | General | Original branding. | Open |
| R66.22 | General | Privacy-safe screenshots. | Open |
| R66.23 | General | Applicable licence notices. | Open |
| R66.24 | General | GitHub Actions. | Open |

### §67 Third-party licensing

| Check | Area | Acceptance | Status |
| --- | --- | --- | --- |
| R67.01 | General | Spicetify. | Open |
| R67.02 | General | Spicetify Marketplace. | Open |
| R67.03 | General | StarryNight. | Open |
| R67.04 | General | libmpv. | Open |
| R67.05 | General | FFmpeg. | Open |
| R67.06 | General | FFprobe. | Open |
| R67.07 | General | Go dependencies. | Open |
| R67.08 | General | Python dependencies. | Open |
| R67.09 | General | yt-dlp. | Open |
| R67.10 | General | Deno. | Open |
| R67.11 | General | aria2. | Open |
| R67.12 | General | Metadata libraries. | Open |
| R67.13 | General | Other bundled or downloaded components. | Open |

### §68 Professional readme and documentation

| Check | Area | Acceptance | Status |
| --- | --- | --- | --- |
| R68.01 | General | Branding. | Open |
| R68.02 | General | Tagline. | Open |
| R68.03 | General | Complete project overview. | Open |
| R68.04 | General | Windows download. | Open |
| R68.05 | General | Linux download. | Open |
| R68.06 | General | Verified supported Spotify versions. | Open |
| R68.07 | General | Verified supported distributions. | Open |
| R68.08 | General | Verified installation types. | Open |
| R68.09 | General | Spicetify. | Open |
| R68.10 | General | Marketplace. | Open |
| R68.11 | General | Native local audio. | Open |
| R68.12 | General | Local and Online modes. | Open |
| R68.13 | General | Library management. | Open |
| R68.14 | General | Downloader. | Open |
| R68.15 | General | Control Centre. | Open |
| R68.16 | General | Managed Spotify versions. | Open |
| R68.17 | General | Version locking. | Open |
| R68.18 | General | Quarterly release policy. | Open |
| R68.19 | General | Installation. | Open |
| R68.20 | General | Updates. | Open |
| R68.21 | General | Repair. | Open |
| R68.22 | General | Rollback. | Open |
| R68.23 | General | Uninstallation. | Open |
| R68.24 | General | Troubleshooting. | Open |
| R68.25 | General | Performance information based on actual measurements. | Open |
| R68.26 | General | Known limitations. | Open |
| R68.27 | General | Third-party notices. | Open |
| R68.28 | General | Non-affiliation disclaimer. | Open |

### §69 Real screenshots

| Check | Area | Acceptance | Status |
| --- | --- | --- | --- |
| R69.01 | General | SpotLabs main interface. | Open |
| R69.02 | General | Local Mode. | Open |
| R69.03 | General | Online Mode. | Open |
| R69.04 | General | Spicetify Marketplace. | Open |
| R69.05 | General | StarryNight. | Open |
| R69.06 | General | Playlist pages. | Open |
| R69.07 | General | Artist pages. | Open |
| R69.08 | General | Album pages. | Open |
| R69.09 | General | Quick Access. | Open |
| R69.10 | General | Audio-quality information. | Open |
| R69.11 | General | Audio Output inspector. | Open |
| R69.12 | General | Floating context menus. | Open |
| R69.13 | General | Lyrics. | Open |
| R69.14 | General | Mini-player. | Open |
| R69.15 | General | Downloads page. | Open |
| R69.16 | General | Actual download manager. | Open |
| R69.17 | General | Multiple library directories. | Open |
| R69.18 | General | Metadata editor. | Open |
| R69.19 | General | Smart playlists. | Open |
| R69.20 | General | Listening statistics. | Open |
| R69.21 | General | Control Centre. | Open |
| R69.22 | General | Spotify Version Manager. | Open |
| R69.23 | General | Windows installer. | Open |
| R69.24 | General | Windows installation completion. | Open |
| R69.25 | General | Linux running application. | Open |
| R69.26 | General | Linux installation evidence. | Open |

### §70 Github actions

| Check | Area | Acceptance | Status |
| --- | --- | --- | --- |
| R70.01 | General | Go tests. | Baseline |
| R70.02 | General | Python tests. | Baseline |
| R70.03 | General | Frontend validation. | Baseline |
| R70.04 | General | Configuration validation. | Baseline |
| R70.05 | General | Dependency-integrity checks. | Baseline |
| R70.06 | General | Windows compilation. | Baseline |
| R70.07 | General | Linux compilation. | Baseline |
| R70.08 | General | Windows installer builds. | Baseline |
| R70.09 | General | Linux package builds. | Baseline |
| R70.10 | General | Artifact verification. | Baseline |
| R70.11 | General | Manifest generation. | Baseline |
| R70.12 | General | Checksum generation. | Baseline |
| R70.13 | General | Release-artifact preparation. | Baseline |

### §71 Official release artifacts

| Check | Area | Acceptance | Status |
| --- | --- | --- | --- |
| R71.01 | General | SpotLabs-v26.12.8.exe | Open |
| R71.02 | General | SpotLabs-v26.12.8.zip | Open |
| R71.03 | General | SpotLabs-v26.12.8-linux-x64.tar.gz | Open |
| R71.04 | General | Verified additional Linux packages where appropriate | Open |
| R71.05 | General | SHA256SUMS.txt | Open |
| R71.06 | General | release-manifest.json | Open |
| R71.07 | General | THIRD-PARTY-NOTICES.txt | Open |
| R71.08 | General | Other required licence or corresponding-source resources | Open |

### §72 Public download verification

| Check | Area | Acceptance | Status |
| --- | --- | --- | --- |
| R72.01 | General | Confirm the repository remains public. | Gated |
| R72.02 | General | Confirm the latest authorised source is present. | Gated |
| R72.03 | General | Confirm the release page exists. | Gated |
| R72.04 | General | Confirm the correct Windows installer is present. | Gated |
| R72.05 | General | Confirm verified Linux packages are present. | Gated |
| R72.06 | General | Confirm checksums are present. | Gated |
| R72.07 | General | Confirm release metadata is correct. | Gated |
| R72.08 | General | Confirm README download links work. | Gated |
| R72.09 | General | Confirm screenshots render. | Gated |
| R72.10 | General | Download the actual published artifacts without authentication. | Gated |
| R72.11 | General | Compare downloaded SHA-256 hashes with the verified local artifacts. | Gated |
| R72.12 | General | Confirm the artifacts correspond to the intended source revision. | Gated |

### §74 Persistent project context

| Check | Area | Acceptance | Status |
| --- | --- | --- | --- |
| R74.01 | General | Original project objective. | Baseline |
| R74.02 | General | Complete development history. | Baseline |
| R74.03 | General | Original native audio architecture. | Baseline |
| R74.04 | General | Spicetify integration. | Baseline |
| R74.05 | General | Marketplace integration. | Baseline |
| R74.06 | General | Existing UI decisions. | Baseline |
| R74.07 | General | StarryNight customisations. | Baseline |
| R74.08 | General | Downloader architecture. | Baseline |
| R74.09 | General | Downloader's twelve original operations. | Baseline |
| R74.10 | General | Cross-platform architecture. | Baseline |
| R74.11 | General | Feature inventory. | Baseline |
| R74.12 | General | Current supported Spotify versions. | Baseline |
| R74.13 | General | Dependency information. | Baseline |
| R74.14 | General | Known historical bugs. | Baseline |
| R74.15 | General | Current unresolved issues. | Baseline |
| R74.16 | General | Installation architecture. | Baseline |
| R74.17 | General | Build commands. | Baseline |
| R74.18 | General | Release process. | Baseline |
| R74.19 | General | Quarterly maintenance strategy. | Baseline |

### §75 Required final verification report

| Check | Area | Acceptance | Status |
| --- | --- | --- | --- |
| R75.01 | General | Verified working. | Open |
| R75.02 | General | Implemented but unverified. | Open |
| R75.03 | General | Partially implemented. | Open |
| R75.04 | General | Missing. | Open |
| R75.05 | General | Broken. | Open |
| R75.06 | General | Blocked. | Open |
| R75.07 | General | Not applicable. | Open |
| R75.08 | General | Explicitly excluded. | Open |
| R75.09 | Final performance report | Stock Spotify. | Open |
| R75.10 | Final performance report | Previous SpotLabs build where available. | Open |
| R75.11 | Final performance report | Current SpotLabs v26.12.8. | Open |
| R75.12 | Final performance report | Total application memory. | Open |
| R75.13 | Final performance report | Backend memory. | Open |
| R75.14 | Final performance report | Idle downloader memory. | Open |
| R75.15 | Final performance report | Active downloader memory. | Open |
| R75.16 | Final performance report | Foreground CPU. | Open |
| R75.17 | Final performance report | Background CPU. | Open |
| R75.18 | Final performance report | GPU usage where measurable. | Open |
| R75.19 | Final performance report | Extended-use memory growth. | Open |
| R75.20 | Final performance report | Animation suspension. | Open |
| R75.21 | Final compatibility report | Verified Windows versions. | Open |
| R75.22 | Final compatibility report | Verified Linux distributions. | Open |
| R75.23 | Final compatibility report | Approved Spotify builds. | Open |
| R75.24 | Final compatibility report | Approved Spicetify versions. | Open |
| R75.25 | Final compatibility report | Marketplace compatibility. | Open |
| R75.26 | Final compatibility report | Linux audio support. | Open |
| R75.27 | Final compatibility report | Windows media integration. | Open |
| R75.28 | Final compatibility report | Linux MPRIS. | Open |
| R75.29 | Final compatibility report | Version-lock behaviour. | Open |
| R75.30 | Final compatibility report | Managed upgrade results. | Open |
| R75.31 | Final compatibility report | Managed downgrade results. | Open |
| R75.32 | Final compatibility report | Remaining limitations. | Open |
| R75.33 | Final installation report | Clean Windows installation result. | Open |
| R75.34 | Final installation report | Clean Linux installation results. | Open |
| R75.35 | Final installation report | Backend health-check results. | Open |
| R75.36 | Final installation report | Upgrade and migration results. | Open |
| R75.37 | Final installation report | Repair results. | Open |
| R75.38 | Final installation report | Rollback results. | Open |
| R75.39 | Final installation report | Uninstallation results. | Open |
| R75.40 | Final installation report | Previous installer failure findings. | Open |
| R75.41 | Final GitHub report | Final source revision. | Open |
| R75.42 | Final GitHub report | Build identifier. | Open |
| R75.43 | Final GitHub report | Local installer paths. | Open |
| R75.44 | Final GitHub report | Linux package paths. | Open |
| R75.45 | Final GitHub report | Artifact sizes. | Open |
| R75.46 | Final GitHub report | SHA-256 checksums. | Open |
| R75.47 | Final GitHub report | Repository URL. | Open |
| R75.48 | Final GitHub report | Release URL. | Open |
| R75.49 | Final GitHub report | Actual public download URLs. | Open |
| R75.50 | Final GitHub report | Documentation locations. | Open |
| R75.51 | Final GitHub report | Feature-verification report location. | Open |
| R75.52 | Final GitHub report | Publication verification results. | Open |

## Architecture and compatibility checks

### §7 Native Spotify component audit

| Check | Acceptance | Status |
| --- | --- | --- |
| R7.01 | Apply and document the following native-first rule: Reuse the genuine Spotify component. | Open |
| R7.02 | Apply and document the following native-first rule: Adapt it through available Spicetify interfaces. | Open |
| R7.03 | Apply and document the following native-first rule: Extend it with SpotLabs data and behaviour. | Open |
| R7.04 | Apply and document the following native-first rule: Introduce a minimal compatibility adapter. | Open |
| R7.05 | Apply and document the following native-first rule: Recreate only when native reuse is genuinely impractical. | Open |
| R7.06 | Verify native component use or record the specific compatibility reason for a minimal adapter for Home. | Open |
| R7.07 | Verify native component use or record the specific compatibility reason for a minimal adapter for Library. | Open |
| R7.08 | Verify native component use or record the specific compatibility reason for a minimal adapter for Playlist pages. | Open |
| R7.09 | Verify native component use or record the specific compatibility reason for a minimal adapter for Album pages. | Open |
| R7.10 | Verify native component use or record the specific compatibility reason for a minimal adapter for Artist pages. | Open |
| R7.11 | Verify native component use or record the specific compatibility reason for a minimal adapter for Search. | Open |
| R7.12 | Verify native component use or record the specific compatibility reason for a minimal adapter for Navigation history. | Open |
| R7.13 | Verify native component use or record the specific compatibility reason for a minimal adapter for Playback controls. | Open |
| R7.14 | Verify native component use or record the specific compatibility reason for a minimal adapter for Now Playing. | Open |
| R7.15 | Verify native component use or record the specific compatibility reason for a minimal adapter for Queue. | Open |
| R7.16 | Verify native component use or record the specific compatibility reason for a minimal adapter for Lyrics. | Open |
| R7.17 | Verify native component use or record the specific compatibility reason for a minimal adapter for Mini-player. | Open |
| R7.18 | Verify native component use or record the specific compatibility reason for a minimal adapter for Fullscreen playback. | Open |
| R7.19 | Verify native component use or record the specific compatibility reason for a minimal adapter for Buttons. | Open |
| R7.20 | Verify native component use or record the specific compatibility reason for a minimal adapter for Icons. | Open |
| R7.21 | Verify native component use or record the specific compatibility reason for a minimal adapter for Menus. | Open |
| R7.22 | Verify native component use or record the specific compatibility reason for a minimal adapter for Dropdowns. | Open |
| R7.23 | Verify native component use or record the specific compatibility reason for a minimal adapter for Dialogs. | Open |
| R7.24 | Verify native component use or record the specific compatibility reason for a minimal adapter for Sliders. | Open |
| R7.25 | Verify native component use or record the specific compatibility reason for a minimal adapter for Tooltips. | Open |
| R7.26 | Verify native component use or record the specific compatibility reason for a minimal adapter for Notifications. | Open |
| R7.27 | Verify native component use or record the specific compatibility reason for a minimal adapter for Settings. | Open |
| R7.28 | Verify native component use or record the specific compatibility reason for a minimal adapter for Artwork selection. | Open |
| R7.29 | Verify native component use or record the specific compatibility reason for a minimal adapter for Downloads. | Open |

### §9 Native audio architecture

| Check | Acceptance | Status |
| --- | --- | --- |
| R9.01 | Verify architecture and actual runtime use of Go. | Baseline |
| R9.02 | Verify architecture and actual runtime use of libmpv. | Baseline |
| R9.03 | Verify architecture and actual runtime use of Native audio decoding. | Baseline |
| R9.04 | Verify architecture and actual runtime use of FFmpeg and FFprobe. | Baseline |
| R9.05 | Verify architecture and actual runtime use of WASAPI Shared. | Baseline |
| R9.06 | Verify architecture and actual runtime use of WASAPI Exclusive. | Baseline |
| R9.07 | Verify architecture and actual runtime use of Authenticated local IPC. | Baseline |
| R9.08 | Verify architecture and actual runtime use of Filesystem notifications. | Baseline |

### §14 Playback state synchronization

| Check | Acceptance | Status |
| --- | --- | --- |
| R14.01 | Compare authoritative engine state, then exercise overlapping inputs and verify synchronization of Main player. | Open |
| R14.02 | Compare authoritative engine state, then exercise overlapping inputs and verify synchronization of Play/Pause icon. | Open |
| R14.03 | Compare authoritative engine state, then exercise overlapping inputs and verify synchronization of Seek slider. | Open |
| R14.04 | Compare authoritative engine state, then exercise overlapping inputs and verify synchronization of Volume slider. | Open |
| R14.05 | Compare authoritative engine state, then exercise overlapping inputs and verify synchronization of Track artwork. | Open |
| R14.06 | Compare authoritative engine state, then exercise overlapping inputs and verify synchronization of Track metadata. | Open |
| R14.07 | Compare authoritative engine state, then exercise overlapping inputs and verify synchronization of Now Playing. | Open |
| R14.08 | Compare authoritative engine state, then exercise overlapping inputs and verify synchronization of Queue. | Open |
| R14.09 | Compare authoritative engine state, then exercise overlapping inputs and verify synchronization of Lyrics. | Open |
| R14.10 | Compare authoritative engine state, then exercise overlapping inputs and verify synchronization of Mini-player. | Open |
| R14.11 | Compare authoritative engine state, then exercise overlapping inputs and verify synchronization of System media controls. | Open |
| R14.12 | Compare authoritative engine state, then exercise overlapping inputs and verify synchronization of Keyboard media keys. | Open |
| R14.13 | Compare authoritative engine state, then exercise overlapping inputs and verify synchronization of Linux MPRIS. | Open |

### §38 Shared core and platform adapters

| Check | Acceptance | Status |
| --- | --- | --- |
| R38.01 | Review the owner and both platform adapters for Go application core. | Baseline |
| R38.02 | Review the owner and both platform adapters for Playback state. | Baseline |
| R38.03 | Review the owner and both platform adapters for Library indexing. | Baseline |
| R38.04 | Review the owner and both platform adapters for Metadata. | Baseline |
| R38.05 | Review the owner and both platform adapters for Artwork. | Baseline |
| R38.06 | Review the owner and both platform adapters for Queue. | Baseline |
| R38.07 | Review the owner and both platform adapters for History. | Baseline |
| R38.08 | Review the owner and both platform adapters for Favourites. | Baseline |
| R38.09 | Review the owner and both platform adapters for Smart playlists. | Baseline |
| R38.10 | Review the owner and both platform adapters for Listening statistics. | Baseline |
| R38.11 | Review the owner and both platform adapters for Authenticated IPC. | Baseline |
| R38.12 | Review the owner and both platform adapters for Python downloader. | Baseline |
| R38.13 | Review the owner and both platform adapters for Spotify frontend integration. | Baseline |
| R38.14 | Review the owner and both platform adapters for Appearance. | Baseline |
| R38.15 | Review the owner and both platform adapters for Configuration formats. | Baseline |
| R38.16 | Review the owner and both platform adapters for Audio-library loading. | Baseline |
| R38.17 | Review the owner and both platform adapters for Audio output. | Baseline |
| R38.18 | Review the owner and both platform adapters for System media integration. | Baseline |
| R38.19 | Review the owner and both platform adapters for Filesystem paths. | Baseline |
| R38.20 | Review the owner and both platform adapters for Startup. | Baseline |
| R38.21 | Review the owner and both platform adapters for Process management. | Baseline |
| R38.22 | Review the owner and both platform adapters for Installation. | Baseline |
| R38.23 | Review the owner and both platform adapters for Repair. | Baseline |
| R38.24 | Review the owner and both platform adapters for Package management. | Baseline |
| R38.25 | Review the owner and both platform adapters for Spotify version locking where supported. | Baseline |

### §39 Linux desktop matrix

| Check | Acceptance | Status |
| --- | --- | --- |
| R39.01 | Record a clean native Spotify install, playback modes, audio and media-control result on CachyOS. | Open |
| R39.02 | Record a clean native Spotify install, playback modes, audio and media-control result on Arch Linux. | Open |
| R39.03 | Record a clean native Spotify install, playback modes, audio and media-control result on Ubuntu. | Open |
| R39.04 | Record a clean native Spotify install, playback modes, audio and media-control result on Debian. | Open |
| R39.05 | Record a clean native Spotify install, playback modes, audio and media-control result on Fedora. | Open |
| R39.06 | Record a clean native Spotify install, playback modes, audio and media-control result on KDE Plasma. | Open |
| R39.07 | Record a clean native Spotify install, playback modes, audio and media-control result on GNOME. | Open |
| R39.08 | Record a clean native Spotify install, playback modes, audio and media-control result on Hyprland. | Open |
| R39.09 | Record a clean native Spotify install, playback modes, audio and media-control result on Wayland. | Open |
| R39.10 | Record a clean native Spotify install, playback modes, audio and media-control result on X11. | Open |

### §40 Linux downloader portability

| Check | Acceptance | Status |
| --- | --- | --- |
| R40.01 | Verify equivalent worker behavior without relying on CMD launchers. | Open |
| R40.02 | Verify equivalent worker behavior without relying on Windows PowerShell. | Open |
| R40.03 | Verify equivalent worker behavior without relying on Windows executable extensions. | Open |
| R40.04 | Verify equivalent worker behavior without relying on Portable Windows Python binaries. | Open |
| R40.05 | Verify equivalent worker behavior without relying on Windows Firefox profile paths. | Open |
| R40.06 | Verify equivalent worker behavior without relying on Windows filesystem separators. | Open |
| R40.07 | Verify equivalent worker behavior without relying on Windows process-management APIs. | Open |
| R40.08 | Verify equivalent worker behavior without relying on Windows-only dependency locations. | Open |

### §45 Current Spotify compatibility review

| Check | Acceptance | Status |
| --- | --- | --- |
| R45.01 | Exercise the signed current host and record compatibility for Spicetify compatibility. | Open |
| R45.02 | Exercise the signed current host and record compatibility for Spotify internal UI changes. | Open |
| R45.03 | Exercise the signed current host and record compatibility for Required frontend components. | Open |
| R45.04 | Exercise the signed current host and record compatibility for DOM selectors. | Open |
| R45.05 | Exercise the signed current host and record compatibility for CSS selectors. | Open |
| R45.06 | Exercise the signed current host and record compatibility for Navigation. | Open |
| R45.07 | Exercise the signed current host and record compatibility for Playback controls. | Open |
| R45.08 | Exercise the signed current host and record compatibility for Library integration. | Open |
| R45.09 | Exercise the signed current host and record compatibility for Theme compatibility. | Open |
| R45.10 | Exercise the signed current host and record compatibility for Marketplace compatibility. | Open |

### §55 Additional verified Linux packages

| Check | Acceptance | Status |
| --- | --- | --- |
| R55.01 | Install the verified artifact on its native package manager and exercise removal of Arch/CachyOS package. | Open |
| R55.02 | Install the verified artifact on its native package manager and exercise removal of Debian/Ubuntu DEB. | Open |
| R55.03 | Install the verified artifact on its native package manager and exercise removal of Fedora RPM. | Open |

### §64 Build-system review

| Check | Acceptance | Status |
| --- | --- | --- |
| R64.01 | Review existence, references and behavior of Build.ps1. | Baseline |
| R64.02 | Review existence, references and behavior of Manage.ps1. | Baseline |
| R64.03 | Review existence, references and behavior of dependencies.json. | Baseline |
| R64.04 | Review existence, references and behavior of compatibility.json. | Baseline |
| R64.05 | Review existence, references and behavior of packaging/SpotLabs.iss. | Baseline |
| R64.06 | Review existence, references and behavior of packaging/Install-SpotLabs.ps1. | Baseline |
| R64.07 | Review existence, references and behavior of packaging/Build-Release.ps1. | Baseline |
| R64.08 | Review existence, references and behavior of packaging/Test-Source.ps1. | Baseline |
| R64.09 | Review existence, references and behavior of packaging/Get-Compiler.ps1. | Baseline |
| R64.10 | Review existence, references and behavior of packaging/Dependencies.ps1. | Baseline |
| R64.11 | Review existence, references and behavior of packaging/Host.ps1. | Baseline |
| R64.12 | Review existence, references and behavior of packaging/Runtime.ps1. | Baseline |
| R64.13 | Review existence, references and behavior of packaging/Start-SpotLabs.vbs. | Baseline |
| R64.14 | Review existence, references and behavior of packaging/appearance.json. | Baseline |
| R64.15 | Review existence, references and behavior of tests/Test-Startup.ps1. | Baseline |
| R64.16 | Review existence, references and behavior of tests/Test-Backend.ps1. | Baseline |

## Final release report checklist

### Performance

On 8 December 2026, the Windows development host ran the rebuilt v1, installed v1.1 and v26.12.8 candidate backends individually in isolated fixture profiles. They used identical libmpv, FFmpeg and FFprobe binaries and the same generated 90-second stereo 48 kHz FLAC. Each stage had a four-second warm-up and five consecutive three-second samples. Playback was muted, advanced throughout sample collection, and reported WASAPI Shared. Memory columns show median and observed range. CPU shows the wall-time-weighted process total as a percentage of one logical core, followed by the range of individual windows.

| Build | Stage | Private MiB | Working set MiB | CPU, one core |
| --- | --- | ---: | ---: | ---: |
| v1 rebuilt | Idle | 65.17 (65.16–65.19) | 71.56 (71.55–71.60) | 0.00% (0.00–0.00) |
| v1 rebuilt | Muted playback | 66.71 (66.68–66.73) | 80.43 (80.40–80.47) | 1.97% (1.04–3.10) |
| v1.1 installed | Idle | 64.64 (64.61–64.66) | 30.65 (30.60–30.66) | 0.00% (0.00–0.00) |
| v1.1 installed | Muted playback | 66.19 (66.18–66.23) | 39.66 (39.59–39.69) | 1.24% (0.52–2.59) |
| v26.12.8 candidate | Idle | 65.43 (65.37–65.43) | 31.07 (31.03–31.08) | 0.00% (0.00–0.00) |
| v26.12.8 candidate | Muted playback | 66.94 (66.88–67.00) | 39.98 (39.87–40.05) | 0.72% (0.00–2.59) |

The candidate used 0.79 MiB more median private memory while idle and 0.75 MiB more during playback than the installed v1.1 backend. The v1 rebuild had a larger working set with comparable private memory. The short CPU intervals had overlapping playback ranges, and idle CPU was below the accounting resolution of this run. Reproducible CPU improvements and memory reduction remain unestablished.

The measured candidate executable matched the backend in the Windows preview ZIP, SHA-256 `b5a0b3ea14f8810705fec4046ad0dcdc3a9a3953ebe7f9e78464a50fc8ed7e47`. The rebuilt v1 and installed v1.1 executable digests were `f7d09ba35d6d34e1ac8a5cd686d738d7c22f1729c43e6a6d5ae3d244daac786a` and `c5ecdfed4370f0ba93d019867842a19572a9dd972a120978552ac58d107c37e6`. The generated host-only report contains the raw samples and dependency digests.

Stock Spotify and its total process group, GPU, active and idle downloader, full-app foreground or background CPU, prolonged memory growth and large-library performance remain open. Automatic decorative animation suspension is implemented and covered by the frontend test above; its whole-desktop resource impact remains unmeasured. Verify the remaining measurements on a controlled desktop with a generated library.

### Compatibility and installation

Record Windows version, architecture and install type, actual Linux distributions and desktops, signed Spotify build and tested Spicetify and Marketplace versions. Include negotiated audio, Windows taskbar results separately from SMTC, MPRIS, both playback modes, managed repairs and version-lock results. Preserve evidence for fresh install, missing dependency, port conflict, preserved-state upgrade, failed setup, repair, rollback and uninstall.

### Publication

The public repository is `SP1CE027/SpotLabs`. v26.12.8 is a prerelease for the exact source revision recorded in `release-manifest.json`; its public packages are the EXE, Windows ZIP and experimental Linux x64 archive. The installer is unsigned and no publisher update key is provisioned. The attached `SHA256SUMS.txt` records the release file digests. Download the public files without authentication and compare them against those hashes. Historical v1 tags and assets remain unchanged. [Public repository](https://github.com/SP1CE027/SpotLabs) · [v26.12.8 release](https://github.com/SP1CE027/SpotLabs/releases/tag/v26.12.8)

### Previous local artifacts

These are generated from the previous development version and excluded from the v26.12.8 approval.

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| `SpotLabs-v1.1-dev.exe` | 15,100,721 | `1493a26f7965cc73db5117bb9384e3bf23ee1190de3b80bb7214c343fed8aa89` |
| `SpotLabs-v1.1-dev.zip` | 7,072,371 | `82e58a13d9a55d916e7f4af08c9dd9ec24ed6e5f597af8acf87718dd05949e88` |
| `SpotLabs-v1.1-dev-linux-x64.tar.gz` | 8,327,449 | `1205270815b34979acbab5c8667ac77c7aa298c54b039ff49aff892789aec172` |
