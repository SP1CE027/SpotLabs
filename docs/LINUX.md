# SpotLabs on Linux

The x64 tarball contains the native audio backend, shared Python downloader and a private desktop integration for the exact pinned Spotify vendor package. The installer and launcher run as a regular desktop user. The Linux desktop remains a preview while the compatibility manifest has no stable approved packages.

## One-entry CLI setup

From the extracted directory, run the coordinated setup as your regular desktop user:

```sh
sh ./install-backend.sh setup
```

It supports x86-64 Debian 12 or later, Ubuntu 24.04 or later, Arch Linux and CachyOS. It lists the system packages, asks for explicit confirmation before using `sudo` with APT or pacman, installs the backend and downloader environment, installs Deno only if needed from its official release with SHA-256 verification, and checks the authenticated local audio backend. It then separately asks whether to attach the checksum-pinned Spotify preview to a private profile. Use `--without-spotify` to finish backend setup without attaching Spotify. The `--music` and `--downloads` options accept absolute paths. `--yes` confirms both the native package installation and the optional private Spotify attachment.

There is no approved stable Linux Spotify package in `compatibility.json`; the optional attachment is an explicit preview. Fedora, Flatpak, and non-x86-64 setup are not supported by this entry point.

## Install the backend

The package needs Linux x86-64, Python 3.11 or newer with `venv`, the distribution's Mutagen package, FFmpeg and FFprobe, and the system `libmpv.so.2` library. Online downloads also need a compatible `yt-dlp` build with its EJS component and Deno on `PATH`. FFmpeg, libmpv, and the Python dependencies remain under the system package manager. SpotLabs creates a dedicated Python environment that uses the distribution's Mutagen package and ignores per-user Python imports when starting its worker.

The setup entry point uses `python3`, `python3-venv`, `python3-mutagen`, `ffmpeg`, `mpv`, `yt-dlp`, `aria2`, and `libarchive-tools` on supported APT systems. `xdg-user-dirs` provides the user's configured music directory. `dbus-daemon` provides a private session bus for smoke tests.

For Arch and CachyOS, setup uses `python`, `python-mutagen`, `ffmpeg`, `mpv`, `yt-dlp`, `aria2`, and `libarchive` through pacman. The package uses Arch's `libmpv.so.2`, Python venv and `bsdtar` to extract the official Spotify vendor archive into a private XDG directory. Control Centre launches maintenance in an installed terminal such as Konsole, GNOME Terminal, Xfce Terminal, Kitty or xterm. [Arch mpv file list](https://archlinux.org/packages/extra/x86_64/mpv/files/) · [Arch python-mutagen](https://archlinux.org/packages/extra/any/python-mutagen/)

```sh
tar -xzf SpotLabs-v26.12.8-linux-x64.tar.gz
sh ./install-backend.sh setup --music "$HOME/Music/Spotify" --downloads "$HOME/Music/SpotLabs Downloads"
"${XDG_DATA_HOME:-$HOME/.local/share}/spotlabs/run-backend.sh"
```

For backend-only use, run `sh ./install-backend.sh setup --without-spotify`. The lower-level `check`, `install`, `repair`, `rollback`, and `remove` commands remain available for maintenance.

The folder options are optional. Reinstall preserves the saved folders and authenticated loopback configuration unless you specify new folders. The installer rejects backend changes while a playback backend is running. It retains the previously active package for rollback, including when you repair the current build again.

## Preview the private Spotify desktop

Start the backend once to initialize its local connection, then stop it with Ctrl+C. Attach the exact Linux Spotify preview and open **SpotLabs** from the desktop menu.

```sh
app="${XDG_DATA_HOME:-$HOME/.local/share}/spotlabs"
python3 -I -B "$app/current/spotlabs-desktop.py" attach --consent --preview --version '1:1.3.4.258.gc60b10b0946a'
```

The launcher installs SpotLabs and Marketplace into a private copy of the vendor package with a separate Spotify profile. It downloads the pinned DEB and Spicetify assets or accepts retained originals via `--package`, `--spicetify` and `--marketplace`. Use `--appearance starrynight` for the pinned StarryNight preset or `--appearance original` for Spotify's default appearance. Reattachment preserves the last SpotLabs-managed preset. You can use `detach --consent` to remove the desktop entry and retain the separate profile. Debian uses `dpkg-deb`; Arch and CachyOS can use `bsdtar` without installing APT. Flatpak integration and an authenticated Wayland desktop pass remain open. [Maintenance](MAINTENANCE.md) · [Manual acceptance](MANUAL-ACCEPTANCE.md)

## Startup and maintenance

To start the backend automatically on sign-in where a systemd user session is available, run `sh ./install-backend.sh enable-service`. Run `sh ./install-backend.sh disable-service` to stop it and remove the user service. `systemctl --user status spotlabs-backend.service` reports the service state. For a manual launch, use the `run-backend.sh` command above.

From the extracted package, run `sh ./install-backend.sh repair` to reapply its files, `sh ./install-backend.sh rollback` to switch back to the previous installed files, or `sh ./install-backend.sh remove` to remove the installed backend and its user service. Music, downloads, and application state remain in place. The application log and authentication settings are stored under `${XDG_STATE_HOME:-$HOME/.local/state}/spotlabs`.

## Verification

From a checkout with the built tarball, verify the package in a private D-Bus session as a regular user.

```sh
dbus-run-session -- python3 -I -B tests/test_linux_bundle.py path/to/SpotLabs-v26.12.8-linux-x64-experimental.tar.gz
```

The isolated test covers install, reapply, rollback, authenticated IPC, downloader worker startup, FLAC playback through an ALSA null sink, cover art, D-Bus playback state and transport, and removal. A separate Debian 13 run verified systemd startup, authenticated audio readiness, and service removal. ALSA null output does not establish physical device fidelity.

Pass `--capture-gapless` to compare a software ALSA capture against the source's PCM bytes at a compatible track boundary. Enable the application option under Audio Output. SpotLabs prepares the next compatible ordered track in libmpv, using weak gapless mode so format changes can reopen the output. The fixture measures the ALSA stream on Debian. Physical-output measurement remains separate.

On Debian 13, Spicetify `2.46.7` registered the SpotLabs and Marketplace `1.0.12` routes in a private copy of Spotify's signed APT package `1:1.3.4.258.gc60b10b0946a`. The patched copy opened a Spotify window under Xvfb. Package verification showed the original Spotify installation was unchanged. CachyOS or Arch desktop integration, PipeWire device negotiation, authenticated Spotify playback, and Marketplace and theme behavior require separate verification.
