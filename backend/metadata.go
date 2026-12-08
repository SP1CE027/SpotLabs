package main

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"log"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"time"
)

var editableTags = []string{"title", "artist", "album", "album_artist", "genre", "track", "disc", "date"}

var editableTagAliases = map[string][]string{
	"album_artist": {"albumartist", "album artist"},
	"track":        {"tracknumber"},
	"disc":         {"discnumber", "disknumber"},
	"date":         {"year"},
}

func normalizeEditableTags(tags map[string]string) {
	for key, aliases := range editableTagAliases {
		for _, alias := range aliases {
			if tags[key] == "" && tags[alias] != "" {
				tags[key] = tags[alias]
			}
		}
	}
}

// FFmpeg exposes Ogg picture comments as video packets, but the Ogg muxer cannot copy those packets.
func (lib *Library) writeOggTags(ctx context.Context, source, destination string, fields map[string]string) error {
	if lib.oggPython == "" || lib.oggEditor == "" {
		return errors.New("editing Ogg tags with embedded artwork requires the installed SpotLabs Python runtime")
	}
	input, err := os.Open(source)
	if err != nil {
		return err
	}
	defer input.Close()
	output, err := os.OpenFile(destination, os.O_WRONLY|os.O_TRUNC, 0600)
	if err != nil {
		return err
	}
	_, writeErr := io.Copy(output, input)
	if closeErr := output.Close(); writeErr != nil || closeErr != nil {
		return errors.New("could not stage an editable copy of the Ogg file")
	}
	changes := make(map[string]string, len(fields))
	for key, value := range fields {
		for _, alias := range editableTagAliases[key] {
			changes[alias] = ""
		}
		changes[key] = strings.TrimSpace(value)
	}
	payload, err := json.Marshal(changes)
	if err != nil {
		return err
	}
	command := privateCommand(ctx, lib.oggPython, "-I", "-B", lib.oggEditor, destination)
	command.Stdin = bytes.NewReader(payload)
	if err := command.Run(); err != nil {
		return errors.New("the Ogg tags and artwork could not be preserved on the edited copy")
	}
	return nil
}

func artworkEditable(filename string) bool {
	switch strings.ToLower(filepath.Ext(filename)) {
	case ".flac", ".mp3", ".m4a":
		return true
	}
	return false
}

func (lib *Library) editMetadata(ctx context.Context, id string, fields map[string]string, cover []byte) error {
	if len(fields) == 0 && len(cover) == 0 || len(fields) > len(editableTags) {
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
	if !exists {
		return errors.New("the track is no longer in the library")
	}
	ogg := track.Container == "ogg" && (track.Codec == "opus" || track.Codec == "vorbis")
	if len(cover) > 0 && !artworkEditable(track.path) {
		return errors.New("embedded artwork editing is available for FLAC, MP3 and M4A files")
	}
	if !ogg && !artworkEditable(track.path) {
		return errors.New("metadata editing is available for FLAC, MP3, M4A, Ogg Opus and Ogg Vorbis files")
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
	args := slices.Clone(input)
	if len(cover) > 0 {
		image, err := os.CreateTemp(hidden, "pending-cover-*.png")
		if err != nil {
			return err
		}
		defer os.Remove(image.Name())
		_, writeErr := image.Write(cover)
		closeErr := image.Close()
		if writeErr != nil || closeErr != nil {
			return errors.New("the artwork could not be staged")
		}
		args = append(args, "-protocol_whitelist", "file", "-f", "png_pipe", "-i", image.Name(),
			"-map", "1:v:0", "-map", "0", "-map", "-0:v:disp:attached_pic?", "-disposition:v:0", "attached_pic",
			"-metadata:s:v:0", "title=Album cover", "-metadata:s:v:0", "comment=Cover (front)")
	} else {
		args = append(args, "-map", "0")
	}
	args = append(args, "-map_metadata", "0", "-c", "copy", "-y")
	metadataFlag := "-metadata"
	if ogg {
		metadataFlag = "-metadata:s:a"
	}
	for _, key := range editableTags {
		if value, ok := fields[key]; ok {
			for _, alias := range editableTagAliases[key] {
				args = append(args, metadataFlag, alias+"=")
			}
			args = append(args, metadataFlag, key+"="+strings.TrimSpace(value))
		}
	}
	args = append(args, output.Name())
	ffmpeg := mediaTool(lib.tools, "ffmpeg")
	if ogg && track.Picture {
		if err := lib.writeOggTags(ctx, track.path, output.Name(), fields); err != nil {
			return err
		}
	} else if err := privateCommand(ctx, ffmpeg, args...).Run(); err != nil {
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
	if err != nil || (track.Picture || len(cover) > 0) && !updated.Picture {
		return errors.New("the edited file did not pass validation")
	}
	for key, value := range fields {
		if updated.Tags[key] != strings.TrimSpace(value) {
			return errors.New("the file format did not retain the requested " + key + " value; the original was kept")
		}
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
	previous, hadAlias := lib.aliases[rawID]
	lib.aliases[rawID] = id
	identityFile := filepath.Join(lib.data, "track-identities.json")
	err = saveJSON(identityFile, lib.aliases)
	aliasSaved := err == nil
	if aliasSaved {
		err = os.Rename(output.Name(), track.path)
	}
	if err != nil {
		if hadAlias {
			lib.aliases[rawID] = previous
		} else {
			delete(lib.aliases, rawID)
		}
		if aliasSaved {
			if rollbackErr := saveJSON(identityFile, lib.aliases); rollbackErr != nil {
				log.Print("Could not roll back a metadata track identity after file replacement failed")
			}
		}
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
