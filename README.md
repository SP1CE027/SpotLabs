<p align="center"><img src="assets/banner.png" alt="SpotLabs. Beyond streaming."></p>

# SpotLabs

The v26.12.8 local acceptance build includes Spicetify Marketplace setup, Downloads, multiple library folders, listening statistics, smart playlists and metadata editing. It also includes managed Spotify version checks and recovery, signed SpotLabs update tools and an experimental private Linux Spotify desktop. The public download below is the historical v1 prerelease. [Feature register](docs/FEATURES.md) · [Verification ledger](docs/FEATURE-VERIFICATION.md) · [Manual acceptance](docs/MANUAL-ACCEPTANCE.md)

SpotLabs adds a native local music library to Spotify Desktop for Windows. Use the note in Spotify's top bar to switch between your library and Spotify's catalogue. Local playback uses libmpv and WASAPI.

[Download the repaired installer (prerelease)](https://github.com/SP1CE027/SpotLabs/releases/tag/v1-build-61d4a66) · [Compatibility](compatibility.json) · [Build guide](docs/BUILD.md) · [Release notes](docs/RELEASE-v1.md)

![SpotLabs playing a generated demo library in the StarryNight preset](assets/screenshots/application/01-demo-playlist.jpg)

## Install

1. Install genuine Win32 Spotify Desktop and open it once.
2. Run the installer from its GitHub release and choose a music folder and an appearance.
3. Open **SpotLabs** from the Windows Start menu and use the note to switch to Local Music.

![The SpotLabs v1 setup welcome screen](assets/screenshots/installer/01-welcome.jpg)

Setup runs per user on Windows x64 and requires internet access to fetch pinned, checksum-verified dependencies. The EXE is unsigned. Compare its SHA-256 hash with the release checksum before installing. Public releases can be downloaded without a GitHub account.

## Your library

Each immediate subfolder becomes a playlist. The default is the Windows Music folder followed by **Spotify**. Setup creates the folder if needed. Add a conventional cover image or use **Edit cover** inside a local playlist.

~~~text
Music/Spotify/
  Evening Mix/
    cover.webp
    Track 01.flac
    Track 02.opus
  Single Track.m4a
~~~

Files directly in the music folder are under **Quick access → Unfiled Music**.
Quick access also contains **All Songs**, **Recently played**, and **Liked Songs**. Open a track's actions with the three-dot button or a right-click. The visible collection and sort order determine the queue when you start a track.

## Playback and appearance

- Play FLAC, Opus, AAC and other supported formats through WASAPI Shared or Exclusive.
- Select the quality label to inspect the source, decoded PCM, output device, and negotiated format.
- Enable gapless transitions in Audio Output for compatible tracks played in queue order.
- Edit tags in FLAC, MP3, M4A, Ogg Opus and Ogg Vorbis. Change embedded cover artwork in FLAC, MP3 and M4A.
- Use the local queue, Now Playing, lyrics, and floating player with the same playback state.
- Select the local playback session in Windows media controls for keyboard and system transport. Spotify owns the buttons on its taskbar thumbnail.
- Choose StarryNight with the Base palette, original Spotify appearance, or existing Spicetify customizations.
- Use Spicetify Marketplace from Spotify to browse themes, extensions, and snippets. v26.12.8 setup preserves existing Marketplace files. Choose **Spicetify Marketplace themes** in setup to enable Marketplace theme installation.

## Repair and compatibility

The historical v1 package accepts signed Win32 Spotify 1.3.10.2586 and 1.3.11.2657. The current Windows preview offers an explicit opt-in for 1.3.12.2781. Check the [compatibility manifest](compatibility.json) for the current approval state. On an unsupported update the launcher opens Spotify without applying a new patch.

Rerun setup for repair or to change the library folder. If setup fails, open the logs under %LOCALAPPDATA%\SpotifyLocalHiFi. Remove **SpotLabs** in Windows Installed Apps to roll back the integration. [Build guide](docs/BUILD.md) · [Maintenance and recovery](docs/MAINTENANCE.md) · [Linux guide](docs/LINUX.md)

SpotLabs is an unofficial integration. The original project source has no general public license. [Third-party notices](THIRD-PARTY.md)
