package main

import (
	"context"
	"net/url"
	"reflect"
	"time"

	"github.com/godbus/dbus/v5"
	"github.com/godbus/dbus/v5/introspect"
	"github.com/godbus/dbus/v5/prop"
)

const mprisRoot = "org.mpris.MediaPlayer2"
const mprisPlayer = mprisRoot + ".Player"
const mprisPath dbus.ObjectPath = "/org/mpris/MediaPlayer2"

type mediaService struct {
	player *Player
	conn   *dbus.Conn
}

type mediaRoot struct{}

func (mediaRoot) Raise() *dbus.Error { return nil }
func (mediaRoot) Quit() *dbus.Error  { return nil }

func (s *mediaService) command(action string) *dbus.Error {
	p := s.player
	p.mu.Lock()
	defer p.mu.Unlock()
	if p.active.ID == "" {
		return nil
	}
	if err := p.applyLocked(operation{Action: action}); err != nil {
		return dbus.MakeFailedError(err)
	}
	return nil
}

func (s *mediaService) Next() *dbus.Error      { return s.command("next") }
func (s *mediaService) Previous() *dbus.Error  { return s.command("previous") }
func (s *mediaService) Pause() *dbus.Error     { return s.command("pause") }
func (s *mediaService) Play() *dbus.Error      { return s.command("resume") }
func (s *mediaService) PlayPause() *dbus.Error { return s.command("toggle") }
func (s *mediaService) Stop() *dbus.Error      { return s.command("stop") }

func mediaTrackID(track Track) dbus.ObjectPath {
	if track.ID == "" {
		return "/org/mpris/MediaPlayer2/TrackList/NoTrack"
	}
	return dbus.ObjectPath("/org/mpris/MediaPlayer2/Track/t" + track.ID)
}

func (s *mediaService) seek(id dbus.ObjectPath, offset int64, relative bool) *dbus.Error {
	p := s.player
	p.mu.Lock()
	defer p.mu.Unlock()
	if p.active.ID == "" || p.loading || (!relative && id != mediaTrackID(p.active)) {
		return nil
	}
	value := float64(offset) / 1e6
	if relative {
		value += p.saved.Position
	}
	value = min(max(value, 0), p.mpv.number("duration"))
	if err := p.applyLocked(operation{Action: "seek", ID: p.active.ID, Value: value}); err != nil {
		return dbus.MakeFailedError(err)
	}
	_ = s.conn.Emit(mprisPath, mprisPlayer+".Seeked", int64(value*1e6))
	return nil
}

func (s *mediaService) Seek(offset int64) *dbus.Error { return s.seek("", offset, true) }
func (s *mediaService) SetPosition(id dbus.ObjectPath, position int64) *dbus.Error {
	return s.seek(id, position, false)
}
func (s *mediaService) OpenUri(_ string) *dbus.Error {
	return dbus.NewError("org.freedesktop.DBus.Error.NotSupported", nil)
}

func (s *mediaService) properties() (map[string]any, Track) {
	p := s.player
	p.mu.Lock()
	defer p.mu.Unlock()
	track := p.active
	active := track.ID != ""
	status := "Stopped"
	metadata := map[string]dbus.Variant{}
	if active {
		status = "Paused"
		if p.isPlaying() {
			status = "Playing"
		}
		metadata = map[string]dbus.Variant{
			"mpris:trackid": dbus.MakeVariant(mediaTrackID(track)), "xesam:title": dbus.MakeVariant(track.Title),
			"xesam:artist": dbus.MakeVariant([]string{track.Artist}), "xesam:album": dbus.MakeVariant(track.Album),
			"mpris:length": dbus.MakeVariant(int64(track.Duration * 1e6)),
		}
	}
	return map[string]any{
		"PlaybackStatus": status, "Metadata": metadata,
		"Position": int64(p.saved.Position * 1e6), "CanSeek": active && !p.loading,
		"CanPlay": active, "CanPause": active, "CanControl": true,
		"CanGoNext":     active && (len(p.saved.Queue) > 0 || p.saved.Repeat != "off"),
		"CanGoPrevious": active && (len(p.saved.Previous) > 0 || p.saved.Position > 0),
		"Rate":          1.0, "MinimumRate": 1.0, "MaximumRate": 1.0,
	}, track
}

