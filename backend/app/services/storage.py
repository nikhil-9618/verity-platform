"""Private local object storage with path-traversal protection.

The interface is intentionally small so an S3-compatible driver can replace the
local filesystem driver for production (see docs/security.md).
"""
from __future__ import annotations

import hashlib
import os
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from app.core.config import settings


class StorageError(ValueError):
    pass


class FileTooLarge(StorageError):
    pass


@dataclass
class StoredFile:
    stored_name: str
    relative_path: str
    size_bytes: int
    sha256: str


class StorageService:
    def __init__(self, root: str | Path | None = None):
        self.root = Path(root if root is not None else settings.storage_root).resolve()
        (self.root / "media").mkdir(parents=True, exist_ok=True)
        (self.root / "evidence").mkdir(parents=True, exist_ok=True)

    def resolve(self, relative_path: str) -> Path:
        if not relative_path or "\x00" in relative_path:
            raise StorageError("Invalid storage path")
        candidate = (self.root / relative_path).resolve()
        if candidate != self.root and not candidate.is_relative_to(self.root):
            raise StorageError("Path escapes private storage")
        return candidate

    def save_stream(self, file_obj: BinaryIO, extension: str, max_bytes: int) -> StoredFile:
        extension = extension.lower().lstrip(".")
        if not extension.isalnum() or len(extension) > 8:
            raise StorageError("Invalid file extension")
        stored_name = f"{uuid.uuid4().hex}.{extension}"
        relative_path = f"media/{stored_name}"
        target = self.resolve(relative_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        size = 0
        try:
            with target.open("wb") as out:
                while True:
                    chunk = file_obj.read(1024 * 1024)
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > max_bytes:
                        raise FileTooLarge("Upload exceeds the configured size limit")
                    digest.update(chunk)
                    out.write(chunk)
            if size == 0:
                raise StorageError("Uploaded file is empty")
        except Exception:
            target.unlink(missing_ok=True)
            raise
        try:
            os.chmod(target, 0o640)
        except OSError:
            pass
        return StoredFile(stored_name=stored_name, relative_path=relative_path, size_bytes=size, sha256=digest.hexdigest())

    def evidence_dir(self, job_ref: str) -> tuple[Path, str]:
        if not job_ref.replace("-", "").isalnum():
            raise StorageError("Invalid job reference")
        rel = f"evidence/{job_ref}"
        path = self.resolve(rel)
        path.mkdir(parents=True, exist_ok=True)
        return path, rel

    def delete_file(self, relative_path: str | None) -> None:
        if not relative_path:
            return
        try:
            target = self.resolve(relative_path)
            if target.is_file():
                target.unlink()
        except StorageError:
            return

    def delete_evidence_dir(self, job_ref: str) -> None:
        try:
            target = self.resolve(f"evidence/{job_ref}")
            if target.is_dir():
                shutil.rmtree(target)
        except StorageError:
            return


def get_storage() -> StorageService:
    return StorageService(settings.storage_root)
