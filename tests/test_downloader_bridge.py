"""Check the authenticated subprocess bridge against a compiled Windows bundle."""

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import tempfile
import time
import urllib.error
import urllib.request


def verify_tracking_import(scratch, saves, state, run, ffmpeg):
    standalone = scratch / "standalone" / "state"
    standalone.mkdir(parents=True)
    legacy = standalone / "library.sqlite3"
    folder = saves / "Imported playlist"
    folder.mkdir()
    audio = folder / "Downloaded fixture.m4a"
    subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=880:duration=1",
                    "-c:a", "aac", "-metadata", "title=Imported fixture", str(audio)], check=True)
    file = audio.stat()
    before_audio = audio.read_bytes()
    identity = [file.st_size, file.st_mtime_ns, file.st_ino]
    record = {"id": "download001", "status": "complete", "current": True, "verified": True, "position": 1,
              "title": "Imported download", "filename": audio.name, "identity": identity,
              "completed": "2026-01-02T03:04:05Z", "source": {"music_codec": "aac", "duration": 1, "cookies": "omit"},
              "audio": {"output_codec": "aac", "duration": 1, "sample_rate": 44100, "channels": 1,
                        "file_size": file.st_size, "bitrate_kbps": 70, "bitrate_method": "fixture",
                        "artwork_present": False, "verified": True, "audio_reencoded": False, "artwork_status": "missing"}}
    playlist = {"id": "PLImported", "title": "Imported playlist", "folder": folder.name,
                "total": 1, "duplicate": 0, "hidden": 0, "url": "https://www.youtube.com/playlist?list=PLImported"}
    present = playlist | {"id": "PLFixture", "title": "Must not replace SpotLabs title", "folder": "PLFixture",
                          "url": "https://www.youtube.com/playlist?list=PLFixture"}

    with closing(sqlite3.connect(legacy)) as db:
        db.executescript("""
            PRAGMA journal_mode=WAL;
            PRAGMA wal_autocheckpoint=0;
            CREATE TABLE playlists (id TEXT PRIMARY KEY, record TEXT NOT NULL);
            CREATE TABLE tracks (playlist_id TEXT NOT NULL, id TEXT NOT NULL, record TEXT NOT NULL, PRIMARY KEY(playlist_id,id));
            CREATE TABLE placements (playlist_id TEXT NOT NULL, id TEXT NOT NULL, record TEXT NOT NULL, PRIMARY KEY(playlist_id,id));
        """)
        with db:
            db.executemany("INSERT INTO playlists VALUES (?,?)", [(item["id"], json.dumps(item)) for item in (playlist, present)])
            db.executemany("INSERT INTO tracks VALUES (?,?,?)", [
                (playlist["id"], record["id"], json.dumps(record)),
                (playlist["id"], "download002", json.dumps(record | {"id": "download002", "identity": [1, 1, 1]})),
                (playlist["id"], "download003", json.dumps(record | {"id": "download003", "source": []})),
                (present["id"], "trackedone1", json.dumps(record | {"id": "trackedone1"})),
            ])
        original = {path.name: path.read_bytes() for path in standalone.iterdir()}
        assert "library.sqlite3-wal" in original
        action = {"action": "import-tracking", "sourceDatabase": str(legacy)}
        result = run(action)["data"]
        assert result["imported"] == {"playlists": 1, "tracks": 1, "existing": 1, "skipped": 2}, result
        assert str(legacy) not in json.dumps(result) and result["queued"] == 2
        assert run(action)["data"]["imported"] == {"playlists": 0, "tracks": 0, "existing": 2, "skipped": 2}
        assert {path.name: path.read_bytes() for path in standalone.iterdir()} == original
    assert audio.read_bytes() == before_audio
    with closing(sqlite3.connect(state / "library.sqlite3")) as db:
        migrated, = db.execute("SELECT record FROM tracks WHERE playlist_id = 'PLImported'").fetchone()
        assert json.loads(migrated)["identity"] == identity and "cookies" not in json.loads(migrated)["source"]
        untouched, = db.execute("SELECT record FROM playlists WHERE id = 'PLFixture'").fetchone()
        assert json.loads(untouched)["title"] == "Fixture playlist PLFixture"
    backup, = (state.parent / "backups").glob("tracking-before-import-*/library.sqlite3")
    with closing(sqlite3.connect(backup)) as db:
        assert db.execute("SELECT id FROM playlists WHERE id = 'PLImported'").fetchone() is None
    other = scratch / "different" / "standalone" / "state"
    other.mkdir(parents=True)
    unrelated = other / "library.sqlite3"
    unrelated.write_bytes(b"Not the configured output folder")
    mismatch = run({"action": "import-tracking", "sourceDatabase": str(unrelated)})
    assert mismatch["event"] == "error" and "same saves folder" in mismatch["data"]["message"]


