# SPDX-License-Identifier: GPL-3.0-or-later
"""Persist recordings in Blender text data-blocks and portable JSON files."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import bpy

from .core import validate_session
from .recording_codec import decode_embedded_session, encode_embedded_session

TEXT_PREFIX = ".Blender Replay - "
_session_cache: dict[int, dict[str, Any]] = {}


def _safe_name(name: str) -> str:
    clean = "".join(character for character in name if character not in "\n\r\t")
    return clean.strip() or "Recording"


def write_session(context: bpy.types.Context, session: dict[str, Any]) -> bpy.types.Text:
    validate_session(session)
    text_name = context.scene.chronicle_session_text
    text = bpy.data.texts.get(text_name) if text_name else None
    if text is None:
        text = bpy.data.texts.new(TEXT_PREFIX + _safe_name(session.get("name", "Recording")))
        context.scene.chronicle_session_text = text.name
    text.clear()
    text.write(encode_embedded_session(session))
    _session_cache[text.as_pointer()] = session
    return text


def read_session(context: bpy.types.Context) -> dict[str, Any] | None:
    text = bpy.data.texts.get(context.scene.chronicle_session_text)
    if text is None:
        return None
    cached = _session_cache.get(text.as_pointer())
    if cached is not None:
        return cached
    try:
        session = validate_session(decode_embedded_session(text.as_string()))
    except ValueError:
        return None
    _session_cache[text.as_pointer()] = session
    return session


def clear_cache(text: bpy.types.Text | None = None) -> None:
    if text is None:
        _session_cache.clear()
    else:
        _session_cache.pop(text.as_pointer(), None)


def export_session(path: str, session: dict[str, Any]) -> None:
    validate_session(session)
    Path(path).write_text(
        json.dumps(session, indent=2, ensure_ascii=False, sort_keys=True),
        encoding="utf-8",
    )


def import_session(path: str) -> dict[str, Any]:
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    return validate_session(value)
