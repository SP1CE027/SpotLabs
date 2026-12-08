from __future__ import annotations

from pathlib import Path
import unittest


PROJECT = Path(__file__).resolve().parents[1]
UI = (PROJECT / "client/index.js").read_text(encoding="utf-8")
WORKER = (PROJECT / "downloader/scripts/worker.py").read_text(encoding="utf-8")


class DownloaderGraphicalOperationsTests(unittest.TestCase):
    def test_all_twelve_register_operations_have_ui_and_worker_routes(self):
        routes = {
            "DL01": ('button("Download", "download"', "download"),
            "DL02": ('button("Download", "download"', "download"),
            "DL03": ('button("Resume", "resume"', "resume"),
            "DL04": ('button("Retry failed tracks", "retry"', "retry"),
            "DL05": ('button("Sync playlist", "sync"', "sync"),
            "DL06": ('button("Check quality upgrades", "upgrade"', "upgrade"),
            "DL07": ('button("Verify files", "verify"', "verify"),
            "DL08": ('button("Repair artwork", "repair-artwork"', "repair-artwork"),
            "DL09": ('button("Open logs", "open-logs"', "open-logs"),
            "DL10": ('button("Check sign-in", "auth"', "auth"),
            "DL11": ('button("Check for downloader updates", "check-updates"', "check-updates"),
            "DL12": ('button("Check dependency versions", "diagnostics"', "diagnostics"),
        }
        for feature, (ui, worker) in routes.items():
            with self.subTest(feature=feature):
                self.assertTrue(ui in UI, f"{feature} is missing its graphical action")
                worker_route = f"if action == '{worker}'" in WORKER or (
                    "if action not in ('download', 'resume', 'retry', 'sync', 'upgrade'):" in WORKER
                    and worker in ("download", "resume", "retry", "sync", "upgrade")
                )
                self.assertTrue(worker_route, f"{feature} is missing its worker operation route")
        self.assertTrue('control("Update downloader tools", () => setPendingAction("update")' in UI,
                        "The graphical downloader update action is missing.")
        self.assertTrue('Restore previous tools' in UI and 'setPendingAction("rollback-update")' in UI,
                        "The graphical downloader rollback action is missing.")

    def test_multi_playlist_progress_cancel_and_settings_are_visible(self):
        for value in (
            "urls.split(/\\s+/)", 'control("Pause"', 'control("Cancel current operation"',
            '"Save settings"', 'settings.adaptive', 'settings.aria2',
            'settings.audio_quality', 'item.bytesPerSecond', 'diskFree / 1073741824',
            'button("Detect Firefox profiles", "profiles"', 'button("Reset Firefox selection", "reset-profile"',
        ):
            with self.subTest(value=value):
                self.assertIn(value, UI)
        self.assertIn("request.get('destination'", WORKER)
        self.assertIn("'paused': stop.is_set(), 'cancelled': cancel.is_set()", WORKER)


if __name__ == "__main__":
    unittest.main()
