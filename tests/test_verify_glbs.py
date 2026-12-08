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


def test_verify_anims_glb_and_bundled_creature_model(tmp_path: Path) -> None:
    anims = write_synthetic_glb(
        tmp_path / "anims.glb",
        {
            "asset": {"version": "2.0"},
            "nodes": [
                {"name": "DEF-root", "children": [1]},
                {"name": "DEF-spine.001", "children": [2]},
                {"name": "DEF-weapon_root"},
            ],
            "meshes": [],
            "accessors": [{"min": [0.0], "max": [1.5]}],
            "animations": [
                {
                    "name": "Slash_Combo",
                    "samplers": [{"input": 0}],
                    "channels": [{"target": {"node": 2}}],
                }
            ],
        },
    )
    rep = vg.verify_anims_glb(
        anims,
        expected_joints=3,
        expected_anims=["Slash_Combo"],
        attach_bone="DEF-weapon_root",
        attach_parent="DEF-spine.001",
        require_attach_track=True,
    )
    assert rep["status"] == "PASS"
    assert rep["animations"][0]["duration_s"] == 1.5

    # Rejects non-DEF animated node even if it isn't CTRL-/MCH-
    bad_anims = write_synthetic_glb(
        tmp_path / "bad_anims.glb",
        {
            "asset": {"version": "2.0"},
            "nodes": [{"name": "DEF-root"}, {"name": "IK_hand"}],
            "meshes": [],
            "accessors": [{"min": [0.0], "max": [1.0]}],
            "animations": [
                {"name": "BadClip", "samplers": [{"input": 0}], "channels": [{"target": {"node": 1}}]}
            ],
        },
    )
    with pytest.raises(AssertionError, match="IK_hand"):
        vg.verify_anims_glb(bad_anims)

    # Bundled-animation creature GLB passes with allow_animations=True and fails with default False
    tiger = write_synthetic_glb(
        tmp_path / "tiger_bundled.glb",
        {
            "asset": {"version": "2.0"},
            "nodes": [{"name": "DEF-root"}],
            "skins": [{"joints": [0]}],
            "meshes": [{"name": "Tiger_Body"}],
            "animations": [{"name": "Pounce", "samplers": [], "channels": []}],
        },
    )
    with pytest.raises(AssertionError, match="0 animations"):
        vg.verify_rigged_model(tiger)
    rep_t = vg.verify_rigged_model(tiger, allow_animations=True)
    assert rep_t["status"] == "PASS"
    assert rep_t["animations"] == 1


def test_verify_glbs_pure_lbs_joints1_tangents_org_leaks_and_prop_transforms(tmp_path: Path) -> None:
    # 1. Pure-LBS violation (>4 weights/vert via JOINTS_1) must fail closed
    over_weighted = write_synthetic_glb(
        tmp_path / "over_w.glb",
        {
            "asset": {"version": "2.0"},
            "nodes": [{"name": "DEF-root"}],
            "skins": [{"joints": [0]}],
            "meshes": [
                {
                    "name": "Hero_Body",
                    "primitives": [
                        {"attributes": {"POSITION": 0, "JOINTS_0": 1, "WEIGHTS_0": 2, "JOINTS_1": 3, "TANGENT": 4}}
                    ],
                }
            ],
            "animations": [],
        },
    )
    with pytest.raises(AssertionError, match="JOINTS_1"):
        vg.verify_rigged_model(over_weighted)

    # 2. Missing TANGENT fails when require_tangents=True
    no_tan = write_synthetic_glb(
        tmp_path / "no_tan.glb",
        {
            "asset": {"version": "2.0"},
            "nodes": [{"name": "DEF-root"}],
            "skins": [{"joints": [0]}],
            "meshes": [{"name": "Hero_Body", "primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1}}]}],
            "animations": [],
        },
    )
    with pytest.raises(AssertionError, match="TANGENT"):
        vg.verify_rigged_model(no_tan, require_tangents=True)

    # 3. Un-animated ORG-* / Rigify `root` leak in anims GLB must fail closed
    org_leak = write_synthetic_glb(
        tmp_path / "org_leak.glb",
        {
            "asset": {"version": "2.0"},
            "nodes": [{"name": "DEF-root", "children": [1]}, {"name": "ORG-spine"}],
            "meshes": [],
            "animations": [],
        },
    )
    with pytest.raises(AssertionError, match="ORG-spine"):
        vg.verify_anims_glb(org_leak)

    # 4. Node scale/transform applied when measuring static prop extent
    scaled_prop = write_synthetic_glb(
        tmp_path / "scaled_prop.glb",
        {
            "asset": {"version": "2.0"},
            "nodes": [{"name": "PropNode", "mesh": 0, "scale": [1.0, 2.0, 1.0]}],
            "meshes": [{"name": "Staff", "primitives": [{"attributes": {"POSITION": 0, "TANGENT": 1}}]}],
            "accessors": [{"min": [-0.02, -0.5, -0.02], "max": [0.02, 0.5, 0.02]}],
        },
    )
    rep_p = vg.verify_static_prop(scaled_prop, min_max_extent_m=1.9, max_max_extent_m=2.1, require_tangents=True)
    assert rep_p["max_extent_m"] == 2.0
    assert rep_p["tangents_all_present"] is True

    # 5. --rig-profile contract derivation
    prof_path = tmp_path / "hero_rig_profile.json"
    prof_path.write_text(
        json.dumps(
            {
                "name": "hero",
                "archetype": "biped_weapon",
                "deform_bone_count": 64,
                "ctrl_prefixes": {"body_ctrl": "CTRL-", "finger_ctrl": "CTRL-", "finger_def": "DEF-"},
                "weapon_spec": {"enabled": True, "weapon_bone": "DEF-weapon_root", "parent_bone": "DEF-spine.001"},
                "engine_contract": {"pure_lbs_max_weights": 4, "animations_importer": "animation_library"},
            }
        ),
        encoding="utf-8",
    )
    derived = vg.resolve_contract_from_rig_profile(prof_path)
    assert derived["attach_bone"] == "DEF-weapon_root"
    assert derived["attach_parent"] == "DEF-spine.001"
    assert derived["expected_joints"] == 64
    assert derived["allow_animations"] is False
    assert derived["require_pure_lbs_4weights"] is True
