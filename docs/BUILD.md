# Build and maintain SpotLabs

On Windows x64, use PowerShell 7 and Node.js for development checks. The build downloads and verifies dependencies from dependencies.json and compiles the backend with the pinned Go toolchain. The setup recipe uses Inno Setup 6.7.3.

~~~powershell
./packaging/Test-Source.ps1
./packaging/Get-Compiler.ps1
./packaging/Build-Release.ps1
~~~

Artifacts are written to dist. Use -Cache, -Output or -Compiler to override the build locations. The installer includes a prebuilt backend, frontend and maintenance scripts. It downloads Spicetify, libmpv and FFmpeg from verified upstream binaries during setup.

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

## Recovery and releases

The launcher lives under %LOCALAPPDATA%/SpotLabs. The previous runtime location, %LOCALAPPDATA%/SpotifyLocalHiFi, still holds local settings and recovery snapshots. Rerun setup for repair. After a Spotify update, compatibility.json controls which builds can be patched.

Test fresh setup, upgrade, rollback, both playback modes, and appearance on the current signed Spotify Desktop before releasing a new version. Commit the tested state, push an approved tag and dispatch the release workflow against that tag. It creates a draft for download and checksum verification before publication.
