package main

import (
	"bufio"
	"context"
	"crypto/rand"
	"encoding/json"
	"errors"
	"io"
	"os"
	"path/filepath"
	"sync"
	"time"
)

type downloaderConfig struct {
	Python string
	Worker string
	Data   string
	Saves  string
}

type downloadRequest struct {
	Action         string               `json:"action"`
	URLs           []string             `json:"urls,omitempty"`
	Playlist       string               `json:"playlist,omitempty"`
	Profile        string               `json:"profile,omitempty"`
	BrowserConsent bool                 `json:"browserConsent,omitempty"`
	Settings       map[string]any       `json:"settings,omitempty"`
	SourceDatabase string               `json:"sourceDatabase,omitempty"`
	Destination    *downloadDestination `json:"destination,omitempty"`
}

type downloadDestination struct {
	Root   string `json:"root"`
	Mode   string `json:"mode"`
	Folder string `json:"folder"`
}

type downloadRoot struct {
	Path    string   `json:"path"`
	Folders []string `json:"folders"`
}

func (lib *Library) downloadRoots() []downloadRoot {
	result := make([]downloadRoot, 0)
	for _, root := range lib.musicRoots() {
		entries, err := os.ReadDir(root)
		if err != nil {
			continue
		}
		choice := downloadRoot{Path: root, Folders: []string{}}
		for _, entry := range entries {
			if entry.IsDir() && entry.Name() != ".spotlabs-download-stage" && entry.Name() != ".spotlabs-metadata" {
				choice.Folders = append(choice.Folders, entry.Name())
			}
		}
		result = append(result, choice)
	}
	return result
}

func (lib *Library) validateDownloadDestination(destination *downloadDestination) error {
	if destination == nil || destination.Root == "" && destination.Mode == "" && destination.Folder == "" {
		return nil
	}
	for _, root := range lib.musicRoots() {
		if root == destination.Root {
			return nil
		}
	}
	return errors.New("choose a configured SpotLabs library folder")
}

type downloadEvent struct {
	Event string          `json:"event"`
	Data  json.RawMessage `json:"data"`
}

type downloadStatus struct {
	Session   string          `json:"session"`
	Revision  uint64          `json:"revision"`
	Available bool            `json:"available"`
	Running   bool            `json:"running"`
	Action    string          `json:"action,omitempty"`
	ID        uint64          `json:"id"`
	Events    []downloadEvent `json:"events,omitempty"`
}

type downloader struct {
	mu      sync.Mutex
	config  downloaderConfig
	state   downloadStatus
	control io.WriteCloser
}

func newDownloader(config downloaderConfig) *downloader {
	d := &downloader{config: config, state: downloadStatus{Session: rand.Text()}}
	for _, path := range []string{config.Python, config.Worker, config.Data, config.Saves} {
		if !filepath.IsAbs(path) {
			return d
		}
	}
	for _, path := range []string{config.Python, config.Worker} {
		if info, err := os.Stat(path); err != nil || !info.Mode().IsRegular() {
			return d
		}
	}
	d.state.Available = true
	return d
}

func (d *downloader) snapshot() downloadStatus {
	d.mu.Lock()
	defer d.mu.Unlock()
	state := d.state
	state.Events = append([]downloadEvent(nil), state.Events...)
	return state
}

func interruptibleDownload(action string) bool {
	switch action {
	case "download", "resume", "retry", "sync", "upgrade", "verify", "repair-artwork", "preview", "auth":
		return true
	}
	return false
}

func (d *downloader) request(ctx context.Context, request downloadRequest, roots []string) error {
	d.mu.Lock()
	defer d.mu.Unlock()
	if !d.state.Available {
		return errors.New("the downloader runtime is unavailable")
	}
	switch request.Action {
	case "pause", "cancel":
		if d.control == nil || !interruptibleDownload(d.state.Action) {
			return errors.New("no interruptible download operation is running")
		}
		_, err := io.WriteString(d.control, request.Action+"\n")
		return err
	case "download", "resume", "retry", "sync", "upgrade", "verify", "repair-artwork",
		"preview", "status", "profiles", "auth", "open-logs", "open-destination",
		"check-updates", "update", "rollback-update", "diagnostics", "settings", "save-settings", "clear-queue",
		"clear-completed-history", "import-tracking", "reset-profile":
	default:
		return errors.New("unknown downloader operation")
	}
	if d.state.Running {
		return errors.New("another download operation is running")
	}
	lifetime, cancel := context.WithTimeout(ctx, 24*time.Hour)
	cmd := privateCommand(lifetime, d.config.Python, "-I", "-B", "-c",
		"import runpy,sys; sys.path.insert(0,sys.argv[1]); runpy.run_path(sys.argv[2],run_name='__main__')",
		filepath.Dir(d.config.Worker), d.config.Worker)
	cmd.Dir = filepath.Dir(d.config.Worker)
	allowedRoots, _ := json.Marshal(roots)
	cmd.Env = append(os.Environ(), "SPOTLABS_DOWNLOADER_DATA="+d.config.Data, "SPOTLABS_DOWNLOADER_SAVES="+d.config.Saves,
		"SPOTLABS_DOWNLOADER_ROOTS="+string(allowedRoots))
	output, err := cmd.StdoutPipe()
	if err != nil {
		cancel()
		return err
	}
	input, err := cmd.StdinPipe()
	if err != nil {
		output.Close()
		cancel()
		return err
	}
	if err := cmd.Start(); err != nil {
		input.Close()
		output.Close()
		cancel()
		return err
	}
	d.control = input
	d.state.Running, d.state.Action, d.state.Events = true, request.Action, nil
	d.state.ID++
	d.state.Revision++
	go func() {
		defer cancel()
		failed := json.NewEncoder(input).Encode(request) != nil
		if failed {
			input.Close()
		}
		scanner := bufio.NewScanner(output)
		scanner.Buffer(make([]byte, 4096), 256<<10)
		terminal := false
		for scanner.Scan() {
			var event downloadEvent
			if json.Unmarshal(scanner.Bytes(), &event) != nil {
				continue
			}
			switch event.Event {
			case "result", "error":
				terminal = true
			case "progress", "playlist-result", "queue":
			default:
				continue
			}
			d.mu.Lock()
			if event.Event == "progress" && len(d.state.Events) > 0 && d.state.Events[len(d.state.Events)-1].Event == "progress" {
				d.state.Events[len(d.state.Events)-1] = event
			} else {
				d.state.Events = append(d.state.Events, event)
				if len(d.state.Events) > 32 {
					d.state.Events = d.state.Events[1:]
				}
			}
			d.state.Revision++
			d.mu.Unlock()
		}
		if scanner.Err() != nil {
			cancel()
		}
		_ = cmd.Wait()
		d.mu.Lock()
		defer d.mu.Unlock()
		if !terminal || failed {
			d.state.Events = append(d.state.Events, downloadEvent{"error", json.RawMessage(
				"{\"message\":\"The download worker disconnected. Saved work can be resumed.\"}")})
		}
		d.state.Running, d.control = false, nil
		d.state.Revision++
	}()
	return nil
}
