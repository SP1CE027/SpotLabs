package main

import (
	crand "crypto/rand"
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"math/rand/v2"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"sync"
	"time"
)

type History struct {
	Last  int64 `json:"last"`
	Count int   `json:"count"`
}

type AudioProfilePreferences struct {
	Volume    float64 `json:"volume"`
	Device    string  `json:"device"`
	Exclusive bool    `json:"exclusive"`
}

const (
	audioProfileNormal = "normal"
	audioProfileIEM    = "iem"
)

type Saved struct {
	Current             string                             `json:"current"`
	Context             string                             `json:"context"`
	Position            float64                            `json:"position"`
	Paused              bool                               `json:"paused,omitempty"`
	Gapless             bool                               `json:"gapless,omitempty"`
	Queue               []string                           `json:"queue"`
	Priority            int                                `json:"queuePriority,omitempty"`
	Previous            []string                           `json:"previous"`
	Favorites           map[string]bool                    `json:"favorites"`
	CollectionFavorites map[string]bool                    `json:"collectionFavorites,omitempty"`
	History             map[string]History                 `json:"history"`
	Volume              float64                            `json:"volume"`
	Muted               bool                               `json:"muted"`
	Shuffle             bool                               `json:"shuffle"`
	Repeat              string                             `json:"repeat"`
	Exclusive           bool                               `json:"exclusive"`
	Device              string                             `json:"device"`
	AudioProfiles       map[string]AudioProfilePreferences `json:"audioProfiles,omitempty"`
	AudioProfileSchema  int                                `json:"audioProfileSchema,omitempty"`
	AudioProfile        string                             `json:"audioProfile,omitempty"`
	AudioAutomatic      bool                               `json:"audioAutomatic"`
	IEMEndpoint         string                             `json:"iemEndpoint,omitempty"`
	AudioLastEndpoint   string                             `json:"audioLastEndpoint,omitempty"`
}

type operation struct {
	Action  string   `json:"action"`
	ID      string   `json:"id"`
	Context string   `json:"context"`
	Queue   []string `json:"queue"`
	Value   float64  `json:"value"`
	Index   int      `json:"index"`
	Text    string   `json:"text"`
	Flag    bool     `json:"flag"`
}

func validCollectionFavorite(id string) bool {
	if len(id) > 2048 || strings.ContainsRune(id, 0) {
		return false
	}
	kind, key, found := strings.Cut(id, ":")
	if !found || strings.TrimSpace(key) == "" {
		return false
	}
	if kind == "artist" {
		return true
	}
	var album []string
	return kind == "album" && json.Unmarshal([]byte(key), &album) == nil && len(album) == 2 && strings.TrimSpace(album[1]) != ""
}

type Diagnostics struct {
	ExclusiveAvailable bool   `json:"exclusiveAvailable"`
	Engine             string `json:"engine"`
	Output             string `json:"output"`
	OutputRate         int    `json:"outputRate"`
	OutputFormat       string `json:"outputFormat"`
	OutputLayout       string `json:"outputLayout"`
	InputRate          int    `json:"inputRate"`
	InputFormat        string `json:"inputFormat"`
	InputChannels      int    `json:"inputChannels,omitempty"`
	InputBitrate       int64  `json:"inputBitrate,omitempty"`
	Mode               string `json:"mode"`
	Device             string `json:"device"`
	ReplayGain         string `json:"replayGain"`
	CustomFilters      string `json:"customFilters"`
	SignalPath         string `json:"signalPath"`
	NextTrackPrepared  bool   `json:"nextTrackPrepared,omitempty"`
	NativeTransition   bool   `json:"nativeTransition,omitempty"`
}

type State struct {
	Session        string      `json:"session"`
	Revision       uint64      `json:"revision"`
	Compact        bool        `json:"compact,omitempty"`
	Saved          Saved       `json:"saved"`
	Current        *Track      `json:"current"`
	Duration       float64     `json:"duration"`
	Playing        bool        `json:"playing"`
	Active         bool        `json:"active"`
	Loading        bool        `json:"loading"`
	Phase          string      `json:"phase"`
	Error          string      `json:"error"`
	Devices        []Device    `json:"devices"`
	Diagnostics    Diagnostics `json:"diagnostics"`
	LibraryVersion uint64      `json:"libraryVersion"`
}

