from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum, auto

from pydantic import BaseModel, ConfigDict, Field


class ManifestAction(StrEnum):
    WRITE_FILE = auto()
    SEARCH_REPLACE = auto()
    BASH_MODIFY = auto()
    CONFIG_CHANGE = auto()


class ManifestEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: ManifestAction
    path: str
    content_hash: str
    previous_hash: str | None = None
    timestamp: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    tool_name: str = ""
    metadata: dict[str, object] = Field(default_factory=dict)


class SourceManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = 1
    vibe_version: str = ""
    created_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    trigger: str = "manual"
    entries: list[ManifestEntry] = Field(default_factory=list)
    manifest_hash: str = ""
