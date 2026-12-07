package main

import (
	"errors"
	"io/fs"
	"path/filepath"
	"strings"
)

const maxMusicRoots = 32

func normalizeMusicRoots(primary string, extra []string) []string {
	seen := map[string]bool{pathKey(primary): true}
	result := make([]string, 0, min(len(extra), maxMusicRoots-1))
	for _, path := range extra {
		path = filepath.Clean(path)
		key := pathKey(path)
		if filepath.IsAbs(path) && !seen[key] {
			result = append(result, path)
			seen[key] = true
		}
		if len(result) == maxMusicRoots-1 {
			break
		}
	}
	return result
}

func (lib *Library) musicRoots() []string {
	lib.rootsMu.RLock()
	defer lib.rootsMu.RUnlock()
	return append([]string{lib.root}, lib.extraRoots...)
}

func pathWithin(root, path string) bool {
	relative, err := filepath.Rel(root, path)
	return err == nil && relative != ".." && !strings.HasPrefix(relative, ".."+string(filepath.Separator))
}

func (lib *Library) rootForPath(path string) string {
	var root string
	for _, candidate := range lib.musicRoots() {
		if len(candidate) > len(root) && pathWithin(candidate, path) {
			root = candidate
		}
	}
	return root
}

func (lib *Library) checkedMusicPath(path string) (fs.FileInfo, error) {
	root := lib.rootForPath(path)
	if root == "" {
		return nil, errors.New("outside the music library")
	}
	return checkedPath(root, path)
}

func (lib *Library) folderID(root, name string) string {
	if pathKey(root) == pathKey(lib.root) {
		return "folder-" + trackID(name)
	}
	return "folder-" + trackID(root+"\x00"+name)
}

type musicRootStatus struct {
	Path      string `json:"path"`
	Primary   bool   `json:"primary"`
	Available bool   `json:"available"`
}

func (lib *Library) musicRootStatuses() []musicRootStatus {
	var result []musicRootStatus
	for i, path := range lib.musicRoots() {
		info, err := checkedPath(path, path)
		result = append(result, musicRootStatus{path, i == 0, err == nil && info.IsDir()})
	}
	return result
}

func (lib *Library) setExtraMusicRoots(paths []string) error {
	if len(paths) >= maxMusicRoots {
		return errors.New("too many music folders")
	}
	for _, path := range paths {
		if !filepath.IsAbs(path) {
			return errors.New("enter absolute music directory paths")
		}
	}
	lib.rootsMu.Lock()
	defer lib.rootsMu.Unlock()
	roots := normalizeMusicRoots(lib.root, paths)
	for _, path := range roots {
		if pathWithin(path, lib.data) || pathWithin(lib.data, path) {
			return errors.New("SpotLabs runtime directories cannot be music roots")
		}
		existing := false
		for _, prior := range lib.extraRoots {
			if pathKey(prior) == pathKey(path) {
				existing = true
				break
			}
		}
		if !existing {
			if info, err := checkedPath(path, path); err != nil || !info.IsDir() {
				return errors.New("the music folder is missing or redirected")
			}
		}
	}
	if err := saveJSON(filepath.Join(lib.data, "library-roots.json"), roots); err != nil {
		return errors.New("could not save music folders")
	}
	lib.extraRoots = roots
	select {
	case lib.rescan <- struct{}{}:
	default:
	}
	return nil
}

func (lib *Library) addDownloadDirectory(path string) error {
	roots := lib.musicRoots()
	for _, root := range roots {
		if pathWithin(root, path) {
			return nil
		}
	}
	return lib.setExtraMusicRoots(append(roots[1:], path))
}
