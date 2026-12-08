package main

import (
	"context"
	"crypto/sha256"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"log"
	"os"
	"path/filepath"
	"reflect"
	"slices"
	"strconv"
	"strings"
	"sync"
	"time"
	"unicode/utf8"

	"github.com/fsnotify/fsnotify"
)

const audioFormats = "aac,aiff,alac,ape,asf,dsf,flac,mp3,mov,mp4,m4a,3gp,3g2,mj2,ogg,tta,w64,wav,wv"

var audioExtensions = strings.Fields(".aac .aif .aiff .alac .ape .flac .m4a .mp3 .mp4 .ogg .oga .opus .tta .wav .w64 .wma .wv")
var coverNames = strings.Fields("cover.jpg cover.png cover.jpeg folder.jpg folder.png album.jpg album.png front.jpg front.png")

type Track struct {
	ID               string            `json:"id"`
	Title            string            `json:"title"`
	Artist           string            `json:"artist"`
	Album            string            `json:"album"`
	Filename         string            `json:"filename"`
	Folder           string            `json:"folder"`
	Duration         float64           `json:"duration"`
	Codec            string            `json:"codec"`
	Rate             int               `json:"rate"`
	Bits             int               `json:"bits"`
	Channels         int               `json:"channels"`
	Bitrate          int64             `json:"bitrate"`
	ContainerBitrate int64             `json:"containerBitrate,omitempty"`
	Container        string            `json:"container,omitempty"`
	Size             int64             `json:"size"`
	Tags             map[string]string `json:"tags"`
	Picture          bool              `json:"picture"`
	Art              string            `json:"art"`
	Modified         int64             `json:"-"`
	Added            int64             `json:"added,omitempty"`
	demux            string
	path             string
	cover            string
}

type Playlist struct {
	ID, Name, Art   string
	Count           int
	Duration        float64
	cover, fallback string
	directory       string
}

type cachedTrack struct {
	Path, Demux string
	Modified    int64
	Track       Track
}

type libraryCache struct {
	Version int
	Root    string
	Tracks  []cachedTrack
}

type librarySnapshot struct {
	Version   uint64     `json:"version"`
	Playlists []Playlist `json:"playlists"`
	Tracks    []Track    `json:"tracks"`
	Error     string     `json:"error"`
}

type Library struct {
	editMu               sync.Mutex
	aliasMu              sync.RWMutex
	aliases              map[string]string
	root, tools, data    string
	rootsMu              sync.RWMutex
	extraRoots           []string
	rescan               chan struct{}
	mu                   sync.RWMutex
	index                map[string]Track
	snapshot             librarySnapshot
	cache                map[string]Track
	artMu                sync.Mutex
	oggPython, oggEditor string
}

func newLibrary(root, tools, data string) *Library {
	lib := &Library{root: root, tools: tools, data: data, index: make(map[string]Track), cache: make(map[string]Track), rescan: make(chan struct{}, 1)}
	_ = readJSON(filepath.Join(data, "library-roots.json"), &lib.extraRoots)
	lib.extraRoots = normalizeMusicRoots(root, lib.extraRoots)
	_ = readJSON(filepath.Join(data, "track-identities.json"), &lib.aliases)
	var saved libraryCache
	if readJSON(filepath.Join(data, "library.json"), &saved) == nil && saved.Version == 3 && saved.Root == root {
		for _, entry := range saved.Tracks {
			t := entry.Track
			normalizeEditableTags(t.Tags)
			t.path, t.demux, t.Modified = entry.Path, entry.Demux, entry.Modified
			lib.cache[entry.Path] = t
		}
	}
	return lib
}

func trackID(path string) string {
	return fmt.Sprintf("%x", sha256.Sum256([]byte(pathKey(path))))[:32]
}

func checkedPath(root, path string) (fs.FileInfo, error) {
	relative, err := filepath.Rel(root, path)
	if err != nil || relative == ".." || strings.HasPrefix(relative, ".."+string(os.PathSeparator)) {
		return nil, errors.New("outside the music library")
	}
	for current := path; ; current = filepath.Dir(current) {
		info, err := os.Lstat(current)
		if err != nil {
			return nil, err
		}
		if reparse(info) {
			return nil, errors.New("library links and junctions are excluded")
		}
		if pathKey(current) == pathKey(root) {
			return os.Lstat(path)
		}
	}
}