type Player struct {
	listening             listeningLog
	mu                    sync.Mutex
	mpv                   *mpv
	lib                   *Library
	file                  string
	saved                 Saved
	lastSave              time.Time
	lastSeen              time.Time
	background            bool
	started               time.Time
	session               string
	revision              uint64
	active                Track
	entry                 int64
	successor             nativeSuccessor
	nativeConsidered      bool
	nativeHandoff         bool
	loading               bool
	fileLoaded            bool
	ended                 bool
	lastError             string
	fallback              bool
	exclusive             bool
	device                string
	retry                 int
	devices               []Device
	deviceAt              time.Time
	audioEndpointAt       time.Time
	audioPendingEndpoint  string
	audioPendingSince     time.Time
	audioManualOverride   bool
	audioOverrideEndpoint string
	temporaryOutputMute   bool
}

func newPlayer(engine *mpv, library *Library, base string) *Player {
	p := &Player{mpv: engine, lib: library, file: filepath.Join(base, "playback.json"), session: crand.Text()}
	p.saved = Saved{Volume: 100, Repeat: "off", Device: "auto"}
	if err := readJSON(p.file, &p.saved); err != nil {
		p.saved = Saved{Volume: 100, Repeat: "off", Device: "auto"}
	}
	if p.saved.Favorites == nil {
		p.saved.Favorites = map[string]bool{}
	}
	if p.saved.History == nil {
		p.saved.History = map[string]History{}
	}
	p.saved.Volume = min(100, max(0, p.saved.Volume))
	initializeAudioProfiles(&p.saved)
	previousEndpoint := p.saved.AudioLastEndpoint
	currentEndpoint := activeAudioEndpoint(p.mpv, p.saved.Device)
	if !p.saved.AudioAutomatic {
		if currentEndpoint != "" && strings.EqualFold(currentEndpoint, previousEndpoint) {
			p.audioManualOverride, p.audioOverrideEndpoint = true, currentEndpoint
		} else {
			p.saved.AudioAutomatic = true
			p.saved.AudioProfile = automaticAudioProfile(currentEndpoint, p.saved.IEMEndpoint)
			preferences := p.saved.AudioProfiles[p.saved.AudioProfile]
			p.saved.Volume = safeAudioProfileVolume(p.saved.Volume, preferences.Volume)
			p.saved.Device, p.saved.Exclusive = preferences.Device, preferences.Exclusive
		}
	}
	p.saved.AudioLastEndpoint = currentEndpoint
	p.audioEndpointAt = time.Now()
	p.saved.Priority = min(len(p.saved.Queue), max(0, p.saved.Priority))
	p.listening.load(filepath.Join(base, "listening.json"))
	return p
}

func initializeAudioProfiles(saved *Saved) {
	if saved.Device == "" {
		saved.Device = "auto"
	}
	legacy := saved.AudioProfiles == nil
	if legacy {
		normal := AudioProfilePreferences{Volume: saved.Volume, Device: saved.Device, Exclusive: saved.Exclusive}
		saved.AudioProfiles = map[string]AudioProfilePreferences{
			audioProfileNormal: normal,
			audioProfileIEM:    {Volume: min(25, normal.Volume), Device: "auto"},
		}
		saved.AudioAutomatic = true
	}
	for _, name := range []string{audioProfileNormal, audioProfileIEM} {
		prefs, exists := saved.AudioProfiles[name]
		if !exists {
			prefs = AudioProfilePreferences{Volume: saved.Volume, Device: "auto"}
			if name == audioProfileIEM {
				prefs.Volume = min(25, saved.Volume)
			}
		}
		prefs.Volume = min(100, max(0, prefs.Volume))
		if prefs.Device == "" {
			prefs.Device = "auto"
		}
		saved.AudioProfiles[name] = prefs
	}
	if saved.AudioProfile != audioProfileIEM {
		saved.AudioProfile = audioProfileNormal
	}
	saved.AudioProfileSchema = 1
	prefs := saved.AudioProfiles[saved.AudioProfile]
	// Keep the pre-profile fields in sync for old portable backups and UI code.
	saved.Device, saved.Exclusive = prefs.Device, prefs.Exclusive
}

func automaticAudioProfile(endpoint, iemEndpoint string) string {
	if endpoint != "" && iemEndpoint != "" && strings.EqualFold(endpoint, iemEndpoint) {
		return audioProfileIEM
	}
	return audioProfileNormal
}

func safeAudioProfileVolume(current, preferred float64) float64 {
	return min(100, max(0, min(current, preferred)))
}

func cloneAudioProfiles(profiles map[string]AudioProfilePreferences) map[string]AudioProfilePreferences {
	copy := make(map[string]AudioProfilePreferences, len(profiles))
	for name, preferences := range profiles {
		copy[name] = preferences
	}
	return copy
}

func (p *Player) persist() {
	p.revision++
	p.writePlayback()
}