def verify(bundle, python, worker):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with tempfile.TemporaryDirectory(prefix="SpotLabs bridge test ") as scratch:
        profile = Path(scratch) / "data"
        profile.mkdir()
        library = Path(scratch) / "saves"
        library.mkdir()
        token = secrets.token_hex(32)
        config = profile / "config.json"
        config.write_text(json.dumps({"Root": str(library), "Token": token, "Port": 0, "Downloader": {
            "Python": str(python), "Worker": str(worker), "Data": str(profile / "downloader"), "Saves": str(library)
        }}), encoding="utf-8")

        def request(path, body=None, key=token, read_json=True):
            port = json.loads(config.read_text(encoding="utf-8"))["Port"]
            if port == 0:
                raise ConnectionRefusedError("backend has not assigned its port")
            req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/{path}",
                                         None if body is None else json.dumps(body).encode(),
                                         headers={"Authorization": "Bearer " + key, "Origin": "https://xpui.app.spotify.com",
                                                  "Content-Type": "application/json"})
            with opener.open(req, timeout=55 if path.startswith("metadata/") else 2) as response:
                return json.load(response) if read_json else response.status

        command = [str(bundle / "LocalHiFi.exe"), "--data", str(profile)]
        with subprocess.Popen(command, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as process:
            try:
                for attempt in range(60):
                    try:
                        request("health")
                        break
                    except (OSError, ValueError):
                        if process.poll() is not None or attempt == 59:
                            raise
                        time.sleep(.1)
                assert request("downloads")["available"]
                try:
                    request("downloads", {"action": "status"}, key="invalid")
                    raise AssertionError("Accepted bad authentication")
                except urllib.error.HTTPError as error:
                    assert error.code == 401

                def run(body):
                    request("downloads", body)
                    for _ in range(50):
                        state = request("downloads")
                        if not state["running"]:
                            return state["events"][-1]
                        time.sleep(.1)
                    raise AssertionError("Worker timed out")

                assert run({"action": "status"}) == {"event": "result", "data": {
                    "playlists": [], "queued": 0, "queue": [], "history": []}}
                state = profile / "downloader" / "state"
                database = state / "library.sqlite3"
                queued = ["PLFixture", "PLNew"]
                (state / "queue.json").write_text(json.dumps([
                    "https://www.youtube.com/playlist?list=" + pid for pid in queued]), encoding="utf-8")
                tracks = {"PLFixture": "trackedone1", "PLSecond": "trackedtwo2"}
                with closing(sqlite3.connect(database)) as db, db:
                    for pid in tracks:
                        (library / pid).mkdir()
                        db.execute("INSERT INTO playlists VALUES (?, ?)", (pid, json.dumps({
                            "id": pid, "title": "Fixture playlist " + pid, "folder": pid})))
                        db.execute("INSERT INTO tracks VALUES (?, ?, ?)", (pid, tracks[pid], json.dumps({
                            "id": tracks[pid], "title": "Expected fixture", "status": "complete",
                            "position": 1, "filename": "missing.m4a"})))
                    db.executemany("""INSERT INTO download_history
                        (playlist_id, title, operation, status, verified, failed, pending, finished)
                        VALUES ('PLFixture', 'Fixture', 'download', ?, 0, 0, 0, '2026-01-02T03:04:05Z')""",
                                   [("partial",), ("complete",)])
                pending = run({"action": "status"})["data"]
                assert pending["queued"] == 2 and [item["id"] for item in pending["queue"]] == queued
                assert pending["queue"][0]["title"] == "Fixture playlist PLFixture"
                assert str(library) not in json.dumps(pending)
                assert [item["status"] for item in pending["history"]] == ["complete", "partial"]
                assert run({"action": "verify", "playlist": "PLNonexistent"})["data"]["code"] == "input"
                assert run({"action": "verify", "playlist": "PLFixture"})["data"]["verification"] == {
                    "verified": 0, "missing": 1, "needsRepair": 1}
                with closing(sqlite3.connect(database)) as db:
                    status = {pid: json.loads(record)["status"] for pid, record in
                              db.execute("SELECT playlist_id, record FROM tracks")}
                assert status == {"PLFixture": "failed", "PLSecond": "complete"}
                after_clear = run({"action": "clear-completed-history"})["data"]
                assert after_clear["historyRemoved"] == 1
                assert [item["status"] for item in after_clear["history"]] == ["partial"]
                assert len(after_clear["playlists"]) == 2 and after_clear["queued"] == 2
                assert run({"action": "preview", "profile": "f"*32,
                            "urls": ["https://www.youtube.com/playlist?list=PLFixture"]})["data"]["code"] == "auth"
                assert run({"action": "preview",
                            "urls": ["https://example.org/playlist?list=PLFixture"]})["data"]["code"] == "input"
                assert run({"action": "save-settings", "settings": {"workers": 2}})["event"] == "result"
                assert run({"action": "settings"})["data"]["workers"] == 2
                secondary = Path(scratch) / "second"
                secondary.mkdir()
                fixture = secondary / "fixture.flac"
                ffmpeg = str(bundle / "ffmpeg.exe")
                verify_tracking_import(Path(scratch), library, state, run, ffmpeg)
                subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
                                "-c:a", "flac", str(fixture)], check=True)
                assert request("library-roots", [str(secondary)])[1]["available"]
                def wait_track(predicate):
                    for _ in range(80):
                        tracks = request("library")["tracks"]
                        if result := next((track for track in tracks if predicate(track)), None):
                            return result
                        time.sleep(.125)
                    raise AssertionError("Expected track did not enter the library")
                before = wait_track(lambda track: track["filename"] == fixture.name)
                def audio_fingerprint():
                    return subprocess.check_output([ffmpeg, "-nostdin", "-v", "error", "-i", str(fixture), "-map", "0:a",
                                                    "-c:a", "copy", "-f", "streamhash", "-hash", "sha256", "-"])
                digest = audio_fingerprint()
                request("metadata/" + before["id"], {"title": "Verified edit"}, read_json=False)
                after = wait_track(lambda track: track["title"] == "Verified edit")
                assert before["id"] == after["id"]
                assert digest == audio_fingerprint()
                assert len(list((secondary / ".spotlabs-metadata").glob("original-*"))) == 1
                request("command", {"action": "favorite", "id": after["id"], "flag": True})
                backup = request("portable")
                serialized = json.dumps(backup)
                assert token not in serialized and str(profile) not in serialized
                portable = next(item for item in backup["Tracks"] if item["Path"] == fixture.name)
                backups = backup["Tracks"]
                assert len(backups) == 1 and portable["Favorite"]
                request("command", {"action": "favorite", "id": after["id"], "flag": False})
                assert request("portable", backup)["unmatched"] == 0
                assert request("state")["saved"]["favorites"][after["id"]]
                print("Downloader IPC, saved queue, scoped verification, history deletion, standalone tracking import, extra library indexing, metadata and favorites passed.")
            finally:
                process.terminate()
                process.wait(timeout=10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("bundle", type=Path)
    parser.add_argument("python", type=Path)
    parser.add_argument("--worker", type=Path, default=Path("downloader/scripts/worker.py"))
    args = parser.parse_args()
    verify(args.bundle.resolve(), args.python.resolve(), args.worker.resolve())
