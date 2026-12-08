package main

import (
	"context"
	"fmt"
	"io/fs"
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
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