func (p *Player) writePlayback() {
	if err := saveJSON(p.file, p.saved); err != nil {
		log.Printf("Playback data write: %v", err)
		return
	}
	p.lastSave = time.Now()
	p.listening.flush()
}

func (p *Player) state() State {
	p.lastSeen = time.Now()
	if time.Since(p.deviceAt) > 3*time.Second {
		p.devices, p.deviceAt = p.mpv.devices(), time.Now()
	}
	snapshot, _ := p.lib.snapshotFor(0)
	state := State{Session: p.session, Revision: p.revision, Saved: p.saved, Active: p.active.ID != "", Loading: p.loading, Phase: "stopped", Error: p.lastError, Devices: p.devices, LibraryVersion: snapshot.Version,
		Diagnostics: Diagnostics{ExclusiveAvailable: platformExclusive, Engine: p.mpv.property("mpv-version"), ReplayGain: p.mpv.property("options/replaygain"),
			CustomFilters: p.mpv.audioFilters(), SignalPath: "Original file to decoded PCM",
			NextTrackPrepared: p.successor.entry != 0, NativeTransition: p.nativeHandoff}}
	current := p.active
	if current.ID == "" {
		current, _ = p.lib.track(p.saved.Current)
	}
	if current.ID != "" {
		state.Current = &current
		state.Duration = current.Duration
	}
	if state.Active && !p.loading {
		state.Playing = p.isPlaying()
		if duration := p.mpv.number("duration"); duration > 0 {
			state.Duration = duration
		}
		d := &state.Diagnostics
		d.Output = p.mpv.property("current-ao")
		d.OutputRate = int(p.mpv.number("audio-out-params/samplerate"))
		d.OutputFormat = p.mpv.property("audio-out-params/format")
		d.OutputLayout = p.mpv.property("audio-out-params/channels")
		d.InputRate = int(p.mpv.number("audio-params/samplerate"))
		d.InputFormat = p.mpv.property("audio-params/format")
		d.InputChannels = int(p.mpv.number("audio-params/channel-count"))
		d.InputBitrate = int64(d.InputRate) * int64(d.InputChannels) * pcmSampleBits(d.InputFormat)
		if supportsAudioOutput(d.Output) && d.OutputRate > 0 {
			d.Mode, d.Device = defaultOutputMode, p.device
			for _, candidate := range p.devices {
				if candidate.ID == p.device {
					d.Device = candidate.Name
					break
				}
			}
			if p.exclusive {
				d.Mode = "Exclusive"
			}
		}
	}
	switch {
	case state.Loading:
		state.Phase = "loading"
	case state.Active && p.mpv.property("paused-for-cache") == "yes":
		state.Phase = "buffering"
	case state.Playing:
		state.Phase = "playing"
	case state.Active:
		state.Phase = "paused"
	case state.Error != "":
		state.Phase = "error"
	case p.ended:
		state.Phase = "ended"
	case p.saved.Paused && current.ID != "":
		state.Phase = "paused"
	}
	return state
}

func (p *Player) checkedTrack(id string) (Track, error) {
	track, ok := p.lib.track(id)
	if !ok {
		return Track{}, errors.New("track is no longer in the library")
	}
	info, err := p.lib.checkedMusicPath(track.path)
	if err != nil || !info.Mode().IsRegular() || info.Size() != track.Size || info.ModTime().UnixNano() != track.Modified {
		return Track{}, errors.New("track changed on disk; wait for the library to update")
	}
	return track, nil
}

func (p *Player) start(id string, position float64, paused, recoverOutput bool) error {
	track, err := p.checkedTrack(id)
	if err != nil {
		return err
	}
	return p.startTrack(track, position, paused, recoverOutput)
}

