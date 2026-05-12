from __future__ import annotations

import hashlib
from pathlib import Path


def content_hash(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def file_hash(path: Path) -> str:
    try:
        return content_hash(path.read_bytes())
    except FileNotFoundError:
        return "sha256:missing"
    except OSError:
        return "sha256:error"


def merkle_root(hashes: list[str]) -> str:
    if not hashes:
        return content_hash(b"")
    sorted_hashes = sorted(hashes)
    combined = "".join(sorted_hashes).encode("utf-8")
    return content_hash(combined)
