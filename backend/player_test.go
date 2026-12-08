package main

import (
	"os"
	"path/filepath"
	"slices"
	"testing"
)

func TestNextDiscardsUnavailableIndexedTracks(t *testing.T) {
	base := t.TempDir()
	lib := newLibrary(base, "", base)
	for _, change := range []string{"deleted", "replaced"} {
		path := filepath.Join(base, change+".flac")
		if err := os.WriteFile(path, []byte("fixture"), 0600); err != nil {
			t.Fatal(err)
		}
		info, err := os.Stat(path)
		if err != nil {
			t.Fatal(err)
		}
		lib.index[change] = Track{ID: change, path: path, Size: info.Size(), Modified: info.ModTime().UnixNano()}
		if change == "deleted" {
			err = os.Remove(path)
		} else {
			err = os.WriteFile(path, []byte("replacement fixture"), 0600)
		}
		if err != nil {
			t.Fatal(err)
		}
	}
	for _, repeat := range []string{"off", "one", "all"} {
		t.Run(repeat, func(t *testing.T) {
			player := newPlayer(nil, lib, t.TempDir())
			player.active = lib.index["deleted"]
			player.saved.Current = "deleted"
			player.saved.Queue = []string{"removed_from_index", "deleted", "replaced"}
			player.saved.Priority = 2
			player.saved.Position = 12
			player.saved.Repeat = repeat

			if err := player.next(true); err != nil {
				t.Fatalf("advance with stale queued files: %v", err)
			}
			if len(player.saved.Queue) != 0 || player.saved.Priority != 0 {
				t.Fatalf("unavailable entries stayed queued: %+v", player.saved)
			}
			if !player.ended || player.saved.Position != 0 || player.active.ID != "" {
				t.Fatal("automatic advance should end after exhausting unavailable tracks")
			}
			var restored Saved
			if err := readJSON(player.file, &restored); err != nil {
				t.Fatal(err)
			}
			if !slices.Equal(restored.Queue, player.saved.Queue) || restored.Priority != 0 {
				t.Fatalf("unavailable entries remained persisted: %+v", restored)
			}
		})
	}
}