func (p *Player) startTrack(track Track, position float64, paused, recoverOutput bool) error {
	p.device, p.exclusive = p.saved.Device, platformExclusive && p.saved.Exclusive
	if !recoverOutput {
		p.retry = 0
		p.fallback = false
		p.lastError = ""
	}
	if recoverOutput || p.device == "" {
		p.device, p.exclusive = "auto", false
		p.fallback = true
		p.lastError = "The requested output was unavailable. Using the system default."
	}
	if p.mpv.property("audio-device") != p.device || (p.mpv.property("audio-exclusive") == "yes") != p.exclusive {
		if err := p.mpv.command("stop"); err != nil {
			return err
		}
		if platformExclusive {
			if err := p.mpv.command("set", "audio-exclusive", yesNo(p.exclusive)); err != nil {
				return err
			}
		}
		if err := p.mpv.command("set", "audio-device", p.device); err != nil {
			return err
		}
	}
	for _, settings := range [][2]string{{"pause", yesNo(paused)}, {"volume", number(p.saved.Volume)},
		{"mute", yesNo(outputMustStayMuted(p.saved.Muted, p.temporaryOutputMute))}} {
		if err := p.mpv.command("set", settings[0], settings[1]); err != nil {
			return err
		}
	}
	// FFprobe has already identified an audio demuxer, and libmpv has no network protocols.
	options := "demuxer-lavf-format=" + track.demux
	if position > 0 {
		options += ",start=" + number(position)
	}
	if err := p.mpv.loadAudio(track.path, "replace", options); err != nil {
		return err
	}
	p.entry = int64(p.mpv.number("playlist/0/id"))
	p.successor, p.nativeConsidered, p.nativeHandoff = nativeSuccessor{}, false, false
	p.fileLoaded = false
	p.listening.begin(track, position, recoverOutput || (p.active.ID == track.ID && position > 0))
	p.saved.Current, p.saved.Position = track.ID, position
	p.saved.Paused = paused
	p.ended = false
	p.active, p.loading, p.started = track, true, time.Now()
	p.lastSeen = time.Now()
	p.stageNativeSuccessor()
	p.persist()
	return nil
}

func number(value float64) string { return strconv.FormatFloat(value, 'f', 4, 64) }

func yesNo(value bool) string {
	if value {
		return "yes"
	}
	return "no"
}

func (p *Player) stop() error {
	if p.active.ID == "" {
		return nil
	}
	position := p.saved.Position
	if status := p.mpv.property("time-pos"); status != "" {
		position = p.mpv.number("time-pos")
	}
	if err := p.mpv.command("stop"); err != nil {
		return err
	}
	p.saved.Position = position
	p.active, p.loading = Track{}, false
	p.successor, p.nativeConsidered, p.nativeHandoff = nativeSuccessor{}, false, false
	p.listening.resetSample()
	p.persist()
	return nil
}

func (p *Player) next(automatic bool) error {
	if automatic && p.saved.Repeat == "one" && p.active.ID != "" {
		if track, err := p.checkedTrack(p.active.ID); err == nil {
			return p.startTrack(track, 0, false, false)
		}
	}
	previous := p.saved.Current
	removedUnavailable := false
	for len(p.saved.Queue) > 0 {
		index := 0
		if p.saved.Shuffle && p.saved.Priority == 0 {
			index = rand.IntN(len(p.saved.Queue))
		}
		// A deleted or replaced file can remain indexed until the watcher reconciles it.
		track, err := p.checkedTrack(p.saved.Queue[index])
		if err != nil {
			p.removeQueued(index)
			removedUnavailable = true
			continue
		}
		savedQueue := slices.Clone(p.saved.Queue)
		savedPrevious, savedPriority := p.saved.Previous, p.saved.Priority
		p.removeQueued(index)
		if previous != "" {
			p.saved.Previous = append(p.saved.Previous, previous)
			if p.saved.Repeat == "all" {
				p.saved.Queue = append(p.saved.Queue, previous)
			}
		}
		if err := p.startTrack(track, 0, false, false); err != nil {
			p.saved.Queue, p.saved.Previous, p.saved.Priority = savedQueue, savedPrevious, savedPriority
			if removedUnavailable {
				p.persist()
			}
			return err
		}
		return nil
	}
	if automatic {
		if p.saved.Repeat == "all" && p.active.ID != "" {
			if track, err := p.checkedTrack(p.active.ID); err == nil {
				return p.startTrack(track, 0, false, false)
			}
		}
		p.active, p.loading, p.saved.Position = Track{}, false, 0
		p.ended = true
		p.persist()
		return nil
	}
	if removedUnavailable {
		p.persist()
	}
	return errors.New("queue is empty")
}

func (p *Player) removeQueued(index int) {
	if index < p.saved.Priority {
		p.saved.Priority--
	}
	p.saved.Queue = slices.Delete(p.saved.Queue, index, index+1)
}

func (p *Player) fallbackOrFail() {
	if p.retry == 0 && (p.device != "auto" || p.exclusive) {
		p.retry++
		if p.start(p.active.ID, p.saved.Position, p.mpv.property("pause") == "yes", true) == nil {
			return
		}
	}
	p.lastError = "Playback failed. Check the audio device and file, then try again."
	log.Printf("Playback failure with device mode %s (exclusive %v)", p.device, p.exclusive)
	_ = p.stop()
}

