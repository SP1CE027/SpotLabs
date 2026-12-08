(() => {
  if (window.LocalHiFi) return;
  const base = "http://127.0.0.1:__BRIDGE_PORT__/v1/";
  const headers = { Authorization: "Bearer __BRIDGE_TOKEN__" };
  const installation = /* SpotLabs installation metadata */ null;
  const listeners = new Set();
  const artwork = new Map();
  const artworkRequests = new Map();
  let artworkBytes = 0;
  const artworkLimits = [0, 4 * 1024 * 1024, 16 * 1024 * 1024];
  let artworkCache = 1;
  try {
    const saved = localStorage.getItem("spotlabs:artwork-cache");
    if (["0","1","2"].includes(saved)) artworkCache = Number(saved);
  } catch {}
  let status = { state: null, library: { tracks: [], playlists: [] }, connected: false, error: "", hostBar: false, artworkCache };
  let libraryView = status;
  let generation = 0;
  let queuedCommands = 0;
  let failures = 0;
  let pending = Promise.resolve();
  let transportPending = false;
  let pollTimer;
  let polling = false;

  function publish(change) {
    const previous = status;
    status = { ...status, ...change };
    const state = status.state;
    const old = libraryView.state;
    if (Object.keys(change).some(key => key !== "state" && previous[key] !== status[key]) ||
        state?.session !== old?.session || state?.revision === undefined || state.revision !== old?.revision ||
        state.libraryVersion !== old?.libraryVersion || state.phase !== old?.phase || state.error !== old?.error ||
        state.duration !== old?.duration || (status.panel === "output" && state.diagnostics) ||
        (!status.hostBar && state?.saved.position !== old?.saved.position)) libraryView = status;
    for (const listener of listeners) {
      try { listener(); } catch (error) { console.warn("Local Music view update failed", error); }
    }
  }

  async function request(path, options = {}) {
    const timeout = AbortSignal.timeout(path === "extension-conflicts/restore" ? 13000 :
      /^(metadata|track-cover)\//.test(path) ? 55000 : /^(art|lyrics|playlist-cover)\//.test(path) ? 18000 : path.startsWith("releases?") ? 7000 : 3500);
    const response = await fetch(base + path, {
      ...options, headers: { ...headers, ...options.headers }, credentials: "omit",
      redirect: "error", cache: "no-store", signal: options.signal ? AbortSignal.any([timeout,options.signal]) : timeout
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
    if (polling) return;
    polling = true;
    const captured = generation;
    const isCurrent = () => !queuedCommands && generation === captured;
    try {
      if (queuedCommands) return;
      const prior = status.state;
      const query = new URLSearchParams();
      if (prior?.revision !== undefined) {
        query.set("session",prior.session);
        query.set("revision",prior.revision);
        query.set("library",prior.libraryVersion);
      }
      if (document.hidden) query.set("window","hidden");
      const response = await request(query.size ? "state?" + query : "state");
      const state = await response.json();
      if (!isCurrent()) return;
      if (state.compact) {
        const saved = prior.saved;
        state.current = prior.current;
        Object.assign(state.saved,{queue:saved.queue,previous:saved.previous,favorites:saved.favorites,history:saved.history,
          collectionFavorites:saved.collectionFavorites});
      }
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
      polling = false;
      const visible = !document.hidden || status.miniVisible;
      const delay = failures ? Math.min(4500, 900 * failures) : status.state?.active
        ? (visible ? 360 : 2200) : (status.local && visible ? 1100 : 4000);
      pollTimer = setTimeout(poll, delay);
    }
  }

  document.addEventListener("visibilitychange", () => {
    if (!polling) {
      clearTimeout(pollTimer);
      poll();
    }
  });
  window.addEventListener("pagehide", event => {
    if (event.persisted || !status.local || !status.state?.active) return;
    request("command", {method:"POST",headers:{"Content-Type":"application/json"},
      body:'{"action":"stop"}',keepalive:true}).catch(() => {});
  });

  function readArtwork(path) {
    const cached = artwork.get(path);
    if (cached) {
      artwork.delete(path);
      artwork.set(path,cached);
      return Promise.resolve(URL.createObjectURL(cached));
    }
    let download = artworkRequests.get(path);
    if (!download) {
      download = request("art/" + path).then(response => response.blob()).then(blob => {
        artwork.set(path,blob);
        artworkBytes += blob.size;
        trimArtwork();
        return blob;
      }).finally(() => artworkRequests.delete(path));
      artworkRequests.set(path,download);
    }
    return download.then(blob => URL.createObjectURL(blob));
  }

  function trimArtwork() {
    while (artwork.size > artworkCache * 32 || artworkBytes > artworkLimits[artworkCache]) {
      const oldest = artwork.keys().next().value;
      artworkBytes -= artwork.get(oldest).size;
      artwork.delete(oldest);
    }
  }

  function setArtworkCache(value) {
    if (!Number.isInteger(value) || value < 0 || value >= artworkLimits.length) return;
    artworkCache = value;
    try { localStorage.setItem("spotlabs:artwork-cache", String(value)); } catch {}
    trimArtwork();
    publish({artworkCache});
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
    installation: installation && Object.freeze(installation),
    command, clock, collectionDuration, playbackIcon, readArtwork, setArtworkCache, quality, nextRepeat, pauseSpotify, spotifyPlaying,
    readLyrics: (id,signal) => request("lyrics/" + id,{signal}).then(response => response.json()),
    checkRelease: (installed, preview) => request("releases?" + new URLSearchParams({installed, preview})).then(response => response.json()),
    readHealth: () => request("health").then(response => response.json()),
    readUpdateHistory: () => request("update-history").then(response => response.json()),
    readExtensionConflicts: () => request("extension-conflicts").then(response => response.json()),
    restoreExtensionConflict: id => request("extension-conflicts/restore", {method:"POST",
      headers:{"Content-Type":"application/json"}, body:JSON.stringify({id,confirmConflictRisk:true})
    }).then(response => response.json()),
    desktopMaintenance: action => request("desktop-maintenance", {method:"POST",
      headers:{"Content-Type":"application/json"}, body:JSON.stringify(action)}).then(() => undefined),
    readMusicRoots: () => request("library-roots").then(response => response.json()),
    saveMusicRoots: roots => request("library-roots", {
      method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(roots)
    }).then(response => response.json()),
    editMetadata: (id,fields) => request("metadata/" + encodeURIComponent(id),{
      method:"POST", headers:{"Content-Type":"application/json"},body:JSON.stringify(fields)
    }),
    exportPortable: () => request("portable").then(response=>response.json()),
    importPortable: data => request("portable",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify(data)}).then(response=>response.json()),
    readSmartPlaylists: () => request("smart-playlists").then(response => response.json()),
    saveSmartPlaylists: entries => request("smart-playlists",{method:"POST",headers:{"Content-Type":"application/json"},
      body: JSON.stringify(entries)}).then(response => response.json()),
    readListening: period => request("listening?period=" + encodeURIComponent(period)).then(response => response.json()),
    readDownloads: () => request("downloads").then(response => response.json()),
    readDownloadDestinations: () => request("download-destinations").then(response => response.json()),
    downloadAction: action => request("downloads", {
      method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(action)
    }).then(response => response.json()),
    saveCover: (id, image) => request("playlist-cover/" + encodeURIComponent(id), {
      method:"POST", headers:{"Content-Type":"image/png"}, body:image
    }).then(() => undefined),
    saveTrackCover: (id, image) => request("track-cover/" + encodeURIComponent(id), {
      method:"POST", headers:{"Content-Type":"image/png"}, body:image
    }).then(() => undefined),
    snapshot: () => status, libraryView: () => libraryView, publish, playPause,
    hasPendingCommands: () => queuedCommands > 0,
    subscribe: listener => { listeners.add(listener); return () => listeners.delete(listener); }
  });
  poll();
})();
