package main

import (
	"context"
	"crypto/sha1"
	"fmt"
	"log"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"sync/atomic"
	"syscall"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
)

type comObject struct{ vtable *[48]uintptr }

//go:uintptrescapes
func (o *comObject) call(slot int, args ...uintptr) uintptr {
	values := make([]uintptr, 1, len(args)+1)
	values[0] = uintptr(unsafe.Pointer(o))
	r, _, _ := syscall.SyscallN(o.vtable[slot], append(values, args...)...)
	runtime.KeepAlive(o)
	return r
}

func (o *comObject) release() {
	if o != nil {
		o.call(2)
	}
}

func (o *comObject) object(slot int) *comObject {
	var result *comObject
	if int32(o.call(slot, uintptr(unsafe.Pointer(&result)))) < 0 {
		return nil
	}
	return result
}

func guid(text string) windows.GUID {
	id, err := windows.GUIDFromString("{" + text + "}")
	if err != nil {
		panic(err)
	}
	return id
}

var (
	combase        = windows.NewLazySystemDLL("combase.dll")
	winUser        = windows.NewLazySystemDLL("user32.dll")
	roInitialize   = combase.NewProc("RoInitialize")
	roUninitialize = combase.NewProc("RoUninitialize")
	roFactory      = combase.NewProc("RoGetActivationFactory")
	makeHString    = combase.NewProc("WindowsCreateString")
	freeHString    = combase.NewProc("WindowsDeleteString")
	fileStream     = windows.NewLazySystemDLL("shcore.dll").NewProc("CreateRandomAccessStreamOnFile")
	coCreate       = windows.NewLazySystemDLL("ole32.dll").NewProc("CoCreateInstance")

	unknownID = guid("00000000-0000-0000-c000-000000000046")
	agileID   = guid("94ea2b94-e9cc-49e0-c0ff-ee64ca8f5b90")
	buttonID  = mediaButtonID()
)

func makeString(text string) uintptr {
	data, err := windows.UTF16FromString(text)
	if err != nil {
		return 0
	}
	var value uintptr
	makeHString.Call(uintptr(unsafe.Pointer(&data[0])), uintptr(len(data)-1), uintptr(unsafe.Pointer(&value)))
	return value
}

func factory(name, identifier string) *comObject {
	nameValue := makeString(name)
	defer freeHString.Call(nameValue)
	id := guid(identifier)
	var result *comObject
	r, _, _ := roFactory.Call(nameValue, uintptr(unsafe.Pointer(&id)), uintptr(unsafe.Pointer(&result)))
	if int32(r) < 0 {
		return nil
	}
	return result
}

func mediaButtonID() windows.GUID {
	// WinRT assigns parameterized delegate IIDs via version-5 UUIDs.
	const signature = "pinterface({9de1c534-6ae1-11e0-84e1-18a905bcc53f};rc(Windows.Media.SystemMediaTransportControls;{99fa3ff4-1742-42a6-902e-087d41f965ec});rc(Windows.Media.SystemMediaTransportControlsButtonPressedEventArgs;{b7f47116-a56f-4dc8-9e11-92031f4a87c2}))"
	namespace := []byte{0x11, 0xf4, 0x7a, 0xd5, 0x7b, 0x73, 0x42, 0xc0, 0xab, 0xae, 0x87, 0x8b, 0x1e, 0x16, 0xad, 0xee}
	hash := sha1.Sum(append(namespace, signature...))
	hash[6] = hash[6]&0x0f | 0x50
	hash[8] = hash[8]&0x3f | 0x80
	return guid(fmt.Sprintf("%x-%x-%x-%x-%x", hash[:4], hash[4:6], hash[6:8], hash[8:10], hash[10:16]))
}

type mediaButtons struct {
	vtable *[4]uintptr
	refs   atomic.Uint32
	events chan uint32
}

var mediaButtonsABI = [4]uintptr{
	syscall.NewCallback(func(this *mediaButtons, id *windows.GUID, out *uintptr) uintptr {
		*out = 0
		if *id != unknownID && *id != agileID && *id != buttonID {
			return 0x80004002 // E_NOINTERFACE
		}
		this.refs.Add(1)
		*out = uintptr(unsafe.Pointer(this))
		return 0
	}),
	syscall.NewCallback(func(this *mediaButtons) uintptr { return uintptr(this.refs.Add(1)) }),
	syscall.NewCallback(func(this *mediaButtons) uintptr { return uintptr(this.refs.Add(^uint32(0))) }),
	syscall.NewCallback(func(this *mediaButtons, sender uintptr, event *comObject) uintptr {
		var button uint32
		result := event.call(6, uintptr(unsafe.Pointer(&button)))
		if int32(result) >= 0 {
			select {
			case this.events <- button:
			default:
			}
		}
		return result
	}),
}

