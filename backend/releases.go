package main

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"regexp"
	"runtime"
	"time"
)

const latestReleaseAPI = "https://api.github.com/repos/SP1CE027/SpotLabs/releases/latest"

var dateReleaseTag = regexp.MustCompile(`^v[0-9]{2}\.[0-9]{1,2}\.[0-9]{1,2}$`)

var releaseClient = &http.Client{
	Timeout:       5 * time.Second,
	CheckRedirect: func(_ *http.Request, _ []*http.Request) error { return http.ErrUseLastResponse },
}

type releaseStatus struct {
	Status string `json:"status"`
	Tag    string `json:"tag,omitempty"`
	Page   string `json:"page,omitempty"`
	Notes  string `json:"notes,omitempty"`
}

func parseDateRelease(tag string) (time.Time, bool) {
	if !dateReleaseTag.MatchString(tag) {
		return time.Time{}, false
	}
	date, err := time.Parse("2006.1.2", "20"+tag[1:])
	return date, err == nil && date.Format("v06.1.2") == tag
}

func checkPublicRelease(ctx context.Context, client *http.Client, endpoint, installed, platform string, preview bool) (releaseStatus, error) {
	current, valid := parseDateRelease(installed)
	if !valid {
		return releaseStatus{}, errors.New("invalid installed SpotLabs version")
	}
	request, err := http.NewRequestWithContext(ctx, http.MethodGet, endpoint, nil)
	if err != nil {
		return releaseStatus{}, err
	}
	request.Header.Set("Accept", "application/vnd.github+json")
	request.Header.Set("User-Agent", "SpotLabs-release-check")
	response, err := client.Do(request)
	if err != nil {
		return releaseStatus{}, err
	}
	defer response.Body.Close()
	if response.StatusCode == http.StatusNotFound {
		return releaseStatus{Status: "unpublished"}, nil
	}
	if response.StatusCode != http.StatusOK {
		return releaseStatus{}, errors.New("GitHub did not return release information")
	}
	var release struct {
		Tag        string `json:"tag_name"`
		Notes      string `json:"body"`
		Draft      bool   `json:"draft"`
		Prerelease bool   `json:"prerelease"`
		Assets     []struct {
			Name string `json:"name"`
		} `json:"assets"`
	}
	decoder := json.NewDecoder(io.LimitReader(response.Body, 1<<20))
	if err := decoder.Decode(&release); err != nil {
		return releaseStatus{}, err
	}
	latest, valid := parseDateRelease(release.Tag)
	if !valid || release.Draft || release.Prerelease {
		return releaseStatus{Status: "unpublished"}, nil
	}
	if latest.Before(current) || latest.Equal(current) && !preview {
		return releaseStatus{Status: "current", Tag: release.Tag}, nil
	}
	result := releaseStatus{Status: "missingPackage", Tag: release.Tag,
		Page: "https://github.com/SP1CE027/SpotLabs/releases/tag/" + release.Tag, Notes: release.Notes}
	if len(result.Notes) > 24000 {
		result.Notes = result.Notes[:24000]
	}
	artifact := "SpotLabs-" + release.Tag
	switch platform {
	case "windows":
		artifact += ".exe"
	case "linux":
		artifact += "-linux-x64.tar.gz"
	default:
		return result, nil
	}
	for _, asset := range release.Assets {
		if asset.Name == artifact {
			result.Status = "available"
			break
		}
	}
	return result, nil
}

func serveReleaseCheck(w http.ResponseWriter, r *http.Request) {
	installed := r.URL.Query().Get("installed")
	if _, valid := parseDateRelease(installed); !valid {
		http.Error(w, "SpotLabs could not determine the installed version.", http.StatusBadRequest)
		return
	}
	result, err := checkPublicRelease(r.Context(), releaseClient, latestReleaseAPI, installed, runtime.GOOS, r.URL.Query().Get("preview") == "true")
	if err != nil {
		http.Error(w, "Could not check GitHub for SpotLabs updates. Try again later.", http.StatusBadGateway)
		return
	}
	respond(w, result)
}
