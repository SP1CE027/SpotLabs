"""Audit and reconcile only fingerprinted Spicetify conflicts and duplicate registrations."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tempfile


MAX_CONFIG = 2 * 1024 * 1024
MAX_REPORT = 1024 * 1024
REGISTRATION_KEYS = {"extensions", "custom_apps"}


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def reject_link(path: Path) -> None:
    if path.is_symlink():
        raise RuntimeError(f"Refusing a redirected maintenance path: {path.name}")


def safe_read(path: Path, limit: int = MAX_CONFIG) -> bytes:
    reject_link(path)
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
        raise RuntimeError(f"Refusing an unexpected or oversized file: {path.name}")
    return path.read_bytes()


def atomic_write(path: Path, data: bytes) -> None:
    reject_link(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".spotlabs-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as target:
            target.write(data)
            target.flush()
            os.fsync(target.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def parse_ini(data: bytes) -> tuple[str, list[dict]]:
    text = data.decode("utf-8-sig")
    lines = text.splitlines(keepends=True)
    section = ""
    options = []
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1].strip().casefold()
            continue
        if section != "additionaloptions" or not stripped or stripped[0] in ";#":
            continue
        match = re.match(r"^(\s*)([A-Za-z_][\w.-]*)(\s*=\s*)(.*?)(\r?\n)?$", line)
        if match and match.group(2).casefold() in REGISTRATION_KEYS:
            options.append({"index": index, "key": match.group(2).casefold(), "indent": match.group(1),
                            "separator": match.group(3), "ending": match.group(5) or "", "value": match.group(4)})
    return text, options


def tokens(value: str) -> list[str]:
    return [item.strip() for item in value.split("|") if item.strip()]


def replace_registrations(text: str, options: list[dict], replacements: dict[str, list[str]]) -> bytes:
    lines = text.splitlines(keepends=True)
    by_key = {key: [item for item in options if item["key"] == key] for key in replacements}
    remove_lines = set()
    for key, records in by_key.items():
        if not records:
            continue
        first = records[0]
        value = "|".join(replacements[key])
        lines[first["index"]] = first["indent"] + key + first["separator"] + value + first["ending"]
        remove_lines.update(item["index"] for item in records[1:])
    result = "".join(line for index, line in enumerate(lines) if index not in remove_lines)
    return result.encode("utf-8")


def checked_relative(root: Path, value: str) -> Path:
    relative = PurePosixPath(value)
    if ("\\" in value or ":" in value or relative.is_absolute() or not relative.parts or
            any(part in ("", ".", "..") for part in relative.parts)):
        raise RuntimeError("The conflict catalog contains an unsafe component path.")
    reject_link(root)
    if not root.is_dir():
        raise RuntimeError("The Spicetify profile is not an ordinary directory.")
    path = root.joinpath(*relative.parts)
    current = root
    for part in relative.parts:
        current = current / part
        reject_link(current)
    resolved_root = root.resolve()
    if resolved_root not in path.resolve(strict=False).parents:
        raise RuntimeError("A catalog component escaped the Spicetify profile.")
    return path


def component_fingerprint(path: Path) -> str:
    reject_link(path)
    if path.is_file():
        return digest(safe_read(path, 64 * 1024 * 1024))
    if not path.is_dir():
        raise FileNotFoundError(path)
    checksum = hashlib.sha256()
    total = 0
    for item in sorted(path.rglob("*"), key=lambda entry: entry.as_posix().casefold()):
        reject_link(item)
        if item.is_dir():
            continue
        data = safe_read(item, 64 * 1024 * 1024)
        total += len(data)
        if total > 64 * 1024 * 1024:
            raise RuntimeError("The reviewed extension exceeds the backup size limit.")
        checksum.update(item.relative_to(path).as_posix().encode("utf-8"))
        checksum.update(b"\0")
        checksum.update(bytes.fromhex(digest(data)))
    return checksum.hexdigest()


def version_for(root: Path, kind: str, entry: str) -> str:
    if kind == "custom_apps":
        manifest = root / "CustomApps" / entry / "manifest.json"
        try:
            value = json.loads(safe_read(manifest, 128 * 1024))
            version = value.get("version")
            return str(version)[:80] if isinstance(version, (str, int, float)) else "unknown"
        except (OSError, ValueError, RuntimeError):
            return "unknown"
    return "unknown"


def backup_config(config: Path, backup_root: Path, data: bytes) -> str:
    reject_link(backup_root)
    backup_root.mkdir(parents=True, exist_ok=True)
    backup = backup_root / ("config-" + digest(data) + ".ini")
    if backup.exists():
        if digest(safe_read(backup, MAX_CONFIG)) != digest(data):
            raise RuntimeError("An existing extension backup does not match its fingerprint.")
    else:
        atomic_write(backup, data)
    return "extension-conflict-backups/" + backup.name


def active_theme(data: bytes) -> str:
    section = ""
    for line in data.decode("utf-8-sig").splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1].strip().casefold()
        elif section == "setting":
            match = re.match(r"^current_theme\s*=\s*(.*?)\s*$", stripped, re.IGNORECASE)
            if match:
                return match.group(1)
    return ""


def inventory(root: Path, options: list[dict], config_data: bytes) -> list[dict]:
    result = []
    seen = set()
    for option in options:
        key = option["key"]
        for entry in tokens(option["value"]):
            identity = (key, entry.casefold())
            if identity in seen:
                continue
            seen.add(identity)
            result.append({"id": "inventory:" + key + ":" + entry,
                           "name": entry, "componentId": entry, "version": version_for(root, key, entry),
                           "kind": key, "affectedFeature": "SpotLabs and Spotify integration",
                           "evidence": "Active Spicetify registration; no reviewed conflict fingerprint matched.",
                           "action": "skipped", "backup": "", "resolved": False,
                           "restorable": False, "result": "Preserved; no demonstrated conflict."})
    active = {(option["key"], entry.casefold()) for option in options for entry in tokens(option["value"])}
    for kind, folder, suffixes in (("extensions", root / "Extensions", {".js", ".mjs", ".css"}),
                                   ("custom_apps", root / "CustomApps", set())):
        if not folder.is_dir() or folder.is_symlink():
            continue
        for path in sorted(folder.iterdir(), key=lambda entry: entry.name.casefold()):
            if path.is_symlink() or (kind == "extensions" and
                    (not path.is_file() or path.suffix.casefold() not in suffixes)) or \
                    (kind == "custom_apps" and not path.is_dir()):
                continue
            name = path.stem if kind == "extensions" else path.name
            if (kind, name.casefold()) in seen:
                continue
            result.append({"id": "inventory-installed:" + kind + ":" + name, "name": name,
                           "componentId": name, "version": version_for(root, kind, name), "kind": kind,
                           "affectedFeature": "Spicetify customization", "evidence": "Installed component inventory.",
                           "action": "skipped", "backup": "", "resolved": False, "restorable": False,
                           "result": "Installed but not active; left unchanged." if (kind, name.casefold()) not in active
                                    else "Preserved; no demonstrated conflict."})
    theme = active_theme(config_data)
    themes = root / "Themes"
    if themes.is_dir() and not themes.is_symlink():
        for path in sorted(themes.iterdir(), key=lambda entry: entry.name.casefold()):
            if not path.is_dir() or path.is_symlink():
                continue
            files = [name for name in ("user.css", "color.ini", "theme.js") if (path / name).is_file()]
            if files:
                result.append({"id": "inventory-theme:" + path.name, "name": path.name,
                               "componentId": path.name, "version": "unknown", "kind": "theme",
                               "affectedFeature": "Spotify appearance and CSS",
                               "evidence": "Installed theme files: " + ", ".join(files),
                               "action": "skipped", "backup": "", "resolved": False, "restorable": False,
                               "result": "Installed theme preserved; no reviewed conflict fingerprint matched." +
                                        (" Active theme." if path.name.casefold() == theme.casefold() else "")})
    return result


def load_report(path: Path) -> dict:
    if not path.exists():
        return {"schemaVersion": 1, "items": [], "runs": []}
    report = json.loads(safe_read(path, MAX_REPORT))
    if report.get("schemaVersion") != 1 or not isinstance(report.get("items"), list):
        raise RuntimeError("The prior extension conflict report is invalid.")
    return report


def save_report(path: Path, report: dict) -> None:
    data = (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if len(data) > MAX_REPORT:
        raise RuntimeError("The extension conflict report exceeded its size limit.")
    atomic_write(path, data)


def reconcile(args) -> None:
    config, root, backup_root, report_path = args.config, args.profile_root, args.backup_root, args.report
    original = safe_read(config)
    text, options = parse_ini(original)
    report = load_report(report_path)
    prior = {item.get("id"): item for item in report["items"] if isinstance(item, dict)}
    replacements: dict[str, list[str]] = {}
    occurrences: dict[tuple[str, str], int] = {}
    incident_records = []
    pending_removals = []
    fingerprint = digest(original)

    for option in options:
        key = option["key"]
        current = replacements.setdefault(key, [])
        for index, entry in enumerate(tokens(option["value"])):
            occurrence_key = (key, entry.casefold())
            occurrences[occurrence_key] = occurrences.get(occurrence_key, 0) + 1
            occurrence = occurrences[occurrence_key]
            if occurrence == 1:
                current.append(entry)
                continue
            incident_id = "dup-" + digest(f"{key}\0{entry.casefold()}\0{occurrence}\0{fingerprint}".encode())[:20]
            item = {"id": incident_id, "name": entry, "componentId": entry, "version": version_for(root, key, entry),
                    "kind": key, "affectedFeature": "Duplicate Spicetify registration can load the same modification more than once.",
                    "evidence": f"The active AdditionalOptions.{key} list contains {entry!r} more than once.",
                    "action": "disabled", "backup": backup_config(config, backup_root, original),
                    "resolved": True, "restorable": True, "result": "Removed only the repeated registration; kept the first reference.",
                    "restoreOrdinal": occurrence, "restoreIndex": index}
            incident_records.append(item)

    catalog = {"rules": []}
    if args.catalog:
        catalog = json.loads(safe_read(args.catalog, MAX_REPORT))
    rules = catalog.get("rules", [])
    if not isinstance(rules, list):
        raise RuntimeError("The conflict catalog rules are malformed.")
    for rule in rules:
        if not isinstance(rule, dict) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", str(rule.get("id", ""))):
            raise RuntimeError("The conflict catalog contains an invalid rule.")
        kind, entry = str(rule.get("kind", "")), str(rule.get("registration", ""))
        expected = str(rule.get("sha256", ""))
        component = checked_relative(root, str(rule.get("path", "")))
        if kind not in REGISTRATION_KEYS or not entry or not re.fullmatch(r"[0-9a-f]{64}", expected):
            raise RuntimeError("The conflict catalog rule is incomplete.")
        try:
            component_hash = component_fingerprint(component)
        except (FileNotFoundError, RuntimeError):
            continue
        if component_hash != expected:
            continue
        action = str(rule.get("resolution", "disable"))
        evidence = str(rule.get("evidence", "")).strip()
        if action not in ("disable", "remove", "unresolved") or not evidence:
            raise RuntimeError("A reviewed conflict rule needs an allowed action and evidence.")
        if action == "remove" and not rule.get("disableInsufficient"):
            raise RuntimeError("Removal requires documented evidence that disabling is insufficient.")
        if not any(item.casefold() == entry.casefold() for item in replacements.get(kind, [])):
            if action == "unresolved":
                incident_records.append({"id": "rule-" + rule["id"], "name": str(rule.get("name", entry)),
                                         "componentId": entry, "version": version_for(root, kind, entry), "kind": kind,
                                         "affectedFeature": str(rule.get("affectedFeature", "SpotLabs integration")),
                                         "evidence": evidence, "action": "skipped", "backup": "", "resolved": False,
                                         "restorable": False, "result": "Evidence is not sufficient for a safe action; customization was preserved."})
            continue
        if action == "unresolved":
            incident_records.append({"id": "rule-" + rule["id"], "name": str(rule.get("name", entry)),
                                     "componentId": entry, "version": version_for(root, kind, entry), "kind": kind,
                                     "affectedFeature": str(rule.get("affectedFeature", "SpotLabs integration")),
                                     "evidence": evidence, "action": "skipped", "backup": "", "resolved": False,
                                     "restorable": False, "result": "Conflict is unresolved; customization was preserved."})
            continue
        before = replacements[kind].copy()
        replacements[kind] = [item for item in before if item.casefold() != entry.casefold()]
        backup_ref = backup_config(config, backup_root, original)
        removal_backup = ""
        if action == "remove":
            target = backup_root / ("component-" + rule["id"] + "-" + expected)
            reject_link(target)
            if component.is_dir():
                if any(p.is_symlink() for p in component.rglob("*")):
                    raise RuntimeError("A catalog component contains a link and cannot be safely moved.")
                if not target.exists():
                    shutil.copytree(component, target)
                if component_fingerprint(target) != expected:
                    raise RuntimeError("The removed component backup did not verify.")
            else:
                if not target.exists():
                    atomic_write(target, safe_read(component, 64 * 1024 * 1024))
                if component_fingerprint(target) != expected:
                    raise RuntimeError("The removed component backup did not verify.")
            pending_removals.append((component, target, expected))
            removal_backup = "extension-conflict-backups/" + target.name
        incident_records.append({"id": "rule-" + rule["id"], "name": str(rule.get("name", entry)),
                                 "componentId": entry, "version": version_for(root, kind, entry), "kind": kind,
                                 "affectedFeature": str(rule.get("affectedFeature", "SpotLabs integration")),
                                 "evidence": evidence, "action": "removed" if action == "remove" else "disabled",
                                 "backup": removal_backup or backup_ref, "resolved": True, "restorable": True,
                                 "result": "Conflict registration removed and verified." if action == "disable" else
                                          "Registration disabled, then the catalogued component was moved to backup." ,
                                 "configBackup": backup_ref, "componentPath": str(rule["path"]),
                                 "componentBackup": removal_backup, "restoreOrdinal": 1, "restoreIndex": 0,
                                 "componentHash": expected, "resolution": action})

    changed = any(tokens(item["value"]) != replacements.get(item["key"], tokens(item["value"])) for item in options)
    transaction_valid = True
    if changed:
        updated = replace_registrations(text, options, replacements)
        atomic_write(config, updated)
        verified_text, verified_options = parse_ini(safe_read(config))
        for item in verified_options:
            names = [value.casefold() for value in tokens(item["value"])]
            if len(names) != len(set(names)):
                atomic_write(config, original)
                for incident in incident_records:
                    incident["action"], incident["resolved"], incident["restorable"] = "rolled-back", False, False
                    incident["result"] = "Registration verification failed; the original configuration was restored."
                transaction_valid = False
                break
        else:
            text, options = verified_text, verified_options

    if transaction_valid:
        try:
            for component, backup, expected in pending_removals:
                if component_fingerprint(component) != expected:
                    raise RuntimeError("The component changed during conflict handling; it was left in place.")
            for component, backup, expected in pending_removals:
                if component.is_dir():
                    shutil.rmtree(component)
                else:
                    component.unlink()
        except (OSError, RuntimeError):
            rollback_errors = []
            for component, backup, expected in reversed(pending_removals):
                try:
                    restore_missing_component(backup, component, expected)
                except (OSError, RuntimeError) as error:
                    rollback_errors.append(str(error))
            try:
                atomic_write(config, original)
            except OSError as error:
                rollback_errors.append(str(error))
            text, options = parse_ini(original)
            for incident in incident_records:
                if incident.get("resolution") == "remove":
                    incident["action"], incident["resolved"], incident["restorable"] = "rolled-back", False, False
                    incident["result"] = ("Removal failed; the previous registration was restored." if not rollback_errors else
                                           "Removal failed and automatic recovery was incomplete. Review the verified backup before proceeding.")
            transaction_valid = False

    current_inventory = inventory(root, options, safe_read(config))
    merged = {item["id"]: item for item in current_inventory}
    for item in report["items"]:
        if item.get("action") in ("disabled", "removed", "restored", "rolled-back"):
            merged[item["id"]] = item
    for item in incident_records:
        merged[item["id"]] = item
    report["items"] = list(merged.values())
    report["inventory"] = current_inventory
    report["generatedAt"] = datetime.now(timezone.utc).isoformat()
    report["catalogRevision"] = str(catalog.get("revision", "unconfigured"))
    report.setdefault("runs", []).append({"at": report["generatedAt"], "incidents": len(incident_records),
                                          "changed": changed, "sourceFingerprint": fingerprint})
    report["runs"] = report["runs"][-50:]
    try:
        save_report(report_path, report)
    except OSError as error:
        rollback_errors = []
        if changed:
            try:
                atomic_write(config, original)
            except OSError as restore_error:
                rollback_errors.append(str(restore_error))
        for component, backup, expected in reversed(pending_removals):
            try:
                restore_missing_component(backup, component, expected)
            except (OSError, RuntimeError) as restore_error:
                rollback_errors.append(str(restore_error))
        if rollback_errors:
            raise RuntimeError("The report could not be saved and automatic recovery was incomplete; review the verified backup.") from error
        raise
    print(json.dumps({"incidents": len(incident_records), "changed": changed, "report": report_path.name}))


def copy_component(source: Path, destination: Path) -> None:
    reject_link(source)
    if source.is_dir():
        if destination.exists():
            raise RuntimeError("The original extension path is already occupied; restore was not applied.")
        shutil.copytree(source, destination)
    elif source.is_file():
        if destination.exists():
            raise RuntimeError("The original extension path is already occupied; restore was not applied.")
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
    else:
        raise RuntimeError("The extension backup is unavailable.")


def remove_component(path: Path) -> None:
    reject_link(path)
    if path.is_dir():
        shutil.rmtree(path)
    elif path.exists():
        path.unlink()


def restore_missing_component(backup: Path, destination: Path, expected: str) -> bool:
    if component_fingerprint(backup) != expected:
        raise RuntimeError("The extension backup failed integrity verification.")
    if destination.exists():
        if component_fingerprint(destination) == expected:
            return False
        raise RuntimeError("A changed extension component was preserved; restore it manually from its verified backup.")
    copy_component(backup, destination)
    if component_fingerprint(destination) != expected:
        remove_component(destination)
        raise RuntimeError("The extension backup failed integrity verification.")
    return True


def restore(args) -> None:
    if not args.confirm_conflict_risk:
        raise RuntimeError("Restoring may reintroduce the conflict. Explicit confirmation is required.")
    report = load_report(args.report)
    item = next((entry for entry in report["items"] if entry.get("id") == args.id), None)
    if not item or not item.get("restorable") or item.get("action") not in ("disabled", "removed"):
        raise RuntimeError("That conflict report row is not restorable.")
    config, root = args.config, args.profile_root
    original = safe_read(config)
    text, options = parse_ini(original)
    kind, registration = item["kind"], item["componentId"]
    if kind not in REGISTRATION_KEYS or not registration or "|" in registration:
        raise RuntimeError("The conflict report entry is invalid.")
    values = []
    for option in options:
        if option["key"] == kind:
            values = tokens(option["value"])
            break
    component = None
    component_added = False
    if item.get("resolution") == "remove":
        component = checked_relative(root, item.get("componentPath", ""))
        backup_name = Path(item.get("componentBackup", "")).name
        if not backup_name or backup_name in (".", ".."):
            raise RuntimeError("The conflict report has no component backup.")
        backup = args.backup_root / backup_name
        expected = item.get("componentHash", "")
        if not re.fullmatch(r"[0-9a-f]{64}", expected):
            raise RuntimeError("The conflict report has no valid component fingerprint.")
        component_added = restore_missing_component(backup, component, expected)
    ordinal = int(item.get("restoreOrdinal", 1))
    changed = sum(value.casefold() == registration.casefold() for value in values) < ordinal
    try:
        if changed:
            index = max(0, min(int(item.get("restoreIndex", 0)), len(values)))
            values.insert(index, registration)
            atomic_write(config, replace_registrations(text, options, {kind: values}))
            _, verified_options = parse_ini(safe_read(config))
            actual = [value for option in verified_options if option["key"] == kind for value in tokens(option["value"])]
            if sum(value.casefold() == registration.casefold() for value in actual) < ordinal:
                raise RuntimeError("The original registration could not be restored safely.")
        item["action"], item["resolved"], item["restorable"] = "restored", False, False
        item["result"] = "Restored the selected component and registration; this may reintroduce the reported conflict."
        item["restoredAt"] = datetime.now(timezone.utc).isoformat()
        save_report(args.report, report)
    except (OSError, RuntimeError) as error:
        try:
            if changed:
                atomic_write(config, original)
            if component_added and component is not None:
                remove_component(component)
        except (OSError, RuntimeError) as restore_error:
            raise RuntimeError("Restoration failed and rollback was incomplete; check the report and verified backup.") from restore_error
        raise error
    print(json.dumps({"restored": item["id"], "warning": item["result"]}))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("reconcile", "restore"))
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--profile-root", type=Path, required=True)
    parser.add_argument("--backup-root", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--catalog", type=Path)
    parser.add_argument("--id", default="")
    parser.add_argument("--confirm-conflict-risk", action="store_true")
    args = parser.parse_args()
    try:
        if args.action == "reconcile":
            reconcile(args)
        else:
            if not args.id or len(args.id) > 80:
                raise RuntimeError("Choose a valid conflict report ID.")
            restore(args)
    except (OSError, UnicodeError, ValueError, RuntimeError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
