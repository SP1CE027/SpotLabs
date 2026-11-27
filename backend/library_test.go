package main

import (
	"os"
	"path/filepath"
	"testing"
)

func TestPathIsRestricted(t *testing.T) {
	root := t.TempDir()
	track := filepath.Join(root, "音楽.flac")
	if err := os.WriteFile(track, []byte("fixture"), 0600); err != nil {
		t.Fatal(err)
	}
	if _, err := checkedPath(root, track); err != nil {
		t.Fatalf("ordinary Unicode path: %v", err)
	}
	if _, err := checkedPath(root, filepath.Join(root, "..")); err == nil {
		t.Fatal("accepted parent directory outside the library")
	}
	if _, err := checkedPath(root, filepath.Join(root, "missing.flac")); err == nil {
		t.Fatal("accepted missing file")
	}
}

func TestPersistentStateCanBeReplaced(t *testing.T) {
	path := filepath.Join(t.TempDir(), "state.json")
	for _, state := range []Saved{{Volume: 100}, {Volume: 30, Repeat: "one"}} {
		if err := saveJSON(path, state); err != nil {
			t.Fatal(err)
		}
	}
	var state Saved
	if err := readJSON(path, &state); err != nil {
		t.Fatal(err)
	}
	if state.Volume != 30 || state.Repeat != "one" {
		t.Fatalf("stale persistent state: %+v", state)
	}
}

func TestLibraryRevision(t *testing.T) {
	library := newLibrary(t.TempDir(), "", t.TempDir())
	empty := librarySnapshot{Playlists: []Playlist{{ID: "all", Name: "All Songs"}}, Tracks: []Track{}}
	if !library.publish(empty, map[string]Track{}) {
		t.Fatal("first index must publish")
	}
	if library.publish(empty, map[string]Track{}) {
		t.Fatal("unchanged playlists must keep the same revision")
	}
	next := empty
	next.Playlists = append(next.Playlists, Playlist{ID: "new", Name: "New folder"})
	if !library.publish(next, map[string]Track{}) {
		t.Fatal("empty folder must publish")
	}
	snapshot, changed := library.snapshotFor(1)
	if !changed || snapshot.Version != 2 || len(snapshot.Playlists) != 2 {
		t.Fatalf("unexpected revision: %+v", snapshot)
	}
}

func TestWindowsFileIdentitySurvivesRename(t *testing.T) {
	root := t.TempDir()
	original := filepath.Join(root, "first.flac")
	if err := os.WriteFile(original, []byte("fixture"), 0600); err != nil {
		t.Fatal(err)
	}
	before := fileID(root, original)
	renamed := filepath.Join(root, "second.flac")
	if err := os.Rename(original, renamed); err != nil {
		t.Fatal(err)
	}
	if actual := fileID(root, renamed); actual != before {
		t.Fatalf("file identity changed across rename: %s != %s", actual, before)
	}
}

func TestLyricsPreferEmbeddedAndUseLocalSidecar(t *testing.T) {
	root := t.TempDir()
	lib := newLibrary(root, "", t.TempDir())
	track := Track{ID: "track", path: filepath.Join(root, "fixture.opus"), Tags: map[string]string{"lyrics": "Embedded", "syncedlyrics": "[00:00.00]Embedded timed line"}}
	lib.index[track.ID] = track
	if err := os.WriteFile(filepath.Join(root, "fixture.lrc"), []byte("[00:01.00]Sidecar line"), 0600); err != nil {
		t.Fatal(err)
	}
	if got := lib.lyrics(track.ID); got != "[00:00.00]Embedded timed line" {
		t.Fatalf("embedded timed lyrics were not preferred: %q", got)
	}
	delete(track.Tags, "syncedlyrics")
	if got := lib.lyrics(track.ID); got != "[00:01.00]Sidecar line" {
		t.Fatalf("sidecar was not loaded: %q", got)
	}
	if err := os.Remove(filepath.Join(root, "fixture.lrc")); err != nil {
		t.Fatal(err)
	}
	if got := lib.lyrics(track.ID); got != "Embedded" {
		t.Fatalf("embedded plain lyrics were not available as fallback: %q", got)
	}
	if got := lib.lyrics("../fixture"); got != "" {
		t.Fatalf("unknown id returned lyrics: %q", got)
	}
}
