const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const {setImmediate: nextTurn} = require("node:timers/promises");
const {test} = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");

const source = readFileSync(join(__dirname, "../client/boot.js"), "utf8");
const shell = readFileSync(join(__dirname, "../client/shell.js"), "utf8");
const client = readFileSync(join(__dirname, "../client/index.js"), "utf8");
const response = value => ({ok:true, json:async () => value});
const track = {id:"test-track"};
const library = {version:1, tracks:[track], playlists:[]};
const state = (playing, libraryVersion = 1) => ({session:"test", libraryVersion, active:true, playing, current:track});

function deferred() {
  let resolve;
  const promise = new Promise(complete => { resolve = complete; });
  return {promise, resolve};
}

function setup() {
  const timers = [];
  const requests = [];
  const window = {addEventListener() {}};
  vm.runInNewContext(source, {
    window, AbortSignal, URLSearchParams,
    document:{hidden:false,addEventListener(){}},
    clearTimeout() {},
    Spicetify:{Player:{}},
    setTimeout: callback => timers.push(callback),
    fetch: (url, options) => {
      const request = deferred();
      requests.push({...request, path:url.split("/v1/")[1], body:options.body && JSON.parse(options.body)});
      return request.promise;
    }
  });
  window.LocalHiFi.publish({local:true});
  return {bridge:window.LocalHiFi, timers, requests};
}

async function initialize(requests) {
  requests.shift().resolve(response(state(false)));
  await nextTurn();
  requests.shift().resolve(response(library));
  await nextTurn();
}

test("batch metadata sends only filled fields and retries only failed tracks", async () => {
  const created = [];
  const calls = [];
  let failing = true;
  vm.runInNewContext(client + "\neditTrackMetadata(bridge, selection);", {
    Spicetify:{React:{}}, IntersectionObserver:class {},
    document:{createElement(tag) {
      const element = {tag, children:[], setAttribute() {}, addEventListener() {}, showModal() {},
        close() { this.closed = true; }, append(...children) { this.children.push(...children); }};
      created.push(element);
      return element;
    }, querySelector:() => ({append() {}})},
    selection:[{id:"first"},{id:"second"}], bridge:{editMetadata:async (id, fields) => {
      calls.push([id, JSON.parse(JSON.stringify(fields))]);
      if (id === "second" && failing) throw Error("file changed");
    }}
  });
  const form = created.find(item => item.tag === "form");
  const genre = form.children.find(item => item.tag === "label" && item.textContent === "Genre");
  genre.children[0].value = "Jazz";
  await form.onsubmit({preventDefault() {}});
  assert.deepEqual(calls, [["first",{genre:"Jazz"}],["second",{genre:"Jazz"}]]);
  assert.match(created.find(item => item.tag === "p").textContent, /1 saved\. 1 failed/);
  failing = false;
  await form.onsubmit({preventDefault() {}});
  assert.deepEqual(calls.at(-1), ["second",{genre:"Jazz"}]);
  assert.equal(calls.length, 3);
  assert.equal(created.find(item => item.tag === "dialog").closed, true);
});

test("decorative animation preference persists and only resumes while visible", () => {
  const settings = new Map();
  const events = new Map();
  const state = {};
  let suspended = false;
  let motionChange;
  const motion = {matches:true, addEventListener:(_name, callback) => { motionChange = callback; }};
  const animation = {
    playState:"running",
    effect:{target:{closest:() => true, isConnected:true}},
    play() { this.playState = "running"; },
    pause() { this.playState = "paused"; }
  };
  const document = {
    hidden:false,
    documentElement:{classList:{toggle:(_name, value) => { suspended = value; }}},
    createElement:() => ({}),
    head:{append() {}},
    addEventListener:(name, callback) => events.set(name,callback),
    getAnimations:() => [animation]
  };
  const window = {
    addEventListener() {}, matchMedia:() => motion,
    LocalHiFi:{subscribe() {}, snapshot:() => state, publish:change => Object.assign(state,change)}
  };
  vm.runInNewContext(shell, {
    window, document, requestAnimationFrame() {},
    localStorage:{getItem:key => settings.get(key), setItem:(key, value) => settings.set(key,value)},
    Spicetify:{Platform:{History:{location:{pathname:"/"}}}},
    MutationObserver:class { observe() {} }
  });
  assert.equal(state.decorationsEnabled, false);
  assert.equal(suspended, true);
  assert.equal(animation.playState, "paused");

  window.LocalHiFiShell.setDecorationsEnabled(true);
  assert.equal(settings.get("local-hifi:decorative-animations"), "on");
  assert.equal(state.decorationsEnabled, true);
  assert.equal(animation.playState, "running");
  document.hidden = true;
  events.get("visibilitychange")();
  assert.equal(suspended, true);
  assert.equal(animation.playState, "paused");

  window.LocalHiFiShell.setDecorationsEnabled(false);
  document.hidden = false;
  motion.matches = false;
  motionChange();
  assert.equal(settings.get("local-hifi:decorative-animations"), "off");
  assert.equal(state.decorationsEnabled, false);
  assert.equal(suspended, true);
  assert.equal(animation.playState, "paused");
});

