# SPDX-License-Identifier: GPL-3.0-or-later
"""Compact, backwards-compatible encoding for recordings embedded in .blend files."""

from __future__ import annotations

import base64
import binascii
import json
import zlib
from typing import Any

STORAGE_MAGIC = "BLENDER_REPLAY_ZLIB_BASE64_V1\n"


def encode_embedded_session(session: dict[str, Any]) -> str:
    """Encode compact JSON with a low-latency compression level."""
    raw = json.dumps(
        session,
        ensure_ascii=False,
        separators=(",", ":"),
        check_circular=False,
    ).encode("utf-8")
    compressed = zlib.compress(raw, level=3)
    payload = base64.b64encode(compressed).decode("ascii")
    return STORAGE_MAGIC + payload


def decode_embedded_session(value: str) -> dict[str, Any]:
    """Decode compressed recordings and legacy plain JSON recordings."""
    try:
        if value.startswith(STORAGE_MAGIC):
            payload = value[len(STORAGE_MAGIC) :]
            raw = zlib.decompress(base64.b64decode(payload, validate=True))
            result = json.loads(raw.decode("utf-8"))
        else:
            result = json.loads(value)
    except (binascii.Error, json.JSONDecodeError, UnicodeDecodeError, zlib.error) as exc:
        raise ValueError(f"Invalid embedded Blender Replay recording: {exc}") from exc
    if not isinstance(result, dict):
        raise ValueError("The embedded Blender Replay recording must be an object")
    return result
