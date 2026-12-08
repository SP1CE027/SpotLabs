package main

import "testing"

func TestAudioProfileMigrationPreservesCurrentOutput(t *testing.T) {
	saved := Saved{Volume: 62, Device: "wasapi/{speaker}", Exclusive: true}
	initializeAudioProfiles(&saved)
	if saved.AudioProfile != audioProfileNormal || !saved.AudioAutomatic {
		t.Fatalf("legacy playback settings did not migrate to automatic Normal Mode: %+v", saved)
	}
	normal := saved.AudioProfiles[audioProfileNormal]
	iem := saved.AudioProfiles[audioProfileIEM]
	if normal.Volume != 62 || normal.Device != "wasapi/{speaker}" || !normal.Exclusive {
		t.Fatalf("Normal Mode did not retain the previous output settings: %+v", normal)
	}
	if iem.Volume != 25 || iem.Device != "auto" || iem.Exclusive {
		t.Fatalf("IEM Mode did not start with conservative output preferences: %+v", iem)
	}
}

func TestAudioProfilesRemainIndependent(t *testing.T) {
	saved := Saved{Volume: 35, Device: "auto", AudioProfiles: map[string]AudioProfilePreferences{
		audioProfileNormal: {Volume: 78, Device: "speaker-1", Exclusive: true},
		audioProfileIEM:    {Volume: 22, Device: "iem-1"},
	}, AudioProfile: audioProfileIEM, AudioAutomatic: false}
	initializeAudioProfiles(&saved)
	if saved.AudioProfile != audioProfileIEM || saved.AudioAutomatic {
		t.Fatalf("explicit profile selection was not restored: %+v", saved)
	}
	if got := saved.AudioProfiles[audioProfileNormal]; got.Volume != 78 || got.Device != "speaker-1" || !got.Exclusive {
		t.Fatalf("Normal Mode preferences changed: %+v", got)
	}
	if got := saved.AudioProfiles[audioProfileIEM]; got.Volume != 22 || got.Device != "iem-1" || got.Exclusive {
		t.Fatalf("IEM Mode preferences changed: %+v", got)
	}
}

func TestAutomaticAudioProfileNeedsExactAssignedEndpoint(t *testing.T) {
	for _, test := range []struct {
		active, assigned, want string
	}{
		{"wasapi/{kz}", "wasapi/{kz}", audioProfileIEM},
		{"WASAPI/{KZ}", "wasapi/{kz}", audioProfileIEM},
		{"wasapi/{speaker}", "wasapi/{kz}", audioProfileNormal},
		{"", "wasapi/{kz}", audioProfileNormal},
		{"wasapi/{kz}", "", audioProfileNormal},
	} {
		if got := automaticAudioProfile(test.active, test.assigned); got != test.want {
			t.Errorf("automaticAudioProfile(%q, %q) = %q, want %q", test.active, test.assigned, got, test.want)
		}
	}
}

func TestAudioProfileTransitionNeverRaisesVolume(t *testing.T) {
	for _, test := range []struct{ current, preferred, want float64 }{
		{80, 25, 25}, {25, 80, 25}, {12, 12, 12}, {0, 90, 0}, {120, 100, 100}, {-4, 20, 0},
	} {
		if got := safeAudioProfileVolume(test.current, test.preferred); got != test.want {
			t.Errorf("safeAudioProfileVolume(%v, %v) = %v, want %v", test.current, test.preferred, got, test.want)
		}
	}
}

func TestAudioOutputRestartPreservesMuteIntent(t *testing.T) {
	for _, test := range []struct {
		wasMuted, savedMuted, want bool
	}{
		{false, false, false},
		{true, false, true},
		{false, true, true},
		{true, true, true},
	} {
		if got := outputMustStayMuted(test.wasMuted, test.savedMuted); got != test.want {
			t.Errorf("outputMustStayMuted(%t, %t) = %t, want %t", test.wasMuted, test.savedMuted, got, test.want)
		}
	}
}
