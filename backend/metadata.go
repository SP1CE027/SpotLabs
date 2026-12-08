package main

import (
	"bytes"
	"context"
	"errors"
	"io"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"time"
)

var editableTags = []string{"title", "artist", "album", "album_artist", "genre", "track", "disc", "date"}

func metadataSupported(filename string) bool {
	switch strings.ToLower(filepath.Ext(filename)) {
	case ".flac", ".mp3", ".m4a":
		return true
	}
	return false
}

func (lib *Library) editMetadata(ctx context.Context, id string, fields map[string]string) error {
	if len(fields) == 0 || len(fields) > len(editableTags) {
		return errors.New("enter at least one metadata field")
	}
	for key, value := range fields {
		if !slices.Contains(editableTags, key) || len(value) > 400 || strings.ContainsRune(value, 0) {
			return errors.New("invalid metadata field or value")
		}
	}
	lib.editMu.Lock()
	defer lib.editMu.Unlock()
	track, exists := lib.track(id)
	if !exists || !metadataSupported(track.path) {
		return errors.New("metadata editing is available for FLAC, MP3 and M4A files")
	}
	root := lib.rootForPath(track.path)
	info, err := lib.checkedMusicPath(track.path)
	if err != nil || !info.Mode().IsRegular() || info.Size() != track.Size ||
		info.ModTime().UnixNano() != track.Modified {
		return errors.New("the source file changed; wait for the library to refresh")
	}
	// A hidden directory keeps intermediate and backup music out of the index.
	hidden := filepath.Join(filepath.Dir(track.path), ".spotlabs-metadata")
	if err := os.Mkdir(hidden, 0700); err != nil && !os.IsExist(err) {
		return err
	}
	if folder, err := lib.checkedMusicPath(hidden); err != nil || !folder.IsDir() {
		return errors.New("metadata staging directory is redirected")
	}
	output, err := os.CreateTemp(hidden, "pending-*"+filepath.Ext(track.path))
	if err != nil {
		return err
	}
	output.Close()
	defer os.Remove(output.Name())
	ctx, cancel := context.WithTimeout(ctx, 50*time.Second)
	defer cancel()
	input := []string{"-nostdin", "-v", "error", "-protocol_whitelist", "file",
		"-format_whitelist", audioFormats, "-i", track.path}
	args := append(slices.Clone(input), "-map", "0", "-map_metadata", "0", "-c", "copy", "-y")
	for _, key := range editableTags {
		if value, ok := fields[key]; ok {
			args = append(args, "-metadata", key+"="+value)
		}
	}
	args = append(args, output.Name())
	ffmpeg := mediaTool(lib.tools, "ffmpeg")
	if err := privateCommand(ctx, ffmpeg, args...).Run(); err != nil {
		return errors.New("the metadata could not be written to a copy of this file")
	}
	fingerprint := func(path string) ([]byte, error) {
		args := slices.Clone(input)
		args[len(args)-1] = path
		return privateCommand(ctx, ffmpeg, append(args, "-map", "0:a", "-c:a", "copy", "-f", "streamhash", "-hash", "sha256", "-")...).Output()
	}
	before, firstErr := fingerprint(track.path)
	after, secondErr := fingerprint(output.Name())
	if firstErr != nil || secondErr != nil || len(before) == 0 || !bytes.Equal(before, after) {
		return errors.New("the encoded audio fingerprint changed; the original was kept")
	}
	staged, err := os.Stat(output.Name())
	if err != nil {
		return err
	}
	if err := os.Chmod(output.Name(), info.Mode().Perm()); err != nil {
		return err
	}
	updated, err := lib.probe(ctx, root, output.Name(), staged)
	if err != nil || track.Picture && !updated.Picture {
		return errors.New("the edited file did not pass validation")
	}
	current, err := lib.checkedMusicPath(track.path)
	if err != nil || !os.SameFile(info, current) || current.Size() != info.Size() || current.ModTime() != info.ModTime() {
		return errors.New("the original file changed during editing")
	}
	backup, err := os.CreateTemp(hidden, "original-*"+filepath.Ext(track.path))
	if err != nil {
		return err
	}
	success := false
	defer func() {
		if !success {
			_ = os.Remove(backup.Name())
		}
	}()
	original, err := os.Open(track.path)
	if err != nil {
		backup.Close()
		return err
	}
	_, copyErr := io.Copy(backup, original)
	original.Close()
	syncErr, closeErr := backup.Sync(), backup.Close()
	if copyErr != nil || syncErr != nil || closeErr != nil {
		return errors.New("could not back up the original metadata")
	}

	// Identity follows the new inode so queue entries, favorites and history survive.
	rawID := fileID(root, output.Name())
	if rawID == trackID(output.Name()) {
		rawID = fileID(root, track.path)
	}
	current, err = lib.checkedMusicPath(track.path)
	if err != nil || !os.SameFile(info, current) || current.Size() != info.Size() || current.ModTime() != info.ModTime() {
		return errors.New("the original file changed before replacement")
	}
	lib.aliasMu.Lock()
	if lib.aliases == nil {
		lib.aliases = make(map[string]string)
	}
	lib.aliases[rawID] = id
	if err = saveJSON(filepath.Join(lib.data, "track-identities.json"), lib.aliases); err == nil {
		err = os.Rename(output.Name(), track.path)
	}
	lib.aliasMu.Unlock()
	if err != nil {
		return errors.New("could not safely replace the original track")
	}
	success = true
	select {
	case lib.rescan <- struct{}{}:
	default:
	}
	return nil
}

func (lib *Library) mediaID(root, path string) string {
	identity := fileID(root, path)
	lib.aliasMu.RLock()
	defer lib.aliasMu.RUnlock()
	if alias := lib.aliases[identity]; alias != "" {
		return alias
	}
	return identity
}
