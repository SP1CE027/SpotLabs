package main

import (
	"cmp"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"net/http"
	"net/url"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"time"
	"unicode"
)

type lyricResult struct {
	Text    string    `json:"text"`
	Source  string    `json:"source"`
	Checked time.Time `json:"checked"`
}

var lyricsClient = &http.Client{
	Timeout:       8 * time.Second,
	CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
}
var timedLyric = regexp.MustCompile(`\[\d{1,3}:\d{2}(?:[.:]\d{1,3})?\]`)
var lyricRequests = make(chan struct{}, 1)

func lyricKey(value string) string {
	return strings.Join(strings.Fields(strings.Map(func(r rune) rune {
		if unicode.IsLetter(r) || unicode.IsNumber(r) {
			return unicode.ToLower(r)
		}
		if r == '\'' || r == '’' {
			return -1
		}
		return ' '
	}, value)), " ")
}

func (lib *Library) lookupLyrics(ctx context.Context, id string) (lyricResult, error) {
	local := lib.lyrics(id)
	if timedLyric.MatchString(local) {
		text := local
		return lyricResult{Text: text, Source: "Local file"}, nil
	}
	track, ok := lib.track(id)
	if !ok || strings.TrimSpace(track.Title) == "" || strings.TrimSpace(track.Artist) == "" || track.Duration < 1 || track.Duration > 3600 {
		if local != "" {
			return lyricResult{Text: local, Source: "Local file"}, nil
		}
		return lyricResult{}, nil
	}
	select {
	case lyricRequests <- struct{}{}:
		defer func() { <-lyricRequests }()
	case <-ctx.Done():
		return lyricResult{}, ctx.Err()
	}
	path := filepath.Join(lib.data, "lyrics-v2-"+trackID(track.Title+"\x00"+track.Artist+"\x00"+track.Album+"\x00"+strconv.Itoa(int(math.Round(track.Duration))))+".json")
	var cached lyricResult
	if readJSON(path, &cached) == nil && (cached.Text != "" || time.Since(cached.Checked) < 12*time.Hour) {
		if !timedLyric.MatchString(cached.Text) && local != "" {
			return lyricResult{Text: local, Source: "Local file"}, nil
		}
		return cached, nil
	}
	query := url.Values{"track_name": {strings.TrimSpace(track.Title)}, "artist_name": {strings.TrimSpace(track.Artist)},
		"duration": {strconv.Itoa(int(math.Round(track.Duration)))}}
	if track.Album != "" {
		query.Set("album_name", strings.TrimSpace(track.Album))
	}

	lookupCtx, cancel := context.WithTimeout(ctx, 4*time.Second)
	var exact lrcRecord
	status, firstErr := getLyricsJSON(lookupCtx, "https://lrclib.net/api/get?"+query.Encode(), &exact)
	cancel()
	result := lyricResult{Checked: time.Now(), Source: "LRCLIB"}
	match := func(record lrcRecord) bool {
		return lyricKey(record.TrackName) == lyricKey(track.Title) && lyricKey(record.ArtistName) == lyricKey(track.Artist) &&
			math.Abs(record.Duration-track.Duration) <= 3
	}
	if firstErr == nil && status == http.StatusOK && match(exact) && timedLyric.MatchString(exact.SyncedLyrics) {
		result.Text = strings.TrimSpace(exact.SyncedLyrics)
	}
	plain := ""
	if firstErr == nil && match(exact) {
		plain = strings.TrimSpace(exact.PlainLyrics)
	}
	var searchErr error
	if result.Text == "" && firstErr == nil {
		query.Del("album_name")
		query.Del("duration")
		var matches []lrcRecord
		searchCtx, cancel := context.WithTimeout(ctx, 3*time.Second)
		_, searchErr = getLyricsJSON(searchCtx, "https://lrclib.net/api/search?"+query.Encode(), &matches)
		cancel()
		slices.SortStableFunc(matches, func(a, b lrcRecord) int {
			album := lyricKey(track.Album)
			aAlbum, bAlbum := lyricKey(a.AlbumName) == album, lyricKey(b.AlbumName) == album
			if aAlbum != bAlbum {
				if aAlbum {
					return -1
				}
				return 1
			}
			return cmp.Compare(math.Abs(a.Duration-track.Duration), math.Abs(b.Duration-track.Duration))
		})
		for _, record := range matches {
			if match(record) {
				if plain == "" {
					plain = strings.TrimSpace(record.PlainLyrics)
				}
				if text := strings.TrimSpace(record.SyncedLyrics); timedLyric.MatchString(text) {
					result.Text = text
					break
				}
			}
		}
	}
	if result.Text == "" && local != "" {
		return lyricResult{Text: local, Source: "Local file"}, nil
	}
	if result.Text == "" {
		result.Text = plain
	}
	if result.Text == "" {
		var fallback struct{ Lyrics string }
		var fallbackErr error
		// The plain-text provider cannot validate alternate recordings.
		if !versionedLyric.MatchString(lyricKey(track.Title)) {
			fallbackURL := "https://api.lyrics.ovh/v1/" + url.PathEscape(strings.TrimSpace(track.Artist)) + "/" + url.PathEscape(strings.TrimSpace(track.Title))
			_, fallbackErr = getLyricsJSON(ctx, fallbackURL, &fallback)
			if fallbackErr == nil && strings.TrimSpace(fallback.Lyrics) != "" {
				result.Source, result.Text = "Lyrics.ovh", strings.TrimSpace(fallback.Lyrics)
			}
		}
		if result.Text == "" && (firstErr != nil || searchErr != nil || fallbackErr != nil) {
			return lyricResult{}, errors.Join(firstErr, searchErr, fallbackErr)
		}
	}
	_ = saveJSON(path, result)
	return result, nil
}

var versionedLyric = regexp.MustCompile(`\b(live|remix|remastered|acoustic|demo|instrumental|version|edit|extended|karaoke|mix)\b`)

type lrcRecord struct {
	TrackName, ArtistName, AlbumName, PlainLyrics, SyncedLyrics string
	Duration                                                    float64
}

func getLyricsJSON(ctx context.Context, endpoint string, target any) (int, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, endpoint, nil)
	if err != nil {
		return 0, err
	}
	req.Header.Set("User-Agent", "SpotLabs/1.0.0 (local desktop integration)")
	response, err := lyricsClient.Do(req)
	if err != nil {
		return 0, err
	}
	defer response.Body.Close()
	switch response.StatusCode {
	case http.StatusNotFound:
		return response.StatusCode, nil
	case http.StatusOK:
		err = json.NewDecoder(io.LimitReader(response.Body, 2<<20)).Decode(target)
	default:
		err = fmt.Errorf("%s returned HTTP %d", req.URL.Hostname(), response.StatusCode)
	}
	return response.StatusCode, err
}
