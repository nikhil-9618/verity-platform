"""Private object storage with path-traversal protection.

The local filesystem is the working copy. When ``STORAGE_BACKEND=s3`` every
media file and every evidence artifact is also written to S3-compatible storage
(Cloudflare R2), and a missing local file is restored from there on read. That
keeps keys and links valid when the host disk is temporary.
"""
from __future__ import annotations

import hashlib
import logging
import os
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

from app.core.config import settings

logger = logging.getLogger(__name__)


class StorageError(ValueError):
    pass


class FileTooLarge(StorageError):
    pass


class StorageFull(StorageError):
    pass


@dataclass
class StoredFile:
    stored_name: str
    relative_path: str
    size_bytes: int
    sha256: str


class S3Mirror:
    """Thin S3-compatible client (Cloudflare R2) for durable copies."""

    def __init__(self, client: Any, bucket: str):
        self._client = client
        self._bucket = bucket

    @classmethod
    def from_settings(cls) -> "S3Mirror | None":
        if settings.STORAGE_BACKEND.strip().lower() != "s3":
            return None
        missing = [
            name
            for name, value in (
                ("S3_ENDPOINT_URL", settings.S3_ENDPOINT_URL),
                ("S3_BUCKET", settings.S3_BUCKET),
                ("S3_ACCESS_KEY_ID", settings.S3_ACCESS_KEY_ID),
                ("S3_SECRET_ACCESS_KEY", settings.S3_SECRET_ACCESS_KEY),
            )
            if not value.strip()
        ]
        if missing:
            raise StorageError("STORAGE_BACKEND=s3 needs: " + ", ".join(missing))
        import boto3  # imported lazily; local development does not need it
        from botocore.config import Config

        client = boto3.client(
            "s3",
            endpoint_url=settings.S3_ENDPOINT_URL,
            aws_access_key_id=settings.S3_ACCESS_KEY_ID,
            aws_secret_access_key=settings.S3_SECRET_ACCESS_KEY,
            region_name=settings.S3_REGION or "auto",
            config=Config(signature_version="s3v4", retries={"max_attempts": 3}),
        )
        return cls(client, settings.S3_BUCKET)

    def upload(self, local_path: Path, key: str) -> None:
        self._client.upload_file(str(local_path), self._bucket, key)

    def download(self, key: str, local_path: Path) -> bool:
        try:
            local_path.parent.mkdir(parents=True, exist_ok=True)
            self._client.download_file(self._bucket, key, str(local_path))
            return True
        except Exception as exc:  # noqa: BLE001 - a missing object is not fatal
            logger.warning("Object %s could not be restored: %s", key, exc)
            local_path.unlink(missing_ok=True)
            return False

    def delete(self, key: str, db: Any | None = None) -> None:
        try:
            self._client.delete_object(Bucket=self._bucket, Key=key)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Object %s could not be deleted: %s", key, exc)

    def delete_prefix(self, prefix: str, db: Any | None = None) -> None:
        try:
            token: str | None = None
            while True:
                kwargs: dict[str, Any] = {"Bucket": self._bucket, "Prefix": prefix}
                if token:
                    kwargs["ContinuationToken"] = token
                page = self._client.list_objects_v2(**kwargs)
                for item in page.get("Contents", []) or []:
                    self._client.delete_object(Bucket=self._bucket, Key=item["Key"])
                if not page.get("IsTruncated"):
                    break
                token = page.get("NextContinuationToken")
        except Exception as exc:  # noqa: BLE001
            logger.warning("Prefix %s could not be cleared: %s", prefix, exc)


def _format_size(value: int) -> str:
    value = max(0, int(value))
    if value >= 1024 * 1024:
        return f"{value / (1024 * 1024):.1f} MiB"
    if value >= 1024:
        return f"{value / 1024:.1f} KiB"
    return f"{value} bytes"


