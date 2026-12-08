package main

import (
	"os"
	"path/filepath"

	"golang.org/x/sys/unix"
)

func lockRuntime(base string) (*os.File, error) {
	file, err := os.OpenFile(filepath.Join(base, "backend.lock"), os.O_CREATE|os.O_RDWR, 0600)
	if err != nil {
		return nil, err
	}
	if err := unix.Flock(int(file.Fd()), unix.LOCK_EX|unix.LOCK_NB); err != nil {
		file.Close()
		return nil, err
	}
	return file, nil
}
