# Third-party components

| Component | Role | License and source |
| --- | --- | --- |
| Spotify Desktop | User-installed visible host | Spotify’s existing application terms. The project source ships no Spotify executable, bundled Spotify JavaScript, or account data. |
| Spicetify CLI 2.46.7 | Custom app and extension host | LGPL-2.1, [release](https://github.com/spicetify/cli/releases/tag/v2.46.7), [license](https://github.com/spicetify/cli/blob/v2.46.7/LICENSE). |
| Spicetify Marketplace v1.0.12 | Theme, snippet, and extension browser | MIT, [release](https://github.com/spicetify/marketplace/releases/tag/v1.0.12), [license](https://github.com/spicetify/marketplace/blob/v1.0.12/LICENSE). |
| libmpv v0.42.0-232-g1eab28e7b | Native decoder and WASAPI output | LGPL Windows build, [build release](https://github.com/zhongfly/mpv-winbuild/releases/tag/2026-11-26-1eab28e7b5), [mpv source](https://github.com/mpv-player/mpv/tree/1eab28e7b5), [mpv license notes](https://github.com/mpv-player/mpv/blob/master/Copyright). |
| FFmpeg and FFprobe n8.1.3-41-ga8029b6528 | Metadata, thumbnails, and generated test fixtures | LGPL Windows build, [build release and source references](https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/tag/autobuild-2026-11-25-12-41), [FFmpeg license](https://ffmpeg.org/legal.html). |
| Go 1.27.4 | Build toolchain and standard library | BSD-style, [source and license](https://go.googlesource.com/go/+/refs/tags/go1.27.4/LICENSE). |
| fsnotify v1.10.1 | Windows filesystem notifications | BSD-3-Clause, [source and license](https://github.com/fsnotify/fsnotify/tree/v1.10.1). |
| golang.org/x/sys v0.13.0 | Windows bindings | BSD-style, [source and license](https://go.googlesource.com/sys/+/refs/tags/v0.13.0/LICENSE). |

The build downloads pinned and digest-checked external binaries. The project directory contains the build recipe and original integration source. The media transport bridge uses Windows WinRT and Win32 interfaces. [Microsoft System Media Transport Controls interop](https://learn.microsoft.com/en-us/windows/win32/api/systemmediatransportcontrolsinterop/nf-systemmediatransportcontrolsinterop-isystemmediatransportcontrolsinterop-getforwindow)

The v1 installer downloads Spicetify, libmpv and FFmpeg from their pinned upstream releases. The optional theme is fetched at the source revision locked in packaging/appearance.json. The Go, fsnotify and x/sys notices are in licenses. SpotLabs branding was created for the project. [StarryNight source](https://github.com/spicetify/spicetify-themes/tree/0fbe7059587cdb9230223296f9be7cd5dda76014/StarryNight) · [Inno Setup](https://jrsoftware.org/inno-setup/)
