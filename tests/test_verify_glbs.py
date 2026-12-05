from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "local"))

import verify_glbs as vg  # noqa: E402


def write_synthetic_glb(path: Path, gltf_dict: dict) -> Path:
    raw = json.dumps(gltf_dict).encode("utf-8")
    pad = (4 - (len(raw) % 4)) % 4
    chunk = raw + b" " * pad
    total_len = 12 + 8 + len(chunk)
    header = struct.pack("<4sII", b"glTF", 2, total_len)
    chunk_hdr = struct.pack("<II", len(chunk), 0x4E4F534A)
    path.write_bytes(header + chunk_hdr + chunk)
    return path


def test_verify_rigged_model_passes_for_humanoid_and_quadruped(tmp_path: Path) -> None:
    humanoid = write_synthetic_glb(
        tmp_path / "hero.glb",
        {
            "asset": {"version": "2.0"},
            "nodes": [
                {"name": "DEF-root", "children": [1]},
                {"name": "DEF-spine.001", "children": [2]},
                {"name": "DEF-weapon_root"},
            ],
            "skins": [{"joints": [0, 1, 2]}],
            "meshes": [{"name": "Hero_Body"}],
            "animations": [],
        },
    )
    rep = vg.verify_rigged_model(
        humanoid, expected_joints=3, expected_meshes=1, attach_bone="DEF-weapon_root", attach_parent="DEF-spine.001"
    )
    assert rep["status"] == "PASS"
    assert rep["attach_parent"] == "DEF-spine.001"

    # Non-humanoid creature (no weapon bone required)
    quadruped = write_synthetic_glb(
        tmp_path / "tiger.glb",
        {
            "asset": {"version": "2.0"},
            "nodes": [
                {"name": "DEF-root", "children": [1, 2]},
                {"name": "DEF-spine.001"},
                {"name": "DEF-tail.001"},
            ],
            "skins": [{"joints": [0, 1, 2]}],
            "meshes": [{"name": "Tiger_Body"}],
            "animations": [],
        },
    )
    rep_q = vg.verify_rigged_model(quadruped, expected_joints=3, expected_meshes=1)
    assert rep_q["status"] == "PASS"
    assert rep_q["attach_bone"] is None


def test_verify_rigged_model_rejects_ctrl_bone_contamination(tmp_path: Path) -> None:
    bad = write_synthetic_glb(
        tmp_path / "bad.glb",
        {
            "asset": {"version": "2.0"},
            "nodes": [{"name": "DEF-root"}, {"name": "CTRL-hips"}],
            "skins": [{"joints": [0, 1]}],
            "meshes": [{"name": "M"}],
            "animations": [],
        },
    )
    with pytest.raises(AssertionError, match="CTRL-hips"):
        vg.verify_rigged_model(bad)


def test_verify_static_prop_checks_extents(tmp_path: Path) -> None:
    prop = write_synthetic_glb(
        tmp_path / "staff.glb",
        {
            "asset": {"version": "2.0"},
            "meshes": [{"name": "Weapon_Staff", "primitives": [{"attributes": {"POSITION": 0}}]}],
            "accessors": [{"min": [-0.025, -1.07, -0.025], "max": [0.025, 1.07, 0.025]}],
        },
    )
    rep = vg.verify_static_prop(prop, expected_meshes=1, min_max_extent_m=2.0, max_max_extent_m=2.3)
    assert rep["status"] == "PASS"
    assert abs(rep["max_extent_m"] - 2.14) < 1e-3