func (lib *Library) track(id string) (Track, bool) {
	lib.mu.RLock()
	defer lib.mu.RUnlock()
	track, ok := lib.index[id]
	return track, ok
}

func (lib *Library) lyrics(id string) string {
	track, found := lib.track(id)
	if !found {
		return ""
	}
	plain := ""
	for _, key := range []string{"syncedlyrics", "lyrics", "unsyncedlyrics"} {
		if text := strings.TrimSpace(track.Tags[key]); text != "" {
			if timedLyric.MatchString(text) {
				return text
			}
			if plain == "" {
				plain = text
			}
		}
	}
	name := strings.TrimSuffix(track.path, filepath.Ext(track.path)) + ".lrc"
	const limit = 256 << 10
	info, err := lib.checkedMusicPath(name)
	if err != nil || !info.Mode().IsRegular() || info.Size() > limit {
		return plain
	}
	file, err := os.Open(name)
	if err != nil {
		return plain
	}
	defer file.Close()
	text, err := io.ReadAll(io.LimitReader(file, limit+1))
	if err != nil || len(text) > limit || !utf8.Valid(text) {
		return plain
	}
	sidecar := strings.TrimSpace(strings.TrimPrefix(string(text), "\ufeff"))
	if timedLyric.MatchString(sidecar) || plain == "" {
		return sidecar
	}
	return plain
}

func (lib *Library) snapshotFor(version uint64) (librarySnapshot, bool) {
	lib.mu.RLock()
	defer lib.mu.RUnlock()
	return lib.snapshot, version != lib.snapshot.Version
}

func (lib *Library) watch(ctx context.Context) {
	watcher, err := fsnotify.NewWatcher()
	var changes <-chan fsnotify.Event
	var failures <-chan error
	if err == nil {
		defer watcher.Close()
		changes, failures = watcher.Events, watcher.Errors
	} else {
		log.Printf("Library watcher unavailable: %v", err)
	}
	timer := time.NewTimer(0)
	defer timer.Stop()
	reconcile := time.NewTicker(45 * time.Second)
	defer reconcile.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case _, open := <-changes:
			if !open {
				changes = nil
				continue
			}
			timer.Reset(450 * time.Millisecond)
		case err, open := <-failures:
			if !open {
				failures = nil
				continue
			}
			log.Printf("Library watcher reconciliation: %v", err)
			timer.Reset(450 * time.Millisecond)
		case <-lib.rescan:
			timer.Reset(0)
		case <-reconcile.C:
			timer.Reset(0)
		case <-timer.C:
			if lib.scan(ctx, watcher) {
				timer.Reset(5 * time.Second)
			}
		}
	}
}

