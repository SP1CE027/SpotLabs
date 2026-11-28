# SpotLabs v1

The initial packaged release installs SpotLabs into genuine Spotify Desktop. It adds native local playback, folder playlists, custom covers, audio diagnostics, and the optional StarryNight Base appearance.

Download **SpotLabs-v1.exe** for the setup wizard or **SpotLabs-v1.zip** for the prebuilt maintenance bundle. Compare the downloads with SHA256SUMS.txt. The EXE is unsigned.

On Windows x64, open a compatible Win32 Spotify build once, run setup, choose a library folder and appearance, and then open **SpotLabs** from Start. Initial setup downloads pinned runtime dependencies. Rerun setup to repair. Windows Installed Apps can remove the integration while retaining your music and settings.

The v1 installer accepts signed Spotify builds 1.3.10.2586 and 1.3.11.2657. See compatibility.json for verification details. External lyrics depend on the provider and the track. A clean, separate Windows installation and the complete Spotify playback matrix require separate verification.

The installer repair removes the fixed-port requirement for new installations, starts the backend under the installing account, and verifies that process before applying the integration. Startup diagnostics cover missing or incompatible audio libraries, configuration failures, port conflicts, and duplicate processes. See the build guide for the test and log locations.
