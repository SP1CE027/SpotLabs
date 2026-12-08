package main

import (
	"fmt"
	"time"
)

type nativeSuccessor struct {
	entry int64
	id    string
}

func compatibleForGapless(current, next Track) bool {
	return current.Codec != "" && current.Codec == next.Codec && current.Rate > 0 && current.Rate == next.Rate &&
		current.Bits == next.Bits && current.Channels > 0 && current.Channels == next.Channels
}

func (p *Player) stageNativeSuccessor() {
	if p.nativeConsidered || p.active.ID == "" || p.entry == 0 {
		return
	}
	p.nativeConsidered = true
	if !p.saved.Gapless || p.saved.Repeat == "one" || len(p.saved.Queue) == 0 || p.saved.Shuffle && p.saved.Priority == 0 {
		return
	}
	track, err := p.checkedTrack(p.saved.Queue[0])
	if err != nil || !compatibleForGapless(p.active, track) {
		return
	}
	position := int(p.mpv.number("playlist-pos"))
	count := int(p.mpv.number("playlist-count"))
	if position < 0 || count != position+1 || p.nativeEntry(position) != p.entry {
		p.nativeConsidered = false // loadfile can return before mpv marks the playing entry.
		return
	}
	if position > 0 {
		if p.mpv.command("playlist-clear") != nil || p.nativeEntry(0) != p.entry {
			return
		}
		count = 1
	}
	if err := p.mpv.loadAudio(track.path, "append", "demuxer-lavf-format="+track.demux); err != nil {
		return
	}
	if entry := p.nativeEntry(count); entry != 0 {
		p.successor = nativeSuccessor{entry: entry, id: track.ID}
	} else {
		_ = p.mpv.command("playlist-clear")
	}
}

func (p *Player) nativeEntry(index int) int64 {
	return int64(p.mpv.number(fmt.Sprintf("playlist/%d/id", index)))
}

// Clearing future entries leaves any file that crossed the boundary before the command.
func (p *Player) disarmNativeSuccessor() error {
	p.nativeConsidered = false
	if p.successor.entry == 0 {
		return nil
	}
	if err := p.mpv.command("playlist-clear"); err != nil {
		return err
	}
	if p.nativeEntry(0) == p.successor.entry {
		if !p.adoptNativeSuccessor() {
			p.skipStaleSuccessor()
		}
	} else {
		p.successor = nativeSuccessor{}
	}
	return nil
}

func (p *Player) adoptNativeSuccessor() bool {
	if len(p.saved.Queue) == 0 || p.saved.Queue[0] != p.successor.id {
		return false
	}
	track, err := p.checkedTrack(p.successor.id)
	if err != nil {
		return false
	}
	previous := p.active.ID
	p.removeQueued(0)
	p.saved.Previous = append(p.saved.Previous, previous)
	if p.saved.Repeat == "all" {
		p.saved.Queue = append(p.saved.Queue, previous)
	}
	p.saved.Current, p.saved.Position = track.ID, 0
	p.saved.Paused = p.mpv.property("pause") == "yes"
	p.entry, p.active = p.successor.entry, track
	p.loading, p.fileLoaded, p.ended = true, false, false
	p.successor, p.nativeConsidered, p.nativeHandoff = nativeSuccessor{}, false, true
	p.started = time.Now()
	p.listening.begin(track, 0, false)
	p.persist()
	return true
}

func (p *Player) skipStaleSuccessor() {
	if len(p.saved.Queue) > 0 && p.saved.Queue[0] == p.successor.id {
		p.removeQueued(0)
	}
	p.successor, p.nativeConsidered = nativeSuccessor{}, false
	_ = p.mpv.command("stop")
	if err := p.next(true); err != nil {
		p.fallbackOrFail()
	}
}