func (lib *Library) scan(ctx context.Context, watcher *fsnotify.Watcher) bool {
	roots := lib.musicRoots()
	start := time.Now()
	playlists := map[string]*Playlist{"all": {ID: "all", Name: "All Songs"}, "unfiled": {ID: "unfiled", Name: "Unfiled Music"}}
	tracks := []Track{}
	cache := make(map[string]Track)
	dirs := make(map[string]bool)
	watched := make(map[string]bool)
	retry := false
	failedFiles := 0
	warning := ""
	if watcher != nil {
		for _, path := range watcher.WatchList() {
			watched[path] = true
		}
	}
	unavailable := 0
	partial := false
	for _, root := range roots {
		rootInfo, rootErr := checkedPath(root, root)
		if rootErr != nil || !rootInfo.IsDir() {
			unavailable++
			retry = true
			for path, track := range lib.cache {
				if pathWithin(root, path) {
					cache[path] = track
				}
			}
			continue
		}
		err := filepath.WalkDir(root, func(path string, entry fs.DirEntry, err error) error {
			if ctx.Err() != nil {
				return ctx.Err()
			}
			if err != nil {
				retry = true
				return nil
			}
			info, err := entry.Info()
			if err != nil {
				retry = true
				return nil
			}
			if reparse(info) {
				if entry.IsDir() {
					return fs.SkipDir
				}
				return nil
			}
			relative, _ := filepath.Rel(root, path)
			parts := strings.Split(relative, string(os.PathSeparator))
			if entry.IsDir() {
				if relative != "." && (entry.Name() == ".spotlabs-metadata" || entry.Name() == ".spotlabs-download-stage" || slices.ContainsFunc(roots, func(candidate string) bool {
					return pathKey(candidate) != pathKey(root) && pathKey(candidate) == pathKey(path)
				})) {
					return fs.SkipDir
				}
				dirs[path] = true
				if watcher != nil && !watched[path] {
					if err := watcher.Add(path); err != nil {
						retry = true
					}
				}
				if relative != "." && len(parts) == 1 {
					id := lib.folderID(root, parts[0])
					playlists[id] = &Playlist{ID: id, Name: parts[0], directory: path}
				}
				return nil
			}
			if !info.Mode().IsRegular() || !slices.Contains(audioExtensions, strings.ToLower(filepath.Ext(path))) {
				return nil
			}
			folder := "unfiled"
			if len(parts) > 1 {
				folder = lib.folderID(root, parts[0])
			}
			stamp := info.ModTime().UnixNano()
			track, cached := lib.cache[path]
			added := track.Added
			if added == 0 {
				added = time.Now().Unix()
				if cached {
					added = info.ModTime().Unix()
				}
			}
			if !cached || track.Modified != stamp || track.Size != info.Size() {
				if info.Size() == 0 || time.Since(info.ModTime()) < 500*time.Millisecond {
					retry = true
					return nil
				}
				track, err = lib.probe(ctx, root, path, info)
				if err != nil {
					failedFiles++
					return nil
				}
				after, err := os.Stat(path)
				if err != nil || after.Size() != info.Size() || after.ModTime() != info.ModTime() {
					retry = true
					return nil
				}
			}
			track.Folder = folder
			track.Added = added
			track.cover, track.Art = lib.artKey(track, filepath.Dir(path), filepath.Join(root, parts[0]))
			cache[path] = track
			tracks = append(tracks, track)
			return nil
		})
		if ctx.Err() != nil {
			return false
		}
		if err != nil {
			partial = true
			retry = true
		}
	}
	if unavailable > 0 {
		warning = fmt.Sprintf("%d music folder(s) are unavailable. Waiting for them to return.", unavailable)
	}
	if partial {
		warning += " Some music folders could not be read."
	}
	if failedFiles > 0 {
		warning += fmt.Sprintf(" %d audio file(s) could not be read.", failedFiles)
	}
	warning = strings.TrimSpace(warning)
	for path := range watched {
		if !dirs[path] {
			_ = watcher.Remove(path)
		}
	}
	slices.SortFunc(tracks, func(a, b Track) int { return compare(a.Filename, b.Filename, a.ID, b.ID) })
	index := make(map[string]Track, len(tracks))
	for _, track := range tracks {
		index[track.ID] = track
		for _, key := range []string{"all", track.Folder} {
			playlist := playlists[key]
			if playlist == nil {
				continue
			}
			playlist.Count++
			playlist.Duration += track.Duration
			if key != "all" && playlist.Art == "" && track.Art != "" {
				playlist.Art = track.ID + "/" + track.Art
			}
		}
	}
	list := []Playlist{*playlists["all"], *playlists["unfiled"]}
	var folders []Playlist
	for id, playlist := range playlists {
		if strings.HasPrefix(id, "folder-") {
			playlist.cover, playlist.fallback = playlistCover(playlist.directory), playlist.Art
			if playlist.cover != "" {
				if info, err := os.Stat(playlist.cover); err == nil {
					playlist.Art = id + "/" + trackID(fmt.Sprintf("%s|%d|%d", playlist.cover, info.ModTime().UnixNano(), info.Size()))
				}
			}
			folders = append(folders, *playlist)
		}
	}
	slices.SortFunc(folders, func(a, b Playlist) int { return compare(a.Name, b.Name, a.ID, b.ID) })
	list = append(list, folders...)
	// Source metadata and artwork fingerprints are serialized without exposing paths.
	revision := librarySnapshot{Playlists: list, Tracks: tracks, Error: warning}
	changed := lib.publish(revision, index)
	if changed {
		lib.cache = cache
		saved := libraryCache{Version: 3, Root: lib.root}
		for path, track := range cache {
			saved.Tracks = append(saved.Tracks, cachedTrack{path, track.demux, track.Modified, track})
		}
		if err := saveJSON(filepath.Join(lib.data, "library.json"), saved); err != nil {
			log.Printf("Library cache write: %v", err)
		}
		log.Printf("Library revision indexed %d tracks and %d folders in %s", len(tracks), len(folders), time.Since(start).Round(time.Millisecond))
	}
	return retry
}

