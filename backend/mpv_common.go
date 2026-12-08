package main

import (
	"strconv"
	"strings"
	"unsafe"
)

func (m *mpv) loadAudio(path, mode, options string) error {
	version := strings.TrimPrefix(strings.TrimPrefix(m.property("mpv-version"), "mpv "), "v")
	parts := strings.SplitN(version, ".", 3)
	if len(parts) == 3 && parts[0] == "0" {
		if minor, err := strconv.Atoi(parts[1]); err == nil && minor < 38 {
			return m.command("loadfile", path, mode, options)
		}
	}
	return m.command("loadfile", path, mode, "-1", options)
}

func pcmSampleBits(format string) int64 {
	switch strings.TrimSuffix(format, "p") {
	case "u8", "s8":
		return 8
	case "s16":
		return 16
	case "s24":
		return 24
	case "s32", "float":
		return 32
	case "s64", "double":
		return 64
	default:
		return 0
	}
}

var safeMpvOptions = [][2]string{
	{"config", "no"}, {"idle", "yes"}, {"vid", "no"}, {"osc", "no"},
	{"audio-fallback-to-null", "no"},
	{"replaygain", "no"}, {"volume", "100"}, {"gapless-audio", "weak"},
	{"prefetch-playlist", "yes"},
	{"load-scripts", "no"}, {"ytdl", "no"}, {"audio-file-auto", "no"}, {"autoload-files", "no"},
	{"sub-auto", "no"}, {"cover-art-auto", "no"}, {"load-unsafe-playlists", "no"},
	{"demuxer", "lavf"}, {"demuxer-lavf-o", "protocol_whitelist=file"},
}

// cString copies a NUL-terminated string borrowed from libmpv. Callers must
// convert it before releasing the owning property or node contents.
func cString(ptr uintptr) string {
	if ptr == 0 {
		return ""
	}
	p := (*byte)(unsafe.Pointer(ptr))
	length := 0
	for *(*byte)(unsafe.Add(unsafe.Pointer(p), length)) != 0 {
		length++
	}
	return string(unsafe.Slice(p, length))
}

type mpvNode struct {
	value  uintptr
	format int32
}

type mpvList struct {
	count  int32
	values *mpvNode
	keys   *uintptr
}

type Device struct {
	ID   string `json:"id"`
	Name string `json:"name"`
}

func parseMpvDevices(node mpvNode) []Device {
	devices := []Device{{"auto", defaultOutputName}}
	if node.format != 7 || node.value == 0 {
		return devices
	}
	// mpv_node_list pointers are C-owned and borrowed from node. The caller
	// keeps that node alive through this copy and frees it with libmpv afterward.
	list := (*mpvList)(unsafe.Pointer(node.value))
	for _, item := range unsafe.Slice(list.values, list.count) {
		if item.format != 8 || item.value == 0 {
			continue
		}
		fields := (*mpvList)(unsafe.Pointer(item.value))
		keys := unsafe.Slice(fields.keys, fields.count)
		var device Device
		for i, field := range unsafe.Slice(fields.values, fields.count) {
			if field.format == 1 {
				switch cString(keys[i]) {
				case "name":
					device.ID = cString(field.value)
				case "description":
					device.Name = cString(field.value)
				}
			}
		}
		driver, _, ok := strings.Cut(device.ID, "/")
		if ok && supportsAudioOutput(driver) {
			devices = append(devices, device)
		}
	}
	return devices
}

type engineEvent struct {
	id, code int32
	reply    uint64
	data     uintptr
}

type endFile struct {
	reason, code int32
	entry        int64
}
