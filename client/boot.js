(() => {
  if (window.LocalHiFi) return;
  const base = "http://127.0.0.1:__BRIDGE_PORT__/v1/";
  const headers = { Authorization: "Bearer __BRIDGE_TOKEN__" };
  const listeners = new Set();
  let status = { state: null, library: { tracks: [], playlists: [] }, connected: false, error: "", hostBar: false };
  let generation = 0;
  let queuedCommands = 0;
  let failures = 0;
  let pending = Promise.resolve();
  let transportPending = false;

  function publish(change) {
    status = { ...status, ...change };
    for (const listener of listeners) {
      try { listener(); } catch (error) { console.warn("Local Music view update failed", error); }
    }
  }

  async function request(path, options = {}) {
    const response = await fetch(base + path, {
      ...options, headers: { ...headers, ...options.headers }, credentials: "omit",
      redirect: "error", cache: "no-store", signal: AbortSignal.timeout(/^(art|lyrics|playlist-cover)\//.test(path) ? 18000 : 3500)
    });
    if (!response.ok) throw Error((await response.text()).trim() || "Local audio service returned an error.");
    return response;
  }

  function spotifyPlaying(player) {
    return Boolean(player?.data?.item?.uri && player.isPlaying?.());
  }

  async function pauseSpotify() {
    const player = Spicetify.Player;
    if (spotifyPlaying(player)) {
      await player.pause();
      for (let attempt = 0; attempt < 10 && spotifyPlaying(player); attempt++) {
        await new Promise(resolve => setTimeout(resolve, 100));
      }
      if (spotifyPlaying(player)) throw Error("Spotify playback is still active. Pause it before starting local audio.");
    }
  }

  function command(action, fields = {}) {
    generation++;
    queuedCommands++;
    pending = pending.catch(() => {}).then(async () => {
      try {
        if (["play", "play-queued", "next", "previous", "resume", "toggle"].includes(action)) {
          if (!status.local || status.switching) return null;
          await pauseSpotify();
        }
        const response = await request("command", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ...fields, action })
        });
        const state = await response.json();
        publish({ state, connected: true, error: "" });
        return state;
      } catch (error) {
        publish({ error: error.message });
        return null;
      } finally {
        queuedCommands--;
        generation++;
      }
    });
    return pending;
  }

  async function poll() {
    const captured = generation;
    const isCurrent = () => !queuedCommands && generation === captured;
    try {
      if (queuedCommands) return;
      const response = await request("state");
      const state = await response.json();
      if (!isCurrent()) return;
      if (!status.state && state.active && (!status.local || state.playing)) {
        await command(status.local ? "pause" : "stop");
      }
      if (isCurrent()) {
        const restarted = state.session !== status.state?.session;
        if (restarted || state.libraryVersion !== status.library.version) {
          const library = await request("library?since=" + (restarted ? "0" : (status.library.version || "0")));
          if (library.status !== 204) {
            const snapshot = await library.json();
            if (isCurrent()) publish({ library: snapshot });
          }
        }
        if (isCurrent()) {
          const recovering = !status.connected;
          publish({ state, connected: true, ...(recovering && { error: "" }) });
        }
      }
      failures = 0;
    } catch {
      if (isCurrent()) {
        failures++;
        if (failures >= 2) publish({ connected: false, error: "Local audio service is reconnecting." });
      }
    } finally {
      setTimeout(poll, failures ? Math.min(4500, 900 * failures) : status.state?.active ? 360 : 1100);
    }
  }

  function readArtwork(path) {
    return request("art/" + path).then(response => response.blob()).then(URL.createObjectURL);
  }

  function clock(value) {
    const seconds = Math.max(0, Math.floor(Number(value) || 0));
    return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
  }

  function collectionDuration(value) {
    const seconds = Number.isFinite(value) ? Math.max(0, Math.floor(value)) : 0;
    if (seconds < 60) return seconds + " sec";
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.floor(seconds % 3600 / 60);
    return [hours && hours + " hr", minutes && minutes + " min"].filter(Boolean).join(" ");
  }

  function playbackIcon(playing) {
    return Spicetify.SVGIcons?.[playing ? "pause" : "play"] || (playing
      ? '<path d="M3 2h3v12H3zm7 0h3v12h-3z"/>'
      : '<path d="M4 2v12l10-6z"/>');
  }

  function nextRepeat(repeat) {
    return ({ off:"all", all:"one", one:"off" })[repeat] || "off";
  }

  function quality(track) {
    if (!track?.codec) return "";
    const sourceBits = /^(flac|alac|ape|wavpack|tta|pcm_.*)$/.test(track.codec) && track.bits;
    const codec = track.codec.startsWith("pcm_") ? "PCM" : track.codec === "opus" ? "Opus" : track.codec.toUpperCase();
    const bitrate = track.bitrate ? Math.round(track.bitrate / 1000) + " kbps" :
      track.containerBitrate ? Math.round(track.containerBitrate / 1000) + " kbps file" : "";
    return [codec, sourceBits && sourceBits + "-bit", track.rate && (track.rate / 1000) + " kHz", bitrate].filter(Boolean).join(" · ");
  }

  async function playPause(start) {
    if (transportPending || status.switching || status.state?.loading) return;
    transportPending = true;
    publish({transportPending:true});
    try {
      const state = status.state;
      if (start) await start();
      else if (state?.current) await command("toggle");
    } finally {
      transportPending = false;
      publish({transportPending:false});
    }
  }

  window.LocalHiFi = Object.freeze({
    command, clock, collectionDuration, playbackIcon, readArtwork, quality, nextRepeat, pauseSpotify, spotifyPlaying,
    readLyrics: id => request("lyrics/" + id).then(response => response.json()),
    saveCover: (id, image) => request("playlist-cover/" + encodeURIComponent(id), {
      method:"POST", headers:{"Content-Type":"image/png"}, body:image
    }).then(() => undefined),
    snapshot: () => status, publish, playPause,
    hasPendingCommands: () => queuedCommands > 0,
    subscribe: listener => { listeners.add(listener); return () => listeners.delete(listener); }
  });
  poll();
})();
