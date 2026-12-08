(() => {
  const bridge = window.LocalHiFi;
  const route = "/local-hifi";
  const modeKey = "local-hifi:source:v2";
  const decorationsKey = "local-hifi:decorative-animations";
  const note = 'path[d="M9 4v12a4 3 0 1 0 2 2V8l9-2v8a4 3 0 1 0 2 2V2z"]';
  const librarySelector = ".main-yourLibraryX-libraryRootlist";
  const searchSelector = "#global-nav-bar .main-globalNav-searchInputSection input";
  const barSelector = '[data-testid="now-playing-bar"]';
  const progressSelector = '[data-testid="playback-progressbar"]';
  const volumeSelector = '[data-testid="volume-bar"]';
  const progressFallback = ".playback-progressbar";
  const sliderInputSelector = '[role="slider"],input[type="range"]';
  const ids = {
    "control-button-playpause": "toggle", "control-button-skip-back": "previous",
    "control-button-skip-forward": "next", "control-button-shuffle": "shuffle",
    "control-button-repeat": "repeat", "volume-bar-toggle-mute-button": "mute",
    "control-button-queue": "queue", "lyrics-button": "lyrics",
    "fullscreen-mode-button": "fullscreen", "cover-art-button": "now", "pip-toggle-button":"mini"
  };
  const undo = new Map();
  const localRails = new Set();
  const localRanges = new Map();
  const sliderPreview = new Map();
  const pausedDecorations = new Set();
  const decorativeEffects = ".starrynight-bg-container,.shootingstar,.playback-progressbar";
  const motionPreference = window.matchMedia?.("(prefers-reduced-motion: reduce)");
  let starField;
  let active = false;
  let switching = false;
  let onlinePath;
  let localView = "home";
  let artworkKey = "";
  let sidebarKey;
  let lastSearch;
  let sliderDrag;
  let scheduled = false;
  let restorePanel = 0;
  let toggleButton;
  let history;
  let requestedPanel = "";
  let forwarding = false;
  let closeMenu;

  const shortcuts = [
    ["all", "All Songs", "library"],
    ["recent", "Recently played", "clock"],
    ["favorites", "Liked Songs", "heart"],
    ["unfiled", "Unfiled Music", "folder"]
  ];
  const iconFallbacks = {
    library: '<path d="M2 3h3v10H2zm5 0h3v10H7zm5 1 2-.5 2 9-2 .5z"/>',
    clock: '<path d="M8 0a8 8 0 1 0 0 16A8 8 0 0 0 8 0zm0 1.5a6.5 6.5 0 1 1 0 13 6.5 6.5 0 0 1 0-13zm-.75 2v5l4 2.2.7-1.3-3.2-1.8V3.5z"/>',
    heart: '<path d="M8 14 1.8 8A3.7 3.7 0 0 1 8 4a3.7 3.7 0 0 1 6.2 4z"/>',
    folder: '<path d="M1 3h5l2 2h7v8H1z"/>',
    down: '<path d="m3.2 5.2 4.8 4.6 4.8-4.6 1 1.1L8 12 2.2 6.3z"/>'
  };

  function iconMarkup(name) {
    const shape = Spicetify.SVGIcons?.[name] || iconFallbacks[name];
    return shape ? '<svg aria-hidden="true" viewBox="0 0 16 16" width="16" height="16" fill="currentColor">'+shape+"</svg>" : "";
  }

  function showMenu(anchor, label, items, point, align = "right") {
    const wasOpen = anchor.getAttribute("aria-expanded") === "true";
    closeMenu?.(false);
    if (wasOpen && !point) return;

    const menu = owned("div", "lh-floating-menu", label);
    menu.setAttribute("role", "menu");
    menu.id = "lh-floating-menu";
    const controller = new AbortController();
    const options = { signal: controller.signal };
    const close = (restoreFocus = true) => {
      controller.abort();
      menu.remove();
      anchor.setAttribute("aria-expanded", "false");
      anchor.removeAttribute("aria-controls");
      if (restoreFocus && anchor.isConnected) anchor.focus({ preventScroll:true });
      if (closeMenu === close) closeMenu = undefined;
    };
    closeMenu = close;
    const buttons = items.map(({ title, icon, onClick, checked }) => {
      const button = document.createElement("button");
      button.type = "button";
      button.setAttribute("role", checked === undefined ? "menuitem" : "menuitemradio");
      if (checked !== undefined) button.setAttribute("aria-checked", String(checked));
      button.innerHTML = icon ? iconMarkup(icon) : "";
      const text = document.createElement("span");
      text.textContent = title;
      button.append(text);
      button.addEventListener("click", () => { close(); onClick(); });
      menu.append(button);
      return button;
    });

    document.body.append(menu);
    const bounds = anchor.getBoundingClientRect();
    const { offsetWidth:width, offsetHeight:height } = menu;
    const x = point?.x ?? (align === "left" ? bounds.left : bounds.right - width);
    const below = point?.y ?? bounds.bottom + 6;
    const above = (point?.y ?? bounds.top - 6) - height;
    menu.style.left = Math.max(8, Math.min(x, window.innerWidth - width - 8)) + "px";
    menu.style.top = Math.max(8, Math.min(below + height <= window.innerHeight - 8 ? below : above,
      window.innerHeight - height - 8)) + "px";
    anchor.setAttribute("aria-expanded", "true");
    anchor.setAttribute("aria-controls", menu.id);
    buttons[0]?.focus({ preventScroll:true });

    document.addEventListener("pointerdown", event => {
      if (!menu.contains(event.target) && !anchor.contains(event.target)) close(false);
    }, { ...options, capture:true });
    document.addEventListener("focusin", event => {
      if (!menu.contains(event.target) && !anchor.contains(event.target)) close(false);
    }, options);
    document.addEventListener("scroll", event => { if (event.target !== menu) close(false); }, { ...options, capture:true });
    window.addEventListener("resize", () => close(), options);
    menu.addEventListener("keydown", event => {
      if (event.key === "Tab") { close(); return; }
      const index = buttons.indexOf(document.activeElement);
      const target = ({
        ArrowDown: (index + 1) % buttons.length,
        ArrowUp: (index + buttons.length - 1) % buttons.length,
        Home: 0, End: buttons.length - 1
      })[event.key];
      if (event.key === "Escape" || target !== undefined) {
        event.preventDefault();
        event.stopPropagation();
        if (event.key === "Escape") close();
        else buttons[target]?.focus({ preventScroll:true });
      }
    });
  }

  function showQuickAccess(anchor) {
    showMenu(anchor, "Quick access", shortcuts.map(([id,title,icon]) => ({
      title, icon, onClick:() => visit(id)
    })), null, "left");
  }

  function attr(element, key, value) {
    if (!element) return;
    const current = element.getAttribute(key);
    if (current === value) return;
    if (!undo.has(element)) undo.set(element, new Map());
    const saved = undo.get(element);
    if (!saved.has(key)) saved.set(key, current);
    if (value === null) element.removeAttribute(key);
    else element.setAttribute(key, value);
  }

  function restoreShell() {
    closeMenu?.(false);
    sliderPreview.clear();
    for (const rail of localRails) rail.style.removeProperty("--lh-slider-percent");
    localRails.clear();
    for (const [element, attributes] of undo) {
      for (const [name, value] of attributes) {
        if (value === null) element.removeAttribute(name);
        else element.setAttribute(name, value);
      }
    }
    undo.clear();
    for (const [range, original] of localRanges) range.value = range.getAttribute("value") ?? original;
    localRanges.clear();
    document.querySelectorAll("[data-lh-owned]").forEach(element => element.remove());
    document.querySelectorAll("dialog[data-lh-fullscreen]").forEach(element => element.close());
    if (lastSearch?.element?.isConnected) lastSearch.element.value = lastSearch.value;
    lastSearch = null;
    sidebarKey = undefined;
    artworkKey = "";
  }

  function visit(view, query = "") {
    closeMenu?.(false);
    const previous = localView;
    localView = view;
    if (view !== "search" && previous === "search") clearSearch();
    bridge.publish({ view, query, panel: "" });
    if (history.location?.pathname !== route || (view !== previous && view !== "search")) {
      history.push({ pathname: route, state: { localView: view } });
    }
  }

  async function changeMode(toLocal) {
    if (switching || active === toLocal) return;
    switching = true;
    bridge.publish({switching:true});
    try {
      if (toLocal) {
        await bridge.pauseSpotify();
        if (history.location.pathname !== route) onlinePath = history.location;
        restorePanel = Spicetify.Panel?.currentPanel || 0;
        if (restorePanel) await Spicetify.Panel?.setPanel(0);
        active = true;
        const field = document.querySelector(searchSelector);
        if (field) { lastSearch = {element:field,value:field.value}; field.value=""; }
        localStorage.setItem(modeKey, "local");
        bridge.publish({ local: true });
        visit("home");
      } else {
        const state = bridge.snapshot().state;
        if ((state?.active || bridge.hasPendingCommands()) && !(await bridge.command("stop"))) {
          throw Error("Local audio output could not be released. Try switching again.");
        }
        active = false;
        requestedPanel = "";
        closeMini();
        sliderDrag = null;
        localStorage.setItem(modeKey, "online");
        restoreShell();
        bridge.publish({ local: false, panel: "", hostBar: false, panelMount: null, rightPanel: "" });
        if (history.location.pathname === route) {
          const { pathname = "/", search = "", hash = "" } = onlinePath || {};
          history.push({ pathname, search, hash });
        }
        if (restorePanel) await Spicetify.Panel?.setPanel(restorePanel);
      }
    } catch (error) {
      Spicetify.showNotification(error.message, true);
    } finally {
      switching = false;
      bridge.publish({switching:false});
      schedule();
    }
  }

  function owned(tag, classes, label) {
    const element = document.createElement(tag);
    element.className = classes;
    element.dataset.lhOwned = "";
    if (label) element.setAttribute("aria-label", label);
    return element;
  }

  function localArtwork(element, key) {
    if (!key) return;
    bridge.readArtwork(key).then(url => {
      if (!element.isConnected) { URL.revokeObjectURL(url); return; }
      element.addEventListener("load", () => URL.revokeObjectURL(url), { once: true });
      element.addEventListener("error", () => URL.revokeObjectURL(url), { once: true });
      element.src = url;
    }).catch(() => {});
  }

  function sidebar() {
    const root = document.querySelector(librarySelector);
    if (!root) return false;
    const { library, view } = bridge.snapshot();
    const existing = root.querySelector(".lh-library-items");
    const filter = root.dataset.lhFilter || "";
    const key = JSON.stringify([library.version, view, filter, library.playlists?.map(p => p.ID)]);
    if (existing && key === sidebarKey) return true;
    if (existing?.querySelector('[aria-expanded="true"]')) closeMenu?.(false);
    existing?.remove();
    const list = owned("div", "lh-library-items", "Your local library");
    const quick = document.createElement("button");
    quick.className = "lh-library-quick";
    quick.type = "button";
    quick.title = "Quick access";
    quick.setAttribute("aria-label", "Quick access");
    quick.setAttribute("aria-haspopup", "menu");
    quick.setAttribute("aria-expanded", "false");
    quick.innerHTML = '<span class="lh-quick-label">Quick access</span><span class="lh-library-chevron">'+iconMarkup("down")+"</span>";
    quick.addEventListener("click", () => showQuickAccess(quick));
    list.append(quick);
    const items = [
      ...(library.playlists || []).filter(item => item.ID.startsWith("folder-"))
    ];
    for (const item of items.filter(item => item.Name.toLowerCase().includes(filter))) {
      const row = document.createElement("button");
      row.type = "button";
      row.className = "main-yourLibraryX-listItem lh-library-row";
      if (item.ID === view) row.setAttribute("aria-current", "page");
      row.title = item.Name;
      row.setAttribute("aria-label",item.Name);
      const cover = document.createElement("img");
      cover.alt = "";
      if (item.Art) localArtwork(cover, item.Art);
      else {
        cover.hidden = true;
        const badge=document.createElement("i");
        badge.className="lh-library-badge";
        badge.textContent=item.ID==="favorites" ? "♥" : item.ID==="recent" ? "↶" : "♫";
        badge.setAttribute("aria-hidden","true");
        row.append(badge);
      }
      const name = document.createElement("span");
      name.textContent = item.Name;
      row.append(cover, name);
      row.addEventListener("click", () => visit(item.ID));
      list.append(row);
    }
    root.append(list);
    sidebarKey = key;
    return true;
  }

  function sliderRail(zone) {
    return zone?.querySelector(".progress-bar") || zone?.querySelector(".x-progressBar-progressBarBg") || zone;
  }

  function sliderZone(target) {
    const bar = target?.closest(barSelector);
    if (!bar) return null;
    // Spotify uses the playback-progressbar class inside its volume component too.
    const volume = target.closest(volumeSelector);
    if (volume && bar.contains(volume)) return { element:volume, action:"volume" };
    const progress = target.closest(progressSelector) || target.closest(progressFallback);
    return progress && bar.contains(progress) ? { element:progress, action:"seek" } : null;
  }

  function slider(root, value, label, max, enabled) {
    if (!root) return;
    const native = root.matches(sliderInputSelector) ? root : root.querySelector(sliderInputSelector);
    attr(native, "aria-valuenow", String(Math.round(value)));
    attr(native, "aria-valuemax", String(Math.round(max)));
    attr(native, "aria-valuetext", label);
    attr(native, "aria-disabled", String(!enabled));
    attr(native, "disabled", enabled ? null : "");
    attr(native, "tabindex", enabled ? "0" : "-1");
    if (native instanceof HTMLInputElement && native.type === "range") {
      if (!localRanges.has(native)) localRanges.set(native, native.value);
      attr(native, "min", "0");
      attr(native, "max", String(max));
      attr(native, "step", "any");
      const assigned = Math.max(0, Math.min(max, value));
      if (native.valueAsNumber !== assigned) native.value = String(assigned);
    }
    const rail = sliderRail(root);
    attr(rail, "data-lh-slider", enabled ? "enabled" : "disabled");
    localRails.add(rail);
    const fraction = max > 0 ? Math.max(0, Math.min(1, value / max)) : 0;
    const width = fraction * 100 + "%";
    if (rail.style.getPropertyValue("--lh-slider-percent") !== width) rail.style.setProperty("--lh-slider-percent", width);
  }

  function sliderValue(action, state) {
    const seek = action === "seek";
    if (seek && !state?.current) return 0;
    const drag = sliderDrag?.action === action ? sliderDrag : null;
    const preview = sliderPreview.get(action);
    for (const pending of [drag, preview]) {
      if (pending && (!seek || pending.track === state?.current?.id)) return pending.value;
    }
    return seek ? state?.saved.position || 0 : state?.saved.volume ?? 100;
  }

  function seekLength(state) {
    return state?.duration || state?.current?.duration || 0;
  }

  function canSeek(state) {
    return Boolean(state?.active && !state.loading && seekLength(state) > 0);
  }

  function setSliderValue(action, value, track) {
    const preview = { value, track };
    sliderPreview.set(action, preview);
    bridge.command(action, { value, ...(track && { id:track }) }).finally(() => {
      if (sliderPreview.get(action) === preview) sliderPreview.delete(action);
      schedule();
    });
    schedule();
  }

  function times(bar, position, length) {
    const elapsed = bar.querySelector('[data-testid="playback-position"]');
    const duration = bar.querySelector('[data-testid="playback-duration"]');
    attr(elapsed, "data-lh-clock", bridge.clock(position));
    attr(duration, "data-lh-clock", bridge.clock(length));
  }

  function transportIcon(button, icon) {
    const native = button.querySelector("svg:not(.lh-control-icon svg)");
    let display = button.querySelector(".lh-control-icon");
    if (!display) {
      display = owned("span", "lh-control-icon");
      display.setAttribute("aria-hidden", "true");
    }
    if (native && display.parentElement !== native.parentElement) native.after(display);
    else if (!display.isConnected) button.append(display);
    button.querySelectorAll("svg:not(.lh-control-icon svg)").forEach(svg => attr(svg, "data-lh-native-icon", ""));
    if (display.dataset.icon !== icon) {
      display.dataset.icon = icon;
      display.innerHTML = '<svg viewBox="0 0 16 16" width="16" height="16" fill="currentColor">' + icon + "</svg>";
    }
  }

  function transport() {
    const bar = document.querySelector(barSelector);
    if (!bar) return false;
    const { state } = bridge.snapshot();
    const saved = state?.saved || {};
    const track = state?.current;
    for (const [id, action] of Object.entries(ids)) {
      const button = bar.querySelector('[data-testid="'+id+'"]');
      if (!button || action === "now") continue;
      attr(button, "disabled", null);
      attr(button, "aria-disabled", "false");
      if (action === "toggle") {
        attr(button, "aria-label", state?.loading ? "Loading local track" : state?.playing ? "Pause local playback" : "Play local music");
        transportIcon(button, bridge.playbackIcon(state?.playing));
      }
      if (action === "mute") {
        attr(button, "aria-label", saved.muted ? "Unmute local playback" : "Mute local playback");
        const speaker = '<path d="M1 6h3l4-3v10l-4-3H1z"/>';
        const sound = saved.muted || saved.volume === 0
          ? '<path d="m10 6 4 4m0-4-4 4" stroke="currentColor" stroke-width="1.4" fill="none"/>'
          : '<path d="M10 5.5a3.8 3.8 0 0 1 0 5m2-7a6.6 6.6 0 0 1 0 9" stroke="currentColor" stroke-width="1.25" fill="none"/>';
        transportIcon(button, speaker + sound);
      }
      if (action === "shuffle") attr(button, "aria-checked", String(Boolean(saved.shuffle)));
      if (action === "repeat") attr(button, "aria-checked", String(Boolean(saved.repeat && saved.repeat !== "off")));
    }
    const widget = bar.querySelector('[data-testid="now-playing-widget"],[data-testid="now-playing-widget-v2"]');
    const key = track ? track.id + "/" + (track.art || "") : "empty";
    const description = track ? "Local Now Playing: " + [track.title, track.artist].filter(Boolean).join(" · ") : "Local Now Playing";
    attr(widget,"aria-label",description);
    if (widget && (!widget.querySelector(".lh-widget") || artworkKey !== key)) {
      widget.querySelector(".lh-widget")?.remove();
      widget.querySelector(".lh-quality")?.remove();
      attr(widget, "data-lh-widget", "");
      const now = owned("button", "lh-widget", description);
      now.type = "button";
      const artwork = document.createElement("img");
      artwork.alt = "";
      if (track?.art) localArtwork(artwork, key);
      else artwork.hidden = true;
      const text = document.createElement("span");
      const title = document.createElement("strong");
      title.textContent = track?.title || "Local Music";
      const artist = document.createElement("small");
      artist.textContent = track?.artist || (track ? "Unknown artist" : "Choose a track");
      text.append(title, artist);
      now.append(artwork, text);
      now.addEventListener("click", () => openPanel("now"));
      widget.append(now);
      const quality = bridge.quality(track);
      if (quality) {
        const inspect = owned("button", "lh-quality", "Audio output details: " + quality);
        inspect.type = "button";
        inspect.title = "Open audio output details";
        inspect.textContent = quality;
        inspect.addEventListener("click", () => bridge.publish({panel:"output"}));
        widget.append(inspect);
      }
      artworkKey = key;
    }
    const progress = bar.querySelector(progressSelector) ||
      [...bar.querySelectorAll(progressFallback)].find(element => !element.closest(volumeSelector));
    const volume = bar.querySelector(volumeSelector);
    const position = sliderValue("seek", state);
    const length = seekLength(state);
    const level = sliderValue("volume", state);
    slider(progress, position, bridge.clock(position), length, canSeek(state));
    slider(volume, level, (saved.muted ? "Muted, " : "") + Math.round(level) + "%", 100, true);
    times(bar, position, length);
    return Boolean(bar.querySelector('[data-testid="control-button-playpause"]'));
  }

  function update() {
    scheduled = false;
    if (document.hidden) return;
    const sky = document.querySelector(".starrynight-bg-container");
    if (sky !== starField) {
      starField = sky;
      for (const star of sky?.children || []) {
        const twinkle = /^twinkle([1-4])$/.exec(star.style.animationName);
        if (!twinkle) continue;
        star.dataset.lhTwinkle = twinkle[1];
        star.style.setProperty("animation-name","none","important");
      }
    }
    for (const element of undo.keys()) if (!element.isConnected) undo.delete(element);
    for (const element of localRails) if (!element.isConnected) localRails.delete(element);
    for (const element of localRanges.keys()) if (!element.isConnected) localRanges.delete(element);
    const nextButton = document.querySelector(note)?.closest("button");
    if (nextButton) {
      toggleButton = nextButton;
      toggleButton.setAttribute("aria-pressed", String(active));
    }
    if (!active) {
      document.documentElement.classList.remove("lh-local-mode");
      return;
    }
    document.documentElement.classList.add("lh-local-mode");
    const mounted = sidebar();
    const hostBar = transport();
    const status = bridge.snapshot();
    if (hostBar !== status.hostBar || mounted !== status.hostLibrary) bridge.publish({ hostBar, hostLibrary: mounted });
    const right = document.querySelector(".Root__right-sidebar");
    if (right) {
      attr(right, "data-lh-right", requestedPanel ? "visible" : "hidden");
      let mount = right.querySelector(".lh-right-mount");
      if (requestedPanel && !mount) {
        mount = owned("div", "lh-right-mount");
        right.append(mount);
      }
      if (!requestedPanel) { mount?.remove(); mount = null; }
      if (status.panelMount !== mount || status.rightPanel !== requestedPanel) {
        bridge.publish({ panelMount: mount, rightPanel: requestedPanel });
      }
    }
  }

  function schedule() {
    if (scheduled || document.hidden) return;
    scheduled = true;
    requestAnimationFrame(update);
  }

  function updateVisibility() {
    const preference = localStorage.getItem(decorationsKey);
    const decorationsEnabled = preference ? preference === "on" : !motionPreference?.matches;
    const suspend = document.hidden || !decorationsEnabled;
    if (suspend) {
      for (const animation of document.getAnimations?.() || []) {
        if (animation.playState === "running" && animation.effect?.target?.closest?.(decorativeEffects)) {
          animation.pause();
          pausedDecorations.add(animation);
        }
      }
    } else {
      for (const animation of pausedDecorations) {
        if (animation.playState === "paused" && animation.effect?.target?.isConnected) animation.play();
      }
      pausedDecorations.clear();
    }
    document.documentElement.classList.toggle("lh-visual-hidden",suspend);
    if (bridge.snapshot().decorationsEnabled !== decorationsEnabled) bridge.publish({decorationsEnabled});
    schedule();
  }

  function setDecorationsEnabled(enabled) {
    localStorage.setItem(decorationsKey, enabled ? "on" : "off");
    updateVisibility();
  }

  function perform(action) {
    const { state, library } = bridge.snapshot();
    const saved = state?.saved || {};
    if (action === "toggle" && !state?.current) {
      const [first, ...others] = library.tracks || [];
      if (first) bridge.playPause(() => bridge.command("play", { id: first.id, queue: others.map(track => track.id), context:"all" }));
    } else if (action === "toggle") {
      bridge.playPause();
    } else if (action === "shuffle") bridge.command(action, { flag: !saved.shuffle });
    else if (action === "repeat") bridge.command(action, { text: bridge.nextRepeat(saved.repeat) });
    else if (action === "mute") bridge.command(action, { flag: !saved.muted });
    else if (action === "fullscreen") fullscreen();
    else if (action === "mini") openMini();
    else if (["queue", "now", "lyrics"].includes(action)) openPanel(action);
    else bridge.command(action);
  }

  function swallow(event) { event.preventDefault(); event.stopImmediatePropagation(); }

  function captureClick(event) {
    if (forwarding) return;
    if (!(event.target instanceof Element)) return;
    const button = event.target.closest("button");
    if (button && (button === toggleButton || button.querySelector(note))) {
      swallow(event);
      changeMode(!active);
      return;
    }
    if (!active) return;
    if (button?.closest("#global-nav-bar") && (button.getAttribute("aria-label") === "Home" || button.classList.contains("main-globalNav-homeButton"))) {
      swallow(event); clearSearch(); visit("home"); return;
    }
    if (button?.closest(".main-yourLibraryX-libraryContainer") && /^(Create|Add playlist)/i.test(button.getAttribute("aria-label") || button.textContent.trim())) {
      swallow(event);
      Spicetify.showNotification("Create a folder in Music / Spotify to add a playlist.");
      return;
    }
    const bar = event.target.closest(barSelector);
    if (!bar || event.target.closest(".lh-widget,.lh-quality")) return;
    const action = ids[button?.dataset.testid];
    if (action) {
      swallow(event); perform(action);
    } else {
      // Suppress Spotify's own click-driven slider and catalogue actions.
      swallow(event);
    }
  }

  function clearSearch() {
    const input = document.querySelector(searchSelector);
    if (input) input.value = "";
  }

  function input(event) {
    if (!active || !(event.target instanceof HTMLInputElement)) return;
    const zone = event.target.type === "range" ? sliderZone(event.target) : null;
    if (zone) {
      swallow(event);
      const state = bridge.snapshot().state;
      const value = event.target.valueAsNumber;
      if (!Number.isFinite(value)) return;
      if (zone.action === "volume") setSliderValue("volume", value);
      else if (canSeek(state)) setSliderValue("seek", value, state.current.id);
    } else if (event.target.matches(searchSelector)) {
      event.stopImmediatePropagation();
      if (lastSearch?.element !== event.target) lastSearch = { element:event.target, value:"" };
      visit(event.target.value ? "search" : "home", event.target.value);
    } else if (event.target.closest(".main-yourLibraryX-libraryContainer") && event.target.type === "search") {
      const root = document.querySelector(librarySelector);
      if (!root) return;
      event.stopImmediatePropagation();
      root.dataset.lhFilter = event.target.value.toLowerCase();
      schedule();
    }
  }

  function pointerDown(event) {
    if (!active || event.button !== 0 || !(event.target instanceof Element)) return;
    if (event.target.closest("button")) return;
    const zone = sliderZone(event.target);
    if (!zone || sliderDrag) return;
    const state = bridge.snapshot().state;
    const { action, element } = zone;
    if (action === "seek" && !canSeek(state)) return;
    const rail = sliderRail(element);
    const rect = rail.getBoundingClientRect();
    if (!rect.width) return;
    swallow(event);
    element.querySelector(sliderInputSelector)?.focus({ preventScroll: true });
    try { rail.setPointerCapture?.(event.pointerId); } catch { /* The document still tracks the pointer. */ }
    sliderDrag = { pointer:event.pointerId, rect, action, value:0,
      max:action === "volume" ? 100 : seekLength(state), track:action === "seek" ? state.current.id : undefined };
    move(event);
  }

  function move(event) {
    if (!sliderDrag || event.pointerId !== sliderDrag.pointer) {
      if (active && event.target instanceof Element && sliderZone(event.target)?.action === "seek") {
        event.stopImmediatePropagation();
      }
      return;
    }
    swallow(event);
    const {rect,max,action} = sliderDrag;
    const value = Math.max(0, Math.min(1,(event.clientX - rect.left) / rect.width)) * max;
    sliderDrag.value = action === "volume" ? Math.round(value) : value;
    schedule();
  }

  function pointerEnd(event) {
    if (!sliderDrag || event.pointerId !== sliderDrag.pointer) return;
    if (event.type === "pointerup") move(event);
    const { action, value, track } = sliderDrag;
    sliderDrag = null;
    if (event.type === "pointerup" && active) {
      swallow(event);
      const state = bridge.snapshot().state;
      if (action === "volume" || (canSeek(state) && state.current.id === track)) setSliderValue(action, value, track);
    }
    schedule();
  }

  function keys(event) {
    if (!active || !(event.target instanceof Element)) return;
    if (event.target.matches(searchSelector) && ["Enter","Escape"].includes(event.key)) {
      swallow(event);
      if (event.key === "Escape") { clearSearch(); visit("home"); }
      return;
    }
    const focus = event.target.closest(sliderInputSelector);
    if (event.target.closest("input,textarea,button,[contenteditable=true]") && !focus) return;
    if (event.key === " " && !focus) {
      swallow(event); perform("toggle"); return;
    }
    const zone = sliderZone(focus);
    const state = bridge.snapshot().state;
    const amount = { ArrowLeft:-5, ArrowDown:-5, ArrowRight:5, ArrowUp:5, PageUp:10, PageDown:-10 }[event.key];
    if (!zone || (amount === undefined && !["Home","End"].includes(event.key))) return;
    swallow(event);
    const { action } = zone;
    if (action === "seek" && !canSeek(state)) return;
    const max = action === "volume" ? 100 : seekLength(state);
    const value = event.key === "Home" ? 0 : event.key === "End" ? max : sliderValue(action,state) + amount;
    setSliderValue(action, Math.max(0,Math.min(max,value)), action === "seek" ? state.current.id : undefined);
  }

  function panelContent(kind) {
    const React = Spicetify.React;
    const h = React.createElement;
    const { state, library } = React.useSyncExternalStore(bridge.subscribe, kind === "lyrics" ? bridge.snapshot : bridge.libraryView);
    const track = state?.current;
    const saved = state?.saved || {};
    const [art, setArt] = React.useState("");
    const [localLyrics, setLocalLyrics] = React.useState(null);
    const [retryLyrics, retry] = React.useReducer(value=>value+1,0);
    const [queueLimit, setQueueLimit] = React.useState(80);
    const artwork = track?.art ? track.id+"/"+track.art : "";
    React.useEffect(() => {
      let cancelled = false;
      let source;
      setArt("");
      if (artwork && kind === "now") bridge.readArtwork(artwork).then(url => {
        if (cancelled) URL.revokeObjectURL(url);
        else { source=url; setArt(url); }
      }).catch(() => {});
      return () => { cancelled=true; if (source) URL.revokeObjectURL(source); };
    }, [artwork,kind]);
    React.useEffect(() => {
      const request = new AbortController();
      setLocalLyrics(null);
      if (track?.id && kind === "lyrics") bridge.readLyrics(track.id, request.signal).then(result => {
        if (!request.signal.aborted) setLocalLyrics({id:track.id,...result});
      }).catch(error => {
        if (!request.signal.aborted) setLocalLyrics({id:track.id,error:error.message});
      });
      return () => request.abort();
    }, [kind,track?.id,retryLyrics]);
    const byID = React.useMemo(() => kind === "queue"
      ? new Map((library.tracks || []).map(item => [item.id,item])) : null,[kind,library.tracks]);
    const button = (text, action, fields, key) => h("button",{key,type:"button",onClick:() => bridge.command(action,fields)},text);
    if (kind === "queue") {
      const queue = saved.queue || [];
      return h("div",{className:"lh-panel-content"},
        track && h("p",null,"Now playing · "+track.title),
        !queue.length && h("p",null,"The local queue is empty."),
        h("ol",{className:"lh-panel-queue"},...queue.slice(0,queueLimit).map((id,index) =>
          h("li",{key:id+"/"+index},
            button(byID.get(id)?.title || "Unavailable track","play-queued",{id,index},"play"),
            index > 0 && button("Move up","reorder",{id,index,value:-1},"up"),
            index < saved.queue.length-1 && button("Move down","reorder",{id,index,value:1},"down"),
            button("Remove","remove",{id,index},"remove")))),
        queue.length > queueLimit && h("button",{type:"button",onClick:()=>setQueueLimit(limit=>limit+80)},"Show more tracks"));
    }
    if (!track) return h("p",{className:"lh-panel-content"},"Choose a local track.");
    const lyrics = (localLyrics?.id === track.id && localLyrics.text) ||
      track.tags?.syncedlyrics || track.tags?.lyrics || track.tags?.unsyncedlyrics;
    if (kind === "lyrics") {
      if (!lyrics && localLyrics?.id !== track.id) return h("p",{className:"lh-panel-content",role:"status"},"Searching for lyrics…");
      if (!lyrics && localLyrics.error !== "404 page not found") return h("div",{className:"lh-panel-content"},
        h("p",{role:"status"},"Lyrics provider unavailable."),h("button",{onClick:retry},"Retry"));
      return h(React.Fragment,null,h(LocalLyrics,{lyrics,position:saved.position,track:track.id}),
        localLyrics?.source && h("small",{className:"lh-panel-content"},"Lyrics from "+localLyrics.source));
    }
    return h("div",{className:"lh-panel-content"},
      art && h("img",{className:"lh-panel-art",src:art,alt:""}),
      h("h2",null,track.title), h("p",null,[track.artist,track.album].filter(Boolean).join(" · ")),
      h("p",null,library.playlists?.find(item=>item.ID===track.folder)?.Name),
      lyrics && h("p",null,lyrics.split(/\r?\n/).map(line=>line.replace(/\[[^\]]*\]/g,"").trim()).filter(Boolean).slice(0,2).join(" · ")),
      button(saved.favorites?.[track.id] ? "Remove from Liked Songs" : "Save to Liked Songs","favorite",{id:track.id,flag:!saved.favorites?.[track.id]}),
      h("button",{type:"button",onClick:() => bridge.publish({panel:"output"})},"Audio Output"),
      h("button",{type:"button",onClick:() => openPanel("lyrics")},"Lyrics"));
  }

  function LocalLyrics({lyrics,position,track}) {
    const React=Spicetify.React, h=React.createElement;
    const current=React.useRef(null);
    const lines=React.useMemo(() => (lyrics || "").split(/\r?\n/).flatMap(line => {
      const times=[...line.matchAll(/\[(\d+):(\d+(?:[.:]\d+)?)\]/g)];
      const text=line.replace(/\[\d+:\d+(?:[.:]\d+)?\]/g,"").trim();
      return times.map(match => ({time:Number(match[1])*60+Number(match[2].replace(":",".")),text}));
    }).sort((a,b)=>a.time-b.time), [lyrics]);
    const index=lines.findLastIndex(line=>line.time<=(position || 0));
    React.useEffect(()=>{ current.current?.scrollIntoView({block:"nearest"}); },[index,track]);
    return h("div",{className:"lh-panel-content"},lines.length ? lines.map((line,i) =>
      h("button",{key:i,ref:i===index ? current : undefined,"aria-current":i===index ? "true" : undefined,
        className:"lh-lyric",onClick:()=>bridge.command("seek",{value:line.time,id:track})},line.text || "♪"))
      : h("p",{className:"lh-plain-lyrics"}, lyrics || "Lyrics are unavailable for this file."));
  }

  function openPanel(kind) {
    requestedPanel = kind === requestedPanel ? "" : kind;
    const button = document.querySelector(barSelector+' [data-testid="control-button-queue"]');
    const right = document.querySelector(".Root__right-sidebar");
    if (requestedPanel && !right && button) {
      forwarding = true;
      try { button.click(); } finally { forwarding = false; }
    } else if (!requestedPanel && button?.getAttribute("aria-pressed") === "true") {
      forwarding = true;
      try { button.click(); } finally { forwarding = false; }
    }
    if (!requestedPanel) bridge.publish({ panelMount:null,rightPanel:"",panel:"" });
    schedule();
    const requested = requestedPanel;
    if (requested) setTimeout(() => {
      if (active && requestedPanel === requested && !bridge.snapshot().panelMount) bridge.publish({ panel:requested });
    }, 850);
  }

  function LocalPanel({ kind }) {
    const React = Spicetify.React;
    const labels = { now:"Now Playing", queue:"Queue", lyrics:"Lyrics" };
    return React.createElement(React.Fragment, null,
      React.createElement("header",{className:"lh-right-heading"},
        React.createElement("strong",null,labels[kind]),
        React.createElement("button",{type:"button","aria-label":"Close "+labels[kind],onClick:()=>openPanel(kind)},"×")),
      React.createElement(PanelBody,{kind,key:kind}));
  }

  function PanelBody({ kind }) { return panelContent(kind); }

  let mini;
  function closeMini() {
    if (!mini) return;
    const current = mini;
    mini = null;
    current.close();
  }

  let openingMini = false;
  async function openMini() {
    if (mini) { closeMini(); return; }
    if (openingMini) return;
    openingMini = true;
    const pip = window.documentPictureInPicture;
    let host;
    if (pip?.requestWindow) {
      try { host = await pip.requestWindow({width:344,height:404}); } catch {}
    }
    openingMini = false;
    if (!active) { host?.close(); return; }
    const doc = host?.document || document;
    const root = doc.createElement("section");
    root.setAttribute("aria-label","Local mini-player");
    const accent = getComputedStyle(document.body).getPropertyValue("--spice-button").trim() || "#dbe8f6";
    root.style.cssText = "position:relative;display:grid;gap:8px;padding:14px;background:#111b29;color:#f5f7fa;font:14px system-ui;border-radius:12px;box-sizing:border-box;color-scheme:dark";
    root.style.setProperty("--lh-mini-accent", accent);
    root.dataset.lhMini = "";
    if (!host) root.style.cssText += ";position:fixed;bottom:92px;right:18px;z-index:10000;width:min(350px,calc(100% - 36px));box-shadow:0 6px 30px #0009";
    else { doc.body.style.margin="0"; doc.body.style.background="#111b29"; doc.title="Local Music mini-player"; }
    const cover=doc.createElement("img"), title=doc.createElement("h3"), artist=doc.createElement("p"), clock=doc.createElement("output");
    const quality = doc.createElement("small");
    cover.alt=""; cover.style.cssText="width:min(48vw,156px);aspect-ratio:1;object-fit:cover;border-radius:8px;justify-self:center";
    title.style.cssText="margin:0;white-space:nowrap;text-overflow:ellipsis;overflow:hidden";
    artist.style.cssText="margin:0;color:#c1cfdf;white-space:nowrap;text-overflow:ellipsis;overflow:hidden";
    quality.style.color="#c1cfdf";
    clock.style.cssText="justify-self:end;font-size:11px;color:#c1cfdf";
    const buttons=doc.createElement("div");
    buttons.style.cssText="display:flex;align-items:center;justify-content:center;gap:12px";
    const icons = {
      Previous:"M3 3h2v10H3zm3 5 7-5v10z", Next:"M11 3h2v10h-2zM3 3l7 5-7 5z",
      Play:"M4 2l10 6-10 6z", Pause:"M4 2h3v12H4zm5 0h3v12H9z",
      Close:"m4 3 4 4 4-4 1 1-4 4 4 4-1 1-4-4-4 4-1-1 4-4-4-4z"
    };
    function changeIcon(node, label) {
      if (node.title === label) return;
      node.title = label;
      node.setAttribute("aria-label",label);
      node.innerHTML = '<svg aria-hidden="true" viewBox="0 0 16 16" width="16" height="16" fill="currentColor"><path d="'+icons[label]+'"/></svg>';
    }
    function button(label,handler,container=buttons) {
      const node=doc.createElement("button");
      node.type="button"; node.onclick=handler;
      node.style.cssText="display:grid;place-items:center;border:0;border-radius:50%;width:34px;height:34px;background:#ffffff16;color:inherit;cursor:pointer";
      changeIcon(node,label);
      container.append(node); return node;
    }
    button("Previous",()=>perform("previous"));
    const play=button("Play",()=>perform("toggle"));
    play.style.cssText += ";width:42px;height:42px;background:var(--lh-mini-accent);color:#111b29";
    button("Next",()=>perform("next"));
    button("Close",closeMini,root).style.cssText += ";position:absolute;right:9px;top:9px;width:28px;height:28px";
    function range(label,step,command) {
      const field=doc.createElement("input");
      Object.assign(field,{type:"range",min:"0",step});
      field.style.cssText="width:100%;height:4px;margin:6px 0;accent-color:var(--lh-mini-accent)";
      field.setAttribute("aria-label",label);
      field.onpointerdown=()=>{field.dataset.dragging="";};
      field.onpointerup=field.onpointercancel=()=>{delete field.dataset.dragging;};
      field.onchange=()=>bridge.command(command,{value:Number(field.value)});
      return field;
    }
    const seek=range("Local mini-player position","0.1","seek");
    const volume=range("Local mini-player volume","1","volume"); volume.max="100";
    const volumeLabel=doc.createElement("label");
    volumeLabel.style.cssText="display:flex;align-items:center;gap:8px;font-size:11px;color:#c1cfdf";
    volumeLabel.append("Volume",volume);
    root.append(cover,title,artist,quality,buttons,seek,clock,volumeLabel);
    doc.body.append(root);
    let artKey="";
    function refresh() {
      const {state}=bridge.snapshot(), track=state?.current;
      title.textContent=track?.title || "Local Music";
      artist.textContent=track?.artist || "";
      quality.textContent=bridge.quality(track);
      changeIcon(play,state?.playing ? "Pause" : "Play");
      play.disabled=Boolean(state?.loading);
      seek.max=String(seekLength(state));
      seek.disabled=!canSeek(state);
      if (!("dragging" in seek.dataset)) seek.value=String(state?.saved.position || 0);
      if (!("dragging" in volume.dataset)) volume.value=String(state?.saved.volume ?? 100);
      clock.textContent=bridge.clock(state?.saved.position)+" / "+bridge.clock(seekLength(state));
      const key=track?.art ? track.id+"/"+track.art : "";
      if (key!==artKey) { artKey=key; cover.removeAttribute("src"); localArtwork(cover,key); }
      cover.hidden=!key;
    }
    const unsubscribe=bridge.subscribe(refresh);
    const reportMiniVisibility = () => bridge.publish({miniVisible:!!host && !doc.hidden});
    mini={close(){
      unsubscribe();
      doc.removeEventListener("visibilitychange",reportMiniVisibility);
      bridge.publish({miniVisible:false});
      root.remove();
      if(host && !host.closed) host.close();
    }};
    if (host) {
      doc.addEventListener("visibilitychange",reportMiniVisibility);
      reportMiniVisibility();
    }
    host?.addEventListener("pagehide",closeMini,{once:true});
    refresh();
  }

  function fullscreen() {
    const previous = document.querySelector("dialog[data-lh-fullscreen]");
    if (previous?.open) { previous.close(); return; }
    const dialog = owned("dialog","lh-fullscreen","Local full-screen playback");
    dialog.dataset.lhFullscreen = "";
    const cover = document.createElement("img"), heading = document.createElement("h1"), artist = document.createElement("p");
    const actions = document.createElement("div");
    let playButton;
    for (const [label, action] of [["Previous","previous"],["Play / Pause","toggle"],["Next","next"]]) {
      const button=document.createElement("button");
      if (action === "toggle") playButton = button;
      button.textContent=label;
      button.addEventListener("click",()=>perform(action));
      actions.append(button);
    }
    const close=document.createElement("button");
    const seek=document.createElement("input");
    seek.type="range"; seek.min="0"; seek.step="0.1";
    seek.setAttribute("aria-label","Local playback position");
    seek.addEventListener("change",()=>bridge.command("seek",{value:Number(seek.value)}));
    close.textContent="Exit full screen";
    close.addEventListener("click",()=>dialog.close());
    actions.append(close);
    dialog.append(cover,heading,artist,actions,seek);
    document.body.append(dialog);
    let key="";
    function refresh() {
      const state=bridge.snapshot().state;
      const track=state?.current;
      heading.textContent=track?.title || "Local Music";
      artist.textContent=track?.artist || "";
      playButton.textContent=state?.playing ? "Pause" : "Play";
      playButton.disabled=Boolean(state?.loading || bridge.snapshot().transportPending);
      const art=track?.art ? track.id+"/"+track.art : "";
      if (art !== key) { key=art; cover.removeAttribute("src"); localArtwork(cover,art); }
      cover.hidden=!art;
      seek.max=String(track?.duration||0);
      seek.disabled=!state?.active || !track?.duration;
      if (document.activeElement!==seek) seek.value=String(state?.saved.position || 0);
    }
    const unsubscribe=bridge.subscribe(refresh);
    dialog.addEventListener("close",()=>{ unsubscribe(); dialog.remove(); },{once:true});
    refresh();
    dialog.showModal();
  }

  function init() {
    history = Spicetify.Platform?.History;
    if (!history) { setTimeout(init,250); return; }
    const runtimeStyle = document.createElement("style");
    // The route's stylesheet is loaded lazily. Only shell-level selectors
    // needed before that route mounts are defined here.
    runtimeStyle.textContent =
      ".lh-local-mode .main-yourLibraryX-libraryRootlist>:not(.lh-library-items):not(.main-yourLibraryX-rootListHeader){display:none!important}\n" +
      ".lh-local-mode [data-lh-native-icon]{display:none!important}.lh-control-icon{display:inline-flex;align-items:center;justify-content:center}\n" +
      "__STARRY_NIGHT_LAYOUT__";
    document.head.append(runtimeStyle);
    document.addEventListener("click",captureClick,true);
    document.addEventListener("input",input,true);
    document.addEventListener("keydown",keys,true);
    document.addEventListener("submit",event=>{ if (active && event.target.closest("#global-nav-bar")) swallow(event); },true);
    document.addEventListener("pointerdown",pointerDown,true);
    document.addEventListener("pointermove",move,true);
    document.addEventListener("pointerup",pointerEnd,true);
    document.addEventListener("pointercancel",pointerEnd,true);
    document.addEventListener("lostpointercapture",pointerEnd,true);
    for (const eventType of ["pointerover","mouseover"]) {
      document.addEventListener(eventType,event => {
        if (active && event.target instanceof Element && sliderZone(event.target)?.action === "seek") {
          // The host tooltip tracks the catalogue timeline even while Local Mode owns the rail.
          event.stopImmediatePropagation();
        }
      },true);
    }
    document.addEventListener("visibilitychange",updateVisibility);
    motionPreference?.addEventListener?.("change", updateVisibility);
    window.addEventListener("blur",() => {
      if (!sliderDrag) return;
      sliderDrag = null;
      schedule();
    });
    for (const eventType of ["mousedown", "mouseup", "wheel", "dragstart"]) {
      document.addEventListener(eventType,event => {
        if (active && event.target instanceof Element && sliderZone(event.target)) swallow(event);
      }, { capture:true, passive:false });
    }
    history.listen?.(change => {
      const location = change.location || change;
      if (switching) return;
      if (!active && location.pathname === route) changeMode(true);
      else if (active && location.pathname !== route) changeMode(false);
      else if (active && location.state?.localView && location.state.localView !== localView) {
        closeMenu?.(false);
        localView = location.state.localView;
        clearSearch();
        bridge.publish({view:localView,query:"",panel:""});
      }
    });
    const synchronizeSpotify = async () => {
      if (!bridge.spotifyPlaying(Spicetify.Player)) return;
      if (!active) {
        if (bridge.snapshot().state?.active) bridge.command("stop");
        return;
      }
      try { await bridge.pauseSpotify(); }
      catch {
        await bridge.command("pause");
        Spicetify.showNotification("Spotify catalogue playback is active. Local audio was paused.", true);
      }
    };
    Spicetify.Player?.addEventListener?.("onplaypause", synchronizeSpotify);
    Spicetify.Player?.addEventListener?.("songchange", synchronizeSpotify);
    bridge.subscribe(schedule);
    const hostSelectors = barSelector + ",#global-nav-bar," + librarySelector + ",.Root__right-sidebar,.starrynight-bg-container";
    new MutationObserver(records => {
      if (scheduled || document.hidden) return;
      for (const {target,addedNodes,removedNodes} of records) {
        if (target instanceof Element && target.closest(hostSelectors) ||
            [...addedNodes,...removedNodes].some(node => node instanceof Element &&
              (node.matches(hostSelectors) || node.querySelector(hostSelectors)))) {
          schedule();
          break;
        }
      }
    }).observe(document.body,{ childList:true, subtree:true });
    window.LocalHiFiShell = Object.freeze({ visit, openPanel, changeMode, LocalPanel, showMenu, showQuickAccess, setDecorationsEnabled });
    if (localStorage.getItem(modeKey) === "local" || history.location.pathname === route) changeMode(true);
    updateVisibility();
  }

  init();
})();