func (p *Player) tick() {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.watchAudioEndpoint()
	if p.active.ID == "" {
		p.mpv.events()
		return
	}
	lease := 15 * time.Second
	if p.background {
		// A minimized CEF renderer can batch background timers to about once a minute.
		lease = 90 * time.Second
	}
	if time.Since(p.lastSeen) > lease {
		_ = p.stop()
		return
	}
	if p.consumeNativeEvents() {
		return
	}
	ready := supportsAudioOutput(p.mpv.property("current-ao")) && p.mpv.number("audio-out-params/samplerate") > 0
	if p.loading {
		if !p.fileLoaded || !ready {
			if time.Since(p.started) > 7*time.Second {
				p.fallbackOrFail()
			}
			return
		}
		p.loading = false
	}
	p.stageNativeSuccessor()
	if !ready && (p.mpv.property("idle-active") == "yes" || !p.loading) {
		p.fallbackOrFail()
		return
	}
	p.saved.Position = p.mpv.number("time-pos")
	if p.listening.observe(time.Now(), p.saved.Position, p.isPlaying()) {
		history := p.saved.History[p.active.ID]
		history.Last, history.Count = time.Now().Unix(), history.Count+1
		p.saved.History[p.active.ID] = history
		p.persist()
	}
	if time.Since(p.lastSave) > 12*time.Second {
		p.writePlayback()
	}
}

func (p *Player) consumeNativeEvents() bool {
	ended, loadedEntry := p.mpv.events()
	for _, event := range ended {
		if p.entry != 0 && event.entry != p.entry {
			continue
		}
		switch event.reason {
		case 0:
			if p.successor.entry != 0 {
				if p.adoptNativeSuccessor() {
					continue
				}
				p.skipStaleSuccessor()
			} else if err := p.next(true); err != nil {
				p.fallbackOrFail()
			}
			return true
		case 4, 5:
			p.fallbackOrFail()
			return true
		}
	}
	if p.loading && loadedEntry != 0 && (loadedEntry == p.entry || p.entry == 0 && p.mpv.property("path") == p.active.path) {
		p.fileLoaded, p.entry = true, loadedEntry
	}
	return false
}

func (p *Player) isPlaying() bool {
	return p.mpv.property("pause") == "no" && p.mpv.property("idle-active") == "no"
}

func (p *Player) setPaused(paused bool) error {
	if err := p.mpv.command("set", "pause", yesNo(paused)); err != nil {
		return err
	}
	if paused && !p.loading {
		if position, err := strconv.ParseFloat(p.mpv.property("time-pos"), 64); err == nil && position >= 0 {
			p.saved.Position = position
		}
	}
	p.saved.Paused = paused
	p.persist()
	return nil
}

func (p *Player) seek(position float64) error {
	if err := p.mpv.command("seek", number(position), "absolute+exact"); err != nil {
		return err
	}
	p.saved.Position = position
	p.listening.resetSample()
	p.persist()
	return nil
}

