package main

import (
	"context"
	"crypto/subtle"
	"encoding/hex"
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
const bridgeVersion = "1.1.0"
const bridgeProtocol = "2"

type startupError struct {
	code int
	err  error
}

func (e startupError) Error() string { return e.err.Error() }

type Config struct {
	Root, Token           string
	Port                  int
	Downloader            downloaderConfig
	PreviewSpotifyVersion string `json:",omitempty"`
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
		var startup startupError
		if errors.As(err, &startup) {
			os.Exit(startup.code)
		}
		os.Exit(1)
	}
}

func run() (runErr error) {
	if len(os.Args) >= 2 && os.Args[1] == "--stage-update" {
		return runUpdateStager(os.Args[2:])
	}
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
	instance, err := lockRuntime(base)
	if err != nil {
		return startupError{13, fmt.Errorf("could not lock the backend runtime: %w", err)}
	}
	defer instance.Close()
	var config Config
	configPath := filepath.Join(base, "config.json")
	if err := readJSON(configPath, &config); err != nil {
		return startupError{10, fmt.Errorf("could not read backend configuration: %w", err)}
	}
	_, tokenErr := hex.DecodeString(config.Token)
	if !filepath.IsAbs(config.Root) || len(config.Token) != 64 || tokenErr != nil ||
		config.Port < 0 || (config.Port > 0 && config.Port < 1024) || config.Port > 65535 {
		return startupError{10, errors.New("invalid music directory, port or authentication configuration")}
	}
	if err := os.MkdirAll(filepath.Join(base, "art"), 0700); err != nil {
		return startupError{10, fmt.Errorf("could not create the artwork cache: %w", err)}
	}
	address := net.JoinHostPort("127.0.0.1", strconv.Itoa(config.Port))
	listener, err := net.Listen("tcp4", address)
	if err != nil {
		return startupError{11, fmt.Errorf("cannot bind local control port: %w", err)}
	}
	defer listener.Close()
	engine, err := newMpv(dir)
	if err != nil {
		return startupError{12, err}
	}
	defer engine.close()
	address = listener.Addr().String()
	if config.Port == 0 {
		config.Port = listener.Addr().(*net.TCPAddr).Port
		if err := saveJSON(configPath, config); err != nil {
			return startupError{10, fmt.Errorf("could not save the assigned port: %w", err)}
		}
	}
	log.Printf("SpotLabs %s ready on loopback port %d (PID %d)", bridgeVersion, config.Port, os.Getpid())
	library := newLibrary(config.Root, dir, base)
	downloads := newDownloader(config.Downloader)
	if downloads.state.Available {
		library.oggPython = config.Downloader.Python
		library.oggEditor = filepath.Join(filepath.Dir(config.Downloader.Worker), "ogg_metadata.py")
	}
	if _, err := os.Stat(filepath.Join(base, "library-roots.json")); os.IsNotExist(err) && downloads.state.Available && !pathWithin(config.Root, config.Downloader.Saves) {
		if err := library.addDownloadDirectory(config.Downloader.Saves); err != nil {
			log.Printf("Downloader library folder could not be registered: %v", err)
		}
	}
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
		Handler: bridge(ctx, config, address, base, library, player, downloads)}
	return server.Serve(listener)
}

