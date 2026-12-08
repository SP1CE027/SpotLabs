const react = Spicetify.React;
const h = react.createElement;
const { useEffect, useMemo, useState } = react;
const artworkObservers = new Map();
const artworkObserver = new IntersectionObserver(entries => {
  for (const entry of entries) artworkObservers.get(entry.target)?.(entry.isIntersecting);
}, {rootMargin:"280px"});

function render() {
  return h(LocalRoot);
}

function LocalRoot() {
  const [bridge, setBridge] = useState(window.LocalHiFi);
  useEffect(() => {
    if (bridge) return;
    const timer = setInterval(() => {
      if (window.LocalHiFi) { clearInterval(timer); setBridge(window.LocalHiFi); }
    }, 250);
    return () => clearInterval(timer);
  }, [bridge]);
  return bridge ? h(LocalLibrary, { bridge }) : h("section", { className:"lh-main" },
    h("h1", null, "Local Music"), h("p", { role:"status" }, "Waiting for the Spotify extension."));
}

function Artwork({ bridge, path, size = "", onColor }) {
  const [image, setImage] = useState(null);
  const [visible, setVisible] = useState(false);
  const ref = react.useRef(null);
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    artworkObservers.set(element, near => {
      setVisible(near);
      if (!near) setImage(null);
    });
    artworkObserver.observe(element);
    return () => {
      artworkObservers.delete(element);
      artworkObserver.unobserve(element);
    };
  }, []);
  useEffect(() => {
    let live = true;
    let source;
    if (visible && path) bridge.readArtwork(path).then(url => {
      if (!live) { URL.revokeObjectURL(url); return; }
      source = url;
      setImage({ path, source });
    }).catch(() => {});
    return () => { live = false; if (source) URL.revokeObjectURL(source); };
  }, [bridge, path, visible]);
  function sample(event) {
    if (!onColor) return;
    const canvas = document.createElement("canvas");
    canvas.width=canvas.height=8;
    const context=canvas.getContext("2d",{willReadFrequently:true});
    if (!context) return;
    context.drawImage(event.currentTarget,0,0,8,8);
    const values=context.getImageData(0,0,8,8).data;
    const total=[0,0,0];
    for(let offset=0;offset<values.length;offset+=4) {
      for(let i=0;i<3;i++) total[i]+=values[offset+i];
    }
    onColor("rgb("+total.map(channel=>Math.round(channel/64)).join(",")+")");
  }
  return h("span", { className:"lh-art " + size, ref, "aria-hidden":true },
    visible && image?.path === path ? h("img", { src:image.source, alt:"", onLoad:sample }) : "♫");
}

function control(label, action, props = {}) {
  return h("button", { type:"button", onClick:action, ...props }, label);
}

function range(label, value, max, step, update, disabled) {
  return h(PlaybackRange, { label, value, max, step, update, disabled });
}

function PlaybackRange({ label, value, max, step, update, disabled }) {
  const [preview, setPreview] = useState(null);
  return h("input", {
    type:"range", min:0, max, step, "aria-label":label, disabled,
    value:preview ?? value,
    onInput:event => setPreview(Number(event.target.value)),
    onPointerUp:event => { if (preview !== null) { update(Number(event.currentTarget.value)); setPreview(null); } },
    onKeyUp:event => { if (preview !== null) { update(Number(event.currentTarget.value)); setPreview(null); } },
    onBlur:() => setPreview(null)
  });
}

function searchable(value) {
  return (value || "").normalize("NFKD").toLowerCase().replace(/\p{M}/gu, "").replace(/[^\p{L}\p{N}]+/gu," ").trim();
}

function albumKey(track) {
  return JSON.stringify([track.tags?.album_artist || track.tags?.albumartist || track.artist || "", track.album]);
}

function selectTracks({ collection, tracks, saved }) {
  if (collection === "all") return tracks;
  if (collection === "favorites") return tracks.filter(track => saved.favorites?.[track.id]);
  if (collection === "recent") {
    return tracks.filter(track => saved.history?.[track.id])
      .sort((a,b) => saved.history[b.id].last - saved.history[a.id].last);
  }
  if (collection.startsWith("album:")) return tracks.filter(track => albumKey(track) === collection.slice(6));
  if (collection.startsWith("artist:")) return tracks.filter(track => track.artist === collection.slice(7));
  return tracks.filter(track => track.folder === collection);
}

function trackFields(track, playlistName) {
  return [track.title, track.artist, track.album, track.tags?.album_artist, track.tags?.albumartist,
    track.tags?.genre, track.filename, playlistName].map(searchable).join(" ");
}

const sortOptions = [
  ["order","Track order"], ["title","Title"], ["artist","Artist"], ["album","Album"], ["duration","Duration"]
];
const sortKey = "local-hifi:sort:v1";
const localIcons = {
  shuffle: '<path d="M11 2h4v4h-1.5V4.6C9 4.7 7 12.5 1 13v-1.5c4.9-.6 7-8 12.3-8.5H11zm0 10.5h2.3C11.5 12.3 10 11 9 9.6l1-1.1c1.1 1.2 2.1 2 3.5 2.2V9H15v5h-4zM1 3c2.3.2 4 1.5 5.3 3L5.4 7.2C4.2 5.8 2.8 4.6 1 4.5z"/>',
  more: '<circle cx="3" cy="8" r="1.4"/><circle cx="8" cy="8" r="1.4"/><circle cx="13" cy="8" r="1.4"/>',
  plus: '<path d="M8 0a8 8 0 1 0 0 16A8 8 0 0 0 8 0zm0 1.4a6.6 6.6 0 1 1 0 13.2 6.6 6.6 0 0 1 0-13.2zM7.3 4v3.3H4v1.4h3.3V12h1.4V8.7H12V7.3H8.7V4z"/>',
  check: '<circle cx="8" cy="8" r="8"/><path d="m4.3 8 2.4 2.4 5-5" fill="none" stroke="var(--lh-check-ink,#152027)" stroke-width="1.5"/>',
  sort: '<path d="M2 3h12v1.5H2zm0 4.25h9v1.5H2zm0 4.25h5V13H2z"/>'
};

function collectionIcon(name, native = name) {
  return h("svg",{width:16,height:16,viewBox:"0 0 16 16",fill:"currentColor","aria-hidden":true,
    dangerouslySetInnerHTML:{__html:Spicetify.SVGIcons?.[native] || localIcons[name]}});
}