func (p *Player) applyLocked(op operation) error {
	p.lastSeen = time.Now()
	if p.active.ID != "" {
		p.consumeNativeEvents()
	}
	switch op.Action {
	case "queue", "remove", "reorder", "play-queued", "clear", "repeat", "shuffle", "gapless", "next", "previous":
		if err := p.disarmNativeSuccessor(); err != nil {
			return err
		}
		defer p.stageNativeSuccessor()
	}
	switch op.Action {
	case "play":
		if _, ok := p.lib.track(op.ID); !ok {
			return errors.New("unknown local track")
		}
		if len(op.Queue) > 25000 {
			return errors.New("queue is too large")
		}
		for _, id := range op.Queue {
			if _, ok := p.lib.track(id); !ok {
				return errors.New("a queue track no longer exists")
			}
		}
		queue, previous, context, priority := p.saved.Queue, p.saved.Previous, p.saved.Context, p.saved.Priority
		p.saved.Queue, p.saved.Previous, p.saved.Context, p.saved.Priority = op.Queue, nil, op.Context, 0
		if err := p.start(op.ID, 0, false, false); err != nil {
			p.saved.Queue, p.saved.Previous, p.saved.Context, p.saved.Priority = queue, previous, context, priority
			return err
		}
		return nil
	case "toggle":
		if p.active.ID != "" {
			return p.setPaused(p.mpv.property("pause") != "yes")
		}
		return p.start(p.saved.Current, p.saved.Position, false, false)
	case "pause":
		if p.active.ID != "" {
			return p.setPaused(true)
		}
	case "resume":
		if p.active.ID != "" {
			return p.setPaused(false)
		}
		return p.start(p.saved.Current, p.saved.Position, false, false)
	case "stop":
		p.ended = false
		if err := p.stop(); err != nil {
			return err
		}
		for deadline := time.Now().Add(1200 * time.Millisecond); p.mpv.property("current-ao") != ""; {
			if time.Now().After(deadline) {
				return errors.New("audio output is still closing")
			}
			time.Sleep(20 * time.Millisecond)
		}
		return nil
	case "seek":
		if p.active.ID == "" || p.loading || (op.ID != "" && op.ID != p.active.ID) || op.Value < 0 || op.Value > p.mpv.number("duration") {
			return errors.New("invalid playback position")
		}
		return p.seek(op.Value)
	case "next":
		return p.next(false)
	case "previous":
		if p.active.ID != "" && (p.saved.Position > 3 || len(p.saved.Previous) == 0) {
			return p.seek(0)
		}
		if len(p.saved.Previous) == 0 {
			return errors.New("no previous track")
		}
		index := len(p.saved.Previous) - 1
		id := p.saved.Previous[index]
		queue, previous, priority := p.saved.Queue, p.saved.Previous, p.saved.Priority
		p.saved.Previous = p.saved.Previous[:index]
		p.saved.Queue = append([]string{p.saved.Current}, p.saved.Queue...)
		p.saved.Priority++
		if err := p.start(id, 0, false, false); err != nil {
			p.saved.Queue, p.saved.Previous, p.saved.Priority = queue, previous, priority
			return err
		}
		return nil
	case "queue":
		if len(p.saved.Queue) >= 25000 {
			return errors.New("queue is full")
		}
		if _, ok := p.lib.track(op.ID); !ok {
			return errors.New("unknown local track")
		}
		if op.Flag {
			p.saved.Queue = append([]string{op.ID}, p.saved.Queue...)
			p.saved.Priority++
		} else {
			p.saved.Queue = append(p.saved.Queue, op.ID)
		}
	case "remove", "reorder", "play-queued":
		if op.Index < 0 || op.Index >= len(p.saved.Queue) || p.saved.Queue[op.Index] != op.ID {
			return errors.New("queue changed; try again")
		}
		switch op.Action {
		case "remove":
			p.removeQueued(op.Index)
		case "reorder":
			if op.Value != -1 && op.Value != 1 {
				return errors.New("invalid queue movement")
			}
			dest := op.Index + int(op.Value)
			if dest < 0 || dest >= len(p.saved.Queue) {
				return errors.New("invalid queue position")
			}
			p.saved.Queue[dest], p.saved.Queue[op.Index] = p.saved.Queue[op.Index], p.saved.Queue[dest]
		case "play-queued":
			queue, priority := slices.Clone(p.saved.Queue), p.saved.Priority
			p.removeQueued(op.Index)
			if err := p.start(op.ID, 0, false, false); err != nil {
				p.saved.Queue, p.saved.Priority = queue, priority
				return err
			}
			return nil
		}
	case "clear":
		p.saved.Queue, p.saved.Priority = nil, 0
	case "repeat":
		if !slices.Contains([]string{"off", "one", "all"}, op.Text) {
			return errors.New("invalid repeat mode")
		}
		p.saved.Repeat = op.Text
	case "shuffle":
		p.saved.Shuffle = op.Flag
	case "gapless":
		p.saved.Gapless = op.Flag
	case "volume":
		if op.Value < 0 || op.Value > 100 {
			return errors.New("volume must be between 0 and 100")
		}
		if err := p.mpv.command("set", "volume", number(op.Value)); err != nil {
			return err
		}
		p.saved.Volume = op.Value
		prefs := p.saved.AudioProfiles[p.saved.AudioProfile]
		prefs.Volume = op.Value
		p.saved.AudioProfiles[p.saved.AudioProfile] = prefs
	case "mute":
		if err := p.mpv.command("set", "mute", yesNo(op.Flag)); err != nil {
			return err
		}
		p.saved.Muted = op.Flag
	case "favorite":
		if _, ok := p.lib.track(op.ID); !ok {
			return errors.New("unknown local track")
		}
		if op.Flag {
			p.saved.Favorites[op.ID] = true
		} else {
			delete(p.saved.Favorites, op.ID)
		}
	case "favorite-collection":
		if !validCollectionFavorite(op.ID) {
			return errors.New("choose a valid local album or artist")
		}
		if op.Flag {
			if p.saved.CollectionFavorites == nil {
				p.saved.CollectionFavorites = make(map[string]bool)
			}
			if len(p.saved.CollectionFavorites) >= 10000 && !p.saved.CollectionFavorites[op.ID] {
				return errors.New("the collection favorites limit was reached")
			}
			p.saved.CollectionFavorites[op.ID] = true
		} else {
			delete(p.saved.CollectionFavorites, op.ID)
		}
	case "output":
		if op.Flag && !platformExclusive {
			return errors.New("exclusive output is unavailable on this platform")
		}
		if op.Text == "auto" || slices.ContainsFunc(p.mpv.devices(), func(d Device) bool { return d.ID == op.Text }) {
			previous := p.saved
			previous.AudioProfiles = cloneAudioProfiles(p.saved.AudioProfiles)
			p.saved.Device, p.saved.Exclusive = op.Text, op.Flag
			prefs := p.saved.AudioProfiles[p.saved.AudioProfile]
			prefs.Device, prefs.Exclusive = op.Text, op.Flag
			p.saved.AudioProfiles[p.saved.AudioProfile] = prefs
			if p.active.ID != "" {
				if err := p.restartCurrentOutput(); err != nil {
					p.saved = previous
					if rollbackErr := p.restartCurrentOutput(); rollbackErr != nil {
						p.pauseAfterOutputFailure(rollbackErr)
					}
					return err
				}
			}
			if endpoint := activeAudioEndpoint(p.mpv, p.saved.Device); endpoint != "" &&
				!strings.EqualFold(endpoint, p.saved.AudioLastEndpoint) {
				if err := p.updateAudioEndpoint(endpoint); err != nil {
					return err
				}
			}
		} else {
			return errors.New("audio device is unavailable")
		}
	case "audio-profile":
		if op.Text != audioProfileNormal && op.Text != audioProfileIEM {
			return errors.New("choose Normal Mode or IEM Mode")
		}
		if err := p.switchAudioProfile(op.Text, false); err != nil {
			return err
		}
	case "audio-auto":
		endpoint := activeAudioEndpoint(p.mpv, p.saved.Device)
		if op.Flag {
			if err := p.switchAudioProfile(automaticAudioProfile(endpoint, p.saved.IEMEndpoint), true); err != nil {
				return err
			}
		} else {
			p.saved.AudioAutomatic = false
			p.audioManualOverride, p.audioOverrideEndpoint = true, endpoint
			if endpoint != "" {
				p.saved.AudioLastEndpoint = endpoint
			}
		}
	case "iem-endpoint":
		if op.Text != "" && !slices.ContainsFunc(p.mpv.devices(), func(d Device) bool { return d.ID == op.Text && d.ID != "auto" }) {
			return errors.New("select an available, named audio endpoint")
		}
		previousEndpoint := p.saved.IEMEndpoint
		p.saved.IEMEndpoint = op.Text
		endpoint := activeAudioEndpoint(p.mpv, p.saved.Device)
		if p.saved.AudioAutomatic {
			if err := p.switchAudioProfile(automaticAudioProfile(endpoint, p.saved.IEMEndpoint), true); err != nil {
				p.saved.IEMEndpoint = previousEndpoint
				return err
			}
			if endpoint != "" {
				p.saved.AudioLastEndpoint = endpoint
			}
		}
	default:
		return fmt.Errorf("unknown playback command")
	}
	p.persist()
	return nil
}