func compare(a, b, aid, bid string) int {
	if order := strings.Compare(strings.ToLower(a), strings.ToLower(b)); order != 0 {
		return order
	}
	return strings.Compare(aid, bid)
}

func (lib *Library) publish(revision librarySnapshot, index map[string]Track) bool {
	lib.mu.Lock()
	defer lib.mu.Unlock()
	previous := lib.snapshot
	revision.Version = previous.Version
	if reflect.DeepEqual(previous, revision) {
		lib.index = index
		lib.snapshot.Playlists = revision.Playlists
		return false
	}
	revision.Version++
	lib.snapshot, lib.index = revision, index
	return true
}

type probeStream struct {
	CodecName   string            `json:"codec_name"`
	CodecType   string            `json:"codec_type"`
	SampleRate  string            `json:"sample_rate"`
	BitsRaw     string            `json:"bits_per_raw_sample"`
	BitsSample  int               `json:"bits_per_sample"`
	Channels    int               `json:"channels"`
	Duration    string            `json:"duration"`
	BitRate     string            `json:"bit_rate"`
	Index       int               `json:"index"`
	Disposition map[string]int    `json:"disposition"`
	Tags        map[string]string `json:"tags"`
}

type probeResult struct {
	Streams []probeStream
	Format  struct {
		Name     string `json:"format_name"`
		Duration string
		BitRate  string `json:"bit_rate"`
		Tags     map[string]string
	}
}

func (lib *Library) probe(ctx context.Context, root, path string, info fs.FileInfo) (Track, error) {
	ctx, cancel := context.WithTimeout(ctx, 12*time.Second)
	defer cancel()
	output, err := privateCommand(ctx, mediaTool(lib.tools, "ffprobe"), "-v", "error", "-protocol_whitelist", "file", "-format_whitelist", audioFormats,
		"-show_entries", "format=format_name,duration,bit_rate:format_tags:stream=index,codec_name,codec_type,sample_rate,bits_per_raw_sample,bits_per_sample,channels,duration,bit_rate:stream_disposition=attached_pic:stream_tags",
		"-of", "json", "-i", path).Output()
	if err != nil {
		return Track{}, err
	}
	var result probeResult
	if err := json.Unmarshal(output, &result); err != nil {
		return Track{}, err
	}
	track := Track{ID: lib.mediaID(root, path), Filename: filepath.Base(path), Size: info.Size(), Modified: info.ModTime().UnixNano(), path: path, Tags: map[string]string{}}
	for _, format := range strings.Split(result.Format.Name, ",") {
		if slices.Contains(strings.Split(audioFormats, ","), format) {
			track.demux = format
			break
		}
	}
	if track.demux == "" {
		return Track{}, errors.New("unsupported audio container")
	}
	track.Container = track.demux
	track.ContainerBitrate, _ = strconv.ParseInt(result.Format.BitRate, 10, 64)
	copyTags := func(tags map[string]string) {
		for key, value := range tags {
			if value = strings.TrimSpace(value); value != "" {
				runes := []rune(value)
				limit := 400
				if strings.Contains(strings.ToLower(key), "lyrics") {
					limit = 50000
				}
				if len(runes) > limit {
					value = string(runes[:limit])
				}
				track.Tags[strings.ToLower(key)] = value
			}
		}
	}
	copyTags(result.Format.Tags)
	for _, stream := range result.Streams {
		if stream.Disposition["attached_pic"] == 1 {
			track.Picture = true
		}
		if stream.CodecType != "audio" || track.Codec != "" {
			continue
		}
		copyTags(stream.Tags)
		track.Codec, track.Channels = stream.CodecName, stream.Channels
		track.Rate, _ = strconv.Atoi(stream.SampleRate)
		track.Bits, _ = strconv.Atoi(stream.BitsRaw)
		if track.Bits == 0 {
			track.Bits = stream.BitsSample
		}
		track.Duration, _ = strconv.ParseFloat(stream.Duration, 64)
		track.Bitrate, _ = strconv.ParseInt(stream.BitRate, 10, 64)
	}
	if track.Codec == "" {
		return Track{}, errors.New("no audio stream")
	}
	if track.Duration <= 0 {
		track.Duration, _ = strconv.ParseFloat(result.Format.Duration, 64)
	}
	normalizeEditableTags(track.Tags)
	track.Title, track.Artist, track.Album = track.Tags["title"], track.Tags["artist"], track.Tags["album"]
	if track.Title == "" {
		track.Title = strings.TrimSpace(strings.TrimSuffix(track.Filename, filepath.Ext(track.Filename)))
	}
	return track, nil
}

