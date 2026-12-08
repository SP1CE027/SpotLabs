package main

import (
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestCheckPublicRelease(t *testing.T) {
	const stable = `{"tag_name":"v26.12.8","body":"A release note","assets":[{"name":"SpotLabs-v26.12.8.exe","browser_download_url":"https://example.invalid/setup.exe"}]}`
	for _, test := range []struct {
		name, installed, platform string
		preview                   bool
		response                  int
		body, want                string
	}{
		{"Windows release", "v26.9.4", "windows", false, 200, stable, "available"},
		{"same date preview", "v26.12.8", "windows", true, 200, stable, "available"},
		{"same date stable", "v26.12.8", "windows", false, 200, stable, "current"},
		{"newer installed", "v27.1.2", "windows", true, 200, stable, "current"},
		{"no approved Linux asset", "v26.12.7", "linux", false, 200, stable, "missingPackage"},
		{"no public stable", "v26.12.8", "windows", false, 404, "", "unpublished"},
		{"prerelease", "v26.12.8", "windows", false, 200, `{"tag_name":"v26.12.9","prerelease":true}`, "unpublished"},
		{"invalid calendar tag", "v26.12.8", "windows", false, 200, `{"tag_name":"v27.2.30"}`, "unpublished"},
		{"API failure", "v26.12.8", "windows", false, 503, "", ""},
	} {
		t.Run(test.name, func(t *testing.T) {
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if r.Method != http.MethodGet || r.Header.Get("Authorization") != "" {
					t.Error("release check must read public metadata without credentials")
				}
				w.WriteHeader(test.response)
				_, _ = w.Write([]byte(test.body))
			}))
			defer server.Close()
			result, err := checkPublicRelease(t.Context(), server.Client(), server.URL, test.installed, test.platform, test.preview)
			if result.Status != test.want || (err != nil) != (test.want == "") {
				t.Fatalf("got %+v, %v, expected %q", result, err, test.want)
			}
			if result.Status == "available" && (result.Page != "https://github.com/SP1CE027/SpotLabs/releases/tag/v26.12.8" || result.Notes != "A release note") {
				t.Fatalf("untrusted or missing release information: %+v", result)
			}
		})
	}
}