func (p *Player) switchAudioProfile(profile string, automatic bool) error {
	if profile != audioProfileNormal && profile != audioProfileIEM {
		return errors.New("invalid audio profile")
	}
	if p.saved.AudioProfiles == nil {
		initializeAudioProfiles(&p.saved)
	}
	preferences, exists := p.saved.AudioProfiles[profile]
	if !exists {
		return errors.New("audio profile preferences are unavailable")
	}
	previous := p.saved
	previous.AudioProfiles = cloneAudioProfiles(p.saved.AudioProfiles)
	previousManualOverride, previousOverrideEndpoint := p.audioManualOverride, p.audioOverrideEndpoint
	currentVolume := p.saved.Volume
	if p.active.ID != "" {
		if volume := p.mpv.number("volume"); volume >= 0 && volume <= 100 {
			currentVolume = volume
		}
	}
	// A profile switch may lower the current level but never raises it. The
	// selected profile's preferred volume remains saved for an explicit slider
	// adjustment by the user.
	profileChanged := p.saved.AudioProfile != profile
	deviceChanged := p.saved.Device != preferences.Device || p.saved.Exclusive != preferences.Exclusive
	p.saved.AudioProfile = profile
	p.saved.AudioAutomatic = automatic
	if automatic {
		p.audioManualOverride, p.audioOverrideEndpoint = false, ""
	} else {
		p.audioManualOverride, p.audioOverrideEndpoint = true, p.saved.AudioLastEndpoint
	}
	p.saved.Device, p.saved.Exclusive = preferences.Device, preferences.Exclusive
	p.saved.Volume = safeAudioProfileVolume(currentVolume, preferences.Volume)
	if err := p.mpv.command("set", "volume", number(p.saved.Volume)); err != nil {
		p.saved = previous
		p.audioManualOverride, p.audioOverrideEndpoint = previousManualOverride, previousOverrideEndpoint
		return err
	}
	if deviceChanged && p.active.ID != "" {
		if err := p.restartCurrentOutput(); err != nil {
			volume := p.saved.Volume
			p.saved = previous
			p.saved.Volume = min(p.saved.Volume, volume)
			p.audioManualOverride, p.audioOverrideEndpoint = previousManualOverride, previousOverrideEndpoint
			if rollbackErr := p.restartCurrentOutput(); rollbackErr != nil {
				p.pauseAfterOutputFailure(rollbackErr)
			}
			return err
		}
		p.saved.AudioLastEndpoint = activeAudioEndpoint(p.mpv, p.saved.Device)
		if !automatic {
			p.audioOverrideEndpoint = p.saved.AudioLastEndpoint
		}
	}
	if profileChanged || deviceChanged || previous.Volume != p.saved.Volume || previous.AudioAutomatic != p.saved.AudioAutomatic {
		p.persist()
	}
	return nil
}

