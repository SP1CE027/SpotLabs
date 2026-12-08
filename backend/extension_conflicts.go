package main

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"os"
	"path/filepath"
	"regexp"
)

const maxExtensionConflictReport = 1 << 20

var extensionConflictID = regexp.MustCompile(`^[A-Za-z0-9_.:-]{1,80}$`)

type extensionConflictItem struct {
	ID              string `json:"id"`
	Name            string `json:"name"`
	ComponentID     string `json:"componentId"`
	Version         string `json:"version"`
	Kind            string `json:"kind"`
	AffectedFeature string `json:"affectedFeature"`
	Evidence        string `json:"evidence"`
	Action          string `json:"action"`
	Backup          string `json:"backup"`
	Resolved        bool   `json:"resolved"`
	Restorable      bool   `json:"restorable"`
	Result          string `json:"result"`
	RestoredAt      string `json:"restoredAt,omitempty"`
	RestoreOrdinal  int    `json:"restoreOrdinal,omitempty"`
	RestoreIndex    int    `json:"restoreIndex,omitempty"`
	ConfigBackup    string `json:"configBackup,omitempty"`
	ComponentPath   string `json:"componentPath,omitempty"`
	ComponentBackup string `json:"componentBackup,omitempty"`
	ComponentHash   string `json:"componentHash,omitempty"`
	Resolution      string `json:"resolution,omitempty"`
}

type extensionConflictRun struct {
	At                string `json:"at"`
	Incidents         int    `json:"incidents"`
	Changed           bool   `json:"changed"`
	SourceFingerprint string `json:"sourceFingerprint"`
}

type extensionConflictReport struct {
	SchemaVersion   int                     `json:"schemaVersion"`
	GeneratedAt     string                  `json:"generatedAt,omitempty"`
	CatalogRevision string                  `json:"catalogRevision"`
	Items           []extensionConflictItem `json:"items"`
	Inventory       []extensionConflictItem `json:"inventory"`
	Runs            []extensionConflictRun  `json:"runs"`
}

type extensionConflictRestoreRequest struct {
	ID                  string `json:"id"`
	ConfirmConflictRisk bool   `json:"confirmConflictRisk"`
}

func readExtensionConflictReport(base string) (extensionConflictReport, error) {
	path := filepath.Join(base, "extension-conflicts.json")
	info, err := os.Lstat(path)
	if errors.Is(err, os.ErrNotExist) {
		return extensionConflictReport{SchemaVersion: 1, CatalogRevision: "not-run",
			Items: []extensionConflictItem{}, Inventory: []extensionConflictItem{}}, nil
	}
	if err != nil || !info.Mode().IsRegular() || info.Size() > maxExtensionConflictReport {
		return extensionConflictReport{}, errors.New("the extension compatibility report is unavailable or invalid")
	}
	file, err := os.Open(path)
	if err != nil {
		return extensionConflictReport{}, errors.New("the extension compatibility report could not be opened")
	}
	defer file.Close()
	decoder := json.NewDecoder(io.LimitReader(file, maxExtensionConflictReport+1))
	decoder.DisallowUnknownFields()
	var report extensionConflictReport
	if err := decoder.Decode(&report); err != nil || decoder.Decode(new(any)) != io.EOF ||
		report.SchemaVersion != 1 || len(report.Items) > 4000 || len(report.Inventory) > 4000 {
		return extensionConflictReport{}, errors.New("the extension compatibility report is malformed")
	}
	for _, item := range append(append([]extensionConflictItem(nil), report.Items...), report.Inventory...) {
		if len(item.ID) > 80 || len(item.Name) > 200 || len(item.ComponentID) > 200 || len(item.Version) > 80 ||
			len(item.Kind) > 40 || len(item.AffectedFeature) > 500 || len(item.Evidence) > 2000 ||
			len(item.Action) > 40 || len(item.Backup) > 300 || len(item.Result) > 2000 || len(item.RestoredAt) > 80 ||
			len(item.ConfigBackup) > 300 || len(item.ComponentPath) > 500 || len(item.ComponentBackup) > 300 ||
			len(item.ComponentHash) > 64 || len(item.Resolution) > 40 {
			return extensionConflictReport{}, errors.New("the extension compatibility report contains an oversized item")
		}
	}
	if report.Items == nil {
		report.Items = []extensionConflictItem{}
	}
	if report.Inventory == nil {
		report.Inventory = []extensionConflictItem{}
	}
	return report, nil
}

func restoreExtensionConflict(ctx context.Context, base, id string) error {
	if !extensionConflictID.MatchString(id) {
		return errors.New("choose a valid extension report item")
	}
	return platformRestoreExtensionConflict(ctx, base, id)
}
