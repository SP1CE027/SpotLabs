package main

import (
	"context"
	"fmt"
	"io/fs"
	"os"
	"os/exec"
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
