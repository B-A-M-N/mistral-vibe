from __future__ import annotations

from pathlib import Path

from vibe.core.source_manifest.hasher import content_hash, file_hash, merkle_root


def test_content_hash_deterministic() -> None:
    h1 = content_hash(b"hello world")
    h2 = content_hash(b"hello world")
    assert h1 == h2


def test_content_hash_different_inputs() -> None:
    h1 = content_hash(b"hello")
    h2 = content_hash(b"world")
    assert h1 != h2


def test_content_hash_format() -> None:
    h = content_hash(b"test")
    assert h.startswith("sha256:")
    assert len(h) == len("sha256:") + 64


def test_file_hash_existing(tmp_path: Path) -> None:
    p = tmp_path / "test.txt"
    p.write_bytes(b"file content")
    h = file_hash(p)
    assert h == content_hash(b"file content")


def test_file_hash_missing(tmp_path: Path) -> None:
    p = tmp_path / "nonexistent.txt"
    assert file_hash(p) == "sha256:missing"


def test_merkle_root_empty() -> None:
    h = merkle_root([])
    assert h == content_hash(b"")


def test_merkle_root_ordering() -> None:
    h1 = merkle_root(["a", "b"])
    h2 = merkle_root(["b", "a"])
    assert h1 == h2


def test_merkle_root_different() -> None:
    h1 = merkle_root(["a"])
    h2 = merkle_root(["b"])
    assert h1 != h2
