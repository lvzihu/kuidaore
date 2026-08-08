from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath


DATA_DIR = Path(__file__).resolve().parent.parent / "data"
BACKUP_DIR = DATA_DIR / "backups"
BACKUP_FORMAT = 1


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _safe_name(name: str) -> str:
    candidate = Path(name).name
    if candidate != name or not candidate.endswith(".zip"):
        raise ValueError("Backup name must be a local .zip filename.")
    return candidate


def create_backup(*, label: str = "manual") -> dict:
    """Create an owner-only, local backup containing data but never `.env`."""
    now = datetime.now(timezone.utc)
    safe_label = "".join(char for char in label.lower() if char.isalnum() or char == "-")[:24]
    safe_label = safe_label or "manual"
    name = f"kuidaore-{now.strftime('%Y%m%dT%H%M%SZ')}-{safe_label}.zip"
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    target = BACKUP_DIR / name

    files: list[dict] = []
    payloads: list[tuple[str, bytes]] = []
    if DATA_DIR.exists():
        for path in sorted(DATA_DIR.rglob("*")):
            if not path.is_file() or BACKUP_DIR in path.parents:
                continue
            relative = path.relative_to(DATA_DIR).as_posix()
            data = path.read_bytes()
            files.append({"path": relative, "sha256": _digest(data), "bytes": len(data)})
            payloads.append((relative, data))

    manifest = {
        "format": BACKUP_FORMAT,
        "created_at": now.isoformat(),
        "label": safe_label,
        "contains_private_profile": any(
            item["path"].endswith("booking-profile.json")
            or item["path"].endswith("booking-contact.json")
            for item in files
        ),
        "files": files,
    }
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest, indent=2) + "\n")
        for relative, data in payloads:
            archive.writestr(f"data/{relative}", data)
    target.chmod(0o600)
    return {**manifest, "name": name, "size_bytes": target.stat().st_size}


def _read_and_validate(path: Path) -> tuple[dict, list[tuple[str, bytes]]]:
    try:
        archive = zipfile.ZipFile(path)
    except (FileNotFoundError, zipfile.BadZipFile) as error:
        raise ValueError("Backup is missing or invalid.") from error
    with archive:
        try:
            manifest = json.loads(archive.read("manifest.json"))
        except (KeyError, json.JSONDecodeError) as error:
            raise ValueError("Backup manifest is missing or invalid.") from error
        if manifest.get("format") != BACKUP_FORMAT:
            raise ValueError("Unsupported backup format.")
        payloads = []
        for item in manifest.get("files", []):
            relative = str(item.get("path", ""))
            parts = PurePosixPath(relative).parts
            if not relative or relative.startswith("/") or ".." in parts:
                raise ValueError("Backup contains an unsafe path.")
            try:
                data = archive.read(f"data/{relative}")
            except KeyError as error:
                raise ValueError(f"Backup is missing {relative}.") from error
            if _digest(data) != item.get("sha256"):
                raise ValueError(f"Backup integrity check failed for {relative}.")
            payloads.append((relative, data))
        return manifest, payloads


def list_backups() -> list[dict]:
    if not BACKUP_DIR.exists():
        return []
    results = []
    for path in sorted(BACKUP_DIR.glob("*.zip"), reverse=True):
        try:
            manifest, _ = _read_and_validate(path)
        except ValueError:
            results.append({"name": path.name, "valid": False, "size_bytes": path.stat().st_size})
            continue
        results.append(
            {
                "name": path.name,
                "valid": True,
                "created_at": manifest["created_at"],
                "label": manifest["label"],
                "file_count": len(manifest["files"]),
                "contains_private_profile": manifest["contains_private_profile"],
                "size_bytes": path.stat().st_size,
            }
        )
    return results


def restore_backup(name: str, *, confirm: str) -> dict:
    """Verify and merge a backup locally after preserving current state."""
    if confirm != "RESTORE_LOCAL_BACKUP":
        raise ValueError("Restore requires RESTORE_LOCAL_BACKUP confirmation.")
    source = BACKUP_DIR / _safe_name(name)
    manifest, payloads = _read_and_validate(source)
    safety = create_backup(label="before-restore")
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(dir=DATA_DIR.parent) as temp_dir:
        staging = Path(temp_dir)
        for relative, data in payloads:
            staged = staging / relative
            staged.parent.mkdir(parents=True, exist_ok=True)
            staged.write_bytes(data)
        for relative, _ in payloads:
            staged = staging / relative
            destination = DATA_DIR / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            temporary = destination.with_suffix(destination.suffix + ".restore")
            shutil.copyfile(staged, temporary)
            os.replace(temporary, destination)
            if relative.endswith("booking-profile.json") or relative.endswith("booking-contact.json"):
                destination.chmod(0o600)
    return {
        "restored": name,
        "files_restored": len(manifest["files"]),
        "safety_backup": safety["name"],
    }
