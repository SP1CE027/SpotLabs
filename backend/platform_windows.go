package main

import (
	"context"
	"fmt"
	"io/fs"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"

	"golang.org/x/sys/windows"
)

func pathKey(path string) string { return strings.ToLower(path) }

func mediaTool(dir, name string) string { return filepath.Join(dir, name+".exe") }

func supportsAudioOutput(name string) bool { return name == "wasapi" }

const platformExclusive = true
const defaultOutputName = "Windows default"
const defaultOutputMode = "Shared"

func fileID(root, path string) string {
	file, err := os.Open(path)
	if err == nil {
		defer file.Close()
		var info windows.ByHandleFileInformation
		if windows.GetFileInformationByHandle(windows.Handle(file.Fd()), &info) == nil &&
			info.NumberOfLinks == 1 && (info.FileIndexHigh != 0 || info.FileIndexLow != 0) {
			return trackID(fmt.Sprintf("%s|%08x/%08x%08x", root, info.VolumeSerialNumber, info.FileIndexHigh, info.FileIndexLow))
		}
	}
	// Hard links remain separate library entries. Filesystems that cannot
	// report a stable identity also use the path.
	return trackID(path)
}

func reparse(info fs.FileInfo) bool {
	attr, ok := info.Sys().(*syscall.Win32FileAttributeData)
	return info.Mode()&os.ModeSymlink != 0 || ok && attr.FileAttributes&syscall.FILE_ATTRIBUTE_REPARSE_POINT != 0
}

func privateCommand(ctx context.Context, name string, args ...string) *exec.Cmd {
	cmd := exec.CommandContext(ctx, name, args...)
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000}
	return cmd
}