type message struct {
	window, message, wParam, lParam uintptr
	time                            uint32
	x, y                            int32
	private                         uint32
}

type mediaStatus struct {
	track   Track
	status  uintptr
	canNext uintptr
}

func (p *Player) mediaStatus() mediaStatus {
	p.mu.Lock()
	defer p.mu.Unlock()
	if p.active.ID == "" {
		return mediaStatus{}
	}
	status := mediaStatus{track: p.active, status: 4}
	if p.loading {
		// Keep the Windows session attached while the next file opens.
		status.status = 1
	} else if p.isPlaying() {
		status.status = 3
	}
	if len(p.saved.Queue) > 0 {
		status.canNext = 1
	}
	return status
}

func (p *Player) mediaKey(button uint32) {
	p.mu.Lock()
	defer p.mu.Unlock()
	if p.active.ID == "" {
		return
	}
	command := map[uint32]string{0: "resume", 1: "pause", 2: "stop", 6: "next", 7: "previous"}[button]
	if p.loading && command == "previous" && len(p.saved.Previous) == 0 {
		return
	}
	if command != "" {
		if err := p.applyLocked(operation{Action: command}); err != nil {
			log.Printf("Windows media transport: %v", err)
		}
	}
}

func runMediaControls(ctx context.Context, player *Player) {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	r, _, _ := roInitialize.Call(1)
	if int32(r) < 0 {
		log.Printf("Windows media initialization failed: 0x%x", uint32(r))
		return
	}
	defer roUninitialize.Call()
	class, _ := windows.UTF16PtrFromString("STATIC")
	title, _ := windows.UTF16PtrFromString("Spotify Local HiFi")
	window, _, _ := winUser.NewProc("CreateWindowExW").Call(0x80, uintptr(unsafe.Pointer(class)), uintptr(unsafe.Pointer(title)), 0, 0, 0, 0, 0, 0, 0, 0, 0)
	if window == 0 {
		log.Print("Windows media controls could not create a hidden window")
		return
	}
	defer winUser.NewProc("DestroyWindow").Call(window)
	interop := factory("Windows.Media.SystemMediaTransportControls", "ddb0472d-c911-4a1f-86d9-dc3d71a95f5a")
	if interop == nil {
		log.Print("Windows media transport factory is unavailable")
		return
	}
	defer interop.release()
	iid := guid("99fa3ff4-1742-42a6-902e-087d41f965ec")
	var controls *comObject
	r = interop.call(6, window, uintptr(unsafe.Pointer(&iid)), uintptr(unsafe.Pointer(&controls)))
	if int32(r) < 0 || controls == nil {
		log.Printf("Windows media transport window binding failed: 0x%x", uint32(r))
		return
	}
	defer controls.release()
	updater := controls.object(8)
	if updater == nil {
		return
	}
	defer updater.release()
	controls.call(11, 0) // Enabled only during local playback.
	for _, method := range []int{13, 15, 17, 25} {
		controls.call(method, 1)
	}
	buttons := &mediaButtons{vtable: &mediaButtonsABI, events: make(chan uint32, 8)}
	buttons.refs.Store(1)
	var pin runtime.Pinner
	pin.Pin(buttons)
	defer pin.Unpin()
	var registration uint64
	r = controls.call(32, uintptr(unsafe.Pointer(buttons)), uintptr(unsafe.Pointer(&registration)))
	if int32(r) < 0 {
		log.Printf("Windows media button registration failed: 0x%x", uint32(r))
		return
	}
	defer controls.call(33, uintptr(registration))
	defer controls.call(11, 0)
	log.Print("Windows system media transport registered")

	timer := time.NewTicker(250 * time.Millisecond)
	defer timer.Stop()
	peek := winUser.NewProc("PeekMessageW")
	translate := winUser.NewProc("TranslateMessage")
	dispatch := winUser.NewProc("DispatchMessageW")
	var lastID, lastArt string
	var lastStatus, lastNext, lastEnabled uintptr
	for {
		select {
		case <-ctx.Done():
			return
		case button := <-buttons.events:
			player.mediaKey(button)
		case <-timer.C:
			var msg message
			for {
				address := uintptr(unsafe.Pointer(&msg))
				if available, _, _ := peek.Call(address, 0, 0, 0, 1); available == 0 {
					break
				}
				translate.Call(address)
				dispatch.Call(address)
			}
		}
		state := player.mediaStatus()
		art := ""
		if state.track.Art != "" {
			path := filepath.Join(player.lib.data, "art", state.track.Art+".jpg")
			if _, err := os.Stat(path); err == nil {
				art = path
			}
		}
		if state.track.ID != lastID || art != lastArt {
			if state.track.ID != "" {
				setMediaMetadata(updater, state.track, art)
			} else {
				updater.call(16)
				updater.call(17)
			}
			lastID, lastArt = state.track.ID, art
		}
		if state.canNext != lastNext {
			controls.call(27, state.canNext)
			lastNext = state.canNext
		}
		if state.status != lastStatus {
			controls.call(7, state.status)
			lastStatus = state.status
		}
		enabled := uintptr(0)
		if state.status != 0 {
			enabled = 1
		}
		if enabled != lastEnabled {
			controls.call(11, enabled)
			lastEnabled = enabled
		}
	}
}

