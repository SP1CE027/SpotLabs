package main

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"runtime"
	"slices"
	"strings"
	"time"
)

const maximumUpdateBytes = 350 << 20
const updateReleaseBase = "https://github.com/SP1CE027/SpotLabs/releases/download/"

var revisionPattern = regexp.MustCompile(`^[a-f0-9]{40}$`)
var digestPattern = regexp.MustCompile(`^[a-f0-9]{64}$`)

type releaseAsset struct {
	Name   string `json:"name"`
	Bytes  int64  `json:"bytes"`
	SHA256 string `json:"sha256"`
}

type updateManifest struct {
	Product         string         `json:"product"`
	Version         string         `json:"version"`
	Architecture    string         `json:"architecture"`
	SourceRevision  string         `json:"sourceRevision"`
	SourceDirty     *bool          `json:"sourceDirty"`
	ReleaseVerified bool           `json:"releaseVerified"`
	Supported       []string       `json:"supportedSpotify"`
	Approved        []string       `json:"approvedSpotify"`
	Artifacts       []releaseAsset `json:"artifacts"`
	Artifact        *releaseAsset  `json:"artifact"`
}

func trustedUpdateAsset(data, signature, publicKey []byte, tag, architecture, host string) (releaseAsset, error) {
	key, err := base64.StdEncoding.DecodeString(strings.TrimSpace(string(publicKey)))
	if err != nil || len(key) != ed25519.PublicKeySize {
		return releaseAsset{}, errors.New("no valid SpotLabs release signing key is installed")
	}
	signed, err := base64.StdEncoding.DecodeString(strings.TrimSpace(string(signature)))
	if err != nil || !ed25519.Verify(key, data, signed) {
		return releaseAsset{}, errors.New("the release manifest signature did not match the installed SpotLabs key")
	}
	var manifest updateManifest
	if err := json.Unmarshal(bytes.TrimPrefix(data, []byte{0xef, 0xbb, 0xbf}), &manifest); err != nil {
		return releaseAsset{}, errors.New("invalid signed release manifest")
	}
	if manifest.Product != "SpotLabs" || manifest.Version != tag || manifest.Architecture != architecture ||
		manifest.SourceDirty == nil || *manifest.SourceDirty || !manifest.ReleaseVerified || !revisionPattern.MatchString(manifest.SourceRevision) {
		return releaseAsset{}, errors.New("the signed release does not approve this exact SpotLabs version and platform")
	}
	name := "SpotLabs-" + tag
	switch architecture {
	case "windows-x64":
		name += ".exe"
		if !slices.Contains(manifest.Supported, host) {
			return releaseAsset{}, errors.New("the signed update does not support the installed Windows Spotify version")
		}
	case "linux-x64":
		name += "-linux-x64.tar.gz"
		if len(manifest.Approved) == 0 || host != "" && !slices.Contains(manifest.Approved, host) {
			return releaseAsset{}, errors.New("the signed Linux update does not approve this Spotify host")
		}
	default:
		return releaseAsset{}, errors.New("SpotLabs updates are unavailable for this architecture")
	}
	if manifest.Artifact != nil {
		manifest.Artifacts = append(manifest.Artifacts, *manifest.Artifact)
	}
	var selected releaseAsset
	for _, asset := range manifest.Artifacts {
		if asset.Name != name {
			continue
		}
		if selected.Name != "" || asset.Bytes <= 0 || asset.Bytes > maximumUpdateBytes || !digestPattern.MatchString(asset.SHA256) {
			return releaseAsset{}, errors.New("the signed artifact has invalid or duplicate integrity information")
		}
		selected = asset
	}
	if selected.Name == "" {
		return releaseAsset{}, errors.New("the signed release does not include the expected platform artifact")
	}
	return selected, nil
}

func openUpdateAsset(ctx context.Context, source, tag, name string) (io.ReadCloser, error) {
	if source != "" {
		if !filepath.IsAbs(source) {
			return nil, errors.New("the local release directory must be absolute")
		}
		path := filepath.Join(source, name)
		info, err := os.Lstat(path)
		if err != nil || !info.Mode().IsRegular() {
			return nil, fmt.Errorf("missing local release file %s", name)
		}
		return os.Open(path)
	}
	client := &http.Client{Timeout: 4 * time.Minute, CheckRedirect: func(req *http.Request, history []*http.Request) error {
		host := req.URL.Host
		if len(history) >= 4 || req.URL.User != nil || req.URL.Scheme != "https" ||
			host != "github.com" && host != "release-assets.githubusercontent.com" && host != "objects.githubusercontent.com" {
			return errors.New("the release download redirected outside its trusted hosts")
		}
		return nil
	}}
	request, err := http.NewRequestWithContext(ctx, http.MethodGet, updateReleaseBase+tag+"/"+name, nil)
	if err != nil {
		return nil, err
	}
	request.Header.Set("User-Agent", "SpotLabs-updater")
	response, err := client.Do(request)
	if err != nil {
		return nil, fmt.Errorf("could not retrieve %s from the official repository", name)
	}
	if response.StatusCode != http.StatusOK {
		response.Body.Close()
		return nil, fmt.Errorf("the official repository returned HTTP %d for %s", response.StatusCode, name)
	}
	return response.Body, nil
}