test("a stale state poll cannot overwrite a completed Play/Pause command", async () => {
  const {bridge, timers, requests} = setup();
  await initialize(requests);
  timers.shift()();
  const stale = requests.shift();
  const toggled = bridge.playPause();
  await nextTurn();
  const toggle = requests.shift();
  assert.deepEqual(toggle.body, {action:"toggle"});
  toggle.resolve(response(state(true)));
  await toggled;
  stale.resolve(response(state(false)));
  await nextTurn();
  assert.equal(bridge.snapshot().state.playing, true);
});

test("a poll that fires during pending commands waits to sample again", async () => {
  const {bridge, timers, requests} = setup();
  await initialize(requests);
  const first = bridge.command("next");
  const second = bridge.command("pause");
  await nextTurn();
  const next = requests.shift();
  assert.equal(next.body.action, "next");
  await timers.shift()();
  assert.equal(requests.length, 0);
  next.resolve(response(state(true)));
  await first;
  await nextTurn();
  const pause = requests.shift();
  assert.equal(pause.body.action, "pause");
  pause.resolve(response(state(false)));
  await second;
  timers.shift()();
  const poll = requests.shift();
  assert.equal(poll.path, "state");
  poll.resolve(response(state(false)));
  assert.equal(bridge.snapshot().state.playing, false);
});

test("late library JSON cannot overwrite a newer command's state", async () => {
  const {bridge, timers, requests} = setup();
  await initialize(requests);
  timers.shift()();
  requests.shift().resolve(response(state(false, 2)));
  await nextTurn();
  const body = deferred();
  requests.shift().resolve({ok:true, status:200, json:() => body.promise});
  await nextTurn();
  const toggle = bridge.playPause();
  await nextTurn();
  requests.shift().resolve(response(state(true, 2)));
  await toggle;
  body.resolve({...library, version:2});
  await nextTurn();
  assert.equal(bridge.snapshot().state.playing, true);
  assert.equal(bridge.snapshot().library.version, 1);
});

test("compact polls keep library views stable while updating the playback clock", async () => {
  const {bridge,timers,requests} = setup();
  bridge.publish({hostBar:true});
  const initial = {...state(false),revision:2,phase:"paused",saved:{position:10,queue:["next"],favorites:{[track.id]:true},
    collectionFavorites:{"artist:Fixture":true}}};
  requests.shift().resolve(response(initial));
  await nextTurn();
  requests.shift().resolve(response(library));
  await nextTurn();
  const view = bridge.libraryView();
  timers.shift()();
  const poll = requests.shift();
  assert.equal(poll.path,"state?session=test&revision=2&library=1");
  poll.resolve(response({...initial,compact:true,current:null,saved:{position:11,queue:null,favorites:null}}));
  await nextTurn();
  assert.equal(bridge.snapshot().state.saved.position,11);
  assert.deepEqual(bridge.snapshot().state.saved.queue,["next"]);
  assert.equal(bridge.snapshot().state.saved.collectionFavorites["artist:Fixture"],true);
  assert.equal(bridge.snapshot().state.current,track);
  assert.equal(bridge.libraryView(),view);
});

test("collection duration and track position use independent formats", () => {
  const {bridge} = setup();
  for (const [seconds, formatted] of [
    [0,"0 sec"], [53,"53 sec"], [60,"1 min"], [3*60+59,"3 min"],
    [3600,"1 hr"], [646*60+1,"10 hr 46 min"],
    [1130*60+22,"18 hr 50 min"], [1776*60+24,"29 hr 36 min"]
  ]) {
    assert.equal(bridge.collectionDuration(seconds), formatted);
  }
  assert.equal(bridge.clock(225), "3:45");
  assert.notEqual(bridge.playbackIcon(true), bridge.playbackIcon(false));
});

