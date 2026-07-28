import json
import unittest

from core import (
    canonical_json,
    coalesce_checkpoint,
    intern_mesh_state,
    new_session,
    operator_identifier_to_path,
    resolve_mesh_state,
    stable_digest,
    unseen_items,
    validate_session,
)
from recording_codec import STORAGE_MAGIC, decode_embedded_session, encode_embedded_session


class CoreTests(unittest.TestCase):
    def test_operator_identifier_supports_rna_and_python_forms(self):
        self.assertEqual(operator_identifier_to_path("MESH_OT_subdivide"), ("mesh", "subdivide"))
        self.assertEqual(operator_identifier_to_path("mesh.subdivide"), ("mesh", "subdivide"))

    def test_operator_identifier_rejects_unknown_form(self):
        with self.assertRaisesRegex(ValueError, "Unrecognised"):
            operator_identifier_to_path("subdivide")

    def test_session_is_json_safe_and_valid(self):
        session = new_session(" Demo ", "5.2.0", "Scene", 250_000)
        self.assertEqual(session["name"], "Demo")
        self.assertEqual(session["recording_state"], "recording")
        self.assertEqual(session["segments"], [])
        self.assertEqual(validate_session(json.loads(json.dumps(session))), session)

    def test_validate_session_rejects_future_schema(self):
        with self.assertRaisesRegex(ValueError, "Unsupported schema"):
            validate_session({"schema_version": 99, "events": []})

    def test_validate_session_rejects_invalid_segments_and_state(self):
        with self.assertRaisesRegex(ValueError, "segments"):
            validate_session({"schema_version": 1, "events": [], "segments": {}})
        with self.assertRaisesRegex(ValueError, "state"):
            validate_session(
                {"schema_version": 1, "events": [], "recording_state": "unknown"}
            )
        with self.assertRaisesRegex(ValueError, "mesh blobs"):
            validate_session({"schema_version": 1, "events": [], "mesh_blobs": []})

    def test_digest_is_stable_across_dict_order(self):
        first = {"b": [2, 3], "a": 1}
        second = {"a": 1, "b": [2, 3]}
        self.assertEqual(canonical_json(first), canonical_json(second))
        self.assertEqual(stable_digest(first), stable_digest(second))

    def test_unseen_items_detects_new_and_adjusted_operators(self):
        new, mutated = unseen_items(
            [(1, "same"), (2, "new"), (3, "changed")],
            {1: "same", 3: "old"},
        )
        self.assertEqual(new, [(2, "new")])
        self.assertEqual(mutated, [(3, "changed")])

    def test_checkpoint_coalescing_keeps_latest_state_and_deletions(self):
        previous = {
            "type": "checkpoint",
            "objects": [{"name": "Keep", "value": 1}, {"name": "Delete", "value": 1}],
            "materials": [{"name": "Material", "roughness": 0.2}],
            "meshes": [
                {"object": "Keep", "blob": "old"},
                {"object": "Delete", "blob": "gone"},
            ],
            "deleted_objects": [],
        }
        current = {
            "type": "checkpoint",
            "objects": [{"name": "Keep", "value": 2}],
            "materials": [{"name": "Material", "roughness": 0.8}],
            "meshes": [{"object": "Keep", "blob": "new"}],
            "deleted_objects": ["Delete"],
        }
        merged = coalesce_checkpoint(previous, current)
        self.assertEqual(merged["objects"], [{"name": "Keep", "value": 2}])
        self.assertEqual(merged["meshes"], [{"object": "Keep", "blob": "new"}])
        self.assertEqual(merged["materials"][0]["roughness"], 0.8)
        self.assertEqual(merged["deleted_objects"], ["Delete"])

    def test_mesh_snapshots_are_content_addressed_and_resolved(self):
        session = new_session("Demo", "5.2.0", "Scene", 1000)
        state = {
            "object": "Plane",
            "mesh": "PlaneMesh",
            "vertices": [[0.0, 0.0, 0.0]],
            "edges": [],
            "faces": [],
            "digest": "geometry",
        }
        first = intern_mesh_state(session, state)
        second = intern_mesh_state(session, state)
        self.assertEqual(first, second)
        self.assertEqual(len(session["mesh_blobs"]), 1)
        self.assertEqual(resolve_mesh_state(session, first), state)

    def test_embedded_codec_compresses_and_reads_legacy_json(self):
        session = new_session("Repeated geometry", "5.2.0", "Scene", 1000)
        session["events"] = [{"type": "context", "value": [1.0] * 5000}]
        encoded = encode_embedded_session(session)
        self.assertTrue(encoded.startswith(STORAGE_MAGIC))
        self.assertLess(len(encoded), len(json.dumps(session)) // 4)
        self.assertEqual(decode_embedded_session(encoded), session)
        self.assertEqual(decode_embedded_session(json.dumps(session)), session)


if __name__ == "__main__":
    unittest.main()
