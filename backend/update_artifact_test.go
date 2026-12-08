package main

import (
	"context"
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestStageSignedUpdate(t *testing.T) {
	const tag = "v26.12.9"
	const current = "v26.12.8"
	for _, fixture := range []struct{ platform, extension, host string }{
		{"windows-x64", ".exe", "1.3.11.2657"},
		{"linux-x64", "-linux-x64.tar.gz", "1:1.3.4.258.gc60b10b0946a"},
	} {
		t.Run(fixture.platform, func(t *testing.T) {
			public, private, err := ed25519.GenerateKey(nil)
			if err != nil {
				t.Fatal(err)
			}
			source, staging := t.TempDir(), t.TempDir()
			name := "SpotLabs-" + tag + fixture.extension
			payload := []byte("controlled platform release payload")
			clean := false
			manifest := updateManifest{
				Product: "SpotLabs", Version: tag, Architecture: fixture.platform, SourceRevision: strings.Repeat("a", 40),
				SourceDirty: &clean, ReleaseVerified: true, Approved: []string{fixture.host}, Supported: []string{fixture.host},
				Artifacts: []releaseAsset{{Name: name, Bytes: int64(len(payload)), SHA256: fmt.Sprintf("%x", sha256.Sum256(payload))}},
			}
			write := func(name string, data []byte) string {
				t.Helper()
				path := filepath.Join(source, name)
				if err := os.WriteFile(path, data, 0600); err != nil {
					t.Fatal(err)
				}
				return path
			}
			publish := func() []byte {
				t.Helper()
				data, err := json.Marshal(manifest)
				if err != nil {
					t.Fatal(err)
				}
				write("release-manifest.json", data)
				write("release-manifest.sig", []byte(base64.StdEncoding.EncodeToString(ed25519.Sign(private, data))))
				return data
			}
			trust := write("test-trust.pub", []byte(base64.StdEncoding.EncodeToString(public)))
			meta := publish()
			write(name, payload)
			stage := func(installed, host, key, want string) {
				t.Helper()
				result, err := stageSpotLabsUpdate(context.Background(), source, tag, installed, fixture.platform, host, key, staging)
				if want == "" {
					actual, readErr := os.ReadFile(filepath.Join(staging, name))
					if err != nil || readErr != nil || result.Name != name || string(actual) != string(payload) {
						t.Fatalf("staged %+v, stage error %v, read error %v", result, err, readErr)
					}
					if err := os.Remove(filepath.Join(staging, name)); err != nil {
						t.Fatal(err)
					}
					return
				}
				if err == nil || !strings.Contains(err.Error(), want) {
					t.Fatalf("wanted %q, received %v", want, err)
				}
				if _, err := os.Stat(filepath.Join(staging, name)); !os.IsNotExist(err) {
					t.Fatalf("failed asset became available: %v", err)
				}
			}
			stage(current, fixture.host, trust, "")
			stage("v26.12.10", fixture.host, trust, "at least as recent")
			stage(current, "0.0.0.0", trust, "signed")
			stage(current, fixture.host, trust+"-missing", "no SpotLabs update signing key")
			write("release-manifest.json", append(meta, '\n'))
			stage(current, fixture.host, trust, "signature did not match")
			publish()
			write(name, []byte(strings.Repeat("x", len(payload))))
			stage(current, fixture.host, trust, "SHA-256 check")
			manifest.ReleaseVerified = false
			publish()
			stage(current, fixture.host, trust, "does not approve")
		})
	}
}