type mediaArtwork struct {
	trackID string
	key     string
	uri     string
}

func runMediaControls(ctx context.Context, player *Player) {
	conn, err := dbus.ConnectSessionBus()
	if err != nil {
		return
	}
	defer conn.Close()
	reply, err := conn.RequestName(mprisRoot+".spotlabs", dbus.NameFlagDoNotQueue)
	if err != nil || reply != dbus.RequestNameReplyPrimaryOwner {
		return
	}
	root := mediaRoot{}
	service := &mediaService{player, conn}
	if conn.Export(root, mprisPath, mprisRoot) != nil || conn.Export(service, mprisPath, mprisPlayer) != nil {
		return
	}
	previous, _ := service.properties()
	properties := prop.Map{
		mprisRoot: {
			"CanQuit": {Value: false}, "CanRaise": {Value: false}, "HasTrackList": {Value: false}, "Identity": {Value: "SpotLabs"},
			"SupportedUriSchemes": {Value: []string{}}, "SupportedMimeTypes": {Value: []string{}},
		},
		mprisPlayer: {},
	}
	for key, value := range previous {
		emit := prop.EmitTrue
		if key == "Position" {
			emit = prop.EmitFalse
		}
		properties[mprisPlayer][key] = &prop.Prop{Value: value, Emit: emit}
	}
	exported, err := prop.Export(conn, mprisPath, properties)
	if err != nil {
		return
	}
	node := introspect.Node{Name: string(mprisPath), Interfaces: []introspect.Interface{
		introspect.IntrospectData, prop.IntrospectData,
		{Name: mprisRoot, Methods: introspect.Methods(root), Properties: exported.Introspection(mprisRoot)},
		{Name: mprisPlayer, Methods: introspect.Methods(service), Properties: exported.Introspection(mprisPlayer),
			Signals: []introspect.Signal{{Name: "Seeked", Args: []introspect.Arg{{Name: "Position", Type: "x"}}}}},
	}}
	if conn.Export(introspect.NewIntrospectable(&node), mprisPath, "org.freedesktop.DBus.Introspectable") != nil {
		return
	}
	timer := time.NewTicker(500 * time.Millisecond)
	defer timer.Stop()
	artReady := make(chan mediaArtwork, 1)
	var artwork mediaArtwork
	var cancelArtwork context.CancelFunc
	var lastArtAttempt time.Time
	artAttempts := 0
	defer func() {
		if cancelArtwork != nil {
			cancelArtwork()
		}
	}()
	for {
		select {
		case <-ctx.Done():
			return
		case result := <-artReady:
			if result.trackID == artwork.trackID && result.key == artwork.key {
				artwork = result
			}
		case <-timer.C:
			values, track := service.properties()
			if track.ID != artwork.trackID || track.Art != artwork.key {
				if cancelArtwork != nil {
					cancelArtwork()
				}
				artwork = mediaArtwork{trackID: track.ID, key: track.Art}
				lastArtAttempt, artAttempts = time.Time{}, 0
			}
			if track.Art != "" && artwork.uri == "" && artAttempts < 3 && time.Since(lastArtAttempt) > 4*time.Second {
				if cancelArtwork != nil {
					cancelArtwork()
				}
				artContext, cancel := context.WithCancel(ctx)
				cancelArtwork = cancel
				lastArtAttempt = time.Now()
				artAttempts++
				go func(result mediaArtwork) {
					path, err := player.lib.artwork(artContext, result.trackID, result.key)
					if err != nil {
						return
					}
					result.uri = (&url.URL{Scheme: "file", Path: path}).String()
					select {
					case artReady <- result:
					case <-artContext.Done():
					}
				}(artwork)
			}
			if artwork.uri != "" {
				values["Metadata"].(map[string]dbus.Variant)["mpris:artUrl"] = dbus.MakeVariant(artwork.uri)
			}
			for key, value := range values {
				if !reflect.DeepEqual(previous[key], value) {
					exported.SetMust(mprisPlayer, key, value)
				}
			}
			previous = values
		}
	}
}