func bridge(ctx context.Context, config Config, address, data string, library *Library, player *Player, downloads *downloader) http.Handler {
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
		case r.Method == http.MethodGet && r.URL.Path == "/v1/releases":
			serveReleaseCheck(w, r)
		case r.Method == http.MethodGet && r.URL.Path == "/v1/health":
			respond(w, map[string]string{"version": bridgeVersion, "protocol": bridgeProtocol,
				"pid": strconv.Itoa(os.Getpid()), "audio": "ready", "session": player.session})
		case r.Method == http.MethodGet && r.URL.Path == "/v1/extension-conflicts":
			report, err := readExtensionConflictReport(data)
			if err != nil {
				http.Error(w, "could not read the extension compatibility report", http.StatusInternalServerError)
				return
			}
			respond(w, report)
		case r.Method == http.MethodPost && r.URL.Path == "/v1/extension-conflicts/restore":
			if r.Header.Get("Content-Type") != "application/json" {
				http.Error(w, "JSON required", http.StatusUnsupportedMediaType)
				return
			}
			decoder := json.NewDecoder(http.MaxBytesReader(w, r.Body, 4096))
			decoder.DisallowUnknownFields()
			var request extensionConflictRestoreRequest
			if decoder.Decode(&request) != nil || decoder.Decode(new(any)) != io.EOF || !request.ConfirmConflictRisk {
				http.Error(w, "confirm the item-specific conflict warning before restoring", http.StatusBadRequest)
				return
			}
			if err := restoreExtensionConflict(r.Context(), data, request.ID); err != nil {
				http.Error(w, err.Error(), http.StatusUnprocessableEntity)
				return
			}
			report, err := readExtensionConflictReport(data)
			if err != nil {
				http.Error(w, "the extension conflict was restored, but the updated report could not be read", http.StatusInternalServerError)
				return
			}
			respond(w, report)
		case r.Method == http.MethodGet && r.URL.Path == "/v1/update-history":
			entries, err := readUpdateHistory(data)
			if err != nil {
				http.Error(w, "could not read SpotLabs update history", http.StatusInternalServerError)
				return
			}
			respond(w, entries)
		case r.Method == http.MethodPost && r.URL.Path == "/v1/desktop-maintenance":
			if r.Header.Get("Content-Type") != "application/json" {
				http.Error(w, "JSON required", http.StatusUnsupportedMediaType)
				return
			}
			decoder := json.NewDecoder(http.MaxBytesReader(w, r.Body, 128))
			var action string
			if decoder.Decode(&action) != nil || decoder.Decode(new(any)) != io.EOF {
				http.Error(w, "invalid desktop maintenance request", http.StatusBadRequest)
				return
			}
			command, err := desktopMaintenanceCommand(action)
			if err == nil {
				err = command.Start()
			}
			if err != nil {
				http.Error(w, err.Error(), http.StatusUnprocessableEntity)
				return
			}
			go func() { _ = command.Wait() }()
			w.WriteHeader(http.StatusAccepted)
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
				state.Saved.CollectionFavorites = nil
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
		case r.Method == http.MethodGet && r.URL.Path == "/v1/portable":
			player.mu.Lock()
			data, err := player.exportPortable()
			player.mu.Unlock()
			if err != nil {
				http.Error(w, "could not export portable data", http.StatusInternalServerError)
				return
			}
			respond(w, data)
		case r.Method == http.MethodPost && r.URL.Path == "/v1/portable":
			if r.Header.Get("Content-Type") != "application/json" {
				http.Error(w, "JSON required", http.StatusUnsupportedMediaType)
				return
			}
			decoder := json.NewDecoder(http.MaxBytesReader(w, r.Body, 16<<20))
			decoder.DisallowUnknownFields()
			var data portableData
			if decoder.Decode(&data) != nil || decoder.Decode(new(any)) != io.EOF {
				http.Error(w, "invalid SpotLabs backup", http.StatusBadRequest)
				return
			}
			player.mu.Lock()
			unmatched, err := player.importPortable(data)
			player.mu.Unlock()
			if err != nil {
				http.Error(w, err.Error(), http.StatusUnprocessableEntity)
				return
			}
			respond(w, map[string]int{"unmatched": unmatched})
		case r.Method == http.MethodGet && r.URL.Path == "/v1/smart-playlists":
			entries, err := library.smartPlaylists()
			if err != nil {
				http.Error(w, "smart playlists are unavailable", http.StatusInternalServerError)
				return
			}
			respond(w, entries)
		case r.Method == http.MethodPost && r.URL.Path == "/v1/smart-playlists":
			if r.Header.Get("Content-Type") != "application/json" {
				http.Error(w, "JSON required", http.StatusUnsupportedMediaType)
				return
			}
			decoder := json.NewDecoder(http.MaxBytesReader(w, r.Body, 48<<10))
			decoder.DisallowUnknownFields()
			var entries []smartPlaylist
			if decoder.Decode(&entries) != nil || entries == nil || decoder.Decode(new(any)) != io.EOF {
				http.Error(w, "invalid playlist rules", http.StatusBadRequest)
				return
			}
			if err := library.saveSmartPlaylists(entries); err != nil {
				http.Error(w, "could not save the smart playlist rules", http.StatusUnprocessableEntity)
				return
			}
			respond(w, entries)
		case r.Method == http.MethodGet && r.URL.Path == "/v1/listening":
			period := r.URL.Query().Get("period")
			if period != "week" && period != "month" && period != "year" && period != "all" {
				http.Error(w, "invalid listening period", http.StatusBadRequest)
				return
			}
			player.mu.Lock()
			stats := player.listening.statistics(period, time.Now())
			player.mu.Unlock()
			respond(w, stats)
		case r.Method == http.MethodGet && r.URL.Path == "/v1/downloads":
			respond(w, downloads.snapshot())
		case r.Method == http.MethodGet && r.URL.Path == "/v1/download-destinations":
			respond(w, library.downloadRoots())
		case r.Method == http.MethodPost && r.URL.Path == "/v1/downloads":
			if r.Header.Get("Content-Type") != "application/json" {
				http.Error(w, "JSON required", http.StatusUnsupportedMediaType)
				return
			}
			decoder := json.NewDecoder(http.MaxBytesReader(w, r.Body, 48<<10))
			decoder.DisallowUnknownFields()
			var request downloadRequest
			if decoder.Decode(&request) != nil || decoder.Decode(new(any)) != io.EOF {
				http.Error(w, "invalid downloader request", http.StatusBadRequest)
				return
			}
			err := library.validateDownloadDestination(request.Destination)
			if err == nil {
				err = downloads.request(ctx, request, library.musicRoots())
			}
			if err != nil {
				http.Error(w, err.Error(), http.StatusUnprocessableEntity)
				return
			}
			respond(w, downloads.snapshot())
		case r.Method == http.MethodGet && r.URL.Path == "/v1/library-roots":
			respond(w, library.musicRootStatuses())
		case r.Method == http.MethodPost && r.URL.Path == "/v1/library-roots":
			if r.Header.Get("Content-Type") != "application/json" {
				http.Error(w, "JSON required", http.StatusUnsupportedMediaType)
				return
			}
			decoder := json.NewDecoder(http.MaxBytesReader(w, r.Body, 64<<10))
			var roots []string
			if decoder.Decode(&roots) != nil || roots == nil || decoder.Decode(new(any)) != io.EOF {
				http.Error(w, "invalid music folders", http.StatusBadRequest)
				return
			}
			if err := library.setExtraMusicRoots(roots); err != nil {
				http.Error(w, err.Error(), http.StatusUnprocessableEntity)
				return
			}
			respond(w, library.musicRootStatuses())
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
		case r.Method == http.MethodPost && strings.HasPrefix(r.URL.Path, "/v1/metadata/"):
			if r.Header.Get("Content-Type") != "application/json" {
				http.Error(w, "JSON required", http.StatusUnsupportedMediaType)
				return
			}
			decoder := json.NewDecoder(http.MaxBytesReader(w, r.Body, 8<<10))
			var fields map[string]string
			if decoder.Decode(&fields) != nil || decoder.Decode(new(any)) != io.EOF {
				http.Error(w, "invalid metadata request", http.StatusBadRequest)
				return
			}
			id := strings.TrimPrefix(r.URL.Path, "/v1/metadata/")
			// Metadata stream-copy can take longer than ordinary transport requests.
			_ = http.NewResponseController(w).SetWriteDeadline(time.Now().Add(55 * time.Second))
			if err := library.editMetadata(r.Context(), id, fields, nil); err != nil {
				http.Error(w, err.Error(), http.StatusUnprocessableEntity)
				return
			}
			w.WriteHeader(http.StatusNoContent)
		case r.Method == http.MethodPost && strings.HasPrefix(r.URL.Path, "/v1/track-cover/"):
			if r.Header.Get("Content-Type") != "image/png" {
				http.Error(w, "A PNG preview is required.", http.StatusUnsupportedMediaType)
				return
			}
			id := strings.TrimPrefix(r.URL.Path, "/v1/track-cover/")
			cover, err := readSquareCover(http.MaxBytesReader(w, r.Body, 4<<20))
			if err == nil {
				_ = http.NewResponseController(w).SetWriteDeadline(time.Now().Add(55 * time.Second))
				err = library.editMetadata(r.Context(), id, nil, cover)
			}
			if err != nil {
				http.Error(w, err.Error(), http.StatusUnprocessableEntity)
				return
			}
			w.WriteHeader(http.StatusNoContent)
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
