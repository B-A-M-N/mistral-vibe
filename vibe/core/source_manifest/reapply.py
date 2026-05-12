from __future__ import annotations

from pathlib import Path
from typing import cast

from vibe.core.source_manifest.hasher import file_hash
from vibe.core.source_manifest.models import (
    ManifestAction,
    ManifestEntry,
    SourceManifest,
)

_REAPPLY_STATUS_APPLIED = "APPLIED"
_REAPPLY_STATUS_NEEDS_REAPPLY = "NEEDS_REAPPLY"
_REAPPLY_STATUS_CONFLICT = "CONFLICT"
_REAPPLY_STATUS_FILE_MISSING = "FILE_MISSING"


class ManifestReapplier:
    def __init__(self, manifest: SourceManifest) -> None:
        self._manifest = manifest

    def verify(self) -> list[tuple[ManifestEntry, str]]:
        results: list[tuple[ManifestEntry, str]] = []
        for entry in self._manifest.entries:
            current_hash = file_hash(Path(entry.path))
            if current_hash == entry.content_hash:
                results.append((entry, _REAPPLY_STATUS_APPLIED))
            elif current_hash == entry.previous_hash:
                results.append((entry, _REAPPLY_STATUS_NEEDS_REAPPLY))
            elif current_hash == "sha256:missing":
                results.append((entry, _REAPPLY_STATUS_FILE_MISSING))
            else:
                results.append((entry, _REAPPLY_STATUS_CONFLICT))
        return results

    def reapply(self, dry_run: bool = False) -> list[tuple[ManifestEntry, bool, str]]:
        results: list[tuple[ManifestEntry, bool, str]] = []
        for entry, status in self.verify():
            if status != _REAPPLY_STATUS_NEEDS_REAPPLY:
                continue
            result = self._reapply_entry(entry, dry_run)
            if result is not None:
                results.append(result)
        return results

    def _reapply_entry(
        self, entry: ManifestEntry, dry_run: bool
    ) -> tuple[ManifestEntry, bool, str] | None:
        if entry.action == ManifestAction.WRITE_FILE:
            return self._reapply_write(entry, dry_run)
        if entry.action == ManifestAction.SEARCH_REPLACE:
            return self._reapply_patch(entry, dry_run)
        if entry.action == ManifestAction.BASH_MODIFY:
            cmd = entry.metadata.get("command", "unknown")
            return (entry, False, f"Cannot auto-reapply bash command: {cmd}")
        if entry.action == ManifestAction.CONFIG_CHANGE:
            return self._reapply_config(entry, dry_run)
        return None

    def _reapply_write(
        self, entry: ManifestEntry, dry_run: bool
    ) -> tuple[ManifestEntry, bool, str]:
        raw = entry.metadata.get("content_bytes")
        if not isinstance(raw, (bytes, bytearray)):
            return (entry, False, "No content_bytes in metadata")
        content_bytes = cast(bytes, raw)
        if dry_run:
            return (entry, True, "Would write file")
        try:
            Path(entry.path).write_bytes(content_bytes)
            return (entry, True, "Written")
        except OSError as exc:
            return (entry, False, str(exc))

    def _reapply_patch(
        self, entry: ManifestEntry, dry_run: bool
    ) -> tuple[ManifestEntry, bool, str]:
        raw = entry.metadata.get("search_replace_pairs", [])
        if not isinstance(raw, list):
            return (entry, False, "No search_replace_pairs in metadata")
        pairs = cast(list[dict[str, str]], raw)
        if dry_run:
            return (entry, True, f"Would replay {len(pairs)} search/replace pairs")
        try:
            path = Path(entry.path)
            content = path.read_text(encoding="utf-8")
            for pair in pairs:
                content = content.replace(
                    pair.get("search", ""), pair.get("replace", ""), 1
                )
            path.write_text(content, encoding="utf-8")
            return (entry, True, f"Replayed {len(pairs)} pairs")
        except OSError as exc:
            return (entry, False, str(exc))

    def _reapply_config(
        self, entry: ManifestEntry, dry_run: bool
    ) -> tuple[ManifestEntry, bool, str]:
        raw = entry.metadata.get("after_toml")
        if not isinstance(raw, str):
            return (entry, False, "No after_toml in metadata")
        after_toml = cast(str, raw)
        if dry_run:
            return (entry, True, "Would write config")
        try:
            Path(entry.path).write_text(after_toml, encoding="utf-8")
            return (entry, True, "Config written")
        except OSError as exc:
            return (entry, False, str(exc))
