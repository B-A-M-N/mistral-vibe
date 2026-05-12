from __future__ import annotations

from pathlib import Path

from vibe.core.source_manifest.hasher import content_hash
from vibe.core.source_manifest.manager import SourceManifestManager
from vibe.core.source_manifest.models import ManifestAction


def test_record_write(tmp_path: Path) -> None:
    mgr = SourceManifestManager(tmp_path)
    p = tmp_path / "test.txt"
    p.write_bytes(b"old content")
    entry = mgr.record_write(str(p), b"new content", "write_file")
    assert entry is not None
    assert entry.action == ManifestAction.WRITE_FILE
    assert entry.content_hash == content_hash(b"new content")
    assert entry.previous_hash == content_hash(b"old content")
    assert len(mgr._current.entries) == 1


def test_record_write_new_file(tmp_path: Path) -> None:
    mgr = SourceManifestManager(tmp_path)
    entry = mgr.record_write(str(tmp_path / "new.txt"), b"fresh", "write_file")
    assert entry is not None
    assert entry.previous_hash is None


def test_record_patch(tmp_path: Path) -> None:
    mgr = SourceManifestManager(tmp_path)
    p = tmp_path / "test.py"
    p.write_text("def old_func(): pass")
    blocks = [{"search": "old_func", "replace": "new_func"}]
    entry = mgr.record_patch(str(p), blocks, b"def new_func(): pass", "search_replace")
    assert entry is not None
    assert entry.action == ManifestAction.SEARCH_REPLACE
    assert entry.metadata["search_replace_pairs"] == blocks


def test_record_bash_modify(tmp_path: Path) -> None:
    mgr = SourceManifestManager(tmp_path)
    entry = mgr.record_bash_modify(
        str(tmp_path / "file.txt"),
        b"before",
        b"after",
        "sed -i 's/before/after/g'",
        "bash",
    )
    assert entry is not None
    assert entry.action == ManifestAction.BASH_MODIFY
    assert entry.metadata["command"] == "sed -i 's/before/after/g'"


def test_record_config_change(tmp_path: Path) -> None:
    mgr = SourceManifestManager(tmp_path)
    entry = mgr.record_config_change(
        str(tmp_path / "config.toml"), 'key = "old"', 'key = "new"'
    )
    assert entry is not None
    assert entry.action == ManifestAction.CONFIG_CHANGE
    assert entry.tool_name == "config"


def test_save_and_load_manifest(tmp_path: Path) -> None:
    mgr = SourceManifestManager(tmp_path)
    p = tmp_path / "test.txt"
    p.write_bytes(b"old")
    mgr.record_write(str(p), b"new", "write_file")
    path = mgr.save_manifest(trigger="test")
    assert path is not None
    assert path.exists()

    loaded = mgr.get_manifest(path)
    assert loaded is not None
    assert loaded.trigger == "test"
    assert len(loaded.entries) == 1
    assert loaded.manifest_hash != ""


def test_save_empty_manifest_returns_none(tmp_path: Path) -> None:
    mgr = SourceManifestManager(tmp_path)
    result = mgr.save_manifest()
    assert result is None


def test_list_manifests(tmp_path: Path) -> None:
    mgr = SourceManifestManager(tmp_path)
    mgr.record_write(str(tmp_path / "a.txt"), b"a", "write_file")
    mgr.save_manifest(trigger="first")
    mgr.record_write(str(tmp_path / "b.txt"), b"b", "write_file")
    mgr.save_manifest(trigger="second")

    manifests = mgr.list_manifests()
    assert len(manifests) == 2
    assert manifests[0].name > manifests[1].name


def test_load_latest_manifest(tmp_path: Path) -> None:
    mgr = SourceManifestManager(tmp_path)
    mgr.record_write(str(tmp_path / "a.txt"), b"a", "write_file")
    mgr.save_manifest(trigger="first")
    mgr.record_write(str(tmp_path / "b.txt"), b"b", "write_file")
    mgr.save_manifest(trigger="second")

    latest = mgr.load_latest_manifest()
    assert latest is not None
    assert latest.trigger == "second"
