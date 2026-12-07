package main

import (
	"context"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestMultipleLibraryRootsKeepPlaylistIdentity(t *testing.T) {
	base := t.TempDir()
	primary := filepath.Join(base, "primary")
	second := filepath.Join(base, "second")
	data := filepath.Join(base, "data")
	for _, dir := range []string{filepath.Join(primary, "Mix"), filepath.Join(second, "Mix"), data} {
		if err := os.MkdirAll(dir, 0700); err != nil {
			t.Fatal(err)
		}
	}
	lib := newLibrary(primary, "", data)
	if err := lib.setExtraMusicRoots([]string{primary, second, second}); err != nil {
		t.Fatal(err)
	}
	if len(lib.musicRoots()) != 2 {
		t.Fatalf("duplicate roots not removed: %v", lib.musicRoots())
	}
	lib.scan(context.Background(), nil)
	index, _ := lib.snapshotFor(0)
	if len(index.Playlists) != 4 {
		t.Fatalf("both same-name folders should be listed: %+v", index.Playlists)
	}
	original := "folder-" + trackID("Mix")
	if _, ok := lib.folderPlaylist(original); !ok {
		t.Fatal("existing playlist ID changed")
	}
	if original == lib.folderID(second, "Mix") {
		t.Fatal("same-name folders share an ID")
	}
	if err := os.Rename(second, filepath.Join(base, "disconnected")); err != nil {
		t.Fatal(err)
	}
	if !lib.scan(context.Background(), nil) {
		t.Fatal("the unavailable root should be retried")
	}
	if roots := lib.musicRootStatuses(); len(roots) != 2 || roots[1].Available {
		t.Fatalf("unexpected status %+v", roots)
	}
	if err := lib.setExtraMusicRoots([]string{second}); err != nil {
		t.Fatal("existing disconnected root must be retained")
	}
	if len(newLibrary(primary, "", data).musicRoots()) != 2 {
		t.Fatal("extra root was not saved")
	}
}

func TestListeningStatisticsExcludeSeekJumps(t *testing.T) {
	var history listeningLog
	history.load(filepath.Join(t.TempDir(), "listening.json"))
	start := time.Date(2026, time.December, 8, 12, 0, 0, 0, time.Local)
	history.begin(Track{ID: "track", Title: "Fixture", Artist: "Artist", Duration: 4}, 0, false)
	history.observe(start, 0, true)
	history.observe(start.Add(time.Second), 20, true)
	history.observe(start.Add(2*time.Second), 1, false)
	if history.observe(start.Add(3*time.Second), 2, true) {
		t.Fatal("one second should not count as a play")
	}
	if !history.observe(start.Add(4*time.Second), 3, true) {
		t.Fatal("two seconds should count as a play")
	}
	history.flush()
	var reloaded listeningLog
	reloaded.load(history.file)
	if result := reloaded.statistics("week", start); result.Seconds != 2 || result.Plays != 1 || len(result.Tracks) != 1 {
		t.Fatalf("unexpected stats: %+v", result)
	}
}

func TestSmartPlaylistValidation(t *testing.T) {
	item := smartPlaylist{ID: "abcdef1234567890abcdef12", Name: "Hi-fi", Field: "sample-rate", Value: "96000"}
	if err := validateSmartPlaylists([]smartPlaylist{item}); err != nil {
		t.Fatal(err)
	}
	if err := validateSmartPlaylists([]smartPlaylist{item, item}); err == nil {
		t.Fatal("accepted duplicate IDs")
	}
	item.Value = "not a sample rate"
	if err := validateSmartPlaylists([]smartPlaylist{item}); err == nil {
		t.Fatal("accepted malformed rule")
	}
}
