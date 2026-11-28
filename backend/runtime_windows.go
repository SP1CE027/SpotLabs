package main

import (
	"os"
	"path/filepath"

	"golang.org/x/sys/windows"
)

func lockRuntime(base string) (*os.File, error) {
	file, err := os.OpenFile(filepath.Join(base, "backend.lock"), os.O_CREATE|os.O_RDWR, 0600)
	if err != nil {
		return nil, err
	}
	var operation windows.Overlapped
	err = windows.LockFileEx(windows.Handle(file.Fd()), windows.LOCKFILE_EXCLUSIVE_LOCK|windows.LOCKFILE_FAIL_IMMEDIATELY, 0, 1, 0, &operation)
	if err != nil {
		file.Close()
		return nil, err
	}
	return file, nil
}