test("the artwork cache preference accepts only supported bounds", () => {
  const {bridge} = setup();
  assert.equal(bridge.snapshot().artworkCache, 1);
  bridge.setArtworkCache(0);
  assert.equal(bridge.snapshot().artworkCache, 0);
  bridge.setArtworkCache(10);
  assert.equal(bridge.snapshot().artworkCache, 0);
  bridge.setArtworkCache(2);
  assert.equal(bridge.snapshot().artworkCache, 2);
});

async function setupSliders() {
  class Element {
    constructor(selectors, parent) {
      Object.assign(this, {selectors, parent});
      this.children = [];
      parent?.children.push(this);
    }
    closest(selector) {
      return this.matches(selector) ? this : this.parent?.closest(selector) ?? null;
    }
    matches(selector) { return selector.split(",").some(key => this.selectors.includes(key.trim())); }
    querySelector(selector) {
      for (const child of this.children) {
        const match = child.matches(selector) ? child : child.querySelector(selector);
        if (match) return match;
      }
      return null;
    }
    contains(element) { return element === this || !!element.parent && this.contains(element.parent); }
    getBoundingClientRect() { return {left:10,width:100}; }
    focus() {}
  }
  class HTMLInputElement extends Element {
    constructor(parent) {
      super(['input[type="range"]', 'input'],parent);
      this.type = "range";
    }
  }
  const bar = new Element(['[data-testid="now-playing-bar"]']);
  const volume = new Element(['.playback-progressbar'],new Element(['[data-testid="volume-bar"]'],bar));
  const seek = new Element(['.playback-progressbar','[data-testid="playback-progressbar"]'],bar);
  const inputs = {seek:new HTMLInputElement(seek),volume:new HTMLInputElement(volume)};
  for (const wrapper of [volume,seek]) new Element([".progress-bar"],wrapper);
  const callbacks = new Map();
  const commands = [];
  const status = {state:{saved:{volume:40,position:80}, current:{id:"first",duration:110}, active:true,duration:100}};
  const bridge = {
    command: (action, fields) => { commands.push({action,...fields}); return new Promise(() => {}); },
    snapshot: () => status, publish: change => Object.assign(status,change),
    subscribe() {}, pauseSpotify() {}
  };
  const window = {LocalHiFi:bridge, addEventListener() {}};
  vm.runInNewContext(readFileSync(join(__dirname,"../client/shell.js"),"utf8"), {
    window, Element, HTMLInputElement,
    document:{createElement:()=>({}),head:{append(){}},querySelector:()=>null,documentElement:{classList:{toggle(){}}},
      addEventListener:(event,callback)=>callbacks.set(event,callback)},
    Spicetify:{Platform:{History:{location:{pathname:"/local-hifi"}}}},
    localStorage:{getItem:()=>null,setItem(){}},
    MutationObserver:class { observe() {} },
    requestAnimationFrame() {}
  });
  await window.LocalHiFiShell.changeMode(true);
  function emit(type, action, fields) {
    const target = inputs[action];
    if (fields.value !== undefined) target.valueAsNumber = fields.value;
    callbacks.get(type)({type, target, button:0, pointerId:1,
      preventDefault(){}, stopImmediatePropagation(){}, ...fields});
  }
  return {commands, status, emit};
}

test("keyboard volume steps accumulate while previous requests are pending", async () => {
  const {commands, emit} = await setupSliders();
  emit("keydown","volume",{key:"ArrowRight"});
  emit("keydown","volume",{key:"ArrowRight"});
  assert.deepEqual(commands, [{action:"volume",value:45},{action:"volume",value:50}]);
});

test("seek uses release coordinates and refuses a drag started on a different track", async () => {
  const {commands, status, emit} = await setupSliders();
  emit("pointerdown","seek",{clientX:20});
  emit("pointerup","seek",{clientX:90});
  emit("pointerdown","seek",{clientX:20});
  status.state.current={id:"second",duration:75};
  emit("pointerup","seek",{clientX:80});
  assert.deepEqual(commands, [{action:"seek",value:80,id:"first"}]);
});

test("the nested volume slider routes pointer and input events only to volume", async () => {
  const {commands, emit} = await setupSliders();
  emit("pointerdown","volume",{clientX:50});
  emit("pointermove","volume",{clientX:62});
  emit("pointerup","volume",{clientX:70});
  emit("input","volume",{value:32});
  emit("input","seek",{value:18});
  assert.deepEqual(commands, [
    {action:"volume",value:60},
    {action:"volume",value:32},
    {action:"seek",value:18,id:"first"}
  ]);
});
