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
    const source = terms.length ? tracks : selectTracks({ collection, tracks, saved });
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
  }, [tracks, playlistMap, collection, terms, sort, favoriteKeys, historyKeys]);

  const selected = playlistMap.get(collection);
  const title = terms.length ? "Local search" : selected?.Name || ({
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
    const items = [
      {title:"Play next", onClick:() => bridge.command("queue",{id:track.id,flag:true})},
      {title:"Add to queue", onClick:() => bridge.command("queue",{id:track.id})},
      {title:liked ? "Remove from Liked Songs" : "Add to Liked Songs", onClick:() => favorite(track)},
      ...(track.folder ? [{title:"Open local folder collection", onClick:() => choose(track.folder)}] : []),
      ...(track.artist ? [{title:"Go to local artist", onClick:() => choose("artist:"+track.artist)}] : []),
      ...(track.album ? [{title:"Go to local album", onClick:() => choose("album:"+albumKey(track))}] : []),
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
    const dialog = document.createElement("dialog");
    dialog.className = "lh-cover-dialog";
    dialog.setAttribute("aria-label", "Edit playlist cover");
    const input = document.createElement("input");
    input.type = "file";
    input.accept = "image/png,image/jpeg,image/webp";
    input.setAttribute("aria-label", "Choose a playlist image");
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
        await bridge.saveCover(selected.ID, image);
        dialog.close();
      } catch (error) {
        status.textContent = error.message;
        save.disabled = input.disabled = close.disabled = false;
      }
    };
    dialog.append(input, preview, status, save, close);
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
  const kind = collection.startsWith("folder-") ? "Local playlist" : collection.startsWith("artist:") ? "Local artist"
    : collection.startsWith("album:") ? "Local album" : "Local collection";
  const openGroups = terms.length > 0;
  const albums = openGroups ? [...new Map(filtered.filter(track => track.album).map(track => [albumKey(track),track])).values()].slice(0,6) : [];
  const artists = openGroups ? [...new Set(filtered.map(track => track.artist).filter(Boolean))].slice(0,6) : [];
  const isHome = collection === "home" && !terms.length && !panel;
  const homeAlbums = useMemo(() => isHome ?
    [...new Map(tracks.filter(track=>track.album).map(track=>[albumKey(track),track])).values()].slice(0,8) : [], [tracks,isHome]);
  const homeArtists = useMemo(() => isHome ?
    [...new Map(tracks.filter(track=>track.artist).map(track=>[track.artist,track])).values()].slice(0,8) : [], [tracks,isHome]);
  function homeShelf(label, tiles) {
    return tiles.length ? h("section",{className:"lh-home-shelf"},
      h("h2",null,label),h("div",{className:"lh-home-grid"}, ...tiles.map(({key,title,art,go}) =>
        control(h(react.Fragment,null,h(Artwork,{bridge,path:art,size:"lh-home-art"}),h("strong",null,title)),go,{className:"lh-home-card",key})))) : null;
  }

  return h("section", { className:"lh-app"+(hostLibrary?" lh-unified":""), "aria-label":"Local Music" },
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
          (!current || !hostBar) && tab("output","Audio Output"))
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
      panel === "output" && h("section", { className:"lh-section" },
        h("h1", null, "Audio Output"),
        h("div", { className:"lh-settings" },
          h("label", null, "Device", h("select", {value:availableEndpoint,onChange:event=>setEndpoint(event.target.value)},
            !state?.devices?.some(device => device.id === availableEndpoint) && h("option", {value:availableEndpoint}, availableEndpoint === "auto" ? "Windows default" : "Saved device (unavailable)"),
            ...((state?.devices || []).map(device => h("option", {key:device.id,value:device.id}, device.name))))),
          h("label", null, "Requested mode", h("select", {value:availableMode ? "exclusive" : "shared", onChange:event=>setMode(event.target.value==="exclusive")},
            h("option", {value:"shared"}, "WASAPI Shared"),h("option", {value:"exclusive"}, "WASAPI Exclusive"))),
          control("Apply output", () => bridge.command("output",{text:availableEndpoint,flag:availableMode}), {className:"lh-primary", disabled:!connected})
        ),
        h("dl", { className:"lh-diagnostics" },
          h("dt", null, "Source"),
          h("dd", null, current ? [current.filename,bridge.quality(current),current.container,current.channels && current.channels+" channels"].filter(Boolean).join(" · ") : "Play a track to inspect"),
          h("dt", null, "Decoded PCM"),
          h("dd", null, diagnostics.inputRate ? [diagnostics.inputRate+" Hz",diagnostics.inputFormat].filter(Boolean).join(" · ") : "Unavailable"),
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
