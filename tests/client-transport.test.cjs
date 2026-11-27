const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const {setImmediate: nextTurn} = require("node:timers/promises");
const {test} = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");

const source = readFileSync(join(__dirname, "../client/boot.js"), "utf8");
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
  const window = {};
  vm.runInNewContext(source, {
    window, AbortSignal,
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
