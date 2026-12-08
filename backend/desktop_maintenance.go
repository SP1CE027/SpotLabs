package main

import (
	"errors"
	"os"
	"os/exec"
	"path/filepath"
)

func desktopMaintenanceCommand(action string) (*exec.Cmd, error) {
	switch action {
	case "spotify-status", "spotify-lock", "spotify-unlock", "spotify-install", "spotify-rollback", "spotify-recover",
		"update-check", "update-install", "update-rollback", "update-recover", "appearance", "repair", "reset-index", "logs":
		return platformMaintenanceCommand(action)
	default:
		return nil, errors.New("unknown desktop maintenance action")
	}
}

func maintenanceScript(path string) error {
	info, err := os.Lstat(path)
	if err != nil || !info.Mode().IsRegular() || !filepath.IsAbs(path) {
		return errors.New("the installed desktop maintenance tool is unavailable. Repair SpotLabs from its setup package")
	}
	return nil
}
