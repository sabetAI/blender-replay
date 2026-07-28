# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure-Python helpers shared by Blender Replay and its unit tests."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

SCHEMA_VERSION = 1
RECORDER_VERSION = "0.4.0"


def new_session(
    name: str,
    blender_version: str,
    scene_name: str,
    max_checkpoint_vertices: int,
) -> dict[str, Any]:
    """Return an empty, JSON-safe recording document."""
    return {
        "schema_version": SCHEMA_VERSION,
        "recorder_version": RECORDER_VERSION,
        "name": name.strip() or "Recording",
        "started_at": datetime.now(UTC).isoformat(),
        "blender_version": blender_version,
        "source_scene": scene_name,
        "settings": {
            "max_checkpoint_vertices": max_checkpoint_vertices,
        },
        "recording_state": "recording",
        "segments": [],
        "events": [],
        "mesh_blobs": {},
        "warnings": [],
    }


def validate_session(value: Any) -> dict[str, Any]:
    """Validate the stable parts of the on-disk recording contract."""
    if not isinstance(value, dict):
        raise ValueError("The recording root must be a JSON object")
    if value.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported schema version {value.get('schema_version')!r}; "
            f"expected {SCHEMA_VERSION}"
        )
    if not isinstance(value.get("events"), list):
        raise ValueError("The recording must contain an events list")
    if not isinstance(value.get("warnings", []), list):
        raise ValueError("The recording warnings must be a list")
    if not isinstance(value.get("segments", []), list):
        raise ValueError("The recording segments must be a list")
    if not isinstance(value.get("mesh_blobs", {}), dict):
        raise ValueError("The recording mesh blobs must be an object")
    state = value.get("recording_state")
    if state is not None and state not in {"recording", "paused", "stopped"}:
        raise ValueError(f"Unsupported recording state {state!r}")
    return value


def operator_identifier_to_path(identifier: str) -> tuple[str, str]:
    """Convert Blender's RNA operator identifier into a bpy.ops path."""
    if "_OT_" in identifier:
        namespace, operator = identifier.split("_OT_", 1)
        return namespace.lower(), operator
    if "." in identifier:
        namespace, operator = identifier.split(".", 1)
        return namespace.lower(), operator
    raise ValueError(f"Unrecognised Blender operator identifier: {identifier!r}")


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def stable_digest(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def coalesce_checkpoint(
    previous: dict[str, Any],
    current: dict[str, Any],
) -> dict[str, Any]:
    """Merge consecutive state deltas into one authoritative checkpoint."""
    merged = dict(previous)
    merged.update(current)

    keyed_collections = {
        "objects": "name",
        "materials": "name",
        "meshes": "object",
    }
    for collection, key in keyed_collections.items():
        values = {
            item[key]: item
            for item in previous.get(collection, [])
            if key in item
        }
        values.update(
            {
                item[key]: item
                for item in current.get(collection, [])
                if key in item
            }
        )
        merged[collection] = list(values.values())

    deleted = set(previous.get("deleted_objects", []))
    deleted.update(current.get("deleted_objects", []))
    restored = {item["name"] for item in current.get("objects", []) if "name" in item}
    deleted.difference_update(restored)
    for name in deleted:
        merged["objects"] = [
            item for item in merged["objects"] if item.get("name") != name
        ]
        merged["meshes"] = [
            item for item in merged["meshes"] if item.get("object") != name
        ]
    merged["deleted_objects"] = sorted(deleted)
    return merged


def intern_mesh_state(
    session: dict[str, Any],
    state: dict[str, Any],
) -> dict[str, Any]:
    """Store a mesh snapshot once and return a small checkpoint reference."""
    payload = {
        key: value
        for key, value in state.items()
        if key not in {"object", "mesh"}
    }
    blob_id = stable_digest(payload)
    session.setdefault("mesh_blobs", {}).setdefault(blob_id, payload)
    return {
        "object": state["object"],
        "mesh": state["mesh"],
        "digest": state.get("digest"),
        "blob": blob_id,
    }


def resolve_mesh_state(
    session: dict[str, Any],
    reference: dict[str, Any],
) -> dict[str, Any]:
    """Resolve new blob references while retaining legacy inline compatibility."""
    blob_id = reference.get("blob")
    if not blob_id:
        return reference
    payload = session.get("mesh_blobs", {}).get(blob_id)
    if not isinstance(payload, dict):
        raise ValueError(f"Missing mesh checkpoint blob {blob_id!r}")
    return {
        **payload,
        "object": reference["object"],
        "mesh": reference["mesh"],
        "digest": reference.get("digest", payload.get("digest")),
    }


def unseen_items(
    items: Iterable[tuple[int, str]],
    seen: dict[int, str],
) -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    """Split pointer/fingerprint pairs into new and mutated operator records."""
    new: list[tuple[int, str]] = []
    mutated: list[tuple[int, str]] = []
    for pointer, fingerprint in items:
        if pointer not in seen:
            new.append((pointer, fingerprint))
        elif seen[pointer] != fingerprint:
            mutated.append((pointer, fingerprint))
    return new, mutated
