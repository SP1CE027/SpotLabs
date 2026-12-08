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
	"time"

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

func platformMaintenanceCommand(action string) (*exec.Cmd, error) {
	script := filepath.Join(os.Getenv("LOCALAPPDATA"), "SpotLabs", "packaging", "DesktopMaintenance.ps1")
	if err := maintenanceScript(script); err != nil {
		return nil, err
	}
	program := filepath.Join(os.Getenv("SystemRoot"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
	cmd := exec.Command(program, "-NoProfile", "-ExecutionPolicy", "RemoteSigned", "-File", script, "-Action", action)
	cmd.SysProcAttr = &syscall.SysProcAttr{CreationFlags: windows.CREATE_NEW_CONSOLE}
	return cmd, nil
}

func platformRestoreExtensionConflict(ctx context.Context, base, id string) error {
	appData := os.Getenv("APPDATA")
	if !filepath.IsAbs(base) || !filepath.IsAbs(appData) {
		return fmt.Errorf("the active Spicetify profile could not be located")
	}
	profile := filepath.Join(appData, "spicetify")
	config := filepath.Join(profile, "config-xpui.ini")
	python := filepath.Join(base, "download-manager", "bin", "python", "python.exe")
	script := filepath.Join(base, "extension-conflicts.py")
	if err := maintenanceScript(python); err != nil {
		return err
	}
	if err := maintenanceScript(script); err != nil {
		return err
	}
	if err := maintenanceScript(config); err != nil {
		return fmt.Errorf("the active Spicetify profile has no reportable configuration")
	}
	return runExtensionConflictRestore(ctx, python, script, config, profile,
		filepath.Join(base, "extension-conflict-backups"), filepath.Join(base, "extension-conflicts.json"),
		filepath.Join(base, "extension-conflicts-catalog.json"), id)
}

func runExtensionConflictRestore(ctx context.Context, python, script, config, profile, backups, report, catalog, id string) error {
	operation, cancel := context.WithTimeout(ctx, 12*time.Second)
	defer cancel()
	command := exec.CommandContext(operation, python, "-I", "-B", script, "restore",
		"--config", config, "--profile-root", profile, "--backup-root", backups,
		"--report", report, "--catalog", catalog, "--id", id, "--confirm-conflict-risk")
	command.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000}
	if output, err := command.CombinedOutput(); err != nil {
		if len(output) > 0 && len(output) <= 2048 {
			return fmt.Errorf("extension restoration failed: %s", strings.TrimSpace(string(output)))
		}
		return fmt.Errorf("extension restoration did not complete")
	}
	return nil
}
