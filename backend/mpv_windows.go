package main

import (
	"fmt"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"syscall"
	"unsafe"

	"golang.org/x/sys/windows"
)

type mpv struct {
	handle       uintptr
	dll          *syscall.DLL
	api          map[string]*syscall.Proc
	startedEntry int64
}

func newMpv(dir string) (*mpv, error) {
	path := filepath.Join(dir, "libmpv-2.dll")
	handle, err := windows.LoadLibraryEx(path, 0, windows.LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR|windows.LOAD_LIBRARY_SEARCH_SYSTEM32)
	if err != nil {
		return nil, fmt.Errorf("load bundled libmpv or one of its dependencies: %w", err)
	}
	dll := &syscall.DLL{Name: path, Handle: syscall.Handle(handle)}
	m := &mpv{dll: dll, api: map[string]*syscall.Proc{}}
	for _, name := range strings.Fields("create initialize set_option_string command get_property_string get_property free_node_contents free terminate_destroy wait_event") {
		if m.api[name], err = dll.FindProc("mpv_" + name); err != nil {
			dll.Release()
			return nil, err
		}
	}
	m.handle, _, _ = m.api["create"].Call()
	if m.handle == 0 {
		dll.Release()
		return nil, fmt.Errorf("could not allocate native engine")
	}
	options := [][2]string{
		{"config", "no"}, {"idle", "yes"}, {"vid", "no"}, {"osc", "no"},
		{"ao", "wasapi"}, {"audio-fallback-to-null", "no"}, {"audio-exclusive", "no"},
		{"replaygain", "no"}, {"volume", "100"}, {"gapless-audio", "weak"},
		{"load-scripts", "no"}, {"ytdl", "no"}, {"audio-file-auto", "no"}, {"autoload-files", "no"},
		{"sub-auto", "no"}, {"cover-art-auto", "no"}, {"load-unsafe-playlists", "no"},
		{"demuxer", "lavf"}, {"demuxer-lavf-o", "protocol_whitelist=file"},
	}
	for _, option := range options {
		if err = m.option(option[0], option[1]); err != nil {
			m.close()
			return nil, err
		}
	}
	if result, _, _ := m.api["initialize"].Call(m.handle); int32(result) < 0 {
		m.close()
		return nil, fmt.Errorf("native audio initialization: %d", int32(result))
	}
	return m, nil
}

func (m *mpv) close() {
	m.api["terminate_destroy"].Call(m.handle)
	m.dll.Release()
}

func (m *mpv) option(name, value string) error {
	a, _ := syscall.BytePtrFromString(name)
	b, _ := syscall.BytePtrFromString(value)
	result, _, _ := m.api["set_option_string"].Call(m.handle, uintptr(unsafe.Pointer(a)), uintptr(unsafe.Pointer(b)))
	runtime.KeepAlive(a)
	runtime.KeepAlive(b)
	if int32(result) < 0 {
		return fmt.Errorf("native audio option %s: %d", name, int32(result))
	}
	return nil
}

func (m *mpv) command(args ...string) error {
	values := make([]*byte, len(args)+1)
	for i, arg := range args {
		value, err := syscall.BytePtrFromString(arg)
		if err != nil {
			return err
		}
		values[i] = value
	}
	result, _, _ := m.api["command"].Call(m.handle, uintptr(unsafe.Pointer(&values[0])))
	runtime.KeepAlive(values)
	if int32(result) < 0 {
		return fmt.Errorf("native audio command %s: %d", args[0], int32(result))
	}
	return nil
}

func (m *mpv) property(name string) string {
	input, _ := syscall.BytePtrFromString(name)
	ptr, _, _ := m.api["get_property_string"].Call(m.handle, uintptr(unsafe.Pointer(input)))
	runtime.KeepAlive(input)
	if ptr == 0 {
		return ""
	}
	defer m.api["free"].Call(ptr)
	// libmpv owns the NUL-terminated string until mpv_free is called.
	return cString(ptr)
}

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

func (m *mpv) number(name string) float64 {
	value, _ := strconv.ParseFloat(m.property(name), 64)
	return value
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

func (m *mpv) audioFilters() string {
	name, _ := syscall.BytePtrFromString("af")
	var node mpvNode
	result, _, _ := m.api["get_property"].Call(m.handle, uintptr(unsafe.Pointer(name)), 6, uintptr(unsafe.Pointer(&node)))
	if int32(result) < 0 {
		return "Unavailable"
	}
	defer m.api["free_node_contents"].Call(uintptr(unsafe.Pointer(&node)))
	if node.format == 7 && node.value != 0 && (*mpvList)(unsafe.Pointer(node.value)).count > 0 {
		return "Configured"
	}
	return "None configured"
}

type Device struct {
	ID   string `json:"id"`
	Name string `json:"name"`
}

func (m *mpv) devices() []Device {
	name, _ := syscall.BytePtrFromString("audio-device-list")
	var node mpvNode
	r, _, _ := m.api["get_property"].Call(m.handle, uintptr(unsafe.Pointer(name)), 6, uintptr(unsafe.Pointer(&node)))
	if int32(r) < 0 {
		return []Device{{"auto", "Windows default"}}
	}
	defer m.api["free_node_contents"].Call(uintptr(unsafe.Pointer(&node)))
	devices := []Device{{"auto", "Windows default"}}
	if node.format != 7 || node.value == 0 {
		return devices
	}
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
		if strings.HasPrefix(device.ID, "wasapi/") {
			devices = append(devices, device)
		}
	}
	if endpoint := defaultEndpoint(); endpoint != "" {
		for _, device := range devices[1:] {
			if strings.EqualFold(device.ID, "wasapi/"+endpoint) {
				devices[0].Name = "Windows default · " + device.Name
				break
			}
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

func (m *mpv) events() ([]endFile, int64) {
	var ended []endFile
	var loaded int64
	for {
		ptr, _, _ := m.api["wait_event"].Call(m.handle, 0)
		event := (*engineEvent)(unsafe.Pointer(ptr))
		switch event.id {
		case 0: // MPV_EVENT_NONE
			return ended, loaded
		case 6: // MPV_EVENT_START_FILE
			if event.data != 0 {
				m.startedEntry = *(*int64)(unsafe.Pointer(event.data))
			}
		case 7: // MPV_EVENT_END_FILE
			if event.data != 0 {
				ended = append(ended, *(*endFile)(unsafe.Pointer(event.data)))
			}
		case 8: // MPV_EVENT_FILE_LOADED
			loaded = m.startedEntry
		}
	}
}
