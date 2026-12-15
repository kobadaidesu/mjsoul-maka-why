"""Pseudonymous local game keys for the review table."""

import hashlib
import hmac
import os
import secrets
import tempfile
from functools import lru_cache
from pathlib import Path


@lru_cache(maxsize=2)
def local_secret(path: Path) -> bytes:
    if not path.exists():
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        # Publish a complete secret once, even if two builds start together.
        with tempfile.NamedTemporaryFile(dir=path.parent) as f:
            f.write(secrets.token_bytes(32))
            f.flush()
            try:
                os.link(f.name, path)
            except FileExistsError:
                pass
    if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o077:
        raise RuntimeError("Review key must be a private regular file")
    key = path.read_bytes()
    if len(key) != 32:
        raise RuntimeError("Invalid review key")
    return key


def replay_key(game_id: str, path: Path) -> str:
    return hmac.new(
        local_secret(path), b"review-game\0" + game_id.encode(), hashlib.sha256
    ).hexdigest()
