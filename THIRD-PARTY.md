# Third-party components

| Component | Role | License and source |
| --- | --- | --- |
| Spotify Desktop | User-installed visible host | Spotify’s existing application terms. The project source ships no Spotify executable, bundled Spotify JavaScript, or account data. |
| Spicetify CLI 2.46.7 | Custom app and extension host | LGPL-2.1, [release](https://github.com/spicetify/cli/releases/tag/v2.46.7), [license](https://github.com/spicetify/cli/blob/v2.46.7/LICENSE); copy included as `licenses/Spicetify-CLI.txt`. |
| Spicetify Marketplace v1.0.12 | Theme, snippet, and extension browser | MIT, [release](https://github.com/spicetify/marketplace/releases/tag/v1.0.12), [license](https://github.com/spicetify/marketplace/blob/v1.0.12/LICENSE). |
| libmpv v0.42.0-232-g1eab28e7b | Native decoder and WASAPI output | LGPL Windows build, [build release](https://github.com/zhongfly/mpv-winbuild/releases/tag/2026-11-26-1eab28e7b5), [mpv source](https://github.com/mpv-player/mpv/tree/1eab28e7b5), [mpv license notes](https://github.com/mpv-player/mpv/blob/master/Copyright). |
| FFmpeg and FFprobe n8.1.3-41-ga8029b6528 | Metadata, thumbnails, and generated test fixtures | LGPL Windows build, [build release and source references](https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/tag/autobuild-2026-11-25-12-41), [FFmpeg license](https://ffmpeg.org/legal.html). |
| Go 1.27.4 | Build toolchain and standard library | BSD-style, [source and license](https://go.googlesource.com/go/+/refs/tags/go1.27.4/LICENSE). |
| fsnotify v1.10.1 | Windows filesystem notifications | BSD-3-Clause, [source and license](https://github.com/fsnotify/fsnotify/tree/v1.10.1). |
| golang.org/x/sys v0.27.0 | Windows bindings | BSD-style, [source and license](https://go.googlesource.com/sys/+/refs/tags/v0.27.0/LICENSE). |
| purego v0.11.3 | Calls to Linux libmpv | Apache-2.0, [source and license](https://github.com/ebitengine/purego/tree/v0.11.3). |
| godbus/dbus v5.2.4 | Linux MPRIS transport | BSD-2-Clause, [source and license](https://github.com/godbus/dbus/tree/v5.2.4). |
| Python 3.14.10 | Downloader runtime | PSF license, [release](https://www.python.org/downloads/release/python-31410/), [license](https://docs.python.org/3.14/license.html). |
| Mutagen 1.47.0 | Downloader audio metadata | GPL-2.0-or-later, [source and license](https://github.com/quodlibet/mutagen/tree/release-1.47.0). |
| yt-dlp 2026.12.07.232651 | Downloader extraction | [Upstream licensing, including executable dependencies](https://github.com/yt-dlp/yt-dlp#licensing). |
| Deno 2.9.8 | Downloader JavaScript runtime | MIT and third-party notices, [source and license](https://github.com/denoland/deno/tree/v2.9.8). |
| aria2 | Optional standalone downloader transfer tool | GPL-2.0-or-later, [source and license](https://github.com/aria2/aria2). |

The build downloads pinned and digest-checked external binaries. The project directory contains the build recipe and original integration source. The media transport bridge uses Windows WinRT and Win32 interfaces. [Microsoft System Media Transport Controls interop](https://learn.microsoft.com/en-us/windows/win32/api/systemmediatransportcontrolsinterop/nf-systemmediatransportcontrolsinterop-isystemmediatransportcontrolsinterop-getforwindow)

Windows setup fetches the pinned Spicetify CLI, Marketplace, libmpv and FFmpeg dependencies as part of installation. The optional StarryNight theme is fetched at the source revision locked in packaging/appearance.json. Its upstream MIT license is included as `licenses/StarryNight.txt`; the pinned Spicetify CLI license is included as `licenses/Spicetify-CLI.txt`. The Go, fsnotify, x/sys, godbus, purego and Marketplace notices are in `licenses/`. SpotLabs branding was created for the project. [StarryNight source](https://github.com/spicetify/spicetify-themes/tree/0fbe7059587cdb9230223296f9be7cd5dda76014/StarryNight) · [Inno Setup](https://jrsoftware.org/inno-setup/)

The Windows installer downloads Marketplace and its placeholder palette, Python, Mutagen, yt-dlp, and Deno directly using pinned SHA-256 values. The standalone downloader can also manage aria2 through upstream releases. Linux uses system packages for libmpv and FFmpeg. These runtime dependencies are fetched or installed by the setup flow; their binaries are not bundled in the public EXE, ZIP or Linux archive. The release includes this inventory and the applicable license texts carried in `licenses/`.
