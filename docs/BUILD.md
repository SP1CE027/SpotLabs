# Build and maintain SpotLabs

On Windows x64, use PowerShell 7 and Node.js for development checks. The build downloads and verifies dependencies from dependencies.json and compiles the backend with the pinned Go toolchain. The setup recipe uses Inno Setup 6.7.3.

~~~powershell
./packaging/Test-Source.ps1
./packaging/Get-Compiler.ps1
./packaging/Build-Release.ps1
~~~

Artifacts are written to `dist`. Use `-Cache`, `-Output` or `-Compiler` to override the build locations. The unsigned installer includes a prebuilt backend, frontend and maintenance scripts. It prepares pinned Spicetify, Marketplace, libmpv, FFmpeg and the downloader tools during online setup. Ordinary unapproved Windows builds carry `-preview` in their filenames.

Pass `-LocalAcceptance` to either packager for exact versioned filenames with the `local-acceptance` manifest channel. Pass `-Prerelease` to both packagers when preparing a public prerelease; it uses exact versioned filenames and records the `prerelease` channel without changing Spotify approval or update-signing state. Build each platform to a separate directory, verify each with `./packaging/Verify-Artifacts.ps1 -Output <directory>`, then combine them with `./packaging/Assemble-PublicRelease.ps1 -WindowsOutput <windows-directory> -LinuxOutput <linux-directory> -Output <empty-directory>`. The combined manifest records both platform builds and the checksum file covers the exact release assets. The `-RequireRelease` flag is only for an approved stable release and clean source revision. For production update trust and platform-specific manifest names, see the [maintenance guide](MAINTENANCE.md).

Run the Windows startup checks against the compiled bundle to exercise Windows PowerShell 5.1, native dependency loading, simultaneous installations in isolated data directories, and startup error reporting.

~~~powershell
./tests/Test-Startup.ps1 -Bundle "$env:LOCALAPPDATA/SpotLabs/build-cache/bundle"
~~~

To run native audio tests on Windows with a sound output device:

~~~powershell
./Build.ps1 -Cache ./dist/build-cache
./tests/Test-Backend.ps1 -Bundle ./dist/build-cache/bundle -Scratch ./dist/backend-tests
~~~

## ZIP setup

Extract the ZIP to a folder you will keep and use Windows PowerShell:

~~~powershell
./packaging/Install-SpotLabs.ps1 -Action Install -Appearance Preserve
./packaging/Install-SpotLabs.ps1 -Action Launch
~~~

Use -MusicRoot to choose another folder or -Action Remove to undo the integration. The EXE also registers the Start menu entry and Windows uninstaller.

The development preview for signed Win32 Spotify `1.3.12.2781` requires explicit opt-in. Use the compatibility checkbox in the EXE or pass `-PreviewSpotifyVersion 1.3.12.2781` to the ZIP installer. The installer checks both the Local Music and Marketplace routes on an isolated copy before applying the preview.

## Linux runtime

Build the Linux archive with `./packaging/Build-Linux.ps1`. Extract it and run `sh install-backend.sh setup` from a terminal as a regular user. The coordinated entry point supports Debian 12+, Ubuntu 24.04+, Arch and CachyOS x86-64, prompts before installing system dependencies, provisions the backend and verified Deno when needed, and asks separately whether to attach the private Spotify preview. Use `--without-spotify` for backend-only setup. It uses per-user XDG locations and reports the `run-backend.sh` path. The lower-level `check`, `install`, `repair`, `rollback`, and `remove` commands remain available for maintenance. Linux packages remain experimental while the compatibility manifest has no approved Linux Spotify host.

On a Linux test machine with FFmpeg, libmpv, ALSA, Python and D-Bus, run `dbus-run-session -- python3 -I -B tests/test_linux_bundle.py <archive>` as a standard user. This exercises an isolated package with generated audio. The graphical Spotify integration has its own release checks.

## Recovery and releases

The launcher lives under %LOCALAPPDATA%/SpotLabs. The previous runtime location, %LOCALAPPDATA%/SpotifyLocalHiFi, still holds local settings and recovery snapshots. Rerun setup for repair. After a Spotify update, compatibility.json controls which builds can be patched.

Setup chooses an available loopback port and verifies the identity and audio readiness of the backend it started before patching Spotify. Startup is registered for the current Windows user. The installer log and backend log are available under %LOCALAPPDATA%\SpotifyLocalHiFi as installer.log and backend.log.

Run the EXE again to access the repair, launch, and uninstall options. [Setup maintenance screen](https://github.com/SP1CE027/SpotLabs/blob/main/assets/screenshots/installer/02-maintenance.jpg)

Test fresh setup, upgrade, rollback, both playback modes, Marketplace and appearance before designating a stable release. Review the [verification ledger](FEATURE-VERIFICATION.md), keep automated fixture evidence separate from manual desktop acceptance, and build from the exact source revision. Public prereleases may be prepared while essential manual acceptance remains open, but must remain marked prerelease. Keep existing public tags and binaries intact.
