from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


PROJECT = Path(__file__).resolve().parents[1]
TOOL = PROJECT / "packaging/extension-conflicts.py"


def tree_digest(path: Path) -> str:
    checksum = hashlib.sha256()
    for item in sorted(path.rglob("*"), key=lambda entry: entry.as_posix().casefold()):
        if item.is_dir():
            continue
        checksum.update(item.relative_to(path).as_posix().encode("utf-8"))
        checksum.update(b"\0")
        checksum.update(hashlib.sha256(item.read_bytes()).digest())
    return checksum.hexdigest()


class ExtensionConflictTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="spotlabs-extension-")
        self.root = Path(self.temp.name)
        self.profile = self.root / "profile"
        self.profile.mkdir()
        self.backups = self.root / "backups"
        self.report = self.root / "report.json"
        self.config = self.profile / "config-xpui.ini"
        self.catalog = self.profile / "catalog.json"

    def tearDown(self):
        self.temp.cleanup()

    def invoke(self, action="reconcile", item_id=None, confirm=False, expected=0):
        args = [sys.executable, "-I", "-B", str(TOOL), action,
                "--config", str(self.config), "--profile-root", str(self.profile),
                "--backup-root", str(self.backups), "--report", str(self.report),
                "--catalog", str(self.catalog)]
        if item_id:
            args.extend(("--id", item_id))
        if confirm:
            args.append("--confirm-conflict-risk")
        result = subprocess.run(args, capture_output=True, text=True)
        self.assertEqual(result.returncode, expected, result.stderr)
        return result

    def read_report(self):
        return json.loads(self.report.read_text(encoding="utf-8"))

    def test_duplicate_registrations_are_deduped_precisely_and_recoverable(self):
        (self.profile / "Extensions").mkdir()
        (self.profile / "Extensions/repeat.js").write_text("same-area extension", encoding="utf-8")
        (self.profile / "Extensions/benign.js").write_text("benign customization", encoding="utf-8")
        marketplace = self.profile / "CustomApps/marketplace"
        marketplace.mkdir(parents=True)
        (marketplace / "manifest.json").write_text(json.dumps({"name": "Marketplace", "version": "1.0.12"}))
        theme = self.profile / "Themes/StarryNight"
        theme.mkdir(parents=True)
        (theme / "user.css").write_text("body { color: cream; }")
        self.config.write_text("[AdditionalOptions]\nextensions = repeat.js|repeat.js|benign.js\n"
                               "custom_apps = marketplace|marketplace\n[Setting]\ncurrent_theme = StarryNight\n",
                               encoding="utf-8")
        self.catalog.write_text(json.dumps({"revision": "test", "rules": []}), encoding="utf-8")

        first = self.invoke()
        updated = self.config.read_text(encoding="utf-8")
        self.assertIn("extensions = repeat.js|benign.js", updated)
        self.assertIn("custom_apps = marketplace", updated)
        report = self.read_report()
        duplicate_rows = [item for item in report["items"] if item["id"].startswith("dup-")]
        self.assertEqual(len(duplicate_rows), 2)
        self.assertTrue(all(item["resolved"] and item["restorable"] for item in duplicate_rows))
        self.assertTrue(all((self.backups / Path(item["backup"]).name).is_file() for item in duplicate_rows))
        inventory = report["inventory"]
        self.assertTrue(any(item["version"] == "1.0.12" and item["name"] == "marketplace" for item in inventory))
        self.assertTrue(any(item["kind"] == "theme" and item["name"] == "StarryNight" for item in inventory))
        self.assertEqual(json.loads(first.stdout)["incidents"], 2)

        self.invoke()
        self.assertEqual(len([item for item in self.read_report()["items"] if item["id"].startswith("dup-")]), 2)
        row = duplicate_rows[0]
        self.invoke("restore", row["id"], confirm=False, expected=1)
        self.invoke("restore", row["id"], confirm=True)
        restored = self.config.read_text(encoding="utf-8")
        self.assertIn("extensions = repeat.js|repeat.js|benign.js", restored)

    def test_fingerprinted_disable_remove_fallback_and_unresolved_preserve(self):
        extensions = self.profile / "Extensions"
        extensions.mkdir()
        disable_file = extensions / "known.js"
        disable_file.write_text("confirmed disable conflict", encoding="utf-8")
        unresolved_file = extensions / "unknown.js"
        unresolved_file.write_text("not enough evidence", encoding="utf-8")
        custom = self.profile / "CustomApps/confirmed-app"
        custom.mkdir(parents=True)
        (custom / "manifest.json").write_text(json.dumps({"name": "Confirmed App", "version": "3.4.5"}))
        (custom / "extension.js").write_text("confirmed remove fallback", encoding="utf-8")
        marketplace = self.profile / "CustomApps/marketplace"
        marketplace.mkdir(parents=True)
        (marketplace / "manifest.json").write_text(json.dumps({"name": "Marketplace", "version": "1.0.12"}))
        self.config.write_text("[AdditionalOptions]\nextensions = known.js|unknown.js|benign.js\n"
                               "custom_apps = confirmed-app|marketplace\n", encoding="utf-8")
        rules = [
            {"id": "fixture-disable", "name": "Known conflict", "kind": "extensions", "registration": "known.js",
             "path": "Extensions/known.js", "sha256": hashlib.sha256(disable_file.read_bytes()).hexdigest(),
             "resolution": "disable", "evidence": "Isolated fixture reproduced duplicate playback-state handlers.",
             "affectedFeature": "Playback-state synchronization"},
            {"id": "fixture-remove", "name": "Removal fallback", "kind": "custom_apps",
             "registration": "confirmed-app", "path": "CustomApps/confirmed-app",
             "sha256": tree_digest(custom), "resolution": "remove", "disableInsufficient": True,
             "evidence": "Isolated fixture remained conflicting after the route was disabled.",
             "affectedFeature": "Local and Online navigation"},
            {"id": "fixture-unresolved", "name": "Unresolved suspect", "kind": "extensions",
             "registration": "unknown.js", "path": "Extensions/unknown.js",
             "sha256": hashlib.sha256(unresolved_file.read_bytes()).hexdigest(), "resolution": "unresolved",
             "evidence": "The same interface target was observed, but no failure reproduced.",
             "affectedFeature": "Lyrics"},
            {"id": "fixture-mismatch", "name": "Benign same-area extension", "kind": "extensions",
             "registration": "benign.js", "path": "Extensions/unknown.js", "sha256": "0" * 64,
             "resolution": "disable", "evidence": "Fingerprint mismatch must not be treated as evidence."}
        ]
        self.catalog.write_text(json.dumps({"revision": "fixture-rules", "rules": rules}), encoding="utf-8")

        self.invoke()
        config = self.config.read_text(encoding="utf-8")
        self.assertIn("extensions = unknown.js|benign.js", config)
        self.assertIn("custom_apps = marketplace", config)
        self.assertTrue(disable_file.exists())
        self.assertTrue(unresolved_file.exists())
        self.assertFalse(custom.exists())
        report = self.read_report()
        by_id = {item["id"]: item for item in report["items"]}
        self.assertEqual(by_id["rule-fixture-disable"]["action"], "disabled")
        self.assertTrue(by_id["rule-fixture-disable"]["resolved"])
        self.assertEqual(by_id["rule-fixture-remove"]["action"], "removed")
        self.assertTrue(by_id["rule-fixture-remove"]["resolved"])
        self.assertEqual(by_id["rule-fixture-unresolved"]["action"], "skipped")
        self.assertFalse(by_id["rule-fixture-unresolved"]["resolved"])
        self.assertIn("marketplace", [item["name"] for item in report["inventory"]])

        row = by_id["rule-fixture-remove"]
        self.invoke("restore", row["id"], confirm=False, expected=1)
        self.invoke("restore", row["id"], confirm=True)
        self.assertTrue(custom.is_dir())
        self.assertIn("custom_apps = confirmed-app|marketplace", self.config.read_text(encoding="utf-8"))
        restored = next(item for item in self.read_report()["items"] if item["id"] == row["id"])
        self.assertEqual(restored["action"], "restored")
        self.assertFalse(restored["resolved"])
        self.assertTrue(restored["restoredAt"])
        self.assertTrue(restored["result"].startswith("Restored"))

    def test_remove_rule_requires_evidence_disable_is_insufficient(self):
        ext = self.profile / "Extensions/removal.js"
        ext.parent.mkdir()
        ext.write_text("fixture", encoding="utf-8")
        self.config.write_text("[AdditionalOptions]\nextensions = removal.js\n", encoding="utf-8")
        self.catalog.write_text(json.dumps({"rules": [{"id": "unsafe", "kind": "extensions", "registration": "removal.js",
            "path": "Extensions/removal.js", "sha256": hashlib.sha256(ext.read_bytes()).hexdigest(),
            "resolution": "remove", "evidence": "No removal evidence."}]}), encoding="utf-8")
        self.invoke(expected=1)
        self.assertTrue(ext.exists())
        self.assertIn("removal.js", self.config.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
