from __future__ import annotations

from vibe.core.source_manifest.models import (
    ManifestAction,
    ManifestEntry,
    SourceManifest,
)


def test_manifest_action_values() -> None:
    assert ManifestAction.WRITE_FILE == "write_file"
    assert ManifestAction.SEARCH_REPLACE == "search_replace"
    assert ManifestAction.BASH_MODIFY == "bash_modify"
    assert ManifestAction.CONFIG_CHANGE == "config_change"


def test_manifest_entry_creation() -> None:
    entry = ManifestEntry(
        action=ManifestAction.WRITE_FILE,
        path="/tmp/test.py",
        content_hash="sha256:abc123",
        tool_name="write_file",
    )
    assert entry.action == ManifestAction.WRITE_FILE
    assert entry.path == "/tmp/test.py"
    assert entry.content_hash == "sha256:abc123"
    assert entry.previous_hash is None
    assert entry.timestamp


def test_manifest_entry_with_previous_hash() -> None:
    entry = ManifestEntry(
        action=ManifestAction.SEARCH_REPLACE,
        path="/tmp/test.py",
        content_hash="sha256:new",
        previous_hash="sha256:old",
        tool_name="search_replace",
        metadata={"search_replace_pairs": [{"search": "a", "replace": "b"}]},
    )
    assert entry.previous_hash == "sha256:old"
    assert entry.metadata["search_replace_pairs"] == [{"search": "a", "replace": "b"}]


def test_source_manifest_roundtrip() -> None:
    entry = ManifestEntry(
        action=ManifestAction.WRITE_FILE,
        path="/tmp/test.py",
        content_hash="sha256:abc",
        tool_name="write_file",
    )
    manifest = SourceManifest(
        vibe_version="2.9.6",
        trigger="manual",
        entries=[entry],
        manifest_hash="sha256:root",
    )
    dumped = manifest.model_dump()
    restored = SourceManifest.model_validate(dumped)
    assert restored.version == 1
    assert restored.vibe_version == "2.9.6"
    assert restored.trigger == "manual"
    assert len(restored.entries) == 1
    assert restored.entries[0].path == "/tmp/test.py"
    assert restored.manifest_hash == "sha256:root"
