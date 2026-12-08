package main

import (
	"errors"
	"fmt"
	"maps"
	"math"
	"path/filepath"
	"regexp"
	"slices"
	"strings"
)

type portableTrack struct {
	Root     int
	Path     string
	ID       string
	Favorite bool
	History  History
}

type portableSettings struct {
	Volume  float64
	Muted   bool
	Shuffle bool
	Repeat  string
	Gapless *bool `json:",omitempty"`
}

type portableData struct {
	Version             int
	RootNames           []string
	Tracks              []portableTrack
	Settings            portableSettings
	SmartPlaylists      []smartPlaylist
	CollectionFavorites map[string]bool `json:",omitempty"`
}

var portableID = regexp.MustCompile("^[0-9a-f]{32}$")

func (lib *Library) trackReferences() (map[string]portableTrack, map[string]string, []string) {
	roots := lib.musicRoots()
	names := make([]string, len(roots))
	for i, root := range roots {
		names[i] = filepath.Base(root)
		if names[i] == root || names[i] == string(filepath.Separator) {
			names[i] = fmt.Sprintf("Library %d", i+1)
		}
	}
	lib.mu.RLock()
	defer lib.mu.RUnlock()
	references := make(map[string]portableTrack, len(lib.index))
	ids := make(map[string]string, len(lib.index))
	for id, track := range lib.index {
		root := -1
		for i, candidate := range roots {
			if pathWithin(candidate, track.path) && (root < 0 || len(candidate) > len(roots[root])) {
				root = i
			}
		}
		if root < 0 {
			continue
		}
		relative, err := filepath.Rel(roots[root], track.path)
		if err != nil {
			continue
		}
		item := portableTrack{Root: root, Path: filepath.ToSlash(relative), ID: id}
		references[id] = item
		ids[portablePathKey(root, item.Path)] = id
	}
	return references, ids, names
}

func portablePathKey(root int, path string) string {
	return fmt.Sprintf("%d:%s", root, pathKey(path))
}

func (p *Player) exportPortable() (portableData, error) {
	refs, _, names := p.lib.trackReferences()
	smart, err := p.lib.smartPlaylists()
	if err != nil {
		return portableData{}, err
	}
	gapless := p.saved.Gapless
	result := portableData{Version: 1, RootNames: names, Tracks: []portableTrack{}, SmartPlaylists: smart,
		CollectionFavorites: maps.Clone(p.saved.CollectionFavorites),
		Settings: portableSettings{Volume: p.saved.Volume, Muted: p.saved.Muted, Shuffle: p.saved.Shuffle,
			Repeat: p.saved.Repeat, Gapless: &gapless}}
	touched := map[string]bool{}
	for id := range p.saved.Favorites {
		touched[id] = true
	}
	for id := range p.saved.History {
		touched[id] = true
	}
	for id := range touched {
		if !portableID.MatchString(id) {
			continue
		}
		item, available := refs[id]
		if !available {
			item = portableTrack{Root: -1, ID: id}
		}
		item.Favorite, item.History = p.saved.Favorites[id], p.saved.History[id]
		result.Tracks = append(result.Tracks, item)
	}
	slices.SortFunc(result.Tracks, func(a, b portableTrack) int { return strings.Compare(a.ID, b.ID) })
	return result, nil
}

func (p *Player) importPortable(data portableData) (int, error) {
	if data.Version != 1 || len(data.Tracks) > 100000 || len(data.RootNames) > maxMusicRoots {
		return 0, errors.New("unsupported SpotLabs backup format")
	}
	if p.active.ID != "" {
		return 0, errors.New("stop local playback before importing settings")
	}
	settings := data.Settings
	if math.IsNaN(settings.Volume) || settings.Volume < 0 || settings.Volume > 100 ||
		!slices.Contains([]string{"off", "one", "all"}, settings.Repeat) {
		return 0, errors.New("invalid portable playback settings")
	}
	if err := validateSmartPlaylists(data.SmartPlaylists); err != nil {
		return 0, err
	}
	priorSmart, err := p.lib.smartPlaylists()
	if err != nil {
		return 0, err
	}
	byID := make(map[string]smartPlaylist)
	for _, item := range data.SmartPlaylists {
		byID[item.ID] = item
	}
	for _, item := range priorSmart {
		if _, exists := byID[item.ID]; !exists {
			data.SmartPlaylists = append(data.SmartPlaylists, item)
		}
	}
	if err := validateSmartPlaylists(data.SmartPlaylists); err != nil {
		return 0, err
	}
	refs, ids, _ := p.lib.trackReferences()
	next := p.saved
	if len(data.CollectionFavorites) > 10000 {
		return 0, errors.New("too many portable collection favorites")
	}
	if len(data.CollectionFavorites) > 0 {
		next.CollectionFavorites = make(map[string]bool, len(p.saved.CollectionFavorites))
		maps.Copy(next.CollectionFavorites, p.saved.CollectionFavorites)
		for id, value := range data.CollectionFavorites {
			if !value || !validCollectionFavorite(id) {
				return 0, errors.New("invalid portable collection favorite")
			}
			next.CollectionFavorites[id] = true
		}
		if len(next.CollectionFavorites) > 10000 {
			return 0, errors.New("the merged collection favorites limit was reached")
		}
	}
	next.Favorites = make(map[string]bool, len(p.saved.Favorites))
	for id, value := range p.saved.Favorites {
		next.Favorites[id] = value
	}
	next.History = make(map[string]History, len(p.saved.History))
	for id, value := range p.saved.History {
		next.History[id] = value
	}
	unmatched := 0
	for _, item := range data.Tracks {
		if !portableID.MatchString(item.ID) || item.History.Last < 0 || item.History.Count < 0 ||
			item.Root < -1 || item.Root >= len(data.RootNames) || len(item.Path) > 4096 {
			return 0, errors.New("invalid portable track reference")
		}
		id := ids[portablePathKey(item.Root, item.Path)]
		if id == "" && refs[item.ID].ID != "" {
			id = item.ID
		}
		if id == "" {
			unmatched++
			continue
		}
		if item.Favorite {
			next.Favorites[id] = true
		}
		previous := next.History[id]
		if item.History.Count > 0 {
			next.History[id] = History{Last: max(previous.Last, item.History.Last), Count: max(previous.Count, item.History.Count)}
		}
	}
	next.Volume, next.Muted, next.Shuffle, next.Repeat = settings.Volume, settings.Muted, settings.Shuffle, settings.Repeat
	if settings.Gapless != nil {
		next.Gapless = *settings.Gapless
	}
	if err := p.lib.saveSmartPlaylists(data.SmartPlaylists); err != nil {
		return 0, err
	}
	if err := saveJSON(p.file, next); err != nil {
		if rollback := p.lib.saveSmartPlaylists(priorSmart); rollback != nil {
			return 0, errors.Join(err, rollback)
		}
		return 0, err
	}
	p.saved = next
	p.revision++
	return unmatched, nil
}
