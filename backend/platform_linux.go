package main

import (
	"context"
	"fmt"
	"io/fs"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"syscall"
	"time"
)

func pathKey(path string) string { return path }

func mediaTool(_, name string) string { return name }

func supportsAudioOutput(name string) bool {
	switch name {
	case "pipewire", "pulse", "alsa", "jack", "oss", "sndio":
		return true
	default:
		return false
	}
}

const platformExclusive = false
const defaultOutputName = "System default"
const defaultOutputMode = "System managed"

var linuxReleaseSlot = regexp.MustCompile(`^release-[a-f0-9]{20}$`)
var linuxDesktopSlot = regexp.MustCompile(`^desktop-[a-f0-9]{32}$`)

func fileID(root, path string) string {
	if info, err := os.Lstat(path); err == nil {
		if stat, ok := info.Sys().(*syscall.Stat_t); ok && stat.Nlink == 1 && stat.Ino != 0 {
			return trackID(fmt.Sprintf("%s|%x/%x", root, stat.Dev, stat.Ino))
		}
	}
	return trackID(path)
}

func reparse(info fs.FileInfo) bool { return info.Mode()&os.ModeSymlink != 0 }

func privateCommand(ctx context.Context, name string, args ...string) *exec.Cmd {
	return exec.CommandContext(ctx, name, args...)
}

func platformMaintenanceCommand(action string) (*exec.Cmd, error) {
	executable, err := os.Executable()
	if err != nil {
		return nil, err
	}
	script := filepath.Join(filepath.Dir(executable), "desktop-maintenance.py")
	if err := maintenanceScript(script); err != nil {
		return nil, err
	}
	for _, terminal := range []struct{ name, flag string }{
		{"x-terminal-emulator", "-e"}, {"konsole", "-e"}, {"xfce4-terminal", "-x"},
		{"gnome-terminal", "--"}, {"kgx", "--"}, {"kitty", "--"}, {"xterm", "-e"},
	} {
		program := filepath.Join("/usr/bin", terminal.name)
		if info, err := os.Stat(program); err == nil && info.Mode().IsRegular() && info.Mode().Perm()&0111 != 0 {
			cmd := exec.Command(program, terminal.flag, "/usr/bin/python3", "-I", "-B", script, action)
			cmd.SysProcAttr = &syscall.SysProcAttr{Setsid: true}
			return cmd, nil
		}
	}
	return nil, fmt.Errorf("no supported desktop terminal was found for SpotLabs maintenance")
}

func platformRestoreExtensionConflict(ctx context.Context, state, id string) error {
	home, err := os.UserHomeDir()
	if err != nil || !filepath.IsAbs(state) {
		return fmt.Errorf("the active Spicetify profile could not be located")
	}
	dataRoot := os.Getenv("XDG_DATA_HOME")
	if !filepath.IsAbs(dataRoot) {
		dataRoot = filepath.Join(home, ".local", "share")
	}
	app := filepath.Join(dataRoot, "spotlabs")
	current := filepath.Join(app, "current")
	if !isManagedSymlink(current, linuxReleaseSlot) {
		return fmt.Errorf("repair the SpotLabs installation before restoring an extension")
	}
	python := filepath.Join(app, "python", "bin", "python")
	script := filepath.Join(current, "extension-conflicts.py")
	if err := maintenanceScript(python); err != nil {
		return err
	}
	if err := maintenanceScript(script); err != nil {
		return err
	}
	desktop := filepath.Join(app, "spotify-desktop", "current")
	if !isManagedSymlink(desktop, linuxDesktopSlot) {
		return fmt.Errorf("there is no attached private Spotify profile to restore")
	}
	profile := filepath.Join(desktop, "spicetify-config")
	config := filepath.Join(profile, "config-xpui.ini")
	if err := maintenanceScript(config); err != nil {
		return fmt.Errorf("the active Spicetify profile has no reportable configuration")
	}
	return runExtensionConflictRestore(ctx, python, script, config, profile,
		filepath.Join(state, "extension-conflict-backups"), filepath.Join(state, "extension-conflicts.json"),
		filepath.Join(current, "extension-conflicts.json"), id)
}

func runExtensionConflictRestore(ctx context.Context, python, script, config, profile, backups, report, catalog, id string) error {
	operation, cancel := context.WithTimeout(ctx, 12*time.Second)
	defer cancel()
	command := exec.CommandContext(operation, python, "-I", "-B", script, "restore",
		"--config", config, "--profile-root", profile, "--backup-root", backups,
		"--report", report, "--catalog", catalog, "--id", id, "--confirm-conflict-risk")
	if output, err := command.CombinedOutput(); err != nil {
		if len(output) > 0 && len(output) <= 2048 {
			return fmt.Errorf("extension restoration failed: %s", strings.TrimSpace(string(output)))
		}
		return fmt.Errorf("extension restoration did not complete")
	}
	return nil
}

func isManagedSymlink(path string, name *regexp.Regexp) bool {
	info, err := os.Lstat(path)
	if err != nil || info.Mode()&os.ModeSymlink == 0 {
		return false
	}
	target, err := os.Readlink(path)
	return err == nil && name.MatchString(target)
}