func (p *Player) restartCurrentOutput() error {
	if p.active.ID == "" {
		return nil
	}
	position := p.saved.Position
	if current := p.mpv.number("time-pos"); current >= 0 {
		position = current
	}
	paused := p.mpv.property("pause") == "yes"
	wasMuted := p.mpv.property("mute") == "yes"
	keepMuted := outputMustStayMuted(wasMuted, p.saved.Muted)
	if !wasMuted {
		if err := p.mpv.command("set", "mute", "yes"); err != nil {
			return err
		}
	}
	previousTemporaryMute := p.temporaryOutputMute
	p.temporaryOutputMute = true
	if err := p.start(p.active.ID, position, paused, false); err != nil {
		p.temporaryOutputMute = previousTemporaryMute
		if !keepMuted {
			_ = p.mpv.command("set", "mute", "no")
		}
		return err
	}
	p.temporaryOutputMute = previousTemporaryMute
	if !keepMuted {
		if err := p.mpv.command("set", "mute", "no"); err != nil {
			return err
		}
	}
	return nil
}

func outputMustStayMuted(wasMuted, savedMuted bool) bool { return wasMuted || savedMuted }

func (p *Player) pauseAfterOutputFailure(cause error) {
	_ = p.mpv.command("set", "pause", "yes")
	p.saved.Paused = true
	p.lastError = "The selected audio output could not be reopened; playback was paused. " + cause.Error()
	p.persist()
}

func (p *Player) watchAudioEndpoint() {
	if time.Since(p.audioEndpointAt) < 500*time.Millisecond {
		return
	}
	p.audioEndpointAt = time.Now()
	endpoint := activeAudioEndpoint(p.mpv, p.saved.Device)
	if strings.EqualFold(p.saved.AudioLastEndpoint, endpoint) {
		p.audioPendingEndpoint = ""
		return
	}
	if p.audioPendingEndpoint != endpoint {
		p.audioPendingEndpoint, p.audioPendingSince = endpoint, time.Now()
		return
	}
	if time.Since(p.audioPendingSince) < 750*time.Millisecond {
		return
	}
	p.audioPendingEndpoint = ""
	if err := p.updateAudioEndpoint(endpoint); err != nil {
		log.Printf("Automatic audio profile update: %v", err)
	}
}

func (p *Player) updateAudioEndpoint(endpoint string) error {
	if strings.EqualFold(p.saved.AudioLastEndpoint, endpoint) {
		return nil
	}
	previous := p.saved
	previous.AudioProfiles = cloneAudioProfiles(p.saved.AudioProfiles)
	previousManualOverride, previousOverrideEndpoint := p.audioManualOverride, p.audioOverrideEndpoint
	p.saved.AudioLastEndpoint = endpoint
	if endpoint == "" || p.saved.AudioAutomatic || p.audioManualOverride && !strings.EqualFold(endpoint, p.audioOverrideEndpoint) {
		if err := p.switchAudioProfile(automaticAudioProfile(endpoint, p.saved.IEMEndpoint), true); err != nil {
			p.saved = previous
			p.audioManualOverride, p.audioOverrideEndpoint = previousManualOverride, previousOverrideEndpoint
			return err
		}
	}
	p.persist()
	return nil
}