function LocalLibrary({ bridge }) {
  const status = react.useSyncExternalStore(bridge.subscribe, bridge.libraryView);
  const { state, library, connected, error, hostBar, hostLibrary } = status;
  const collection = status.view || "home";
  const panel = status.panel || "";
  const query = status.query || "";
  const setPanel = panel => bridge.publish({panel});
  const [sort, setSort] = useState(() => {
    const stored = localStorage.getItem(sortKey);
    return sortOptions.some(([key]) => key === stored) ? stored : "order";
  });
  const [limit, setLimit] = useState(80);
  const [solidPanels, setSolidPanels] = useState(() => localStorage.getItem("spotlabs:solid-panels") === "on");
  function changePanelTransparency(solid) {
    localStorage.setItem("spotlabs:solid-panels", solid ? "on" : "off");
    setSolidPanels(solid);
  }
  const [smartPlaylists, setSmartPlaylists] = useState([]);
  useEffect(() => {
    if (!connected) return;
    let live = true;
    bridge.readSmartPlaylists().then(entries=>{if (live) setSmartPlaylists(entries);}).catch(()=>{});
    return () => { live = false; };
  }, [bridge, connected]);
  const smart = collection.startsWith("smart:") ? smartPlaylists.find(item => item.ID === collection.slice(6)) : null;
  const [mode, setMode] = useState(null);
  const [endpoint, setEndpoint] = useState(null);
  const [palette, setPalette] = useState(null);
  const saved = state?.saved || {};
  const tracks = library.tracks || [];
  const playlists = library.playlists || [];
  const trackMap = useMemo(() => new Map(tracks.map(track => [track.id,track])), [tracks]);
  const playlistMap = useMemo(() => new Map(playlists.map(item => [item.ID,item])), [playlists]);
  const terms = useMemo(() => searchable(query).split(" ").filter(Boolean), [query]);
  const directories = playlists.filter(playlist => playlist.ID.startsWith("folder-") &&
    (!terms.length || terms.every(term => searchable(playlist.Name).includes(term))));
  const favoriteKeys = Object.keys(saved.favorites || {}).sort().join(",");
  const historyKeys = JSON.stringify(saved.history || {});
  const filtered = useMemo(() => {
    const source = terms.length ? tracks : smart ? tracks.filter(track => matchesSmartPlaylist(smart, track, saved)) : selectTracks({ collection, tracks, saved });
    const result = terms.length ? source.filter(track => {
      const text = trackFields(track, playlistMap.get(track.folder)?.Name);
      return terms.every(term => text.includes(term));
    }) : [...source];
    if (sort === "duration") result.sort((a,b) => (a.duration || 0) - (b.duration || 0));
    else if (sort !== "order") result.sort((a,b) => (a[sort] || "").localeCompare(b[sort] || "",undefined,{ numeric:true, sensitivity:"base" }));
    if (sort === "order" && collection.startsWith("album:") && !terms.length) {
      result.sort((a,b) => (parseInt(a.tags?.disc || "0",10) - parseInt(b.tags?.disc || "0",10)) ||
        (parseInt(a.tags?.track || "0",10) - parseInt(b.tags?.track || "0",10)));
    }
    return result;
  }, [tracks, playlistMap, collection, terms, sort, favoriteKeys, historyKeys, smart]);

  const selected = playlistMap.get(collection);
  const title = terms.length ? "Local search" : smart?.Name || selected?.Name || ({
    home:"Local Music", search:"Search", all:"All Songs", unfiled:"Unfiled Music", favorites:"Liked Songs", recent:"Recently played"
  })[collection] || (collection.startsWith("album:") ? JSON.parse(collection.slice(6))[1] : collection.slice(7));

  useEffect(() => {
    if (collection.startsWith("folder-") && playlists.length && !selected) window.LocalHiFiShell?.visit("all");
  }, [collection, selected, playlists]);
  useEffect(() => {
    setLimit(80);
  }, [collection, terms, sort]);

  function choose(id) { window.LocalHiFiShell?.visit(id); }
  function start(track) {
    if (!track || !connected || status.switching) return;
    const index = filtered.findIndex(item => item.id === track.id);
    const queue = filtered.slice(index + 1).map(item => item.id);
    return bridge.command("play", {id:track.id, queue, context:query ? "" : collection});
  }
  function tab(key, label) {
    return control(label, () => setPanel(panel === key ? "" : key), { "aria-pressed":panel === key, className:"lh-chip", key });
  }
  function nav(id, label, count) {
    return control(h(react.Fragment, null, h("span", null, label), count !== undefined && h("small",null,count)),
      () => choose(id), { "aria-current": collection === id && !terms.length ? "page" : undefined, key:id });
  }
  function favorite(track) {
    return bridge.command("favorite", {id:track.id, flag:!bridge.snapshot().state?.saved?.favorites?.[track.id]});
  }

  function trackMenu(anchor, track, point) {
    if (!anchor) return;
    const liked = Boolean(saved.favorites?.[track.id]);
    const artworkEditable = /\.(flac|mp3|m4a)$/i.test(track.filename) || track.container === "ogg" && ["opus","vorbis"].includes(track.codec);
    const tagsEditable = artworkEditable;
    const items = [
      {title:"Play next", onClick:() => bridge.command("queue",{id:track.id,flag:true})},
      {title:"Add to queue", onClick:() => bridge.command("queue",{id:track.id})},
      {title:liked ? "Remove from Liked Songs" : "Add to Liked Songs", onClick:() => favorite(track)},
      ...(track.folder ? [{title:"Open local folder collection", onClick:() => choose(track.folder)}] : []),
      ...(track.artist ? [{title:"Go to local artist", onClick:() => choose("artist:"+track.artist)}] : []),
      ...(track.album ? [{title:"Go to local album", onClick:() => choose("album:"+albumKey(track))}] : []),
      ...(tagsEditable ? [{title:"Edit track metadata", onClick:()=>editTrackMetadata(bridge,track)}] : []),
      ...(artworkEditable ? [{title:"Change embedded artwork", onClick:() =>
        showCoverEditor("Change embedded artwork", image => bridge.saveTrackCover(track.id, image))}] : []),
      {title:"Audio file information", onClick:() => showTrackInfo(track)}
    ];
    window.LocalHiFiShell?.showMenu(anchor, "Actions for "+track.title, items, point);
  }

  function showTrackInfo(track) {
    const dialog = document.createElement("dialog");
    dialog.className = "lh-cover-dialog";
    dialog.setAttribute("aria-label","Audio file information");
    const heading = document.createElement("h2");
    heading.textContent = track.title;
    dialog.append(heading);
    for (const value of [track.artist, track.filename, bridge.quality(track), track.duration && bridge.clock(track.duration)]) {
      if (!value) continue;
      const line = document.createElement("p");
      line.textContent = value;
      dialog.append(line);
    }
    const close = document.createElement("button");
    close.type = "button";
    close.textContent = "Close";
    close.addEventListener("click", () => dialog.close());
    dialog.addEventListener("close", () => dialog.remove(), {once:true});
    dialog.append(close);
    document.querySelector(".lh-app").append(dialog);
    dialog.showModal();
  }

  function openSort(anchor) {
    window.LocalHiFiShell?.showMenu(anchor,"Sort local tracks",sortOptions.map(([key,title]) => ({
      title, checked:sort === key, onClick:() => { localStorage.setItem(sortKey,key); setSort(key); }
    })));
  }

  function editCover() {
    showCoverEditor("Edit playlist cover", image => bridge.saveCover(selected.ID, image));
  }

  function showCoverEditor(label, saveImage) {
    const dialog = document.createElement("dialog");
    dialog.className = "lh-cover-dialog";
    dialog.setAttribute("aria-label", label);
    const input = document.createElement("input");
    input.type = "file";
    input.accept = "image/png,image/jpeg,image/webp";
    input.setAttribute("aria-label", "Choose a cover image");
    const preview = document.createElement("canvas");
    preview.hidden = true;
    preview.setAttribute("aria-label", "Square crop preview");
    const status = document.createElement("p");
    status.setAttribute("role", "status");
    const save = document.createElement("button");
    save.type = "button";
    save.textContent = "Save cover";
    save.disabled = true;
    const close = document.createElement("button");
    close.type = "button";
    close.textContent = "Cancel";
    close.onclick = () => dialog.close();
    input.onchange = async () => {
      save.disabled = true;
      preview.hidden = true;
      status.textContent = "";
      const file = input.files[0];
      if (!file) return;
      if (file.size > 32 * 1024 * 1024) {
        status.textContent = "Choose an image smaller than 32 MB.";
        return;
      }
      try {
        const bitmap = await createImageBitmap(file);
        if (input.files[0] !== file || !dialog.open) { bitmap.close(); return; }
        const side = Math.min(bitmap.width, bitmap.height);
        preview.width = preview.height = Math.min(720, side);
        preview.getContext("2d").drawImage(bitmap, (bitmap.width-side)/2, (bitmap.height-side)/2,
          side, side, 0, 0, preview.width, preview.height);
        bitmap.close();
        preview.hidden = false;
        save.disabled = false;
      } catch {
        if (input.files[0] === file) status.textContent = "This image could not be opened.";
      }
    };
    save.onclick = async () => {
      save.disabled = input.disabled = close.disabled = true;
      try {
        const image = await new Promise(resolve => preview.toBlob(resolve, "image/png"));
        if (!image) throw Error("The preview could not be saved.");
        await saveImage(image);
        dialog.close();
      } catch (error) {
        status.textContent = error.message;
        save.disabled = input.disabled = close.disabled = false;
      }
    };
    dialog.append(input, preview, status, save, close);
    dialog.addEventListener("cancel", event => { if (input.disabled) event.preventDefault(); });
    dialog.addEventListener("close", () => dialog.remove(), {once:true});
    document.querySelector(".lh-app").append(dialog);
    dialog.showModal();
  }

  const current = state?.current;
  const ownsCollection = Boolean(current && saved.context === collection && !query && filtered.some(track=>track.id===current.id));
  const collectionPlaying = ownsCollection && state.playing;
  const diagnostics = state?.diagnostics || {};
  const availableMode = mode ?? Boolean(saved.exclusive);
  const availableEndpoint = endpoint ?? saved.device ?? "auto";
  const shownQueue = saved.queue || [];
  const totals = useMemo(() => filtered.reduce(({duration, known},track) => Number.isFinite(track.duration) && track.duration > 0
    ? {duration:duration + track.duration, known:known + 1} : {duration, known}, {duration:0,known:0}), [filtered]);
  const totalTime = totals.known
    ? (totals.known < filtered.length ? "at least " : "") + bridge.collectionDuration(totals.duration)
    : "";
  const kind = smart ? "Smart playlist" : collection.startsWith("folder-") ? "Local playlist" : collection.startsWith("artist:") ? "Local artist"
    : collection.startsWith("album:") ? "Local album" : "Local collection";
  const openGroups = terms.length > 0;
  const albums = openGroups ? [...new Map(filtered.filter(track => track.album).map(track => [albumKey(track),track])).values()].slice(0,6) : [];
  const artists = openGroups ? [...new Set(filtered.map(track => track.artist).filter(Boolean))].slice(0,6) : [];
  const isHome = collection === "home" && !terms.length && !panel;
  const canEditCollection = connected && !terms.length && filtered.length >= 2 && filtered.length <= 50 &&
    (collection.startsWith("folder-") || collection.startsWith("album:")) &&
    filtered.every(track => /\.(flac|mp3|m4a)$/i.test(track.filename) || track.container === "ogg" && ["opus","vorbis"].includes(track.codec));
  const homeAlbums = useMemo(() => isHome ?
    [...new Map(tracks.filter(track=>track.album).map(track=>[albumKey(track),track])).values()].slice(0,8) : [], [tracks,isHome]);
  const homeArtists = useMemo(() => isHome ?
    [...new Map(tracks.filter(track=>track.artist).map(track=>[track.artist,track])).values()].slice(0,8) : [], [tracks,isHome]);
  const collectionFavorites = saved.collectionFavorites;
  const likedCollections = useMemo(() => {
    if (!isHome || !collectionFavorites) return [];
    const tiles = new Map();
    for (const track of tracks) {
      for (const [id,name] of [[track.album && "album:"+albumKey(track),track.album],
                               [track.artist && "artist:"+track.artist,track.artist]]) {
        if (id && collectionFavorites[id] && !tiles.has(id)) tiles.set(id, {key:id,title:name,art:track.art && track.id+"/"+track.art});
      }
    }
    return [...tiles.values()].slice(0,16);
  }, [tracks,isHome,collectionFavorites]);
  const recommendations = useMemo(() => {
    if (!isHome) return [];
    const scores = new Map();
    for (const track of tracks) {
      const score = Math.min(saved.history?.[track.id]?.count || 0, 4) + (saved.favorites?.[track.id] ? 3 : 0);
      if (score) scores.set(track.folder, (scores.get(track.folder) || 0) + score);
    }
    return playlists.filter(item => item.ID.startsWith("folder-") && scores.has(item.ID))
      .sort((a,b) => scores.get(b.ID)-scores.get(a.ID) || a.Name.localeCompare(b.Name)).slice(0,6);
  }, [tracks,playlists,isHome,favoriteKeys,historyKeys]);
  function homeShelf(label, tiles) {
    return tiles.length ? h("section",{className:"lh-home-shelf"},
      h("h2",null,label),h("div",{className:"lh-home-grid"}, ...tiles.map(({key,title,art,go}) =>
        control(h(react.Fragment,null,h(Artwork,{bridge,path:art,size:"lh-home-art"}),h("strong",null,title)),go,{className:"lh-home-card",key})))) : null;
  }

  return h("section", { className:"lh-app"+(hostLibrary?" lh-unified":"")+(solidPanels?" lh-solid-panels":""), "aria-label":"Local Music" },
    status.panelMount && window.LocalHiFiShell?.LocalPanel && Spicetify.ReactDOM?.createPortal?.(
      h(window.LocalHiFiShell.LocalPanel,{kind:status.rightPanel}), status.panelMount),
    !hostLibrary && h("aside", { className:"lh-sidebar", "aria-label":"Local Library fallback" },
      h("h2", null, "Local Music"),
      control("Quick access", event=>window.LocalHiFiShell?.showQuickAccess(event.currentTarget),{"aria-haspopup":"menu","aria-expanded":false}),
      directories.length > 0 && h("h3", null, "Folders"),
      ...directories.map(folder => nav(folder.ID, folder.Name, folder.Count))
    ),
    h("main", { className:"lh-main" },
      h("div", { className:"lh-toolbar" },
        h("div", { className:"lh-tabs", "aria-label":"Local playback views" },
          !hostBar && tab("queue","Queue"),!hostBar && tab("now","Now Playing"),
          (!current || !hostBar) && tab("output","Audio Output"),
          tab("downloads","Downloads"), tab("smart","Smart playlists"), tab("stats","Listening statistics"), tab("control","Control Centre"))
      ),
      (!connected || error || state?.error || library.error) && h("div", { className:"lh-status", role:"status" },
        error || state?.error || library.error || "Connecting to the local audio service."),
      !hostBar && (current || state?.active) && h("div", { className:"lh-section lh-inline-transport", "aria-label":"Local playback controls" },
        current && h("strong", null, current.title),
        control(state?.playing ? "Pause local playback" : "Resume local playback", () => bridge.playPause(), {className:"lh-primary", disabled:state?.loading}),
        control("Previous", () => bridge.command("previous"), {className:"lh-chip", disabled:!state?.active}),
        control("Next", () => bridge.command("next"), {className:"lh-chip", disabled:!shownQueue.length}),
        control("Stop local playback", () => bridge.command("stop"), {className:"lh-chip", disabled:!state?.active}),
        range("Local playback position", saved.position || 0, current?.duration || 0, .1, value => bridge.command("seek",{value}), !state?.active),
        h("span", null, bridge.clock(saved.position) + " / " + bridge.clock(current?.duration))
      ),
      panel === "control" && h(ControlCentre, {bridge, connected, library, setSmartPlaylists, setPanel,
        decorationsEnabled:status.decorationsEnabled, artworkCache:status.artworkCache, gapless:saved.gapless,
        solidPanels, changePanelTransparency}),
      panel === "downloads" && h(DownloadCentre, {bridge, connected}),
      panel === "smart" && h(SmartPlaylists, {bridge, connected, entries:smartPlaylists, setEntries:setSmartPlaylists,
        open:item=>choose("smart:"+item.ID)}),
      panel === "stats" && h(ListeningStatistics, {bridge, connected}),
      panel === "output" && h("section", { className:"lh-section" },
        h("h1", null, "Audio Output"),
        h("div", { className:"lh-settings" },
          h("label", null, "Device", h("select", {value:availableEndpoint,onChange:event=>setEndpoint(event.target.value)},
            !state?.devices?.some(device => device.id === availableEndpoint) && h("option", {value:availableEndpoint}, availableEndpoint === "auto" ? "System default" : "Saved device (unavailable)"),
            ...((state?.devices || []).map(device => h("option", {key:device.id,value:device.id}, device.name))))),
          diagnostics.exclusiveAvailable !== false && h("label", null, "Requested mode", h("select", {value:availableMode ? "exclusive" : "shared", onChange:event=>setMode(event.target.value==="exclusive")},
            h("option", {value:"shared"}, "WASAPI Shared"),h("option", {value:"exclusive"}, "WASAPI Exclusive"))),
          control("Apply output", () => bridge.command("output",{text:availableEndpoint,flag:availableMode}), {className:"lh-primary", disabled:!connected}),
          h("label", null, h("input", {type:"checkbox", checked:Boolean(saved.gapless), disabled:!connected,
            onChange:event=>bridge.command("gapless",{flag:event.target.checked})}), " Gapless for compatible tracks in queue order")
        ),
        h("dl", { className:"lh-diagnostics" },
          h("dt", null, "Source"),
          h("dd", null, current ? [current.filename,bridge.quality(current),current.container,current.channels && current.channels+" channels"].filter(Boolean).join(" · ") : "Play a track to inspect"),
          h("dt", null, "Decoded PCM"),
          h("dd", null, diagnostics.inputRate ? [diagnostics.inputRate+" Hz",diagnostics.inputFormat,
            diagnostics.inputChannels && diagnostics.inputChannels+" channels",
            diagnostics.inputBitrate && Math.round(diagnostics.inputBitrate/1000)+" kbps PCM"].filter(Boolean).join(" · ") : "Unavailable"),
          h("dt", null, "Negotiated engine output"),
          h("dd", null, diagnostics.outputRate ? [diagnostics.output.toUpperCase()+" "+diagnostics.mode,diagnostics.outputRate+" Hz",diagnostics.outputFormat,diagnostics.outputLayout].filter(Boolean).join(" · ") : "No active output"),
          diagnostics.device && h("dt", null, "Output device"),
          diagnostics.device && h("dd", null, diagnostics.device),
          h("dt", null, "Sample-rate conversion"),
          h("dd", null, diagnostics.inputRate && diagnostics.outputRate ? (diagnostics.inputRate === diagnostics.outputRate ? "Engine input and output rates match" : "Engine is converting the sample rate") : "Unavailable"),
          h("dt", null, "Software volume"),
          h("dd", null, saved.muted ? "Muted" : (saved.volume ?? 100) + "%"),
          h("dt", null, "ReplayGain"),
          h("dd", null, diagnostics.replayGain === "no" ? "Disabled" : diagnostics.replayGain || "Unavailable"),
          h("dt", null, "Custom audio filters"),
          h("dd", null, diagnostics.customFilters || "Unavailable"),
          h("dt", null, "Signal path"),
          h("dd", null, diagnostics.signalPath || "Unavailable"),
          saved.gapless && h("dt", null, "Native transition"),
          saved.gapless && h("dd", null, diagnostics.nextTrackPrepared ? "Next compatible track prepared" :
            diagnostics.nativeTransition ? "Current track began in the native queue" : "Waiting for compatible queued tracks"),
          h("dt", null, "Engine"),
          h("dd", null, diagnostics.engine || "libmpv")
        )
      ),
      panel === "now" && h("section", { className:"lh-section lh-now" },
        h("h1", null, "Now Playing"),
        current ? h(react.Fragment, null,
          h(Artwork, {bridge,path:current.art && current.id+"/"+current.art,size:"lh-art-large"}),
          h("h2", null, current.title),
          h("p", null, [current.artist,current.album].filter(Boolean).join(" · ")),
          h("p", null, current.filename),
          control("Audio Output", () => setPanel("output"), {className:"lh-chip"}),
          (current.tags?.lyrics || current.tags?.unsyncedlyrics) &&
            h("details", null, h("summary",null,"Lyrics"), h("pre",null,current.tags.lyrics || current.tags.unsyncedlyrics))
        ) : h("p", null, "Choose a local track.")
      ),
      panel === "queue" && h("section", { className:"lh-section" },
        h("h1", null, "Queue"),
        current && h("p", null, "Now playing · " + current.title),
        h("div", {className:"lh-tabs"},
          control("Shuffle", () => bridge.command("shuffle",{flag:!saved.shuffle}), {"aria-pressed":Boolean(saved.shuffle),className:"lh-chip"}),
          control("Repeat " + (saved.repeat || "off"), () => bridge.command("repeat",{text:bridge.nextRepeat(saved.repeat)}), {className:"lh-chip"}),
          control("Clear queue", () => bridge.command("clear"), {className:"lh-chip",disabled:!shownQueue.length})
        ),
        shownQueue.length ? h("ol", { className:"lh-queue" }, ...shownQueue.map((id,index) => {
          const track = trackMap.get(id);
          return h("li",{key:id+"-"+index},
            control(track?.title || "Unavailable track", () => bridge.command("play-queued",{id,index}), {className:"lh-track-link", disabled:!track}),
            control("↑", () => bridge.command("reorder",{id,index,value:-1}), {className:"lh-chip","aria-label":"Move track up",disabled:index===0}),
            control("↓", () => bridge.command("reorder",{id,index,value:1}), {className:"lh-chip","aria-label":"Move track down",disabled:index===shownQueue.length-1}),
            control("Remove", () => bridge.command("remove",{id,index}), {className:"lh-chip"}));
        })) : h("p",null,"The local queue is empty.")
      ),
      isHome && h(react.Fragment,null,
        h("h1",null,"Local Music"),
        h("div",{className:"lh-home-shortcuts"}, nav("all","All Songs",tracks.length),nav("favorites","Liked Songs"),nav("recent","Recently played")),
        homeShelf("Your Playlists",directories.map(item=>({key:item.ID,title:item.Name,art:item.Art,go:()=>choose(item.ID)}))),
        homeShelf("Suggested local playlists",recommendations.map(item=>({key:item.ID,title:item.Name,art:item.Art,go:()=>choose(item.ID)}))),
        homeShelf("Favourite albums and artists",likedCollections.map(item=>({...item,go:()=>choose(item.key)}))),
        homeShelf("Recently played",selectTracks({collection:"recent",tracks,saved}).slice(0,8).map(track=>({
          key:track.id,title:track.title,art:track.art && track.id+"/"+track.art,go:()=>bridge.command("play",{id:track.id,queue:[]})
        }))),
        homeShelf("Your Albums",homeAlbums.map(track=>({key:albumKey(track),title:track.album,art:track.art && track.id+"/"+track.art,go:()=>choose("album:"+albumKey(track))}))),
        homeShelf("Your Artists",homeArtists.map(track=>({key:track.artist,title:track.artist,art:track.art && track.id+"/"+track.art,go:()=>choose("artist:"+track.artist)}))),
        !tracks.length && h("p",{className:"lh-empty"},"Add music to your Spotify music folder.")
      ),
      !panel && !isHome && h(react.Fragment, null,
        h("header", { className:"lh-heading", style:palette?.id===selected?.ID ? {"--lh-playlist-color":palette?.color} : undefined },
          collection === "all" && !terms.length
            ? h("span",{className:"lh-art lh-art-heading lh-catalog-art","aria-hidden":true},h("i"),h("b"),h("em"))
            : h(Artwork,{bridge,path:!terms.length ? selected?.Art : undefined,size:"lh-art-heading",onColor:selected && (color=>setPalette({id:selected.ID,color}))}),
          h("div",{className:"lh-heading-copy"},h("span",{className:"lh-collection-kind"},kind),
            h("h1",null,title),h("p",null,filtered.length+" "+(filtered.length===1?"song":"songs")+(totalTime ? ", "+totalTime : "")))
        ),
        h("div",{className:"lh-toolbar lh-play-actions"},
          control(h("svg",{viewBox:"0 0 16 16",width:20,height:20,"aria-hidden":true,fill:"currentColor",
            dangerouslySetInnerHTML:{__html:bridge.playbackIcon(collectionPlaying)}}),
            () => bridge.playPause(ownsCollection ? undefined : ()=>start(filtered[0])),
            {className:"lh-primary lh-play-circle","aria-label":collectionPlaying ? "Pause collection" : "Play collection",
              disabled:!connected||!filtered.length||state?.loading||status.transportPending}),
          control(collectionIcon("shuffle"), () => bridge.command("shuffle",{flag:!bridge.snapshot().state?.saved?.shuffle}),
            {className:"lh-action-icon","aria-label":"Shuffle","aria-pressed":Boolean(saved.shuffle),disabled:!connected}),
          selected?.ID.startsWith("folder-") && control("Edit cover", editCover, {className:"lh-chip"}),
          canEditCollection && control("Edit tags for " + filtered.length + " tracks", () => editTrackMetadata(bridge, filtered),
            {className:"lh-chip"}),
          !terms.length && (collection.startsWith("album:") || collection.startsWith("artist:")) &&
            control(collectionFavorites?.[collection] ? "Remove favourite" : "Add to favourites", () =>
              bridge.command("favorite-collection", {id:collection, flag:!collectionFavorites?.[collection]}),
              {className:"lh-chip", "aria-pressed":Boolean(collectionFavorites?.[collection]), disabled:!connected || !filtered.length}),
          control(h(react.Fragment,null,collectionIcon("sort"),sortOptions.find(([key])=>key===sort)[1]),
            event=>openSort(event.currentTarget), {className:"lh-sort","aria-label":"Sort by "+sortOptions.find(([key])=>key===sort)[1],
              "aria-haspopup":"menu","aria-expanded":false})
        ),
        openGroups && (directories.length || albums.length || artists.length) ? h("div", {className:"lh-groups"},
          directories.length > 0 && h("div",null,h("h2",null,"Playlists"),...directories.slice(0,6).map(item=>control(item.Name,()=>choose(item.ID),{className:"lh-chip",key:item.ID}))),
          albums.length > 0 && h("div",null,h("h2",null,"Albums"),...albums.map(track=>control(track.album,()=>choose("album:"+albumKey(track)),{className:"lh-chip",key:albumKey(track)}))),
          artists.length > 0 && h("div",null,h("h2",null,"Artists"),...artists.map(artist=>control(artist,()=>choose("artist:"+artist),{className:"lh-chip",key:artist})))
        ) : null,
        filtered.length > 0 && h("div",{className:"lh-track lh-track-head","aria-hidden":true},
          h("span",null,"#"),h("span",{className:"lh-column-title"},"Title"),
          h("span",{className:"lh-album"},"Album"),h("span",{className:"lh-length"},"Time")),
        filtered.length ? h("div",{className:"lh-tracks",role:"list","aria-label":"Local tracks"},...filtered.slice(0,limit).map((track,index) =>
          h("div",{className:"lh-track-wrap",role:"listitem",key:track.id},
            h("div",{className:"lh-track"+(current?.id===track.id?" lh-current":""),
              onClick:event=>{if (!event.target.closest("button,a,input")) start(track);},
              onContextMenu:event=>{
                event.preventDefault();
                event.stopPropagation();
                trackMenu(event.currentTarget.querySelector(".lh-track-menu"),track,{x:event.clientX,y:event.clientY});
              }},
              h("span",{className:"lh-track-number","aria-label":current?.id===track.id && state.playing ? "Playing" : undefined},
                h("span",null,current?.id===track.id && state.playing ? "♫" : index+1),
                h("svg",{className:"lh-row-play",width:12,height:12,viewBox:"0 0 16 16",fill:"currentColor","aria-hidden":true,
                  dangerouslySetInnerHTML:{__html:bridge.playbackIcon(false)}})),
              h(Artwork,{bridge,path:track.art && track.id+"/"+track.art}),
              h("div",{className:"lh-title"},
                control(track.title,()=>start(track),{className:"lh-track-link",disabled:!connected,"aria-label":"Play "+track.title}),
                track.artist ? control(track.artist,()=>choose("artist:"+track.artist),{className:"lh-link"}) : h("small",null,"Unknown artist")),
              track.album ? control(track.album,()=>choose("album:"+albumKey(track)),{className:"lh-link lh-album"}) : h("span",{className:"lh-album"}),
              h("span",{className:"lh-length"},bridge.clock(track.duration)),
              control(saved.favorites?.[track.id] ? collectionIcon("check","check-circle-fill") : collectionIcon("plus","plus-circle"),
                ()=>favorite(track),{className:"lh-action-icon lh-track-favorite","aria-label":saved.favorites?.[track.id]?"Remove from Liked Songs":"Add to Liked Songs",
                  "aria-pressed":Boolean(saved.favorites?.[track.id]), disabled:!connected}),
              control(collectionIcon("more","more"),event=>trackMenu(event.currentTarget,track),
                {className:"lh-action-icon lh-track-menu","aria-label":"Actions for "+track.title,"aria-haspopup":"menu","aria-expanded":false})
            )
          ))) : h("p",{className:"lh-empty"}, terms.length ? "No local results." : "This collection is empty."),
        filtered.length > limit && control("Show more tracks", () => setLimit(limit+80), {className:"lh-chip lh-more"})
      )
    )
  );
}

