package main

import (
	"cmp"
	"log"
	"math"
	"slices"
	"time"
)

type listeningEntry struct {
	Title, Artist string
	Seconds       float64
	Plays         int
	Last          time.Time
}

type listeningLog struct {
	days     map[string]map[string]listeningEntry
	file     string
	dirty    bool
	track    Track
	played   float64
	counted  bool
	position float64
	at       time.Time
}

func (l *listeningLog) load(file string) {
	l.file = file
	if err := readJSON(file, &l.days); err != nil || l.days == nil {
		l.days = make(map[string]map[string]listeningEntry)
	}
}

func (l *listeningLog) flush() {
	if !l.dirty {
		return
	}
	if err := saveJSON(l.file, l.days); err != nil {
		log.Printf("Listening statistics write failed: %v", err)
		return
	}
	l.dirty = false
}

func (l *listeningLog) begin(track Track, position float64, continued bool) {
	if !continued || l.track.ID != track.ID {
		l.played, l.counted = 0, false
	}
	l.track, l.position = track, position
	l.resetSample()
}

func (l *listeningLog) resetSample() { l.at = time.Time{} }

func (l *listeningLog) observe(now time.Time, position float64, playing bool) bool {
	prior, elapsed := l.position, now.Sub(l.at).Seconds()
	l.position, l.at = position, now
	advance := position - prior
	// Seek jumps, pauses and long gaps don't count as listening.
	if !playing || elapsed <= 0 || elapsed > 2 || advance <= 0 || advance > elapsed+0.35 || l.track.ID == "" {
		return false
	}
	seconds := math.Min(advance, elapsed)
	l.played += seconds
	day := now.Format(time.DateOnly)
	if l.days[day] == nil {
		l.days[day] = make(map[string]listeningEntry)
	}
	entry := l.days[day][l.track.ID]
	entry.Title, entry.Artist, entry.Last = l.track.Title, l.track.Artist, now
	entry.Seconds += seconds
	threshold := max(1, min(30, l.track.Duration/2))
	qualified := !l.counted && l.played >= threshold
	if qualified {
		entry.Plays++
		l.counted = true
	}
	l.days[day][l.track.ID] = entry
	l.dirty = true
	return qualified
}

type listeningStats struct {
	Seconds  float64
	Plays    int
	Tracks   []listeningEntry
	Artists  []listeningEntry
	Recent   []listeningEntry
	Activity map[string]float64
}

func (l *listeningLog) statistics(period string, now time.Time) listeningStats {
	var first string
	switch period {
	case "week":
		first = now.AddDate(0, 0, -6).Format(time.DateOnly)
	case "month":
		first = now.AddDate(0, 0, -29).Format(time.DateOnly)
	case "year":
		first = time.Date(now.Year(), 1, 1, 0, 0, 0, 0, now.Location()).Format(time.DateOnly)
	}
	tracks := make(map[string]listeningEntry)
	artists := make(map[string]listeningEntry)
	stats := listeningStats{Activity: make(map[string]float64)}
	for day, entries := range l.days {
		if day < first {
			continue
		}
		for id, entry := range entries {
			stats.Seconds += entry.Seconds
			stats.Plays += entry.Plays
			stats.Activity[day] += entry.Seconds
			track := tracks[id]
			if entry.Last.After(track.Last) {
				track.Title, track.Artist, track.Last = entry.Title, entry.Artist, entry.Last
			}
			track.Seconds += entry.Seconds
			track.Plays += entry.Plays
			tracks[id] = track
			if entry.Artist != "" {
				artist := artists[entry.Artist]
				artist.Artist = entry.Artist
				artist.Seconds += entry.Seconds
				artist.Plays += entry.Plays
				artists[entry.Artist] = artist
			}
		}
	}
	for _, entry := range tracks {
		stats.Tracks = append(stats.Tracks, entry)
		stats.Recent = append(stats.Recent, entry)
	}
	for _, entry := range artists {
		stats.Artists = append(stats.Artists, entry)
	}
	rank := func(a, b listeningEntry) int {
		if order := cmp.Compare(b.Plays, a.Plays); order != 0 {
			return order
		}
		if order := cmp.Compare(b.Seconds, a.Seconds); order != 0 {
			return order
		}
		if order := cmp.Compare(a.Title, b.Title); order != 0 {
			return order
		}
		return cmp.Compare(a.Artist, b.Artist)
	}
	slices.SortFunc(stats.Tracks, rank)
	slices.SortFunc(stats.Artists, rank)
	slices.SortFunc(stats.Recent, func(a, b listeningEntry) int { return b.Last.Compare(a.Last) })
	stats.Tracks = stats.Tracks[:min(10, len(stats.Tracks))]
	stats.Artists = stats.Artists[:min(10, len(stats.Artists))]
	stats.Recent = stats.Recent[:min(10, len(stats.Recent))]
	return stats
}
