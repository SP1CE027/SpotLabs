from __future__ import annotations

from io import BytesIO
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import zipfile


PROJECT = Path(__file__).resolve().parents[1]
SETUP_PATH = PROJECT / "packaging/linux/setup-linux.py"
SPEC = importlib.util.spec_from_file_location("spotlabs_linux_setup", SETUP_PATH)
setup = importlib.util.module_from_spec(SPEC)
assert SPEC is not None and SPEC.loader is not None
SPEC.loader.exec_module(setup)


def make_archive(executable: bytes) -> bytes:
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_STORED) as archive:
        archive.writestr("deno", executable)
    return buffer.getvalue()


def release_fetcher(version: str, executable: bytes):
    tag = "v" + version
    name = "deno-x86_64-unknown-linux-gnu.zip"
    archive_url = f"https://github.com/denoland/deno/releases/download/{tag}/{name}"
    checksum_url = archive_url + ".sha256sum"
    archive = make_archive(executable)
    checksum = hashlib.sha256(archive).hexdigest()
    metadata = json.dumps({
        "tag_name": tag,
        "assets": [
            {"name": name, "browser_download_url": archive_url},
            {"name": name + ".sha256sum", "browser_download_url": checksum_url},
        ],
    }).encode()

    def fetch(url: str, _maximum: int) -> bytes:
        if url == "https://api.github.com/repos/denoland/deno/releases/latest":
            return metadata
        if url == checksum_url:
            return f"{checksum} *{name}\n".encode("ascii")
        if url == archive_url:
            return archive
        raise AssertionError(f"Unexpected release URL: {url}")

    return fetch, archive


class LinuxSetupTests(unittest.TestCase):
    def test_supported_package_managers_and_python_floors(self):
        available = lambda name: name in {"apt-get", "pacman"}
        for values in (
            {"ID": "arch", "VERSION_ID": "2026.12.01"},
            {"ID": "cachyos", "ID_LIKE": "arch", "VERSION_ID": "rolling"},
            {"ID": "manjaro", "ID_LIKE": "arch"},
        ):
            self.assertEqual(setup.package_manager(values, available), "pacman")
        self.assertEqual(setup.package_manager({"ID": "debian", "VERSION_ID": "12"}, available), "apt")
        self.assertEqual(setup.package_manager({"ID": "ubuntu", "VERSION_ID": "24.04"}, available), "apt")
        with self.assertRaisesRegex(RuntimeError, "Debian 12"):
            setup.package_manager({"ID": "debian", "VERSION_ID": "11"}, available)
        with self.assertRaisesRegex(RuntimeError, "Ubuntu 24.04"):
            setup.package_manager({"ID": "ubuntu", "VERSION_ID": "22.04"}, available)
        with self.assertRaisesRegex(RuntimeError, "Debian/Ubuntu or Arch/CachyOS"):
            setup.package_manager({"ID": "fedora"}, available)

    def test_package_sets_match_supported_native_managers(self):
        self.assertIn("python3-mutagen", setup.packages("apt"))
        self.assertIn("libarchive-tools", setup.packages("apt"))
        self.assertIn("python-mutagen", setup.packages("pacman"))
        self.assertIn("libarchive", setup.packages("pacman"))

    def test_deno_release_requires_expected_asset_hash_and_elf(self):
        executable = b"\x7fELF deno fixture"
        fetch, archive = release_fetcher("2.9.8", executable)
        version, downloaded, checksum = setup.deno_release(fetch)
        self.assertEqual(version, "v2.9.8")
        self.assertEqual(downloaded, archive)
        self.assertEqual(hashlib.sha256(downloaded).hexdigest(), checksum)

        def bad_checksum(url: str, maximum: int) -> bytes:
            value = fetch(url, maximum)
            if url.endswith(".sha256sum"):
                return ("0" * 64 + "  deno-x86_64-unknown-linux-gnu.zip").encode()
            return value

        with self.assertRaisesRegex(RuntimeError, "SHA-256"):
            setup.deno_release(bad_checksum)

        non_elf_fetch, _ = release_fetcher("2.9.8", b"not a Linux executable")
        with tempfile.TemporaryDirectory() as temporary, mock.patch.object(setup, "APP", Path(temporary) / "spotlabs"), \
                mock.patch.object(setup.shutil, "which", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "Linux executable"):
                setup.install_deno(non_elf_fetch)

    def test_private_deno_install_is_verified_and_idempotent(self):
        executable = b"\x7fELF deno fixture"
        fetcher, _ = release_fetcher("2.9.8", executable)
        with tempfile.TemporaryDirectory() as temporary, mock.patch.object(setup, "APP", Path(temporary) / "spotlabs"), \
                mock.patch.object(setup.shutil, "which", return_value=None):
            real_chmod = setup.os.chmod
            with mock.patch.object(setup.os, "chmod", wraps=real_chmod) as chmod:
                installed = setup.install_deno(fetcher)
                chmod.assert_called_once_with(mock.ANY, 0o700)
            binary = Path(temporary) / "spotlabs/tools/bin/deno"
            record = Path(temporary) / "spotlabs/tools/bin/deno.json"
            self.assertEqual(installed["version"], "2.9.8")
            self.assertEqual(hashlib.sha256(binary.read_bytes()).hexdigest(), installed["sha256"])
            self.assertEqual(json.loads(record.read_text(encoding="utf-8")), installed)
            with mock.patch.object(setup.subprocess, "run", return_value=mock.Mock(
                    stdout="deno 2.9.8 x86_64-unknown-linux-gnu\n")):
                again = setup.install_deno(lambda *_: self.fail("idempotent setup fetched Deno again"))
            self.assertEqual(again, installed)

    def test_failed_deno_upgrade_restores_owned_install(self):
        old_executable = b"\x7fELF old deno fixture"
        new_executable = b"\x7fELF new deno fixture"
        old_fetcher, _ = release_fetcher("2.9.8", old_executable)
        new_fetcher, _ = release_fetcher("2.9.9", new_executable)
        with tempfile.TemporaryDirectory() as temporary, mock.patch.object(setup, "APP", Path(temporary) / "spotlabs"), \
                mock.patch.object(setup.shutil, "which", return_value=None):
            setup.install_deno(old_fetcher)
            binary = Path(temporary) / "spotlabs/tools/bin/deno"
            record = Path(temporary) / "spotlabs/tools/bin/deno.json"
            old_binary = binary.read_bytes()
            old_record = record.read_bytes()
            real_replace = setup.os.replace
            failed = False

            def fail_once(source, destination):
                nonlocal failed
                if Path(destination) == record and not failed:
                    failed = True
                    raise OSError("fixture write failure")
                return real_replace(source, destination)

            with mock.patch.object(setup.subprocess, "run", return_value=mock.Mock(
                    stdout="deno 2.9.7 x86_64-unknown-linux-gnu\n")), \
                    mock.patch.object(setup.os, "replace", side_effect=fail_once):
                with self.assertRaisesRegex(OSError, "fixture write failure"):
                    setup.install_deno(new_fetcher)
            self.assertTrue(failed)
            self.assertEqual(binary.read_bytes(), old_binary)
            self.assertEqual(record.read_bytes(), old_record)
            self.assertFalse(any(path.name.startswith((".deno-", ".deno-record-", ".deno-old-"))
                                 for path in binary.parent.iterdir()))


if __name__ == "__main__":
    unittest.main()