func readUpdateMetadata(ctx context.Context, source, tag, name string, limit int64) ([]byte, error) {
	file, err := openUpdateAsset(ctx, source, tag, name)
	if err != nil {
		return nil, err
	}
	defer file.Close()
	data, err := io.ReadAll(io.LimitReader(file, limit+1))
	if err != nil || int64(len(data)) > limit {
		return nil, fmt.Errorf("could not read bounded update metadata %s", name)
	}
	return data, nil
}

type downloadProgress struct {
	path        string
	total       int64
	current     int64
	lastWritten time.Time
}

func (p *downloadProgress) Write(data []byte) (int, error) {
	p.current += int64(len(data))
	if time.Since(p.lastWritten) > 400*time.Millisecond || p.current >= p.total {
		p.lastWritten = time.Now()
		_ = saveJSON(p.path, map[string]int64{"downloaded": min(p.current, p.total), "total": p.total})
	}
	return len(data), nil
}

func stageSpotLabsUpdate(ctx context.Context, source, version, installed, architecture, host, trust, destination string) (releaseAsset, error) {
	target, valid := parseDateRelease(version)
	current, installedValid := parseDateRelease(installed)
	if !valid || !installedValid || target.Before(current) {
		return releaseAsset{}, errors.New("choose a valid SpotLabs version that is at least as recent as the installed version")
	}
	key, err := os.ReadFile(trust)
	if err != nil || len(key) > 256 {
		return releaseAsset{}, errors.New("the installed package has no SpotLabs update signing key")
	}
	metadataName := "release-manifest"
	if source == "" {
		metadataName += "-" + architecture
	}
	meta, err := readUpdateMetadata(ctx, source, version, metadataName+".json", 1<<20)
	if err != nil {
		return releaseAsset{}, err
	}
	signature, err := readUpdateMetadata(ctx, source, version, metadataName+".sig", 512)
	if err != nil {
		return releaseAsset{}, err
	}
	asset, err := trustedUpdateAsset(meta, signature, key, version, architecture, host)
	if err != nil {
		return releaseAsset{}, err
	}
	artifact, err := openUpdateAsset(ctx, source, version, asset.Name)
	if err != nil {
		return releaseAsset{}, err
	}
	defer artifact.Close()
	pending, err := os.CreateTemp(destination, ".download-*")
	if err != nil {
		return releaseAsset{}, err
	}
	defer os.Remove(pending.Name())
	digest := sha256.New()
	progress := &downloadProgress{path: filepath.Join(destination, "progress.json"), total: asset.Bytes}
	count, copyErr := io.Copy(io.MultiWriter(pending, digest, progress), io.LimitReader(artifact, asset.Bytes+1))
	syncErr := pending.Sync()
	closeErr := pending.Close()
	if copyErr != nil || syncErr != nil || closeErr != nil || count != asset.Bytes || hex.EncodeToString(digest.Sum(nil)) != asset.SHA256 {
		return releaseAsset{}, errors.New("downloaded SpotLabs artifact failed its signed size or SHA-256 check")
	}
	if err := os.Rename(pending.Name(), filepath.Join(destination, asset.Name)); err != nil {
		return releaseAsset{}, err
	}
	return asset, nil
}

func runUpdateStager(args []string) error {
	if len(args) != 6 || !filepath.IsAbs(args[4]) || !filepath.IsAbs(args[5]) || runtime.GOARCH != "amd64" {
		return errors.New("invalid update staging request")
	}
	source, version, installed, host, trust, destination := args[0], args[1], args[2], args[3], args[4], args[5]
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Minute)
	defer cancel()
	asset, err := stageSpotLabsUpdate(ctx, source, version, installed, runtime.GOOS+"-x64", host, trust, destination)
	if err != nil {
		_ = os.WriteFile(filepath.Join(destination, "error.txt"), []byte(err.Error()), 0600)
		return err
	}
	return saveJSON(filepath.Join(destination, "verified.json"), asset)
}

type updateHistoryEntry struct {
	At      time.Time `json:"at"`
	Action  string    `json:"action"`
	Version string    `json:"version"`
}

func readUpdateHistory(base string) ([]updateHistoryEntry, error) {
	const limit = 32 << 10
	path := filepath.Join(base, "update-history.ndjson")
	if runtime.GOOS == "windows" {
		path = filepath.Join(base, "updates", "history.ndjson")
	}
	entries := make([]updateHistoryEntry, 0)
	info, err := os.Lstat(path)
	if os.IsNotExist(err) {
		return entries, nil
	}
	if err != nil {
		return nil, err
	}
	if !info.Mode().IsRegular() {
		return nil, errors.New("update history is not an ordinary file")
	}
	file, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer file.Close()
	offset := max(0, info.Size()-limit)
	data, err := io.ReadAll(io.NewSectionReader(file, offset, limit))
	if err != nil {
		return nil, err
	}
	if offset != 0 {
		_, data, _ = bytes.Cut(data, []byte{'\n'})
	}
	for _, line := range bytes.Split(data, []byte{'\n'}) {
		var entry updateHistoryEntry
		if err = json.Unmarshal(bytes.TrimPrefix(line, []byte{0xef, 0xbb, 0xbf}), &entry); err != nil || entry.At.IsZero() {
			continue
		}
		if _, valid := parseDateRelease(entry.Version); !valid {
			continue
		}
		switch entry.Action {
		case "Installed", "Failed", "Recover", "Rollback", "installed", "update-rolled-back", "recovered", "rollback":
			entries = append(entries, entry)
		}
	}
	entries = entries[max(0, len(entries)-30):]
	slices.Reverse(entries)
	return entries, nil
}
