package main

import (
	"errors"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
)

type smartPlaylist struct {
	ID    string
	Name  string
	Field string
	Value string
}

var smartID = regexp.MustCompile("^[0-9a-f]{24}$")

func validateSmartPlaylists(entries []smartPlaylist) error {
	if len(entries) > 50 {
		return errors.New("at most 50 smart playlists are supported")
	}
	ids := map[string]bool{}
	for _, item := range entries {
		if !smartID.MatchString(item.ID) || ids[item.ID] || strings.TrimSpace(item.Name) == "" || len(item.Name) > 120 {
			return errors.New("invalid smart playlist name or ID")
		}
		ids[item.ID] = true
		switch item.Field {
		case "artist", "album", "genre", "codec":
			if strings.TrimSpace(item.Value) == "" || len(item.Value) > 100 {
				return errors.New("enter a value for the playlist rule")
			}
		case "sample-rate":
			rate, err := strconv.Atoi(item.Value)
			if err != nil || rate < 1000 || rate > 1000000 {
				return errors.New("enter a sample rate in Hz")
			}
		case "recently-added":
			days, err := strconv.Atoi(item.Value)
			if err != nil || days < 1 || days > 3650 {
				return errors.New("enter a recently added window from 1 to 3650 days")
			}
		case "liked", "played", "lossless":
			if item.Value != "" {
				return errors.New("this playlist rule does not take a value")
			}
		default:
			return errors.New("invalid smart playlist rule")
		}
	}
	return nil
}

func (lib *Library) smartPlaylists() ([]smartPlaylist, error) {
	entries := []smartPlaylist{}
	err := readJSON(filepath.Join(lib.data, "smart-playlists.json"), &entries)
	if os.IsNotExist(err) {
		return entries, nil
	}
	if entries == nil {
		entries = []smartPlaylist{}
	}
	return entries, err
}

func (lib *Library) saveSmartPlaylists(entries []smartPlaylist) error {
	if err := validateSmartPlaylists(entries); err != nil {
		return err
	}
	if entries == nil {
		entries = []smartPlaylist{}
	}
	return saveJSON(filepath.Join(lib.data, "smart-playlists.json"), entries)
}
