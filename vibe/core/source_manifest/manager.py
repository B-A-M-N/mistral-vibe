from __future__ import annotations

from datetime import UTC, datetime
import json
from pathlib import Path

from vibe.core.logger import logger
from vibe.core.scratchpad import is_scratchpad_path
from vibe.core.source_manifest.hasher import content_hash, file_hash, merkle_root
from vibe.core.source_manifest.models import (
    ManifestAction,
    ManifestEntry,
    SourceManifest,
)


class SourceManifestManager:
    def __init__(self, manifests_dir: Path) -> None:
        self._manifests_dir = manifests_dir
        self._current = SourceManifest()

    def record_write(
        self, path: str, content_bytes: bytes, tool_name: str
    ) -> ManifestEntry | None:
        if is_scratchpad_path(path):
            return None
        previous_hash = file_hash(Path(path))
        entry = ManifestEntry(
            action=ManifestAction.WRITE_FILE,
            path=str(path),
            content_hash=content_hash(content_bytes),
            previous_hash=previous_hash if previous_hash != "sha256:missing" else None,
            tool_name=tool_name,
            metadata={"bytes_written": len(content_bytes)},
        )
        self._current.entries.append(entry)
        return entry

    def record_patch(
        self,
        path: str,
        search_replace_blocks: list[dict[str, str]],
        post_patch_content: bytes,
        tool_name: str,
    ) -> ManifestEntry | None:
        if is_scratchpad_path(path):
            return None
        previous_hash = file_hash(Path(path))
        entry = ManifestEntry(
            action=ManifestAction.SEARCH_REPLACE,
            path=str(path),
            content_hash=content_hash(post_patch_content),
            previous_hash=previous_hash if previous_hash != "sha256:missing" else None,
            tool_name=tool_name,
            metadata={"search_replace_pairs": search_replace_blocks},
        )
        self._current.entries.append(entry)
        return entry

    def record_bash_modify(
        self,
        path: str,
        before_bytes: bytes | None,
        after_bytes: bytes,
        command: str,
        tool_name: str,
    ) -> ManifestEntry | None:
        if is_scratchpad_path(path):
            return None
        entry = ManifestEntry(
            action=ManifestAction.BASH_MODIFY,
            path=str(path),
            content_hash=content_hash(after_bytes),
            previous_hash=content_hash(before_bytes)
            if before_bytes is not None
            else None,
            tool_name=tool_name,
            metadata={"command": command},
        )
        self._current.entries.append(entry)
        return entry

    def record_config_change(
        self, config_path: str, before_toml: str, after_toml: str
    ) -> ManifestEntry | None:
        entry = ManifestEntry(
            action=ManifestAction.CONFIG_CHANGE,
            path=config_path,
            content_hash=content_hash(after_toml.encode("utf-8")),
            previous_hash=content_hash(before_toml.encode("utf-8")),
            tool_name="config",
            metadata={},
        )
        self._current.entries.append(entry)
        return entry

    def save_manifest(self, trigger: str = "manual") -> Path | None:
        if not self._current.entries:
            return None
        self._current.trigger = trigger
        self._current.created_at = datetime.now(UTC).isoformat()
        hashes = [e.content_hash for e in self._current.entries]
        self._current.manifest_hash = merkle_root(hashes)
        self._manifests_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
        short_hash = self._current.manifest_hash[-8:]
        filename = f"{timestamp}-{short_hash}.json"
        target = self._manifests_dir / filename
        try:
            payload = self._current.model_dump(mode="json")
            target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
            logger.info(
                "Saved source manifest: %s (%d entries)",
                target,
                len(self._current.entries),
            )
        except OSError as exc:
            logger.warning("Failed to save source manifest: %s", exc)
            return None
        self._current = SourceManifest()
        return target

    def load_latest_manifest(self) -> SourceManifest | None:
        manifests = self.list_manifests()
        if not manifests:
            return None
        return self.get_manifest(manifests[0])

    def list_manifests(self) -> list[Path]:
        if not self._manifests_dir.exists():
            return []
        files = sorted(self._manifests_dir.glob("*.json"), reverse=True)
        return files

    def get_manifest(self, path: Path) -> SourceManifest | None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return SourceManifest.model_validate(data)
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Failed to load manifest %s: %s", path, exc)
            return None
