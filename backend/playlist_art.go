package main

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"image/png"
	"io"
	"os"
	"path/filepath"
	"strings"
	"time"
)

const managedCover = "localhifi-cover.png"

func playlistCover(dir string) string {
	for _, name := range []string{managedCover, "cover.png", "cover.jpg", "cover.jpeg", "cover.webp", "folder.png", "folder.jpg", "folder.jpeg", "folder.webp"} {
		path := filepath.Join(dir, name)
		if info, err := os.Lstat(path); err == nil && !reparse(info) && info.Mode().IsRegular() && info.Size() > 0 && info.Size() <= 32<<20 {
			return path
		}
	}
	return ""
}

func (lib *Library) folderPlaylist(id string) (Playlist, bool) {
	if !strings.HasPrefix(id, "folder-") {
		return Playlist{}, false
	}
	lib.mu.RLock()
	defer lib.mu.RUnlock()
	for _, playlist := range lib.snapshot.Playlists {
		if playlist.ID == id {
			return playlist, true
		}
	}
	return Playlist{}, false
}

func (lib *Library) playlistArtwork(ctx context.Context, id, key string) (string, error) {
	playlist, ok := lib.folderPlaylist(id)
	if !ok || playlist.Art != id+"/"+key {
		return "", os.ErrNotExist
	}
	target, err := lib.renderPlaylistArtwork(ctx, playlist.cover, key)
	if err == nil {
		return target, nil
	}
	if track, art, ok := strings.Cut(playlist.fallback, "/"); ok {
		return lib.artwork(ctx, track, art)
	}
	return "", os.ErrNotExist
}

func (lib *Library) renderPlaylistArtwork(ctx context.Context, path, key string) (string, error) {
	lib.artMu.Lock()
	defer lib.artMu.Unlock()
	target := filepath.Join(lib.data, "art", key+".jpg")
	if info, err := os.Stat(target); err == nil && info.Size() > 0 {
		return target, nil
	}
	if path == "" {
		return "", os.ErrNotExist
	}
	if _, err := lib.checkedMusicPath(path); err != nil {
		return "", err
	}
	ctx, cancel := context.WithTimeout(ctx, 6*time.Second)
	defer cancel()
	tmp := target + ".tmp"
	defer os.Remove(tmp)
	err := privateCommand(ctx, mediaTool(lib.tools, "ffmpeg"), "-nostdin", "-v", "error", "-y",
		"-max_alloc", "67108864", "-protocol_whitelist", "file", "-format_whitelist", "image2,jpeg_pipe,png_pipe,webp_pipe",
		"-i", path, "-map", "0:v:0", "-frames:v", "1", "-vf", "scale='min(720,iw)':'min(720,ih)':force_original_aspect_ratio=decrease",
		"-c:v", "mjpeg", "-f", "image2", "-update", "1", tmp).Run()
	if err != nil {
		return "", err
	}
	return target, os.Rename(tmp, target)
}

func readSquareCover(input io.Reader) ([]byte, error) {
	data, err := io.ReadAll(input)
	if err != nil {
		return nil, errors.New("The cover exceeds the upload limit.")
	}
	size, err := png.DecodeConfig(bytes.NewReader(data))
	if err != nil || size.Width != size.Height || size.Width < 1 || size.Width > 720 {
		return nil, errors.New("The cover must be a square PNG no larger than 720 × 720.")
	}
	if _, err := png.Decode(bytes.NewReader(data)); err != nil {
		return nil, errors.New("The cover image is damaged.")
	}
	return data, nil
}

func (lib *Library) savePlaylistCover(id string, input io.Reader) error {
	playlist, ok := lib.folderPlaylist(id)
	if !ok {
		return errors.New("Choose a folder playlist.")
	}
	data, err := readSquareCover(input)
	if err != nil {
		return err
	}
	lib.artMu.Lock()
	defer lib.artMu.Unlock()
	dir := playlist.directory
	if info, err := lib.checkedMusicPath(dir); err != nil || !info.IsDir() {
		return errors.New("The playlist folder is unavailable.")
	}
	target := filepath.Join(dir, managedCover)
	if info, err := os.Lstat(target); err == nil {
		if !info.Mode().IsRegular() || reparse(info) || info.Size() > 32<<20 {
			return errors.New("The previous cover could not be safely backed up.")
		}
		previous, err := os.ReadFile(target)
		if err != nil {
			return errors.New("The previous cover could not be read.")
		}
		if !bytes.Equal(previous, data) {
			backup := filepath.Join(dir, fmt.Sprintf("localhifi-cover-%d.bak", time.Now().UnixNano()))
			if err := os.WriteFile(backup, previous, 0600); err != nil {
				return errors.New("The previous cover could not be backed up.")
			}
		}
	} else if !os.IsNotExist(err) {
		return errors.New("The existing cover could not be checked.")
	}
	file, err := os.CreateTemp(dir, ".localhifi-cover-*.tmp")
	if err != nil {
		return errors.New("The playlist folder is not writable.")
	}
	defer os.Remove(file.Name())
	_, writeErr := file.Write(data)
	closeErr := file.Close()
	if writeErr != nil || closeErr != nil || os.Rename(file.Name(), target) != nil {
		return errors.New("The new playlist cover could not be saved.")
	}
	return nil
}