class DatabaseMirror:
    """Durable copy kept in the application database.

    Free and needs no extra account. Uploads live in the ``storage_objects``
    table and are written back to the local disk when a link is opened.
    """

    def __init__(self, session_factory: Any, limit_bytes: int | None = None):
        self._session_factory = session_factory
        self._ready = False
        self.limit_bytes = int(limit_bytes if limit_bytes is not None else settings.STORAGE_MAX_BYTES)

    @classmethod
    def from_settings(cls) -> "DatabaseMirror | None":
        if settings.STORAGE_BACKEND.strip().lower() not in ("postgres", "database"):
            return None
        from app.database.session import SessionLocal

        return cls(SessionLocal)

    def _ensure_table(self, db: Any) -> None:
        if self._ready:
            return
        from app.models.entities import StorageObject

        StorageObject.__table__.create(bind=db.get_bind(), checkfirst=True)
        self._ready = True

    def usage_bytes(self) -> int:
        from sqlalchemy import func

        from app.models.entities import StorageObject

        with self._session_factory() as db:
            self._ensure_table(db)
            return int(db.query(func.coalesce(func.sum(StorageObject.size_bytes), 0)).scalar() or 0)

    def object_count(self) -> int:
        from sqlalchemy import func

        from app.models.entities import StorageObject

        with self._session_factory() as db:
            self._ensure_table(db)
            return int(db.query(func.count(StorageObject.key)).scalar() or 0)

    def _ensure_room(self, db: Any, key: str, incoming: int) -> None:
        from sqlalchemy import func

        from app.models.entities import StorageObject

        used = int(db.query(func.coalesce(func.sum(StorageObject.size_bytes), 0)).scalar() or 0)
        previous = db.get(StorageObject, key)
        if previous is not None:
            used -= int(previous.size_bytes or 0)
        limit = self.limit_bytes
        if limit > 0 and used + incoming > limit:
            raise StorageFull(
                f"Durable storage is full: {_format_size(used)} of {_format_size(limit)} used, and this file "
                f"needs {_format_size(incoming)}. Delete old media or raise STORAGE_MAX_BYTES."
            )

    def upload(self, local_path: Path, key: str) -> None:
        from app.models.entities import StorageObject

        data = local_path.read_bytes()
        with self._session_factory() as db:
            self._ensure_table(db)
            self._ensure_room(db, key, len(data))
            db.merge(StorageObject(key=key, size_bytes=len(data), data=data))
            db.commit()

    def prune(self, media_keys: set[str], evidence_prefixes: list[str], db: Any | None = None) -> int:
        """Delete stored keys that no media record or job refers to anymore."""
        from app.models.entities import StorageObject

        removed = 0
        owns_session = db is None
        session = db or self._session_factory()
        try:
            self._ensure_table(session)
            keys = session.query(StorageObject.key).all()
            for (key,) in keys:
                if key.startswith("media/"):
                    orphan = key not in media_keys
                elif key.startswith("evidence/"):
                    orphan = not any(key.startswith(prefix) for prefix in evidence_prefixes)
                else:
                    orphan = False
                if orphan:
                    session.query(StorageObject).filter(StorageObject.key == key).delete(synchronize_session=False)
                    removed += 1
            if removed and owns_session:
                session.commit()
        finally:
            if owns_session:
                session.close()
        return removed

    def download(self, key: str, local_path: Path) -> bool:
        from app.models.entities import StorageObject

        with self._session_factory() as db:
            self._ensure_table(db)
            obj = db.get(StorageObject, key)
            if obj is None:
                return False
            local_path.parent.mkdir(parents=True, exist_ok=True)
            local_path.write_bytes(obj.data)
            return True

    def delete(self, key: str, db: Any | None = None) -> None:
        from app.models.entities import StorageObject

        if db is not None:
            # Reuse the caller's transaction: a second connection would block
            # on SQLite while the caller still holds the write lock.
            self._ensure_table(db)
            db.query(StorageObject).filter(StorageObject.key == key).delete(synchronize_session=False)
            db.flush()
            return
        with self._session_factory() as session:
            self._ensure_table(session)
            session.query(StorageObject).filter(StorageObject.key == key).delete(synchronize_session=False)
            session.commit()

    def delete_prefix(self, prefix: str, db: Any | None = None) -> None:
        from app.models.entities import StorageObject

        if db is not None:
            self._ensure_table(db)
            db.query(StorageObject).filter(StorageObject.key.like(f"{prefix}%")).delete(synchronize_session=False)
            db.flush()
            return
        with self._session_factory() as session:
            self._ensure_table(session)
            session.query(StorageObject).filter(StorageObject.key.like(f"{prefix}%")).delete(synchronize_session=False)
            session.commit()