function ControlCentre({bridge, connected, library, setSmartPlaylists, setPanel, decorationsEnabled,
  artworkCache, gapless, solidPanels, changePanelTransparency}) {
  const runtime = react.useSyncExternalStore(bridge.subscribe, bridge.libraryView);
  const playback = runtime.state;
  const saved = playback?.saved || {};
  const activeProfile = saved.audioProfile === "iem" ? "iem" : "normal";
  const activeProfileName = activeProfile === "iem" ? "IEM Mode" : "Normal Mode";
  const profilePreferences = saved.audioProfiles?.[activeProfile] || {
    volume:saved.volume ?? (activeProfile === "iem" ? 25 : 100), device:saved.device || "auto", exclusive:Boolean(saved.exclusive)
  };
  const deviceList = playback?.devices || [];
  const currentEndpoint = saved.audioLastEndpoint || "";
  const currentDeviceName = deviceList.find(item => item.id === currentEndpoint)?.name ||
    deviceList.find(item => item.id === saved.device)?.name || (saved.device === "auto" ? "System default" : "Unavailable saved device");
  const [roots, setRoots] = useState(null);
  const [path, setPath] = useState("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [downloadsOpen, setDownloadsOpen] = useState(false);
  useEffect(() => {
    if (!connected) return;
    let live = true;
    bridge.readMusicRoots().then(value => { if (live) setRoots(value); })
      .catch(error => { if (live) setMessage(error.message); });
    return () => { live = false; };
  }, [bridge, connected, library.version]);

  async function save(paths) {
    setSaving(true);
    setMessage("");
    try {
      setRoots(await bridge.saveMusicRoots(paths));
      setPath("");
      setMessage("Library scan requested.");
    } catch (error) {
      setMessage(error.message);
    } finally {
      setSaving(false);
    }
  }

  const extras = (roots || []).filter(item => !item.primary);
  const installation = bridge.installation;
  return h("section", {className:"lh-section lh-management"},
    h("h1", null, "Control Centre"),
    h("section", null, h("h2", null, "Audio Profiles"),
      h("p", null, "Current output: " + currentDeviceName),
      h("p", null, "Current profile: " + activeProfileName),
      h("div", {className:"lh-tabs", "aria-label":"Audio profile selection"},
        control("Normal Mode", () => bridge.command("audio-profile", {text:"normal"}),
          {className:"lh-chip", "aria-pressed":activeProfile === "normal", disabled:!connected}),
        control("IEM Mode", () => bridge.command("audio-profile", {text:"iem"}),
          {className:"lh-chip", "aria-pressed":activeProfile === "iem", disabled:!connected})),
      h("label", null, h("input", {type:"checkbox", checked:Boolean(saved.audioAutomatic), disabled:!connected,
        onChange:event => bridge.command("audio-auto", {flag:event.target.checked})}),
        " Automatically select a profile when the active endpoint changes"),
      h("label", null, "KZ IEM endpoint", h("select", {value:saved.iemEndpoint || "", disabled:!connected,
        onChange:event => bridge.command("iem-endpoint", {text:event.target.value})},
        h("option", {value:""}, "Not assigned"), ...deviceList.filter(item => item.id !== "auto").map(item =>
          h("option", {key:item.id, value:item.id}, item.name)))),
      currentEndpoint ? h("p", null, "Endpoint changes are detected from the operating system's stable device identifier. Analog IEMs sharing the same jack cannot be distinguished.") :
        h("p", null, "This output does not expose a stable endpoint identifier. Automatic KZ detection is unavailable here; manual profile switching remains available."),
      h("label", null, "Preferred volume for " + activeProfileName,
        range("Preferred volume for " + activeProfileName, profilePreferences.volume, 100, 1,
          value => bridge.command("volume", {value}), !connected)),
      saved.volume !== undefined && saved.volume < profilePreferences.volume &&
        h("p", null, "Current playback remains at " + Math.round(saved.volume) + "% after the safety cap. Moving the slider applies your chosen level."),
      h("label", null, "Preferred output for " + activeProfileName, h("select", {value:profilePreferences.device || "auto", disabled:!connected,
        onChange:event => bridge.command("output", {text:event.target.value, flag:Boolean(profilePreferences.exclusive)})},
        ...deviceList.map(item => h("option", {key:item.id, value:item.id}, item.name)))),
      playback?.diagnostics?.exclusiveAvailable && h("label", null, h("input", {type:"checkbox", checked:Boolean(profilePreferences.exclusive), disabled:!connected,
        onChange:event => bridge.command("output", {text:profilePreferences.device || "auto", flag:event.target.checked})}),
        " Request WASAPI Exclusive for " + activeProfileName),
      saved.iemEndpoint && control("Remove KZ endpoint assignment", () => bridge.command("iem-endpoint", {text:""}),
        {className:"lh-chip", disabled:!connected}),
      control("Audio Output details", () => setPanel("output"), {className:"lh-chip"}),
      h("label", null, h("input", {type:"checkbox", checked:Boolean(gapless), disabled:!connected,
        onChange:event => bridge.command("gapless", {flag:event.target.checked})}), " Gapless for compatible tracks in queue order")),
    h("details", {onToggle:event => setDownloadsOpen(event.currentTarget.open)}, h("summary", null, "Downloads"),
      downloadsOpen && h(DownloadCentre, {bridge, connected, embedded:true})),
    h("h2", null, "Library folders"),
    roots && h("ul", {className:"lh-queue"}, ...roots.map(item =>
      h("li", {key:item.path},
        h("span", null, item.path, item.primary && " · Primary", !item.available && " · Unavailable"),
        !item.primary && control("Remove", () => save(extras.filter(other => other !== item).map(other => other.path)),
          {className:"lh-chip", disabled:saving || !connected, "aria-label":"Remove "+item.path})))),
    h("form", {className:"lh-management-form",onSubmit:event => {
      event.preventDefault();
      if (path.trim()) save([...extras.map(item => item.path), path.trim()]);
    }},
      h("label", null, "Music folder path",
        h("input", {value:path, onChange:event => setPath(event.target.value), required:true})),
      h("button", {className:"lh-chip", type:"submit", disabled:!roots || !connected || saving}, "Add folder"),
      control("Rescan", () => save(extras.map(item => item.path)), {className:"lh-chip", disabled:!roots || !connected || saving})),
    h("p", {role:"status"}, message || (roots ? (library.tracks?.length || 0) + " tracks indexed" : "Waiting for the library service.")),
    h(PortableControls, {bridge, connected, setSmartPlaylists}),
    h("section", null,
      h("h2", null, "Appearance"),
      decorationsEnabled !== undefined && h("label", null,
        h("input", {type:"checkbox", checked:decorationsEnabled, onChange:event => window.LocalHiFiShell?.setDecorationsEnabled(event.target.checked)}),
        " StarryNight decorative animations"),
      h("label", null, h("input", {type:"checkbox", checked:solidPanels,
        onChange:event => changePanelTransparency(event.target.checked)}), " Use opaque local library panels"),
      h(DesktopMaintenanceActions, {bridge, connected, actions:[["appearance","Choose a SpotLabs appearance"]]}),
      Spicetify.Config?.custom_apps?.includes("marketplace") &&
        control("Spicetify Marketplace", () => Spicetify.Platform.History.push("/marketplace"), {className:"lh-chip"})),
    h("section", null, h("h2", null, "Performance"),
      h("label", null, "In-memory artwork cache", h("select", {value:artworkCache,
        onChange:event => bridge.setArtworkCache(Number(event.target.value))},
        h("option", {value:0}, "Off"), h("option", {value:1}, "Standard (up to 4 MiB)"),
        h("option", {value:2}, "Extended (up to 16 MiB)")))),
    installation && h(SpotLabsUpdates, {bridge, connected, installation}),
    h(SpotLabsMaintenance, {bridge, connected, library, roots}),
    installation && h("section", null,
      h("h2", null, "About"),
      h("p", null, "SpotLabs " + installation.release + (installation.preview ? " preview" : "") + " · Beyond streaming."),
      h("p", null, [installation.platform, "Spotify " + installation.spotify, "Spicetify " + installation.spicetify,
        installation.marketplace && "Marketplace " + installation.marketplace].filter(Boolean).join(" · ")),
      installation.build && h("p", null, "Build " + installation.build),
      h("p", null, "SpotLabs is an unofficial integration for Spotify Desktop."),
      h("a", {href:"https://github.com/SP1CE027/SpotLabs", target:"_blank", rel:"noreferrer"}, "Project and third-party notices")));
}

function DesktopMaintenanceActions({bridge, connected, actions}) {
  const [status, setStatus] = useState("");
  const [working, setWorking] = useState(false);
  async function open(action) {
    setWorking(true);
    setStatus("");
    try {
      await bridge.desktopMaintenance(action);
      setStatus("Desktop maintenance opened.");
    } catch (error) { setStatus(error.message); }
    finally { setWorking(false); }
  }
  return h(react.Fragment, null, h("div", {className:"lh-tabs"},
    ...actions.map(([action,label]) => control(label, () => open(action),
      {key:action, className:"lh-chip", disabled:working || !connected}))),
    status && h("p", {role:"status"}, status));
}

function SpotLabsMaintenance({bridge, connected, library, roots}) {
  const [diagnostics, setDiagnostics] = useState(null);
  const [error, setError] = useState("");
  const [requesting, setRequesting] = useState(false);
  async function run() {
    setRequesting(true);
    setError("");
    try {
      const [health, downloads] = await Promise.all([bridge.readHealth(), bridge.readDownloads()]);
      setDiagnostics({health, downloads});
    } catch (failure) { setError(failure.message); }
    finally { setRequesting(false); }
  }
  const {health, downloads} = diagnostics || {};
  const downloadState = downloads?.available === false ? "Unavailable" : downloads?.running ? "Busy" : "Idle";
  return h("section", null,
    h("h2", null, "Maintenance"),
    control(requesting ? "Checking…" : "Check backend health", run, {className:"lh-chip", disabled:requesting}),
    error && h("p", {role:"status"}, error),
    health && h("dl", {className:"lh-diagnostics"},
      h("dt", null, "Audio backend"), h("dd", null, `${health.audio} · ${health.version} · Protocol ${health.protocol}`),
      h("dt", null, "Library"), h("dd", null, `${library.tracks?.length || 0} tracks · ${(roots || []).filter(root => root.available).length} available folders`),
      h("dt", null, "Downloader"), h("dd", null, downloadState)),
    h(DesktopMaintenanceActions, {bridge, connected, actions:[
      ["logs","Open installation and backend logs"], ["repair","Repair SpotLabs"], ["reset-index","Rebuild cached library index"]]}),
    h(ExtensionConflictReview, {bridge, connected}),
    h("a", {href:"https://github.com/SP1CE027/SpotLabs#repair-and-compatibility", target:"_blank", rel:"noreferrer"}, "Repair and recovery instructions"));
}

function ExtensionConflictReview({bridge, connected}) {
  const [report, setReport] = useState(null);
  const [error, setError] = useState("");
  const [working, setWorking] = useState(false);
  const [restoring, setRestoring] = useState("");

  async function refresh() {
    setWorking(true);
    setError("");
    try { setReport(await bridge.readExtensionConflicts()); }
    catch (failure) { setError(failure.message); }
    finally { setWorking(false); }
  }

  async function restore(item) {
    const warning = `Restore ${item.name} (${item.version || "version unknown"})?\n\n` +
      `Affected feature: ${item.affectedFeature}\nEvidence: ${item.evidence}\n\n` +
      "This restores its Spicetify registration or component and may reintroduce the reported conflict. Continue?";
    if (!window.confirm(warning)) return;
    setRestoring(item.id);
    setError("");
    try { setReport(await bridge.restoreExtensionConflict(item.id)); }
    catch (failure) { setError(failure.message); }
    finally { setRestoring(""); }
  }

  const actionable = report?.items?.filter(item => item.restorable && item.resolved &&
    ["disabled","removed"].includes(item.action)) || [];
  return h("details", {onToggle:event => { if (event.currentTarget.open && connected && !report) refresh(); }},
    h("summary", null, "Spicetify compatibility report"),
    control(working ? "Refreshing…" : "Refresh report", refresh, {className:"lh-chip", disabled:!connected || working || Boolean(restoring)}),
    error && h("p", {role:"status"}, error),
    report && h("div", null,
      report.generatedAt && h("p", null, "Report generated " + new Date(report.generatedAt).toLocaleString() +
        " · catalog " + report.catalogRevision),
      h("h3", null, "Findings and recorded changes"),
      report.items.length ? h("ul", {className:"lh-queue"}, ...report.items.map(item =>
        h("li", {key:item.id},
          h("strong", null, `${item.name}${item.version && item.version !== "unknown" ? " · " + item.version : ""}`),
          h("p", null, `${item.action}: ${item.result}`),
          h("p", null, `${item.affectedFeature} · ${item.evidence}`),
          item.backup && h("p", null, "Backup: " + item.backup),
          actionable.includes(item) && control(restoring === item.id ? "Restoring…" : "Restore this item",
            () => restore(item), {className:"lh-chip", disabled:Boolean(restoring)})))) :
        h("p", null, report.catalogRevision === "not-run" ?
          "No compatibility audit has been recorded. Repair SpotLabs or reattach the desktop integration to create one." :
          "No registered extension conflict was found."),
      report.inventory?.length > 0 && h("details", null,
        h("summary", null, `Installed customization inventory (${report.inventory.length})`),
        h("ul", {className:"lh-queue"}, ...report.inventory.map(item => h("li", {key:item.id},
          h("strong", null, `${item.name}${item.version && item.version !== "unknown" ? " · " + item.version : ""}`),
          h("p", null, `${item.kind} · ${item.result}`), h("p", null, item.evidence)))))));
}

function SpotLabsUpdates({bridge, connected, installation}) {
  const [result, setResult] = useState(null);
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState("");
  const [history, setHistory] = useState(null);
  const [historyError, setHistoryError] = useState("");
  async function watchHistory(event) {
    if (!event.currentTarget.open || !connected) return;
    setHistoryError("");
    try { setHistory(await bridge.readUpdateHistory()); }
    catch (failure) { setHistoryError(failure.message); }
  }
  async function check() {
    setChecking(true);
    setError("");
    setResult(null);
    try { setResult(await bridge.checkRelease(installation.release, installation.preview)); }
    catch (failure) { setError(failure.message); }
    finally { setChecking(false); }
  }
  const messages = {
    unpublished: "No stable date-versioned SpotLabs release is published.",
    current: "This build is at least as recent as the latest stable release.",
    available: result?.tag + " is available for this platform.",
    missingPackage: result?.tag + " has no stable package listed for this platform."
  };
  const linuxHoldActions = installation.platform?.startsWith("Linux") && installation.linuxPackageManager !== "apt" ? [] : [
    ["spotify-lock","Hold Spotify version"], ["spotify-unlock","Release Spotify hold"]
  ];
  return h("section", null,
    h("h2", null, "Updates"),
    installation.spotifySupport && h("p", null, installation.spotifySupport),
    installation.approvedSpotify && h("p", null, "Latest Spotify build approved for stable use: " + installation.approvedSpotify),
    installation.spotifyType && h("p", null, "Spotify installation: " + installation.spotifyType),
    control(checking ? "Checking…" : "Check for SpotLabs releases", check, {className:"lh-chip", disabled:!connected || checking}),
    h("details", null, h("summary", null, "Install or recover SpotLabs"),
      h(DesktopMaintenanceActions, {bridge, connected, actions:[
        ["update-check","Verify signed update"], ["update-install","Install update"],
        ["update-rollback","Roll back SpotLabs"], ["update-recover","Recover interrupted SpotLabs update"]]})),
    h("details", null, h("summary", null, "Manage Spotify version"),
      h(DesktopMaintenanceActions, {bridge, connected, actions:[
        ["spotify-status","Spotify and version-lock status"], ["spotify-install","Install an approved Spotify version"],
        ...linuxHoldActions,
        ["spotify-rollback","Roll back Spotify"], ["spotify-recover","Recover interrupted Spotify installation"]]})),
    (error || result) && h("p", {role:"status"}, error || messages[result.status]),
    result?.page && h("a", {href:result.page, target:"_blank", rel:"noreferrer"}, "View release on GitHub"),
    result?.notes && h("details", null, h("summary", null, "Release notes"),
      h("p", {style:{whiteSpace:"pre-wrap"}}, result.notes)),
    connected && h("details", {onToggle:watchHistory}, h("summary", null, "Update history"),
      historyError && h("p", {role:"status"}, historyError),
      history?.length > 0 ? h("ul", null, ...history.map((item,index) =>
        h("li", {key:index}, [new Date(item.at).toLocaleString(), item.version, ({
          Installed:"Installed", installed:"Installed", Failed:"Update failed", Recover:"Recovered", recovered:"Recovered",
          Rollback:"Rolled back", rollback:"Rolled back", "update-rolled-back":"Failed update rolled back"
        })[item.action]].join(" · ")))) : history && h("p", null, "No SpotLabs updates recorded.")));
}

const defaultDownloadDestination = {root:"", mode:"", folder:""};

function DownloadDestination({choices, value, onChange, disabled, inherit = false, allowNew = true}) {
  const folders = choices.find(choice => choice.path === value.root)?.folders || [];
  return h("fieldset", {disabled}, h("legend", null, "Download destination"),
    h("label", null, "Library root", h("select", {value:value.root, onChange:event => {
      const root = event.target.value;
      onChange(root === "@saved" ? null : root ? {root, mode:"root", folder:""} : defaultDownloadDestination);
    }}, inherit && h("option", {value:"@saved"}, "Saved download destination"), h("option", {value:""}, "Configured downloads folder"),
      ...choices.map(choice => h("option", {key:choice.path, value:choice.path}, choice.path)))),
    value.root && h("label", null, "Playlist folder", h("select", {value:value.mode,
      onChange:event => onChange({...value, mode:event.target.value, folder:""})},
      h("option", {value:"root"}, "Create a folder using each source playlist title"),
      h("option", {value:"existing", disabled:!folders.length}, "Use an existing playlist"),
      allowNew && h("option", {value:"new"}, "Name a new playlist folder"))),
    value.mode === "existing" && h("label", null, "Existing playlist", h("select", {value:value.folder, required:true,
      onChange:event => onChange({...value, folder:event.target.value})}, h("option", {value:""}, "Choose a playlist"),
      ...folders.map(folder => h("option", {key:folder, value:folder}, folder)))),
    value.mode === "new" && h("label", null, "New playlist name", h("input", {value:value.folder, required:true, maxLength:100,
      onChange:event => onChange({...value, folder:event.target.value})})));
}

function DownloadCentre({bridge, connected, embedded = false}) {
  const [job, setJob] = useState(null);
  const [tools, setTools] = useState(null);
  const [diskFree, setDiskFree] = useState(null);
  const [canRollback, setCanRollback] = useState(false);
  function acceptJob(next) {
    setJob(previous => previous?.session === next.session && previous.revision > next.revision ? previous : next);
  }
  const [urls, setUrls] = useState("");
  const [error, setError] = useState("");
  const [profiles, setProfiles] = useState([]);
  const [profile, setProfile] = useState("");
  const [consent, setConsent] = useState(false);
  const [selected, setSelected] = useState("");
  const [library, setLibrary] = useState(null);
  const [settings, setSettings] = useState(null);
  const [destinations, setDestinations] = useState([]);
  const [destination, setDestination] = useState(null);
  const [defaultDestination, setDefaultDestination] = useState(defaultDownloadDestination);
  const [submitting, setSubmitting] = useState(false);
  const [pendingAction, setPendingAction] = useState(null);
  const [sourceDatabase, setSourceDatabase] = useState("");

  useEffect(() => {
    if (!connected) return;
    let closed = false;
    let timer;
    async function refresh() {
      let delay = 2200;
      try {
        if (!document.hidden) {
          const next = await bridge.readDownloads();
          if (!closed) acceptJob(next);
          if (next.running) delay = 750;
        }
      } catch (issue) {
        if (!closed) setError(issue.message);
      } finally {
        if (!closed) timer = setTimeout(refresh, document.hidden ? 4000 : delay);
      }
    }
    refresh();
    return () => { closed = true; clearTimeout(timer); };
  }, [bridge, connected]);

  useEffect(() => {
    if (!connected) return;
    let live = true;
    bridge.readDownloadDestinations().then(choices => { if (live) setDestinations(choices); })
      .catch(issue => { if (live) setError(issue.message); });
    return () => { live = false; };
  }, [bridge, connected]);

  const terminal = job?.events?.findLast(entry => entry.event === "result" || entry.event === "error");
  const progress = job?.events?.findLast(entry => entry.event === "progress")?.data;
  const queue = job?.events?.findLast(entry => entry.event === "queue")?.data || library;
  const playlistEvents = (job?.events || []).filter(entry => entry.event === "playlist-result");
  useEffect(() => {
    if (!terminal || terminal.event !== "result") return;
    if (job.action === "profiles") setProfiles(terminal.data);
    if (job.action === "settings") {
      const {destination: savedDestination, ...preferences} = terminal.data;
      setSettings(preferences);
      setDefaultDestination(savedDestination?.root ? savedDestination : defaultDownloadDestination);
    }
    if (job.action === "reset-profile") { setProfile(""); setConsent(false); }
    if (job.action === "import-tracking") setSourceDatabase("");
    if (terminal.data?.playlists) setLibrary(terminal.data);
    if (terminal.data?.tools) {
      setTools(previous => ({...previous,...terminal.data.tools}));
      if (terminal.data.freeBytes !== undefined) setDiskFree(terminal.data.freeBytes);
      setCanRollback(Boolean(terminal.data.canRollback));
    }
  }, [job?.id, job?.running, job?.action]);

  const busy = !connected || !job?.available || job.running || submitting;
  const inputs = urls.split(/\s+/).map(url => url.trim()).filter(Boolean);
  async function dispatch(action, extra = {}) {
    setSubmitting(true);
    setError("");
    try {
      acceptJob(await bridge.downloadAction({action, profile:profile || undefined, browserConsent:consent, ...extra}));
    } catch (issue) {
      setError(issue.message);
    } finally {
      setSubmitting(false);
    }
  }
  const button = (text, action, unavailable = false, extra = {}) =>
    control(text, () => dispatch(action, extra), {className:"lh-chip", disabled:busy || unavailable});
  const pauseable = ["download","resume","retry","sync","upgrade","verify","repair-artwork","preview","auth"].includes(job?.action);
  const preview = job?.action === "preview" && terminal?.event === "result" ? terminal.data : null;
  const verification = terminal?.data?.verification;
  const artwork = terminal?.data?.artwork;
  const availableUpdates = terminal?.data?.availableUpdates;
  const imported = terminal?.data?.imported;
  const playlist = selected || undefined;
  const canDownload = inputs.length && ((!destination || (destination.mode !== "existing" && destination.mode !== "new")) || destination.folder.trim()) &&
    !(destination?.mode === "new" && inputs.length !== 1);


  return h("section", {className:"lh-section lh-management"},
    !embedded && h("h1", null, "Downloads"),
    job?.available === false && h("p", {role:"status"}, "The downloader runtime is unavailable."),
    h("label", null, "Playlist URLs", h("textarea", {rows:4, value:urls,
      onChange:event => setUrls(event.target.value), placeholder:"One YouTube or YouTube Music playlist URL per line",
      disabled:busy})),
    h(DownloadDestination, {choices:destinations, value:destination || {...defaultDownloadDestination, root:"@saved"},
      onChange:setDestination, disabled:busy, inherit:true}),
    h("div", {className:"lh-tabs"},
      button("Preview", "preview", inputs.length !== 1, {urls:inputs}),
      button("Download", "download", !canDownload, {urls:inputs, destination:destination || undefined}),
      button("Resume", "resume", false, {playlist}),
      button("Open destination", "open-destination", false, {playlist})),
    preview && h("p", null, preview.title + " · " + preview.accessible + " accessible tracks"),
    queue?.queue?.length > 0 && h("details", {open:true}, h("summary", null, "Saved queue · " + queue.queued),
      h("ol", null, ...queue.queue.map(item => h("li", {key:item.id}, item.title || item.id))),
      queue.queued > queue.queue.length && h("p", null, (queue.queued - queue.queue.length) + " more queued")),
    h("details", null, h("summary", null, "Download history and maintenance"),
      library?.playlists.length > 0 && h("label", null, "Tracked playlist", h("select", {value:selected, disabled:busy,
        onChange:event=>setSelected(event.target.value)}, h("option",{value:""},"All tracked playlists"),
        ...library.playlists.map(item => h("option", {key:item.id,value:item.id}, item.title)))),
      h("div", {className:"lh-tabs"},
        button("Load playlists and history", "status"),
        button("Open logs", "open-logs"),
        button("Verify files", "verify", false, {playlist}),
        button("Repair artwork", "repair-artwork", false, {playlist}),
        button("Check dependency versions", "diagnostics"),
        button("Check for downloader updates", "check-updates"),
        control("Update downloader tools", () => setPendingAction("update"), {className:"lh-chip", disabled:busy}),
        canRollback && control("Restore previous tools", () => setPendingAction("rollback-update"), {className:"lh-chip", disabled:busy}),
        control("Clear saved queue", () => setPendingAction("clear-queue"), {className:"lh-chip", disabled:busy || !queue?.queued})),
      h("div", {className:"lh-tabs"},
        button("Retry failed tracks", "retry", false, {playlist}),
        button("Sync playlist", "sync", false, {playlist}),
        button("Check quality upgrades", "upgrade", false, {playlist})),
      library?.history?.length > 0 && h("section", null, h("h2", null, "Recent download history"),
        h("ul", null, ...library.history.map(item => h("li", {key:item.id},
          [item.title, item.operation, item.status, item.verified + " verified", item.failed + " failed or unavailable",
            item.pending + " pending", new Date(item.finished).toLocaleString()].join(" · ")))),
        control("Clear completed history", () => setPendingAction("clear-completed-history"),
          {className:"lh-chip", disabled:busy})),
      h("details", null, h("summary", null, "Import standalone downloader tracking"),
        h("p", null, "Use the same saves folder in SpotLabs and the standalone downloader. Close the standalone downloader before importing."),
        h("label", null, "Path to standalone state/library.sqlite3", h("input", {type:"text", value:sourceDatabase,
          autoComplete:"off", disabled:busy, onChange:event=>setSourceDatabase(event.target.value)})),
        control("Import tracked downloads", () => setPendingAction("import-tracking"),
          {className:"lh-chip", disabled:busy || !sourceDatabase.trim()})),
      tools && h("ul", null, ...Object.entries(tools).map(([name,version]) =>
        h("li", {key:name}, name + " · " + (version || "Unavailable"))),
        diskFree !== null && h("li", null, (diskFree / 1073741824).toFixed(1) + " GiB free"))),
    pendingAction && h("div", {role:"group", "aria-label":"Confirm download maintenance"},
      h("p", null, ({
        update:"Check official releases and install verified downloader tools?",
        "rollback-update":"Restore the previous verified downloader tools?",
        "clear-queue":"Clear the saved queue? Completed audio files will be kept.",
        "clear-completed-history":"Clear completed history entries? Music files and logs will be kept.",
        "import-tracking":"Import verified downloads and back up the current tracking database?"
      })[pendingAction]),
      control("Confirm", () => {
        dispatch(pendingAction, pendingAction === "import-tracking" ? {sourceDatabase} : {});
        setPendingAction(null);
      }, {className:"lh-chip", disabled:busy}),
      control("Back", () => setPendingAction(null), {className:"lh-chip"})),
    h("details", null, h("summary", null, "Firefox authentication"),
      h("p", null, "With your consent, the downloader reads session cookies from the selected Firefox profile for YouTube. Leave the profile blank to use public access."),
      button("Detect Firefox profiles", "profiles"),
      h("label", null, "Firefox profile", h("select", {value:profile, disabled:busy,
        onChange:event=>{setProfile(event.target.value);setConsent(false);}},
        h("option",{value:""},"Public access"), ...profiles.map(item => h("option",{key:item.id,value:item.id},item.name)))),
      profile && h("label", null, h("input", {type:"checkbox",checked:consent,disabled:busy,
        onChange:event=>setConsent(event.target.checked)}), "Allow SpotLabs to read the selected Firefox session"),
      button("Check sign-in", "auth", !profile || !consent),
      button("Reset Firefox selection", "reset-profile"),
      job?.action === "auth" && terminal?.event === "result" &&
        h("p",{role:"status"},terminal.data.signedIn ? "YouTube accepted the Firefox session." : "No YouTube sign-in cookies detected.")),
    h("details", null, h("summary", null, "Downloader settings"),
      button("Load settings", "settings"),
      settings && h("form", {className:"lh-management-form", onSubmit:event => {
        event.preventDefault();
        dispatch("save-settings", {settings, destination:defaultDestination});
      }}, ...[["workers","Initial workers",1,8],["max_workers","Maximum workers",1,8],
        ["fragments","Fragments",1,8],["reserve_mib","Free-space reserve (MiB)",64,32768],
        ["bandwidth_kib","Bandwidth per track (KiB/s, 0 for unlimited)",0,1048576],
        ["network_retries","Network retries",1,10],["fragment_retries","Fragment retries",1,20],
        ["cookie_batch_size","Tracks per Firefox session check",1,100],["cookie_max_minutes","Minutes per Firefox session check",1,20],
        ["track_timeout","Track timeout (seconds)",90,1800]].map(([key,label,min,max]) =>
        h("label",{key},label,h("input",{type:"number",min,max,value:settings[key],required:true,
          onChange:event=>setSettings({...settings,[key]:Number(event.target.value)})}))),
        h("label", null, h("input",{type:"checkbox",checked:settings.adaptive,
          onChange:event=>setSettings({...settings,adaptive:event.target.checked})}), "Adaptive workers"),
        h("label", null, h("input",{type:"checkbox",checked:settings.aria2,
          onChange:event=>setSettings({...settings,aria2:event.target.checked})}), "Use aria2 for eligible large files"),
        h("label", null, "Audio quality", h("select", {value:settings.audio_quality,
          onChange:event=>setSettings({...settings,audio_quality:event.target.value})},
          h("option", {value:"best"}, "Best available"), h("option", {value:"standard"}, "Prefer standard where available"))),
        h(DownloadDestination, {choices:destinations, value:defaultDestination, onChange:setDefaultDestination, disabled:busy, allowNew:false}),
        h("button",{type:"submit",className:"lh-chip",disabled:busy},"Save settings"))),
    h("div", {role:"status"}, error || (terminal?.event === "error" && terminal.data.message) ||
      (job?.running ? "Download operation running" : terminal?.data?.cancelled ? "Cancelled" :
        terminal?.data?.paused ? "Paused" : terminal?.event === "result" ? "Operation finished" : "")),
    verification && h("p", null, `${verification.verified} verified · ${verification.missing} missing · ${verification.needsRepair} need repair` +
      (verification.unavailable ? ` · ${verification.unavailable} unavailable or redirected` : "")),
    artwork && h("p", null, `${artwork.repaired} artwork repairs · ${artwork.attempted} attempted · ${artwork.total} eligible`),
    imported && h("p", null, `${imported.tracks} tracked files and ${imported.playlists} playlists imported · ${imported.existing} already tracked · ${imported.skipped} skipped`),
    availableUpdates && (Object.keys(availableUpdates).length ? h("ul", {"aria-label":"Updates available from upstream"},
      ...Object.entries(availableUpdates).map(([name,version]) => h("li", {key:name}, `${name} ${version} is available`))) :
      h("p", null, "yt-dlp and Deno are up to date.")),
    job?.running && pauseable && h("div", {className:"lh-tabs"},
      control("Pause",()=>dispatch("pause"),{className:"lh-chip",disabled:submitting}),
      control("Cancel current operation",()=>dispatch("cancel"),{className:"lh-chip",disabled:submitting})),
    progress && h("section", {className:"lh-download-progress"},
      h("h2", null, progress.title),
      h("p", null, progress.verified + " verified · " + progress.pending + " pending · " + progress.failed + " failed"),
      ...progress.active.map((item,index) => h("div", {key:item.title+"-"+index},
        h("p", null, [item.title,item.stage,item.codec].filter(Boolean).join(" · ")),
        item.totalBytes > 0 && item.bytes !== null && h("progress",{max:item.totalBytes, value:item.bytes, "aria-label":item.title}),
        item.bytesPerSecond > 0 && h("span", null, " "+Math.round(item.bytesPerSecond/1024)+" KiB/s" +
          (item.totalBytes > item.bytes ? " · " + bridge.clock((item.totalBytes-item.bytes)/item.bytesPerSecond) + " left" : ""))))),
    ...playlistEvents.map(({data},index) => h("p",{key:data.id+"-"+index},data.message || "Playlist "+data.status)));
}

function ListeningStatistics({bridge, connected}) {
  const [period, setPeriod] = useState("month");
  const [stats, setStats] = useState(null);
  const [status, setStatus] = useState("");
  useEffect(() => {
    if (!connected) return;
    let live = true;
    setStatus("Loading listening statistics.");
    setStats(null);
    bridge.readListening(period).then(value => {
      if (!live) return;
      setStats(value);
      setStatus("");
    }).catch(error => { if (live) setStatus(error.message); });
    return () => { live = false; };
  }, [bridge, connected, period]);
  function ranks(title, values, artistOnly = false) {
    return values?.length > 0 && h("div", null, h("h2",null,title),
      h("ol", null, ...values.map((item,index) => h("li",{key:index},
        [artistOnly ? item.Artist : item.Title, item.Plays + " plays", bridge.collectionDuration(item.Seconds)].join(" · ")))));
  }
  return h("section", {className:"lh-section lh-management"},
    h("h1",null,"Listening statistics"),
    h("label",null,"Period",h("select",{value:period,onChange:event=>setPeriod(event.target.value)},
      h("option",{value:"week"},"Last 7 days"),h("option",{value:"month"},"Last 30 days"),
      h("option",{value:"year"},"This year"),h("option",{value:"all"},"All time"))),
    status && h("p",{role:"status"},status),
    stats && h("p",null,(bridge.collectionDuration(stats.Seconds) || "0 minutes") + " listened · " + stats.Plays + " plays"),
    ranks("Most played tracks",stats?.Tracks),ranks("Most played artists",stats?.Artists,true),
    ranks("Recently played",stats?.Recent),
    stats && Object.keys(stats.Activity).length > 0 && h("details",null,h("summary",null,"Listening by day"),
      h("ul",null,...Object.entries(stats.Activity).sort(([a],[b])=>b.localeCompare(a))
        .map(([day,seconds])=>h("li",{key:day},day+" · "+bridge.collectionDuration(seconds))))));
}

const smartFields = [
  ["artist","Artist"], ["album","Album"], ["genre","Genre"], ["codec","Codec"], ["sample-rate","Sample rate (Hz)"],
  ["liked","Liked tracks"], ["played","Frequently played"], ["recently-added","Recently added"], ["lossless","Lossless audio"]
];
const smartFlags = ["liked","played","lossless"];

function matchesSmartPlaylist(rule, track, saved) {
  if (rule.Field === "liked") return Boolean(saved.favorites?.[track.id]);
  if (rule.Field === "played") return (saved.history?.[track.id]?.count || 0) >= 2;
  if (rule.Field === "recently-added") return track.added > 0 && Date.now()/1000 - track.added <= Number(rule.Value)*86400;
  if (rule.Field === "sample-rate") return track.rate === Number(rule.Value);
  if (rule.Field === "lossless") return /^(flac|alac|ape|wavpack|tta|pcm_.+)$/.test(track.codec);
  const candidate = rule.Field === "genre" ? track.tags?.genre : track[rule.Field];
  return searchable(candidate).includes(searchable(rule.Value)) && Boolean(searchable(rule.Value));
}

function SmartPlaylists({bridge, connected, entries, setEntries, open}) {
  const [edit, setEdit] = useState({ID:"",Name:"",Field:"artist",Value:""});
  const [busy,setBusy] = useState(false);
  const [message,setMessage] = useState("");
  async function save(next) {
    setBusy(true);
    setMessage("");
    try {
      setEntries(await bridge.saveSmartPlaylists(next));
      setEdit({ID:"",Name:"",Field:"artist",Value:""});
    } catch(error) {
      setMessage(error.message);
    } finally {
      setBusy(false);
    }
  }
  function submit(event) {
    event.preventDefault();
    const ID = edit.ID || Array.from(crypto.getRandomValues(new Uint8Array(12)),byte=>byte.toString(16).padStart(2,"0")).join("");
    const item = {...edit, ID, Name:edit.Name.trim(), Value:smartFlags.includes(edit.Field) ? "" : edit.Value.trim()};
    save(edit.ID ? entries.map(entry=>entry.ID===edit.ID ? item : entry) : [...entries,item]);
  }
  return h("section",{className:"lh-section lh-management"},
    h("h1",null,"Smart playlists"),
    h("ul",{className:"lh-queue"}, ...entries.map(item=>h("li",{key:item.ID},
      control(item.Name,()=>open(item),{className:"lh-link"}),
      control("Edit",()=>setEdit(item),{className:"lh-chip",disabled:busy,"aria-label":"Edit "+item.Name}),
      control("Remove",()=>save(entries.filter(entry=>entry.ID!==item.ID)),
        {className:"lh-chip",disabled:busy || !connected,"aria-label":"Remove "+item.Name})))),
    h("form",{className:"lh-management-form",onSubmit:submit},
      h("label",null,"Name",h("input",{value:edit.Name,required:true,maxLength:100,onChange:event=>setEdit({...edit,Name:event.target.value})})),
      h("label",null,"Rule",h("select",{value:edit.Field,onChange:event=>setEdit({...edit,Field:event.target.value,Value:""})},
        ...smartFields.map(([value,label])=>h("option",{key:value,value},label)))),
      !smartFlags.includes(edit.Field) && h("label",null,edit.Field === "recently-added" ? "Days since added" : "Match",h("input",{value:edit.Value,required:true,maxLength:100,
        type:edit.Field==="sample-rate" ? "number" : "text",onChange:event=>setEdit({...edit,Value:event.target.value})})),
      h("button",{type:"submit",className:"lh-chip",disabled:busy || !connected},edit.ID ? "Save changes" : "Create playlist")),
    message && h("p",{role:"status"},message));
}

function editTrackMetadata(bridge, track) {
  const batch = Array.isArray(track);
  let targets = batch ? [...track] : [track];
  const heading = batch ? "Edit tags for " + targets.length + " tracks" : "Edit track metadata";
  const dialog = document.createElement("dialog");
  dialog.className = "lh-cover-dialog lh-management";
  dialog.setAttribute("aria-label",heading);
  const form = document.createElement("form");
  const title = document.createElement("h2");
  title.textContent = heading;
  form.append(title);
  const fields = new Map();
  for (const [key,name] of [["title","Title"],["artist","Artist"],["album","Album"],["album_artist","Album artist"],
    ["genre","Genre"],["track","Track number"],["disc","Disc number"],["date","Release year"]]) {
    if (batch && ["title","track","disc"].includes(key)) continue;
    const label = document.createElement("label");
    label.textContent = name;
    const input = document.createElement("input");
    input.value = batch ? "" : track.tags?.[key] || "";
    input.maxLength = 400;
    label.append(input);
    fields.set(key,input);
    form.append(label);
  }
  const status = document.createElement("p");
  status.textContent = batch ? "Blank fields keep their existing values. SpotLabs saves an original copy of each file." :
    "Saving updates the file on disk. SpotLabs keeps an original copy.";
  status.setAttribute("role","status");
  const save = document.createElement("button");
  save.textContent = batch ? "Save to these files" : "Save to file";
  save.type = "submit";
  const cancel = document.createElement("button");
  cancel.textContent = "Cancel";
  cancel.type = "button";
  cancel.onclick = () => dialog.close();
  form.onsubmit = async event => {
    event.preventDefault();
    const changed = Object.fromEntries([...fields].filter(([,input])=>batch ? input.value.trim() : input.value!==input.defaultValue)
      .map(([key,input])=>[key,input.value]));
    if (!Object.keys(changed).length) return dialog.close();
    save.disabled = cancel.disabled = true;
    const failed = [];
    for (const [index, item] of targets.entries()) {
      if (batch) status.textContent = `Saving ${index+1} of ${targets.length}…`;
      try { await bridge.editMetadata(item.id,changed); }
      catch (error) { failed.push({item,message:error.message}); }
    }
    if (!failed.length) return dialog.close();
    status.textContent = batch ? `${targets.length-failed.length} saved. ${failed.length} failed. ${failed[0].message}` : failed[0].message;
    targets = failed.map(({item}) => item);
    if (batch) save.textContent = "Retry failed files";
    save.disabled = cancel.disabled = false;
  };
  for(const input of fields.values()) input.defaultValue = input.value;
  dialog.addEventListener("cancel",event=>{if (save.disabled) event.preventDefault();});
  dialog.addEventListener("close",()=>dialog.remove(),{once:true});
  form.append(status,save,cancel);
  dialog.append(form);
  document.querySelector(".lh-app").append(dialog);
  dialog.showModal();
}

function PortableControls({bridge, connected, setSmartPlaylists}) {
  const [status,setStatus] = useState("");
  const [busy,setBusy] = useState(false);
  const [file,setFile] = useState(null);
  async function exportData() {
    setBusy(true);
    setStatus("");
    try {
      const data = await bridge.exportPortable();
      const url = URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
      const link = document.createElement("a");
      link.href = url;
      link.download = "SpotLabs-library.json";
      link.click();
      setTimeout(()=>URL.revokeObjectURL(url),10000);
      setStatus("Portable data exported.");
    } catch(error) {
      setStatus(error.message);
    } finally {
      setBusy(false);
    }
  }
  async function importData() {
    if (!file || file.size > 16*1024*1024) return;
    setBusy(true);
    setStatus("");
    try {
      const result = await bridge.importPortable(JSON.parse(await file.text()));
      setSmartPlaylists(await bridge.readSmartPlaylists());
      setFile(null);
      setStatus("Imported portable data. "+result.unmatched+" track references could not be matched.");
    } catch(error) {
      setStatus(error.message);
    } finally {
      setBusy(false);
    }
  }
  return h("section",null,
    h("h2",null,"Portable library settings"),
    h("p",null,"Keep your folders in the same order on the destination PC to match tracks by their relative paths."),
    control("Export",exportData,{className:"lh-chip",disabled:busy || !connected}),
    h("label",null,"SpotLabs backup file",h("input",{type:"file",accept:".json,application/json",disabled:busy,
      onChange:event=>{setFile(event.target.files[0] || null);setStatus("");}})),
    file?.size > 16*1024*1024 && h("p",null,"The backup exceeds the 16 MiB import limit."),
    control("Import and merge",importData,{className:"lh-chip",disabled:busy || !connected || !file || file.size>16*1024*1024}),
    status && h("p",{role:"status"},status));
}
