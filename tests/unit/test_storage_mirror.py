"""Remote mirror tests. No network: the S3 client is a dict-backed fake."""
from __future__ import annotations

import io
from pathlib import Path

import pytest

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.services.storage import DatabaseMirror, S3Mirror, StorageFull, StorageService


class FakeS3:
    def __init__(self):
        self.objects: dict[str, bytes] = {}

    def upload_file(self, filename: str, bucket: str, key: str) -> None:
        self.objects[key] = Path(filename).read_bytes()

    def download_file(self, bucket: str, key: str, filename: str) -> None:
        data = self.objects[key]
        Path(filename).parent.mkdir(parents=True, exist_ok=True)
        Path(filename).write_bytes(data)

    def delete_object(self, Bucket: str, Key: str) -> None:  # noqa: N803 - boto3 keyword names
        self.objects.pop(Key, None)

    def list_objects_v2(self, Bucket: str, Prefix: str, ContinuationToken: str | None = None, **_: object):  # noqa: N803
        contents = [{"Key": key} for key in sorted(self.objects) if key.startswith(Prefix)]
        return {"Contents": contents, "IsTruncated": False}


@pytest.fixture()
def service(tmp_path: Path) -> tuple[StorageService, FakeS3]:
    fake = FakeS3()
    return StorageService(root=tmp_path / "storage", mirror=S3Mirror(fake, "bucket"), use_settings=False), fake


def test_upload_is_mirrored_and_lost_file_is_restored(service):
    storage, fake = service
    stored = storage.save_stream(io.BytesIO(b"media-bytes"), "wav", 1024)
    assert fake.objects[f"media/{stored.stored_name}"] == b"media-bytes"

    local = storage.resolve(stored.relative_path)
    local.unlink()
    assert not local.is_file()

    restored = storage.path_for_read(stored.relative_path)
    assert restored.is_file()
    assert restored.read_bytes() == b"media-bytes"


def test_evidence_directory_is_synced_and_deleted(service):
    storage, fake = service
    directory, _ = storage.evidence_dir("JOB-0042")
    (directory / "frame.png").write_bytes(b"png")
    (directory / "nested").mkdir()
    (directory / "nested" / "crop.png").write_bytes(b"crop")

    assert storage.sync_evidence_dir("JOB-0042") == 2
    assert "evidence/JOB-0042/frame.png" in fake.objects
    assert "evidence/JOB-0042/nested/crop.png" in fake.objects

    storage.delete_evidence_dir("JOB-0042")
    assert not any(key.startswith("evidence/JOB-0042/") for key in fake.objects)
    assert not directory.exists()


def test_delete_file_removes_both_copies(service):
    storage, fake = service
    stored = storage.save_stream(io.BytesIO(b"x"), "mp4", 1024)
    storage.delete_file(stored.relative_path)
    assert f"media/{stored.stored_name}" not in fake.objects
    assert not storage.resolve(stored.relative_path).is_file()


def test_database_mirror_keeps_a_copy(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'db.sqlite'}", future=True)
    factory = sessionmaker(bind=engine, future=True)
    storage = StorageService(root=tmp_path / "storage", mirror=DatabaseMirror(factory), use_settings=False)

    stored = storage.save_stream(io.BytesIO(b"db-bytes"), "wav", 1024)
    local = storage.resolve(stored.relative_path)
    local.unlink()

    restored = storage.path_for_read(stored.relative_path)
    assert restored.read_bytes() == b"db-bytes"

    directory, _ = storage.evidence_dir("JOB-0007")
    (directory / "crop.png").write_bytes(b"crop")
    assert storage.sync_evidence_dir("JOB-0007") == 1

    storage.delete_evidence_dir("JOB-0007")
    assert not directory.exists()
    storage.delete_file(stored.relative_path)
    local.unlink(missing_ok=True)
    assert not storage.path_for_read(stored.relative_path).is_file()


def test_database_mirror_refuses_uploads_over_the_limit(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'db.sqlite'}", future=True)
    factory = sessionmaker(bind=engine, future=True)
    storage = StorageService(root=tmp_path / "storage", mirror=DatabaseMirror(factory, limit_bytes=10), use_settings=False)

    storage.save_stream(io.BytesIO(b"12345"), "wav", 1024)
    with pytest.raises(StorageFull) as error:
        storage.save_stream(io.BytesIO(b"1234567890"), "wav", 1024)
    assert "Durable storage is full" in str(error.value)
    assert "STORAGE_MAX_BYTES" in str(error.value)

    # The refused file must not be left behind on the local disk either.
    leftovers = [p for p in (tmp_path / "storage" / "media").iterdir() if p.stat().st_size == 10]
    assert leftovers == []


def test_prune_removes_rows_without_a_record(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'db.sqlite'}", future=True)
    factory = sessionmaker(bind=engine, future=True)
    mirror = DatabaseMirror(factory)
    storage = StorageService(root=tmp_path / "storage", mirror=mirror, use_settings=False)

    kept = storage.save_stream(io.BytesIO(b"keep"), "wav", 1024)
    gone = storage.save_stream(io.BytesIO(b"gone"), "wav", 1024)
    directory, _ = storage.evidence_dir("JOB-0001")
    (directory / "frame.png").write_bytes(b"png")
    storage.sync_evidence_dir("JOB-0001")
    orphan_dir, _ = storage.evidence_dir("JOB-9999")
    (orphan_dir / "frame.png").write_bytes(b"old")
    storage.sync_evidence_dir("JOB-9999")

    removed = storage.prune_orphans({kept.relative_path}, ["evidence/JOB-0001/"])
    assert removed == 2  # the unused media file and the old job's evidence
    # Only the kept media file and the kept evidence are still stored remotely.
    assert mirror.usage_bytes() == len(b"keep") + len(b"png")

    # A local file that is gone now cannot come back from the durable copy.
    for path in (
        storage.resolve(gone.relative_path),
        storage.resolve("evidence/JOB-9999/frame.png"),
    ):
        path.unlink(missing_ok=True)
        assert not storage.path_for_read(str(path.relative_to(storage.root))).is_file()
    assert storage.path_for_read(kept.relative_path).is_file()


def test_local_backend_has_no_mirror(tmp_path: Path):
    storage = StorageService(root=tmp_path / "storage", use_settings=False)
    assert storage.mirror is None
    stored = storage.save_stream(io.BytesIO(b"x"), "wav", 1024)
    assert storage.path_for_read(stored.relative_path).is_file()
    storage.delete_evidence_dir("JOB-0001")