class StorageService:
    def __init__(
        self,
        root: str | Path | None = None,
        mirror: S3Mirror | DatabaseMirror | None = None,
        use_settings: bool = True,
    ):
        self.root = Path(root if root is not None else settings.storage_root).resolve()
        (self.root / "media").mkdir(parents=True, exist_ok=True)
        (self.root / "evidence").mkdir(parents=True, exist_ok=True)
        if mirror is not None:
            self.mirror: S3Mirror | DatabaseMirror | None = mirror
        elif use_settings:
            self.mirror = DatabaseMirror.from_settings() or S3Mirror.from_settings()
        else:
            self.mirror = None

    def resolve(self, relative_path: str) -> Path:
        if not relative_path or "\x00" in relative_path:
            raise StorageError("Invalid storage path")
        candidate = (self.root / relative_path).resolve()
        if candidate != self.root and not candidate.is_relative_to(self.root):
            raise StorageError("Path escapes private storage")
        return candidate

    def path_for_read(self, relative_path: str) -> Path:
        """Return the local path, restoring the file from remote storage if needed."""
        path = self.resolve(relative_path)
        if path.is_file() or self.mirror is None:
            return path
        self.mirror.download(self.key_for(relative_path), path)
        return path

    @staticmethod
    def key_for(relative_path: str) -> str:
        return relative_path.replace(os.sep, "/").lstrip("/")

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
        if self.mirror is not None:
            try:
                self.mirror.upload(target, self.key_for(relative_path))
            except StorageFull:
                target.unlink(missing_ok=True)
                raise
            except Exception as exc:  # noqa: BLE001 - fail loudly: the durable copy is the point
                target.unlink(missing_ok=True)
                raise StorageError(f"Remote storage rejected the file: {exc}") from exc
        return StoredFile(stored_name=stored_name, relative_path=relative_path, size_bytes=size, sha256=digest.hexdigest())

    def evidence_dir(self, job_ref: str) -> tuple[Path, str]:
        if not job_ref.replace("-", "").isalnum():
            raise StorageError("Invalid job reference")
        rel = f"evidence/{job_ref}"
        path = self.resolve(rel)
        path.mkdir(parents=True, exist_ok=True)
        return path, rel

    def sync_evidence_dir(self, job_ref: str) -> int:
        """Copy every artifact of one job to remote storage. Returns the count uploaded."""
        if self.mirror is None:
            return 0
        rel = f"evidence/{job_ref}"
        directory = self.resolve(rel)
        if not directory.is_dir():
            return 0
        uploaded = 0
        for path in sorted(directory.rglob("*")):
            if not path.is_file():
                continue
            key = self.key_for(path.relative_to(self.root).as_posix())
            try:
                self.mirror.upload(path, key)
                uploaded += 1
            except Exception as exc:  # noqa: BLE001 - the result stays usable locally
                logger.warning("Evidence %s was not uploaded: %s", key, exc)
        return uploaded

    def delete_file(self, relative_path: str | None, db: Any | None = None) -> None:
        if not relative_path:
            return
        try:
            target = self.resolve(relative_path)
            if target.is_file():
                target.unlink()
            if self.mirror is not None:
                self.mirror.delete(self.key_for(relative_path), db)
        except StorageError:
            return

    def delete_evidence_dir(self, job_ref: str, db: Any | None = None) -> None:
        try:
            target = self.resolve(f"evidence/{job_ref}")
            if target.is_dir():
                shutil.rmtree(target)
            if self.mirror is not None:
                self.mirror.delete_prefix(f"evidence/{job_ref}/", db)
        except StorageError:
            return


    def prune_orphans(self, media_keys: set[str], evidence_prefixes: list[str], db: Any | None = None) -> int:
        prune = getattr(self.mirror, "prune", None)
        if prune is None:
            return 0
        return int(prune(media_keys, evidence_prefixes, db))


def get_storage() -> StorageService:
    return StorageService(settings.storage_root)