func (lib *Library) artKey(track Track, dirs ...string) (string, string) {
	cover, size, stamp := "", int64(0), int64(0)
	for _, dir := range dirs {
		for _, name := range coverNames {
			path := filepath.Join(dir, name)
			info, err := os.Lstat(path)
			if err == nil && !reparse(info) && info.Mode().IsRegular() && info.Size() <= 32<<20 {
				cover, size, stamp = path, info.Size(), info.ModTime().UnixNano()
				break
			}
		}
		if cover != "" {
			break
		}
	}
	if !track.Picture && cover == "" {
		return "", ""
	}
	key := trackID(fmt.Sprintf("%s|%d|%d|%s|%d|%d", track.ID, track.Modified, track.Size, cover, stamp, size))
	return cover, key
}

func (lib *Library) artwork(ctx context.Context, id, key string) (string, error) {
	if strings.HasPrefix(id, "folder-") {
		return lib.playlistArtwork(ctx, id, key)
	}
	track, found := lib.track(id)
	if !found || track.Art == "" || track.Art != key {
		return "", os.ErrNotExist
	}
	lib.artMu.Lock()
	defer lib.artMu.Unlock()
	target := filepath.Join(lib.data, "art", key+".jpg")
	if info, err := os.Stat(target); err == nil && info.Size() > 0 {
		return target, nil
	}
	ctx, cancel := context.WithTimeout(ctx, 10*time.Second)
	defer cancel()
	inputs := [][3]string{}
	if track.Picture {
		inputs = append(inputs, [3]string{track.path, "0:v:disp:attached_pic", audioFormats})
	}
	if track.cover != "" {
		inputs = append(inputs, [3]string{track.cover, "0:v:0", "image2,jpeg_pipe,png_pipe,webp_pipe"})
	}
	for _, input := range inputs {
		if _, err := lib.checkedMusicPath(input[0]); err != nil {
			continue
		}
		tmp := target + ".tmp"
		err := privateCommand(ctx, mediaTool(lib.tools, "ffmpeg"), "-nostdin", "-v", "error", "-y",
			"-max_alloc", "67108864", "-protocol_whitelist", "file", "-format_whitelist", input[2], "-i", input[0], "-map", input[1],
			"-frames:v", "1", "-vf", "scale='min(720,iw)':'min(720,ih)':force_original_aspect_ratio=decrease", "-c:v", "mjpeg", "-f", "image2", "-update", "1", tmp).Run()
		if err == nil {
			if err = os.Rename(tmp, target); err == nil {
				return target, nil
			}
		}
		_ = os.Remove(tmp)
	}
	return "", os.ErrNotExist
}
