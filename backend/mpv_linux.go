package main

import (
	"fmt"
	"runtime"
	"strconv"
	"strings"
	"syscall"
	"unsafe"

	"github.com/ebitengine/purego"
)

type mpv struct {
	handle       uintptr
	library      uintptr
	startedEntry int64
	create       func() uintptr
	initialize   func(uintptr) int32
	setOption    func(uintptr, string, string) int32
	runCommand   func(uintptr, **byte) int32
	getString    func(uintptr, string) uintptr
	getNode      func(uintptr, string, int32, *mpvNode) int32
	freeNode     func(*mpvNode)
	free         func(uintptr)
	destroy      func(uintptr)
	waitEvent    func(uintptr, float64) *engineEvent
}

func newMpv(_ string) (*mpv, error) {
	library, err := purego.Dlopen("libmpv.so.2", purego.RTLD_NOW|purego.RTLD_LOCAL)
	if err != nil {
		return nil, fmt.Errorf("load system libmpv.so.2: %w", err)
	}
	m := &mpv{library: library}
	for name, target := range map[string]any{
		"create": &m.create, "initialize": &m.initialize, "set_option_string": &m.setOption,
		"command": &m.runCommand, "get_property_string": &m.getString, "get_property": &m.getNode,
		"free_node_contents": &m.freeNode, "free": &m.free, "terminate_destroy": &m.destroy,
		"wait_event": &m.waitEvent,
	} {
		address, err := purego.Dlsym(library, "mpv_"+name)
		if err != nil {
			m.close()
			return nil, err
		}
		purego.RegisterFunc(target, address)
	}
	m.handle = m.create()
	if m.handle == 0 {
		m.close()
		return nil, fmt.Errorf("could not allocate native engine")
	}
	for _, option := range safeMpvOptions {
		if result := m.setOption(m.handle, option[0], option[1]); result < 0 {
			m.close()
			return nil, fmt.Errorf("native audio option %s: %d", option[0], result)
		}
	}
	if result := m.initialize(m.handle); result < 0 {
		m.close()
		return nil, fmt.Errorf("native audio initialization: %d", result)
	}
	return m, nil
}

func (m *mpv) close() {
	if m.handle != 0 {
		m.destroy(m.handle)
	}
	_ = purego.Dlclose(m.library)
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
	result := m.runCommand(m.handle, &values[0])
	runtime.KeepAlive(values)
	if result < 0 {
		return fmt.Errorf("native audio command %s: %d", args[0], result)
	}
	return nil
}

func (m *mpv) property(name string) string {
	pointer := m.getString(m.handle, name)
	if pointer == 0 {
		return ""
	}
	defer m.free(pointer)
	return cString(pointer)
}

func (m *mpv) number(name string) float64 {
	value, _ := strconv.ParseFloat(m.property(name), 64)
	return value
}

func (m *mpv) audioFilters() string {
	var node mpvNode
	if m.getNode(m.handle, "af", 6, &node) < 0 {
		return "Unavailable"
	}
	defer m.freeNode(&node)
	if node.format == 7 && node.value != 0 && (*mpvList)(unsafe.Pointer(node.value)).count > 0 {
		return "Configured"
	}
	return "None configured"
}

func (m *mpv) devices() []Device {
	var node mpvNode
	if m.getNode(m.handle, "audio-device-list", 6, &node) < 0 {
		return []Device{{"auto", defaultOutputName}}
	}
	defer m.freeNode(&node)
	return parseMpvDevices(node)
}

func activeAudioEndpoint(m *mpv, selected string) string {
	if m == nil {
		if selected != "" && selected != "auto" {
			return selected
		}
		return ""
	}
	device := strings.TrimSpace(m.property("audio-device"))
	if device != "" && device != "auto" {
		for _, candidate := range m.devices() {
			if strings.EqualFold(candidate.ID, device) {
				return candidate.ID
			}
		}
	}
	if selected != "" && selected != "auto" {
		for _, candidate := range m.devices() {
			if strings.EqualFold(candidate.ID, selected) {
				return candidate.ID
			}
		}
	}
	// With "auto", PipeWire/ALSA's actual route is not available here as a
	// stable identity. Keep manual switching and report that limitation.
	return ""
}

func (m *mpv) events() ([]endFile, int64) {
	var ended []endFile
	var loaded int64
	for {
		event := m.waitEvent(m.handle, 0)
		switch event.id {
		case 0:
			return ended, loaded
		case 6:
			if event.data != 0 {
				m.startedEntry = *(*int64)(unsafe.Pointer(event.data))
			}
		case 7:
			if event.data != 0 {
				ended = append(ended, *(*endFile)(unsafe.Pointer(event.data)))
			}
		case 8:
			loaded = m.startedEntry
		}
	}
}