func setMediaMetadata(updater *comObject, track Track, artwork string) {
	updater.call(16)
	updater.call(7, 1) // MediaPlaybackType.Music
	music := updater.object(12)
	if music != nil {
		defer music.release()
		setMediaString(music, 7, track.Title)
		setMediaString(music, 11, track.Artist)
		albumID := guid("00368462-97d3-44b9-b00f-008afcefaf18")
		var album *comObject
		if int32(music.call(0, uintptr(unsafe.Pointer(&albumID)), uintptr(unsafe.Pointer(&album)))) >= 0 && album != nil {
			setMediaString(album, 7, track.Album)
			album.release()
		}
	}
	if artwork != "" {
		if reference := fileStreamReference(artwork); reference != nil {
			updater.call(11, uintptr(unsafe.Pointer(reference)))
			reference.release()
		}
	}
	updater.call(17)
}

func setMediaString(o *comObject, method int, value string) {
	h := makeString(value)
	defer freeHString.Call(h)
	o.call(method, h)
}

func fileStreamReference(path string) *comObject {
	filename, err := windows.UTF16PtrFromString(path)
	if err != nil {
		return nil
	}
	streamID := guid("905a0fe1-bc53-11df-8c49-001e4fc686da")
	var stream *comObject
	r, _, _ := fileStream.Call(uintptr(unsafe.Pointer(filename)), 0, uintptr(unsafe.Pointer(&streamID)), uintptr(unsafe.Pointer(&stream)))
	if int32(r) < 0 || stream == nil {
		return nil
	}
	defer stream.release()
	streamFactory := factory("Windows.Storage.Streams.RandomAccessStreamReference", "857309dc-3fbf-4e7d-986f-ef3b1a07a964")
	if streamFactory == nil {
		return nil
	}
	defer streamFactory.release()
	var result *comObject
	if int32(streamFactory.call(8, uintptr(unsafe.Pointer(stream)), uintptr(unsafe.Pointer(&result)))) < 0 {
		return nil
	}
	return result
}

func defaultEndpoint() string {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	r, _, _ := roInitialize.Call(1)
	if int32(r) < 0 {
		return ""
	}
	defer roUninitialize.Call()
	clsid := guid("bcde0395-e52f-467c-8e3d-c4579291692e")
	iid := guid("a95664d2-9614-4f35-a746-de8db63617e6")
	var enumerator *comObject
	r, _, _ = coCreate.Call(uintptr(unsafe.Pointer(&clsid)), 0, 1, uintptr(unsafe.Pointer(&iid)), uintptr(unsafe.Pointer(&enumerator)))
	if int32(r) < 0 || enumerator == nil {
		return ""
	}
	defer enumerator.release()
	var endpoint *comObject
	// IMMDeviceEnumerator::GetDefaultAudioEndpoint(eRender, eMultimedia).
	if int32(enumerator.call(4, 0, 1, uintptr(unsafe.Pointer(&endpoint)))) < 0 || endpoint == nil {
		return ""
	}
	defer endpoint.release()
	var id *uint16
	if int32(endpoint.call(5, uintptr(unsafe.Pointer(&id)))) < 0 || id == nil {
		return ""
	}
	defer windows.CoTaskMemFree(unsafe.Pointer(id))
	name := windows.UTF16PtrToString(id)
	index := strings.LastIndex(name, "{")
	if index < 0 {
		return ""
	}
	return name[index:]
}

func activeAudioEndpoint(m *mpv, selected string) string {
	if selected != "" && selected != "auto" {
		// When libmpv is available, trust an explicit route only while Windows
		// still enumerates it. A removed endpoint should resolve to the current
		// default so the profile state can recover.
		if m != nil {
			for _, device := range m.devices() {
				if strings.EqualFold(device.ID, selected) {
					return selected
				}
			}
		} else {
			return selected
		}
	}
	if endpoint := defaultEndpoint(); endpoint != "" {
		return "wasapi/" + endpoint
	}
	return ""
}
