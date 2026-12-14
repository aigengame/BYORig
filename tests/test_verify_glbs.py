from __future__ import annotations

import json
import os
import struct
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "local"))

import verify_glbs as vg  # noqa: E402

_UTF8_ENV = {**os.environ, "PYTHONUTF8": "1"}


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
        humanoid, expected_joints=3, expected_meshes=1, weapon_socket="DEF-weapon_root", weapon_parent="DEF-spine.001"
    )
    assert rep["status"] == "PASS"
    assert rep["weapon_socket"] == "DEF-weapon_root"
    assert rep["weapon_parent"] == "DEF-spine.001"

    # Non-humanoid creature (no weapon socket required)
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
    assert rep_q["weapon_socket"] is None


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
        weapon_socket="DEF-weapon_root",
        weapon_parent="DEF-spine.001",
        require_weapon_socket_track=True,
    )
    assert rep["status"] == "PASS"
    assert rep["weapon_socket"] == "DEF-weapon_root"
    assert rep["animations"][0]["duration_s"] == 1.5
    assert rep["animations"][0]["has_weapon_socket_track"] is True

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
    rep_t = vg.verify_rigged_model(tiger, allow_animations=True, expected_anims=["Pounce"])
    assert rep_t["status"] == "PASS"
    assert rep_t["animations"] == 1
    assert rep_t["animation_names"] == ["Pounce"]
    with pytest.raises(AssertionError, match="Roar"):
        vg.verify_rigged_model(tiger, allow_animations=True, expected_anims=["Pounce", "Roar"])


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

    # 5. --rig-profile contract derivation (weapon_socket, track default, ±10% prop extent, def_prefix) & legacy weapon_bone rejection
    prof_path = tmp_path / "hero_rig_profile.json"
    prof_path.write_text(
        json.dumps(
            {
                "name": "hero",
                "archetype": "biped_weapon",
                "deform_bone_count": 64,
                "ctrl_prefixes": {"body_ctrl": "CTRL-", "finger_ctrl": "CTRL-", "finger_def": "DEF-"},
                "weapon_spec": {
                    "enabled": True,
                    "weapon_socket": "DEF-weapon_root",
                    "parent_bone": "DEF-spine.001",
                    "length_m": 2.0,
                },
                "engine_contract": {
                    "def_prefix": "DEF-",
                    "pure_lbs_max_weights": 4,
                    "animations_importer": "animation_library",
                },
            }
        ),
        encoding="utf-8",
    )
    derived = vg.resolve_contract_from_rig_profile(prof_path)
    assert derived.def_prefix == "DEF-"
    assert derived.weapon_socket == "DEF-weapon_root"
    assert derived.weapon_parent == "DEF-spine.001"
    assert derived.require_weapon_socket_track is True
    assert derived.min_max_extent_m == 1.8
    assert derived.max_max_extent_m == 2.2
    assert derived.expected_joints == 64
    assert derived.allow_animations is False
    assert derived.require_pure_lbs_4weights is True

    legacy_prof = tmp_path / "legacy_rig_profile.json"
    legacy_prof.write_text(
        json.dumps({"weapon_spec": {"enabled": True, "weapon_bone": "DEF-weapon_root"}}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="weapon_socket"):
        vg.resolve_contract_from_rig_profile(legacy_prof)

    legacy_smpl_prof = tmp_path / "legacy_smpl_rig_profile.json"
    legacy_smpl_prof.write_text(
        json.dumps({"name": "old_hero", "smpl_to_ctrl": {"pelvis": "CTRL-hips"}}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="smpl_to_ctrl"):
        vg.resolve_contract_from_rig_profile(legacy_smpl_prof)

    # 6. Reporting pure_lbs_4weights_ok=False truthfully when require_pure_lbs_4weights=False
    rep_over = vg.verify_rigged_model(over_weighted, require_pure_lbs_4weights=False)
    assert rep_over["pure_lbs_4weights_ok"] is False

    # 7. Rigify `root` leak in anims GLB must fail closed
    root_leak = write_synthetic_glb(
        tmp_path / "root_leak.glb",
        {
            "asset": {"version": "2.0"},
            "nodes": [{"name": "root", "children": [1]}, {"name": "DEF-root"}],
            "meshes": [],
            "animations": [],
        },
    )
    with pytest.raises(AssertionError, match="root"):
        vg.verify_anims_glb(root_leak)

    # 8. Unnamed glTF node / mesh must not crash with KeyError
    unnamed_glb = write_synthetic_glb(
        tmp_path / "unnamed.glb",
        {
            "asset": {"version": "2.0"},
            "nodes": [{"name": "DEF-root"}, {}],
            "skins": [{"joints": [0, 1]}],
            "meshes": [{}],
            "animations": [],
        },
    )
    with pytest.raises(AssertionError, match="<unnamed:1>"):
        vg.verify_rigged_model(unnamed_glb)

    # 9. CLI --rig-profile with --no-allow-animations overrides quadruped `animations_importer: scene`
    import subprocess

    q_prof_path = tmp_path / "quad_rig_profile.json"
    q_prof_path.write_text(
        json.dumps(
            {
                "name": "quad",
                "archetype": "quadruped",
                "deform_bone_count": 1,
                "weapon_spec": {"enabled": False},
                "engine_contract": {"def_prefix": "DEF-", "pure_lbs_max_weights": 4, "animations_importer": "scene"},
            }
        ),
        encoding="utf-8",
    )
    q_bundled = write_synthetic_glb(
        tmp_path / "quad_bundled.glb",
        {
            "asset": {"version": "2.0"},
            "nodes": [{"name": "DEF-root"}],
            "skins": [{"joints": [0]}],
            "meshes": [{"name": "Quad_Body"}],
            "animations": [{"name": "Pounce", "samplers": [], "channels": []}],
        },
    )
    ok_proc = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts/local/verify_glbs.py"),
            "--rig-profile",
            str(q_prof_path),
            "--model",
            str(q_bundled),
            "--expected-anims",
            "Pounce",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_UTF8_ENV,
    )
    assert ok_proc.returncode == 0, ok_proc.stderr

    missing_anim_proc = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts/local/verify_glbs.py"),
            "--rig-profile",
            str(q_prof_path),
            "--model",
            str(q_bundled),
            "--expected-anims",
            "Pounce,Roar",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_UTF8_ENV,
    )
    assert missing_anim_proc.returncode != 0
    assert "Roar" in missing_anim_proc.stderr

    forbid_proc = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts/local/verify_glbs.py"),
            "--rig-profile",
            str(q_prof_path),
            "--model",
            str(q_bundled),
            "--no-allow-animations",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_UTF8_ENV,
    )
    assert forbid_proc.returncode != 0
    assert "0 animations" in forbid_proc.stderr

    # 10. CLI --rig-profile auto-derives require_weapon_socket_track (with --no-require-weapon-socket-track opt-out) and ±10% prop extent
    hero_small_prof = tmp_path / "hero_small_prof.json"
    hero_small_prof.write_text(
        json.dumps(
            {
                "name": "hero_small",
                "archetype": "biped_weapon",
                "deform_bone_count": 3,
                "weapon_spec": {
                    "enabled": True,
                    "weapon_socket": "DEF-weapon_root",
                    "parent_bone": "DEF-spine.001",
                    "length_m": 2.0,
                },
                "engine_contract": {
                    "def_prefix": "DEF-",
                    "pure_lbs_max_weights": 4,
                    "animations_importer": "animation_library",
                },
            }
        ),
        encoding="utf-8",
    )
    anims_no_track = write_synthetic_glb(
        tmp_path / "anims_no_track.glb",
        {
            "asset": {"version": "2.0"},
            "nodes": [
                {"name": "DEF-root", "children": [1]},
                {"name": "DEF-spine.001", "children": [2]},
                {"name": "DEF-weapon_root"},
            ],
            "meshes": [],
            "accessors": [{"min": [0.0], "max": [1.0]}],
            "animations": [{"name": "Idle", "samplers": [{"input": 0}], "channels": [{"target": {"node": 0}}]}],
        },
    )
    # Default from RigProfile requires WeaponSocket track -> fails
    fail_track = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts/local/verify_glbs.py"),
            "--rig-profile",
            str(hero_small_prof),
            "--anims",
            str(anims_no_track),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_UTF8_ENV,
    )
    assert fail_track.returncode != 0
    assert "DEF-weapon_root" in fail_track.stderr

    # Opt-out via --no-require-weapon-socket-track + auto ±10% prop extent check (2.0m inside [1.8, 2.2]) -> passes
    ok_optout = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts/local/verify_glbs.py"),
            "--rig-profile",
            str(hero_small_prof),
            "--anims",
            str(anims_no_track),
            "--no-require-weapon-socket-track",
            "--prop",
            str(scaled_prop),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_UTF8_ENV,
    )
    assert ok_optout.returncode == 0, ok_optout.stderr

    # 11. Falsifying tests (REV-1/2/4/5): non-default engine_contract.def_prefix, fail-closed --expected-anims & track,
    #     out-of-range derived ±10% prop extent failure + override, inverted bounds, and bool/non-finite length_m
    custom_prefix_prof = tmp_path / "custom_prefix_quad.json"
    custom_prefix_prof.write_text(
        json.dumps(
            {
                "name": "custom_quad",
                "archetype": "quadruped",
                "weapon_spec": {"enabled": False},
                "engine_contract": {"def_prefix": "BONE-", "pure_lbs_max_weights": 4, "animations_importer": "scene"},
            }
        ),
        encoding="utf-8",
    )
    assert vg.resolve_contract_from_rig_profile(custom_prefix_prof).def_prefix == "BONE-"

    # Out-of-range prop (2.5m > derived 2.2m from length_m=2.0) must FAIL, explicit --max-max-extent 2.6 must PASS
    big_prop = write_synthetic_glb(
        tmp_path / "big_prop.glb",
        {
            "asset": {"version": "2.0"},
            "nodes": [{"name": "PropNode", "mesh": 0}],
            "meshes": [{"name": "BigStaff", "primitives": [{"attributes": {"POSITION": 0}}]}],
            "accessors": [{"min": [-0.02, -1.25, -0.02], "max": [0.02, 1.25, 0.02]}],
        },
    )
    fail_extent = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts/local/verify_glbs.py"),
            "--rig-profile",
            str(hero_small_prof),
            "--prop",
            str(big_prop),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_UTF8_ENV,
    )
    assert fail_extent.returncode != 0
    assert "max extent" in fail_extent.stderr

    ok_extent_override = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts/local/verify_glbs.py"),
            "--rig-profile",
            str(hero_small_prof),
            "--prop",
            str(big_prop),
            "--max-max-extent",
            "2.6",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_UTF8_ENV,
    )
    assert ok_extent_override.returncode == 0, ok_extent_override.stderr

    # Inverted bounds (derived min 1.8 > explicit max 1.5) must fail closed
    inv_bounds = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts/local/verify_glbs.py"),
            "--rig-profile",
            str(hero_small_prof),
            "--prop",
            str(scaled_prop),
            "--max-max-extent",
            "1.5",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_UTF8_ENV,
    )
    assert inv_bounds.returncode != 0
    assert "cannot exceed" in inv_bounds.stderr

    # REV-1: --expected-anims must fail closed when animations are disallowed or --anims is absent
    with pytest.raises(ValueError, match="allow_animations"):
        vg.verify_rigged_model(q_bundled, allow_animations=False, expected_anims=["Pounce"])
    bad_exp_cli = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts/local/verify_glbs.py"),
            "--prop",
            str(scaled_prop),
            "--expected-anims",
            "Idle",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_UTF8_ENV,
    )
    assert bad_exp_cli.returncode != 0
    assert "--expected-anims" in bad_exp_cli.stderr

    # REV-2: require_weapon_socket_track=True with empty weapon_socket must fail closed
    with pytest.raises(ValueError, match="non-empty weapon_socket"):
        vg.verify_anims_glb(anims_no_track, weapon_socket="", require_weapon_socket_track=True)
    bad_track_cli = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts/local/verify_glbs.py"),
            "--anims",
            str(anims_no_track),
            "--require-weapon-socket-track",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_UTF8_ENV,
    )
    assert bad_track_cli.returncode != 0
    assert "--require-weapon-socket-track" in bad_track_cli.stderr

    # REV-4 & PR #40 REV-2: bool / string / null / non-positive / NaN validation in Gate3BContract & verify_static_prop
    for bad_idx, bad_obj in enumerate(
        [
            ["not_a_dict"],
            {"weapon_spec": "bad"},
            {"weapon_spec": {"enabled": True, "length_m": True}},
            {"weapon_spec": {"enabled": "false", "weapon_socket": "DEF-w", "length_m": 2.0}},
            {"weapon_spec": {"enabled": None}},
            {"weapon_spec": {"enabled": True, "weapon_socket": "DEF-w", "length_m": None}},
            {"deform_bone_count": True},
            {"deform_bone_count": 0},
            {"deform_bone_count": None},
            {"engine_contract": {"pure_lbs_max_weights": False}},
            {"engine_contract": {"pure_lbs_max_weights": 0}},
            {"engine_contract": {"pure_lbs_max_weights": None}},
        ]
    ):
        bp = tmp_path / f"bad_prof_{bad_idx}.json"
        bp.write_text(json.dumps(bad_obj), encoding="utf-8")
        with pytest.raises(ValueError):
            vg.resolve_contract_from_rig_profile(bp)

    for bad_lo, bad_hi in (
        (float("nan"), float("nan")),
        (float("nan"), 3.0),
        (0.5, float("nan")),
        (float("inf"), 3.0),
        (-0.5, 3.0),
    ):
        with pytest.raises(ValueError):
            vg.verify_static_prop(scaled_prop, min_max_extent_m=bad_lo, max_max_extent_m=bad_hi)

    nan_cli = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts/local/verify_glbs.py"),
            "--prop",
            str(scaled_prop),
            "--min-max-extent",
            "nan",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_UTF8_ENV,
    )
    assert nan_cli.returncode != 0
