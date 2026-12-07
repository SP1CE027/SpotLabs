"""Check the authenticated subprocess bridge against a compiled Windows bundle."""

import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import time
import urllib.error
import urllib.request


def verify(bundle, python, worker):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with tempfile.TemporaryDirectory(prefix="SpotLabs bridge test ") as scratch:
        profile = Path(scratch) / "data"
        profile.mkdir()
        library = Path(scratch) / "music"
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

                assert run({"action": "status"}) == {"event": "result", "data": {"playlists": [], "queued": 0}}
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
                assert backup["Tracks"][0]["Path"] == fixture.name
                backups = backup["Tracks"]
                assert len(backups) == 1 and backups[0]["Favorite"]
                request("command", {"action": "favorite", "id": after["id"], "flag": False})
                assert request("portable", backup)["unmatched"] == 0
                assert request("state")["saved"]["favorites"][after["id"]]
                print("Downloader IPC, extra library indexing, metadata packet preservation, and portable favorites passed.")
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
