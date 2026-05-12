from __future__ import annotations

from pathlib import Path

from vibe.core.source_manifest.hasher import content_hash
from vibe.core.source_manifest.models import (
    ManifestAction,
    ManifestEntry,
    SourceManifest,
)
from vibe.core.source_manifest.reapply import ManifestReapplier


def _make_entry(
    action: ManifestAction,
    path: str,
    content_hash: str,
    previous_hash: str | None = None,
    metadata: dict | None = None,
) -> ManifestEntry:
    return ManifestEntry(
        action=action,
        path=path,
        content_hash=content_hash,
        previous_hash=previous_hash,
        tool_name="test",
        metadata=metadata or {},
    )


def test_verify_applied(tmp_path: Path) -> None:
    p = tmp_path / "test.txt"
    p.write_bytes(b"content")
    h = content_hash(b"content")
    entry = _make_entry(ManifestAction.WRITE_FILE, str(p), h, content_hash(b"old"))
    manifest = SourceManifest(entries=[entry])
    reapplier = ManifestReapplier(manifest)
    results = reapplier.verify()
    assert results[0][1] == "APPLIED"


def test_verify_needs_reapply(tmp_path: Path) -> None:
    p = tmp_path / "test.txt"
    p.write_bytes(b"old")
    entry = _make_entry(
        ManifestAction.WRITE_FILE, str(p), content_hash(b"new"), content_hash(b"old")
    )
    manifest = SourceManifest(entries=[entry])
    reapplier = ManifestReapplier(manifest)
    results = reapplier.verify()
    assert results[0][1] == "NEEDS_REAPPLY"


def test_verify_conflict(tmp_path: Path) -> None:
    p = tmp_path / "test.txt"
    p.write_bytes(b"something_else")
    entry = _make_entry(
        ManifestAction.WRITE_FILE, str(p), content_hash(b"new"), content_hash(b"old")
    )
    manifest = SourceManifest(entries=[entry])
    reapplier = ManifestReapplier(manifest)
    results = reapplier.verify()
    assert results[0][1] == "CONFLICT"


def test_verify_file_missing(tmp_path: Path) -> None:
    entry = _make_entry(
        ManifestAction.WRITE_FILE,
        str(tmp_path / "missing.txt"),
        content_hash(b"new"),
        content_hash(b"old"),
    )
    manifest = SourceManifest(entries=[entry])
    reapplier = ManifestReapplier(manifest)
    results = reapplier.verify()
    assert results[0][1] == "FILE_MISSING"


def test_reapply_dry_run(tmp_path: Path) -> None:
    p = tmp_path / "test.txt"
    p.write_bytes(b"old")
    entry = _make_entry(
        ManifestAction.WRITE_FILE,
        str(p),
        content_hash(b"new"),
        content_hash(b"old"),
        metadata={"content_bytes": b"new"},
    )
    manifest = SourceManifest(entries=[entry])
    reapplier = ManifestReapplier(manifest)
    results = reapplier.reapply(dry_run=True)
    assert len(results) == 1
    assert results[0][1] is True
    assert "Would" in results[0][2]
    assert p.read_bytes() == b"old"


def test_reapply_write_file(tmp_path: Path) -> None:
    p = tmp_path / "test.txt"
    p.write_bytes(b"old")
    entry = _make_entry(
        ManifestAction.WRITE_FILE,
        str(p),
        content_hash(b"new"),
        content_hash(b"old"),
        metadata={"content_bytes": b"new"},
    )
    manifest = SourceManifest(entries=[entry])
    reapplier = ManifestReapplier(manifest)
    results = reapplier.reapply(dry_run=False)
    assert len(results) == 1
    assert results[0][1] is True
    assert p.read_bytes() == b"new"


def test_reapply_bash_warns(tmp_path: Path) -> None:
    p = tmp_path / "test.txt"
    p.write_bytes(b"old")
    entry = _make_entry(
        ManifestAction.BASH_MODIFY,
        str(p),
        content_hash(b"new"),
        content_hash(b"old"),
        metadata={"command": "sed -i s/old/new/g test.txt"},
    )
    manifest = SourceManifest(entries=[entry])
    reapplier = ManifestReapplier(manifest)
    results = reapplier.reapply()
    assert len(results) == 1
    assert results[0][1] is False
    assert "Cannot auto-reapply bash" in results[0][2]
