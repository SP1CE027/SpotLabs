package main

import (
	"context"
	"crypto/subtle"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

const origin = "https://xpui.app.spotify.com"
const bridgeVersion = "1.0.0"

type Config struct {
	Root, Token string
	Port        int
}

func readJSON(path string, destination any) error {
	data, err := os.ReadFile(path)
	if err != nil {
		return err
	}
	return json.Unmarshal(data, destination)
}

func saveJSON(path string, value any) error {
	temp, err := os.CreateTemp(filepath.Dir(path), ".write-*")
	if err != nil {
		return err
	}
	defer os.Remove(temp.Name())
	err = json.NewEncoder(temp).Encode(value)
	if err == nil {
		err = temp.Sync()
	}
	closeErr := temp.Close()
	if err != nil {
		return err
	}
	if closeErr != nil {
		return closeErr
	}
	return os.Rename(temp.Name(), path)
}

func main() {
	if err := run(); err != nil {
		log.Print(err)
		os.Exit(1)
	}
}

func run() (runErr error) {
	exe, err := os.Executable()
	if err != nil {
		return err
	}
	dir := filepath.Dir(exe)
	base := filepath.Dir(dir)
	if len(os.Args) == 3 && os.Args[1] == "--data" {
		base, err = filepath.Abs(os.Args[2])
		if err != nil {
			return err
		}
	}
	var config Config
	if err := readJSON(filepath.Join(base, "config.json"), &config); err != nil || !filepath.IsAbs(config.Root) || len(config.Token) != 64 || config.Port < 1024 || config.Port > 65535 {
		return errors.New("missing or invalid backend configuration")
	}
	if err := os.MkdirAll(filepath.Join(base, "art"), 0700); err != nil {
		return err
	}
	address := net.JoinHostPort("127.0.0.1", strconv.Itoa(config.Port))
	listener, err := net.Listen("tcp4", address)
	if err != nil {
		return fmt.Errorf("cannot bind local control port: %w", err)
	}
	defer listener.Close()
	var file *os.File
	logPath := filepath.Join(base, "backend.log")
	if info, err := os.Stat(logPath); err == nil && info.Size() > 1048576 {
		_ = os.Rename(logPath, logPath+".old")
	}
	file, err = os.OpenFile(logPath, os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0600)
	if err == nil {
		defer file.Close()
		log.SetOutput(file)
		defer func() {
			if runErr != nil {
				log.Print(runErr)
			}
			log.SetOutput(os.Stderr)
		}()
	}
	log.Printf("SpotLabs %s starting on loopback", bridgeVersion)
	engine, err := newMpv(dir)
	if err != nil {
		return err
	}
	defer engine.close()
	library := newLibrary(config.Root, dir, base)
	player := newPlayer(engine, library, base)
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	go library.watch(ctx)
	go runMediaControls(ctx, player)
	go func() {
		timer := time.NewTicker(200 * time.Millisecond)
		defer timer.Stop()
		for {
			select {
			case <-ctx.Done():
				return
			case <-timer.C:
				player.tick()
			}
		}
	}()
	server := http.Server{ReadHeaderTimeout: 2 * time.Second, ReadTimeout: 8 * time.Second, WriteTimeout: 15 * time.Second, IdleTimeout: 20 * time.Second, MaxHeaderBytes: 8192,
		Handler: bridge(config, address, library, player)}
	return server.Serve(listener)
}

func bridge(config Config, address string, library *Library, player *Player) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("Vary", "Origin")
		if r.Host != address || r.Header.Get("Origin") != origin {
			http.Error(w, "origin rejected", http.StatusForbidden)
			return
		}
		w.Header().Set("Access-Control-Allow-Origin", origin)
		if r.Method == http.MethodOptions {
			w.Header().Set("Access-Control-Allow-Headers", "Authorization, Content-Type")
			w.Header().Set("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
			w.Header().Set("Access-Control-Allow-Private-Network", "true")
			w.Header().Set("Access-Control-Max-Age", "600")
			w.WriteHeader(http.StatusNoContent)
			return
		}
		if subtle.ConstantTimeCompare([]byte(r.Header.Get("Authorization")), []byte("Bearer "+config.Token)) != 1 {
			http.Error(w, "authentication required", http.StatusUnauthorized)
			return
		}
		switch {
		case r.Method == http.MethodGet && r.URL.Path == "/v1/health":
			respond(w, map[string]string{"version": bridgeVersion, "session": player.session})
		case r.Method == http.MethodGet && r.URL.Path == "/v1/state":
			player.mu.Lock()
			query := r.URL.Query()
			player.background = query.Get("window") == "hidden"
			state := player.state()
			if query.Get("session") == state.Session && query.Get("revision") == strconv.FormatUint(state.Revision, 10) &&
				query.Get("library") == strconv.FormatUint(state.LibraryVersion, 10) {
				state.Compact = true
				state.Current = nil
				state.Saved.Queue, state.Saved.Previous = nil, nil
				state.Saved.Favorites, state.Saved.History = nil, nil
			}
			respond(w, state)
			player.mu.Unlock()
		case r.Method == http.MethodGet && r.URL.Path == "/v1/library":
			version, _ := strconv.ParseUint(r.URL.Query().Get("since"), 10, 64)
			snapshot, changed := library.snapshotFor(version)
			if !changed {
				w.WriteHeader(http.StatusNoContent)
				return
			}
			respond(w, snapshot)
		case r.Method == http.MethodGet && strings.HasPrefix(r.URL.Path, "/v1/art/"):
			id, key, ok := strings.Cut(strings.TrimPrefix(r.URL.Path, "/v1/art/"), "/")
			if !ok || len(key) != 32 || (len(id) != 32 && !(strings.HasPrefix(id, "folder-") && len(id) == 39)) {
				http.NotFound(w, r)
				return
			}
			path, err := library.artwork(r.Context(), id, key)
			if err != nil {
				http.NotFound(w, r)
				return
			}
			w.Header().Set("Content-Type", "image/jpeg")
			http.ServeFile(w, r, path)
		case r.Method == http.MethodPost && strings.HasPrefix(r.URL.Path, "/v1/playlist-cover/"):
			if r.Header.Get("Content-Type") != "image/png" {
				http.Error(w, "A PNG preview is required.", http.StatusUnsupportedMediaType)
				return
			}
			id := strings.TrimPrefix(r.URL.Path, "/v1/playlist-cover/")
			if err := library.savePlaylistCover(id, http.MaxBytesReader(w, r.Body, 4<<20)); err != nil {
				http.Error(w, err.Error(), http.StatusUnprocessableEntity)
				return
			}
			w.WriteHeader(http.StatusNoContent)
		case r.Method == http.MethodGet && strings.HasPrefix(r.URL.Path, "/v1/lyrics/"):
			result, err := library.lookupLyrics(r.Context(), strings.TrimPrefix(r.URL.Path, "/v1/lyrics/"))
			if err != nil {
				http.Error(w, "Lyrics provider temporarily unavailable.", http.StatusServiceUnavailable)
				return
			}
			if result.Text == "" {
				http.NotFound(w, r)
				return
			}
			respond(w, result)
		case r.Method == http.MethodPost && r.URL.Path == "/v1/command":
			if r.Header.Get("Content-Type") != "application/json" {
				http.Error(w, "JSON required", http.StatusUnsupportedMediaType)
				return
			}
			decoder := json.NewDecoder(http.MaxBytesReader(w, r.Body, 1<<20))
			decoder.DisallowUnknownFields()
			var command operation
			if decoder.Decode(&command) != nil || decoder.Decode(new(any)) != io.EOF {
				http.Error(w, "invalid command JSON", http.StatusBadRequest)
				return
			}
			player.mu.Lock()
			if err := player.applyLocked(command); err != nil {
				player.mu.Unlock()
				http.Error(w, err.Error(), http.StatusUnprocessableEntity)
				return
			}
			respond(w, player.state())
			player.mu.Unlock()
		default:
			http.NotFound(w, r)
		}
	})
}

func respond(w http.ResponseWriter, payload any) {
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(payload)
}
