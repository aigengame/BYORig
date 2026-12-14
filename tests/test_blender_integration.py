"""End-to-end headless Blender 5.2+ integration smoke tests for BYORig.

Guarded by `BYORIG_RUN_BLENDER_TESTS=1` so fast pure-Python unit tests stay under
a few seconds, while CI's `blender-integration` job (and local developers with
Blender 5.2 LTS installed) verify real `bpy`/`bmesh`/Cycles CPU execution across
four pure-CPU, zero-GPU, zero-model-weight end-to-end vertical slices:
  1. Biped closed loop: `build_biped_cage.py` -> Gate-2B `audit_topology.py` ->
     `unwrap_uv.py` -> `rig_biped_core.py` (Gate-3A ROM + glTF + RigProfile +
     standalone `--audit-rom-only` RigProfile refresh) -> Gate-3B `verify_glbs.py`.
  2. Quadruped closed loop: `build_quadruped_cage.py` -> Gate-2B `audit_topology.py` ->
     `unwrap_uv.py` -> `rig_quadruped_core.py` (Gate-3A ROM + bundled glTF + RigProfile)
     -> Gate-3B `verify_glbs.py` (including `--expected-anims ROM_Test` and tangents).
  3. Articulated 5-finger hands & watertight wrist welding: `build_biped_cage.py --open-wrist`
     + `build_hand_cage.py --wrist-mode open` -> `audit_topology.py --audit-hands` ->
     `splice_parts.py --mode weld` -> watertight single-component Gate-2B `audit_topology.py`.
  4. Cycles CPU `EMIT` PBR bake (with internal ORM channel packing & pixel-level
     validation) via `retopo_bake_core.py` + `audit_raw_glbs.py --no-render`.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_LOCAL = REPO_ROOT / "scripts" / "local"
CONFIGS_LANDMARKS = REPO_ROOT / "configs" / "landmarks"

RUN_BLENDER = os.environ.get("BYORIG_RUN_BLENDER_TESTS", "").strip().lower() in {"1", "true", "yes"}
_UTF8_ENV = {**os.environ, "PYTHONUTF8": "1"}

pytestmark = pytest.mark.skipif(
    not RUN_BLENDER,
    reason="Set BYORIG_RUN_BLENDER_TESTS=1 to run headless Blender 5.2+ integration tests.",
)


def _version_sort_key(path: Path) -> tuple[int, ...]:
    nums = [int(n) for n in re.findall(r"\d+", path.parent.name)]
    return tuple(nums) if nums else (0,)


def _resolve_blender() -> str:
    env_bin = os.environ.get("BLENDER_BIN", "").strip()
    if env_bin:
        p = Path(env_bin)
        if p.is_file():
            return str(p)
        found_env = shutil.which(env_bin)
        if found_env:
            return found_env
        pytest.fail(f"BLENDER_BIN={env_bin!r} does not exist.")

    found = shutil.which("blender")
    if found:
        return found

    mac_bin = Path("/Applications/Blender.app/Contents/MacOS/Blender")
    if mac_bin.is_file():
        return str(mac_bin)

    prog_files = Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Blender Foundation"
    if prog_files.is_dir():
        win_bins = sorted(prog_files.glob("Blender */blender.exe"), key=_version_sort_key, reverse=True)
        for cand in win_bins:
            if cand.is_file():
                return str(cand)

    pytest.fail("Blender 5.2+ not found. Set BLENDER_BIN or add blender to PATH.")


def _run_blender(blender_bin: str, args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    cmd = [blender_bin, "-b", "--factory-startup", "--python-exit-code", "1", *args]
    proc = subprocess.run(
        cmd,
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_UTF8_ENV,
    )
    if check and proc.returncode != 0:
        tail_out = (proc.stdout or "")[-2500:]
        tail_err = (proc.stderr or "")[-2500:]
        pytest.fail(
            f"Blender command failed (exit {proc.returncode}): {' '.join(cmd)}\n"
            f"--- STDOUT ---\n{tail_out}\n--- STDERR ---\n{tail_err}"
        )
    return proc


def _run_python(args: list[str]) -> subprocess.CompletedProcess[str]:
    cmd = [sys.executable, *args]
    proc = subprocess.run(
        cmd,
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_UTF8_ENV,
    )
    if proc.returncode != 0:
        tail_out = (proc.stdout or "")[-2500:]
        tail_err = (proc.stderr or "")[-2500:]
        pytest.fail(
            f"Python command failed (exit {proc.returncode}): {' '.join(cmd)}\n"
            f"--- STDOUT ---\n{tail_out}\n--- STDERR ---\n{tail_err}"
        )
    return proc


@pytest.fixture(scope="module")
def blender_bin() -> str:
    return _resolve_blender()


def test_biped_cage_uv_rig_gate3a_and_gate3b_closed_loop(blender_bin: str, tmp_path: Path) -> None:
    """Slice 1: Biped parametric cage -> Gate-2B -> UV -> Dual-Layer Pure-LBS Rig + Gate-3A -> Gate-3B."""
    rig_spec = CONFIGS_LANDMARKS / "biped_humanoid.example.json"
    cage_blend = tmp_path / "biped_cage.blend"
    cage_json = tmp_path / "biped_cage.json"
    topo_json = tmp_path / "biped_topo.json"
    uv_blend = tmp_path / "biped_uv.blend"
    uv_json = tmp_path / "biped_uv.json"
    rigged_blend = tmp_path / "biped_rigged.blend"
    model_glb = tmp_path / "biped_model.glb"
    profile_json = tmp_path / "biped_profile.json"
    rom_json = tmp_path / "biped_rom.json"
    refreshed_profile = tmp_path / "biped_profile_refreshed.json"
    refreshed_rom_json = tmp_path / "biped_rom_refreshed.json"
    gate3b_json = tmp_path / "biped_gate3b.json"

    # 1. Build watertight pure-quad biped base cage
    _run_blender(
        blender_bin,
        [
            "-P",
            str(SCRIPTS_LOCAL / "build_biped_cage.py"),
            "--",
            "--rig-spec",
            str(rig_spec),
            "--out",
            str(cage_blend),
            "--name",
            "Character_Body",
            "--json-out",
            str(cage_json),
        ],
    )
    assert cage_blend.is_file()
    cage_summary = json.loads(cage_json.read_text(encoding="utf-8"))
    assert cage_summary["topology"]["is_watertight"] is True
    assert cage_summary["topology"]["non_manifold_edges"] == 0

    # 2. Gate-2B watertight + biped joint-readiness audit
    _run_blender(
        blender_bin,
        [
            "-P",
            str(SCRIPTS_LOCAL / "audit_topology.py"),
            "--",
            "--in",
            str(cage_blend),
            "--expect-watertight",
            "--rig-spec",
            str(rig_spec),
            "--strict-joints",
            "--json-out",
            str(topo_json),
        ],
    )
    topo_rep = json.loads(topo_json.read_text(encoding="utf-8"))
    assert topo_rep["status"] == "PASS"
    assert topo_rep["failures"] == []

    # 3. Modular Smart UV unwrap + Gate-2B UV audit
    _run_blender(
        blender_bin,
        [
            "-P",
            str(SCRIPTS_LOCAL / "unwrap_uv.py"),
            "--",
            "--in",
            str(cage_blend),
            "--out",
            str(uv_blend),
            "--method",
            "smart",
            "--json-out",
            str(uv_json),
        ],
    )
    assert uv_blend.is_file()
    uv_rep = json.loads(uv_json.read_text(encoding="utf-8"))
    assert uv_rep["status"] == "PASS"
    assert uv_rep["failures"] == []

    # 4. Dual-layer Pure-LBS biped rig + Gate-3A ROM audit + glTF 2.0 export + RigProfile
    _run_blender(
        blender_bin,
        [
            "-P",
            str(SCRIPTS_LOCAL / "rig_biped_core.py"),
            "--",
            "--rig-spec",
            str(rig_spec),
            "--blend-in",
            str(uv_blend),
            "--blend-out",
            str(rigged_blend),
            "--glb-out",
            str(model_glb),
            "--profile-out",
            str(profile_json),
            "--rom-test",
            "--rom-metrics-out",
            str(rom_json),
        ],
    )
    assert rigged_blend.is_file()
    assert model_glb.is_file()
    profile = json.loads(profile_json.read_text(encoding="utf-8"))
    assert profile["archetype"] in {"biped", "biped_weapon"}
    assert profile["deform_bone_count"] >= 20
    assert "smpl_to_ctrl" not in profile
    expected_ctrl = {
        "hips": "CTRL-hips",
        "spine.001": "CTRL-spine.001",
        "spine.002": "CTRL-spine.002",
        "spine.003": "CTRL-spine.003",
        "neck": "CTRL-neck",
        "head": "CTRL-head",
        "clavicle.L": "CTRL-clavicle.L",
        "upper_arm.L": "CTRL-upper_arm.L",
        "forearm.L": "CTRL-forearm.L",
        "hand.L": "CTRL-hand.L",
        "clavicle.R": "CTRL-clavicle.R",
        "upper_arm.R": "CTRL-upper_arm.R",
        "forearm.R": "CTRL-forearm.R",
        "hand.R": "CTRL-hand.R",
        "thigh.L": "CTRL-thigh.L",
        "shin.L": "CTRL-shin.L",
        "foot.L": "CTRL-foot.L",
        "toe.L": "CTRL-toe.L",
        "thigh.R": "CTRL-thigh.R",
        "shin.R": "CTRL-shin.R",
        "foot.R": "CTRL-foot.R",
        "toe.R": "CTRL-toe.R",
    }
    expected_def = {
        "root": "DEF-root",
        "hips": "DEF-hips",
        "chest": "DEF-spine.002",
        "clavicle.L": "DEF-clavicle.L",
        "upper_arm.L": "DEF-upper_arm.L",
        "forearm.L": "DEF-forearm.L",
        "hand.L": "DEF-hand.L",
        "clavicle.R": "DEF-clavicle.R",
        "upper_arm.R": "DEF-upper_arm.R",
        "forearm.R": "DEF-forearm.R",
        "hand.R": "DEF-hand.R",
        "thigh.L": "DEF-thigh.L",
        "shin.L": "DEF-shin.L",
        "foot.L": "DEF-foot.L",
        "thigh.R": "DEF-thigh.R",
        "shin.R": "DEF-shin.R",
        "foot.R": "DEF-foot.R",
    }
    assert profile["ctrl_bones"] == expected_ctrl
    assert list(profile["ctrl_bones"].keys()) == list(expected_ctrl.keys())
    assert profile["def_bones"] == expected_def
    assert list(profile["def_bones"].keys()) == list(expected_def.keys())
    assert profile["clavicle_auto_bones"] == {"L": "MCH-clavicle_auto.L", "R": "MCH-clavicle_auto.R"}
    rom_metrics = json.loads(rom_json.read_text(encoding="utf-8"))
    assert rom_metrics["pass"] is True
    assert rom_metrics["checks"]["status"] == "PASS"

    # 5. Standalone --audit-rom-only + --profile-out refresh on existing rigged .blend
    refresh_proc = _run_blender(
        blender_bin,
        [
            "-P",
            str(SCRIPTS_LOCAL / "rig_biped_core.py"),
            "--",
            "--audit-rom-only",
            "--blend-in",
            str(rigged_blend),
            "--rig-profile",
            str(profile_json),
            "--profile-out",
            str(refreshed_profile),
            "--rom-metrics-out",
            str(refreshed_rom_json),
        ],
    )
    assert "GATE3A_ROM_AUDIT=PASS" in refresh_proc.stdout
    refreshed_rom = json.loads(refreshed_rom_json.read_text(encoding="utf-8"))
    assert refreshed_rom["pass"] is True
    assert refreshed_rom["audited_meshes"] == 1
    refreshed = json.loads(refreshed_profile.read_text(encoding="utf-8"))
    for key in (
        "deform_bone_count",
        "archetype",
        "armature_name",
        "character_mesh_prefix",
        "ctrl_bones",
        "def_bones",
        "clavicle_auto_bones",
        "weapon_spec",
        "engine_contract",
    ):
        assert refreshed[key] == profile[key], f"Refreshed RigProfile drifted on key {key!r}"

    # 6. Gate-3B pure-Python glTF 2.0 contract audit against auto-emitted RigProfile
    verify_proc = _run_python(
        [
            str(SCRIPTS_LOCAL / "verify_glbs.py"),
            "--rig-profile",
            str(profile_json),
            "--model",
            str(model_glb),
            "--require-tangents",
            "--json-out",
            str(gate3b_json),
        ]
    )
    assert "BYORIG_GLB_VERIFY=OK" in verify_proc.stdout
    gate3b = json.loads(gate3b_json.read_text(encoding="utf-8"))
    assert gate3b["model"]["joints"] == profile["deform_bone_count"]
    assert gate3b["model"]["pure_lbs_4weights_ok"] is True
    assert gate3b["model"]["weapon_socket"] == "DEF-weapon_root"

    # 7. Empirical weapon-rail LIMIT_LOCATION parity check (Issues #35 & #38):
    #    Read expected weapon_spec directly from rig_spec JSON (SSOT; zero duplicated staff literals).
    if str(SCRIPTS_LOCAL) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_LOCAL))
    import contract_schemas as cs

    spec_data = json.loads(rig_spec.read_text(encoding="utf-8"))
    spec_ws = spec_data["weapon_spec"]
    ws = profile["weapon_spec"]
    expected_grip_l_off = float(spec_ws["grip_l_rest_offset_y"])
    assert abs(expected_grip_l_off) > 0.0, "Example RigSpec must exercise non-zero grip_l_rest_offset_y"
    rail_min, rail_max = cs.WeaponSpec.resolve_rail_bounds(spec_ws)
    assert ws["grip_l_rest_offset_y"] == pytest.approx(expected_grip_l_off)
    assert ws["rail_bounds_y"] == [rail_min, rail_max]
    assert ws["rail_bounds_y"] == spec_ws["rail_bounds_y"]
    assert "rail_slide_ratio" not in ws
    assert "rest_head" not in ws and "rest_tail" not in ws
    exp_r_min_y, exp_r_max_y = cs.compute_grip_local_y_bounds((rail_min, rail_max), 0.0)
    exp_l_min_y, exp_l_max_y = cs.compute_grip_local_y_bounds((rail_min, rail_max), expected_grip_l_off)
    rail_check_script = tmp_path / "check_weapon_rail_bounds.py"
    rail_check_script.write_text(
        f"""import math, bpy
from mathutils import Vector

arm = bpy.data.objects[{profile["armature_name"]!r}]
pb_w = arm.pose.bones[{ws["ctrl_weapon_bone"]!r}]
pb_r = arm.pose.bones[{ws["mch_grip_r_bone"]!r}]
pb_l = arm.pose.bones[{ws["mch_grip_l_bone"]!r}]
rail_min = {rail_min!r}
rail_max = {rail_max!r}
grip_l_off = {expected_grip_l_off!r}
probe = max(abs(rail_min), abs(rail_max)) + abs(grip_l_off) + 1.0

# Pose CTRL-weapon non-trivially to verify space-invariant CTRL-weapon local clamping
pb_w.location = Vector((0.35, -0.20, 0.45))
pb_w.rotation_euler = (math.radians(32.0), math.radians(-18.0), math.radians(55.0))

for pb_g, exp_lo, exp_hi in ((pb_r, {exp_r_min_y!r}, {exp_r_max_y!r}), (pb_l, {exp_l_min_y!r}, {exp_l_max_y!r})):
    c_lim = next((c for c in pb_g.constraints if c.type == "LIMIT_LOCATION"), None)
    assert c_lim is not None, f"Missing LIMIT_LOCATION on {{pb_g.name}}"
    assert c_lim.owner_space == "LOCAL"
    assert c_lim.use_min_x and c_lim.use_max_x and abs(c_lim.min_x) < 1e-6 and abs(c_lim.max_x) < 1e-6
    assert c_lim.use_min_z and c_lim.use_max_z and abs(c_lim.min_z) < 1e-6 and abs(c_lim.max_z) < 1e-6
    assert c_lim.use_min_y and c_lim.use_max_y
    assert abs(c_lim.min_y - exp_lo) < 1e-5, (pb_g.name, c_lim.min_y, exp_lo)
    assert abs(c_lim.max_y - exp_hi) < 1e-5, (pb_g.name, c_lim.max_y, exp_hi)

def _eval_in_weapon_space(pb_g, loc_vec):
    pb_g.location = Vector(loc_vec)
    bpy.context.view_layer.update()
    return (pb_w.matrix.inverted() @ pb_g.matrix).translation

# Rest pose
p_r0 = _eval_in_weapon_space(pb_r, (0.0, 0.0, 0.0))
p_l0 = _eval_in_weapon_space(pb_l, (0.0, 0.0, 0.0))
assert abs(p_r0.x) < 1e-4 and abs(p_r0.z) < 1e-4 and abs(p_r0.y - 0.0) < 1e-4, p_r0
assert abs(p_l0.x) < 1e-4 and abs(p_l0.z) < 1e-4 and abs(p_l0.y - grip_l_off) < 1e-4, p_l0

# Unclipped deep rear grip inside [rail_min, rail_max]
rear_s = rail_min * 0.85
p_l_rear = _eval_in_weapon_space(pb_l, (0.15, rear_s - grip_l_off, -0.20))
assert abs(p_l_rear.x) < 1e-4 and abs(p_l_rear.z) < 1e-4, p_l_rear
assert abs(p_l_rear.y - rear_s) < 1e-4, f"Rear grip s_L={{rear_s}} clipped: {{p_l_rear.y}}"

# Exact clamping at both ends of [rail_min, rail_max] in CTRL-weapon space
for pb_g in (pb_r, pb_l):
    p_lo = _eval_in_weapon_space(pb_g, (0.25, -probe, -0.30))
    p_hi = _eval_in_weapon_space(pb_g, (-0.25, +probe, +0.30))
    assert abs(p_lo.x) < 1e-4 and abs(p_lo.z) < 1e-4 and abs(p_lo.y - rail_min) < 1e-4, (pb_g.name, p_lo)
    assert abs(p_hi.x) < 1e-4 and abs(p_hi.z) < 1e-4 and abs(p_hi.y - rail_max) < 1e-4, (pb_g.name, p_hi)

print("WEAPON_RAIL_BOUNDS_OK=1", flush=True)
""",
        encoding="utf-8",
    )
    rail_proc = _run_blender(blender_bin, [str(rigged_blend), "-P", str(rail_check_script)])
    assert "WEAPON_RAIL_BOUNDS_OK=1" in rail_proc.stdout

    # 8. Fail-closed check (Issue #38): armed --audit-rom-only --profile-out without --rig-profile/--rig-spec must fail;
    #    also verify asymmetric polearm rail_bounds_y + unarmed weapon_spec:null in Blender (REV-2 & REV-4).
    fail_prof = tmp_path / "should_not_exist.json"
    fail_proc = _run_blender(
        blender_bin,
        [
            "-P",
            str(SCRIPTS_LOCAL / "rig_biped_core.py"),
            "--",
            "--audit-rom-only",
            "--blend-in",
            str(rigged_blend),
            "--profile-out",
            str(fail_prof),
        ],
        check=False,
    )
    assert fail_proc.returncode != 0
    assert "--rig-profile or --rig-spec" in (fail_proc.stdout + fail_proc.stderr)
    assert not fail_prof.exists()

    edge_check_script = tmp_path / "check_edge_weapon_specs.py"
    edge_check_script.write_text(
        f"""import json, sys, bpy
from mathutils import Vector
sys.path.insert(0, {str(SCRIPTS_LOCAL)!r})
import rig_biped_core as rbc

spec = json.loads(open({str(rig_spec)!r}, encoding="utf-8").read())

# A. Unarmed RigSpec with explicit "weapon_spec": null must build cleanly (REV-2)
bpy.ops.wm.read_factory_settings(use_empty=True)
unarmed_spec = dict(spec, archetype="biped_unarmed", weapon_mesh_name="", weapon_spec=None)
arm_u = rbc.build_dual_layer_biped_armature(unarmed_spec)
assert "DEF-weapon_root" not in arm_u.data.bones

# B. Armed RigSpec with "weapon_spec": null must fail closed with ValueError (REV-2)
bpy.ops.wm.read_factory_settings(use_empty=True)
bad_armed = dict(spec, archetype="biped_weapon", weapon_spec=None)
try:
    rbc.build_dual_layer_biped_armature(bad_armed)
    raise AssertionError("Expected ValueError for armed weapon_spec=None")
except ValueError:
    pass

# C. Asymmetric polearm rail_bounds_y [-0.40, 1.50] clamps asymmetrically in CTRL-weapon space (REV-4)
bpy.ops.wm.read_factory_settings(use_empty=True)
asym_ws = dict(
    spec["weapon_spec"],
    length_m=2.00,
    grip_l_rest_offset_y=0.55,
    rail_bounds_y=[-0.40, 1.50],
)
asym_spec = dict(spec, weapon_spec=asym_ws)
arm_a = rbc.build_dual_layer_biped_armature(asym_spec)
pb_w = arm_a.pose.bones["CTRL-weapon"]
for bn in ("MCH-grip.R", "MCH-grip.L"):
    pb_g = arm_a.pose.bones[bn]
    pb_g.location = Vector((0.0, -3.0, 0.0))
    bpy.context.view_layer.update()
    y_lo = (pb_w.matrix.inverted() @ pb_g.matrix).translation.y
    pb_g.location = Vector((0.0, +3.0, 0.0))
    bpy.context.view_layer.update()
    y_hi = (pb_w.matrix.inverted() @ pb_g.matrix).translation.y
    assert abs(y_lo - (-0.40)) < 1e-4 and abs(y_hi - 1.50) < 1e-4, (bn, y_lo, y_hi)

# D. Custom data-driven rig_mechanics overrides apply directly to Blender constraints, drivers, and elbow pole
bpy.ops.wm.read_factory_settings(use_empty=True)
custom_mech = {{
    "clavicle_auto_influence": 0.22,
    "clavicle_limit_max_x_deg": 24.0,
    "forearm_twist_factors": [0.35, 0.75],
    "shoulder_push_ratio": 0.032,
    "elbow_pole_offset_ratio": [0.20, 0.90, -0.08],
}}
mech_spec = dict(spec, archetype="biped_unarmed", weapon_mesh_name="", weapon_spec={{"enabled": False}}, rig_mechanics=custom_mech)
arm_m = rbc.build_dual_layer_biped_armature(mech_spec)
pb_cl = arm_m.pose.bones["MCH-clavicle_auto.L"]
c_follow = next(c for c in pb_cl.constraints if c.type == "COPY_ROTATION")
c_lim_cl = next(c for c in pb_cl.constraints if c.type == "LIMIT_ROTATION")
assert abs(c_follow.influence - 0.22) < 1e-5, c_follow.influence
assert abs(c_lim_cl.max_x - __import__("math").radians(24.0)) < 1e-5, c_lim_cl.max_x
fcurves = arm_m.animation_data.drivers
tw1_expr = next(fc.driver.expression for fc in fcurves if fc.data_path == 'pose.bones["DEF-forearm_twist.01.L"].rotation_euler')
tw2_expr = next(fc.driver.expression for fc in fcurves if fc.data_path == 'pose.bones["DEF-forearm_twist.02.L"].rotation_euler')
assert tw1_expr == "tw * 0.35" and tw2_expr == "tw * 0.75", (tw1_expr, tw2_expr)
arm_len = (Vector(spec["landmarks"]["elbow_l"]) - Vector(spec["landmarks"]["shoulder_l"])).length + (
    Vector(spec["landmarks"]["wrist_l"]) - Vector(spec["landmarks"]["elbow_l"])
).length
exp_pole = Vector(spec["landmarks"]["elbow_l"]) + Vector((arm_len * 0.20, arm_len * 0.90, arm_len * -0.08))
assert (arm_m.data.bones["CTRL-elbow_pole.L"].head_local - exp_pole).length < 1e-4

print("EDGE_WEAPON_SPECS_OK=1", flush=True)
""",
        encoding="utf-8",
    )
    edge_proc = _run_blender(blender_bin, ["-P", str(edge_check_script)])
    assert "EDGE_WEAPON_SPECS_OK=1" in edge_proc.stdout


def test_quadruped_cage_rig_gate3a_and_gate3b_closed_loop(blender_bin: str, tmp_path: Path) -> None:
    """Slice 2: Quadruped parametric cage -> Gate-2B -> UV -> Quadruped Rig + bundled anims -> Gate-3B."""
    rig_spec = CONFIGS_LANDMARKS / "quadruped_feline.example.json"
    cage_blend = tmp_path / "quad_cage.blend"
    topo_json = tmp_path / "quad_topo.json"
    uv_blend = tmp_path / "quad_uv.blend"
    uv_json = tmp_path / "quad_uv.json"
    rigged_blend = tmp_path / "quad_rigged.blend"
    model_glb = tmp_path / "quad_model.glb"
    profile_json = tmp_path / "quad_profile.json"
    rom_json = tmp_path / "quad_rom.json"
    gate3b_json = tmp_path / "quad_gate3b.json"

    _run_blender(
        blender_bin,
        [
            "-P",
            str(SCRIPTS_LOCAL / "build_quadruped_cage.py"),
            "--",
            "--rig-spec",
            str(rig_spec),
            "--out",
            str(cage_blend),
            "--name",
            "Quadruped_Body",
        ],
    )
    assert cage_blend.is_file()

    _run_blender(
        blender_bin,
        [
            "-P",
            str(SCRIPTS_LOCAL / "audit_topology.py"),
            "--",
            "--in",
            str(cage_blend),
            "--expect-watertight",
            "--rig-spec",
            str(rig_spec),
            "--strict-joints",
            "--json-out",
            str(topo_json),
        ],
    )
    assert json.loads(topo_json.read_text(encoding="utf-8"))["status"] == "PASS"

    _run_blender(
        blender_bin,
        [
            "-P",
            str(SCRIPTS_LOCAL / "unwrap_uv.py"),
            "--",
            "--in",
            str(cage_blend),
            "--out",
            str(uv_blend),
            "--method",
            "smart",
            "--json-out",
            str(uv_json),
        ],
    )
    assert json.loads(uv_json.read_text(encoding="utf-8"))["status"] == "PASS"

    _run_blender(
        blender_bin,
        [
            "-P",
            str(SCRIPTS_LOCAL / "rig_quadruped_core.py"),
            "--",
            "--rig-spec",
            str(rig_spec),
            "--blend-in",
            str(uv_blend),
            "--blend-out",
            str(rigged_blend),
            "--glb-out",
            str(model_glb),
            "--bundle-animations",
            "--profile-out",
            str(profile_json),
            "--rom-test",
            "--rom-metrics-out",
            str(rom_json),
        ],
    )
    assert rigged_blend.is_file()
    assert model_glb.is_file()
    q_profile = json.loads(profile_json.read_text(encoding="utf-8"))
    assert q_profile["archetype"] == "quadruped"
    q_rom = json.loads(rom_json.read_text(encoding="utf-8"))
    assert q_rom["pass"] is True
    assert q_rom["checks"]["status"] == "PASS"

    q_verify = _run_python(
        [
            str(SCRIPTS_LOCAL / "verify_glbs.py"),
            "--rig-profile",
            str(profile_json),
            "--model",
            str(model_glb),
            "--expected-anims",
            "ROM_Test",
            "--require-tangents",
            "--json-out",
            str(gate3b_json),
        ]
    )
    assert "BYORIG_GLB_VERIFY=OK" in q_verify.stdout
    q_gate3b = json.loads(gate3b_json.read_text(encoding="utf-8"))
    assert q_gate3b["model"]["joints"] == q_profile["deform_bone_count"]
    assert q_gate3b["model"]["pure_lbs_4weights_ok"] is True

    # Empirical check: custom quadruped RigSpec['rig_mechanics'] overrides pelvis head ratio & helper push gain
    quad_mech_script = tmp_path / "check_quad_rig_mechanics.py"
    quad_mech_script.write_text(
        f"""import sys, bpy
from mathutils import Vector
sys.path.insert(0, {str(SCRIPTS_LOCAL)!r})
import audit_topology as topo_mod
import rig_quadruped_core as rqc

spec = topo_mod.load_quadruped_spec({str(rig_spec)!r})
spec["rig_mechanics"] = {{"pelvis_head_x_ratio": 0.30, "joint_helper_push_gain_ratio": 0.12}}
bpy.ops.wm.read_factory_settings(use_empty=True)
rig, _ = rqc.build_hybrid_quadruped_rig(spec)
exp_pelvis_x = spec["landmarks"]["hip_l"][0] * 0.30
assert abs(rig.data.bones["DEF-pelvis.L"].head_local.x - exp_pelvis_x) < 1e-4, (
    rig.data.bones["DEF-pelvis.L"].head_local.x, exp_pelvis_x
)
fore_seg = (Vector(spec["landmarks"]["elbow_l"]) - Vector(spec["landmarks"]["shoulder_l"])).length
exp_gain = f"{{fore_seg * 0.12:.6f}}"
el_expr = next(
    fc.driver.expression
    for fc in rig.animation_data.drivers
    if fc.data_path == 'pose.bones["DEF-elbow_helper.L"].location'
)
assert el_expr.endswith(f"* {{exp_gain}}"), (el_expr, exp_gain)
print("QUAD_RIG_MECHANICS_OK=1", flush=True)
""",
        encoding="utf-8",
    )
    qm_proc = _run_blender(blender_bin, ["-P", str(quad_mech_script)])
    assert "QUAD_RIG_MECHANICS_OK=1" in qm_proc.stdout


def test_articulated_hand_cage_and_watertight_wrist_weld(blender_bin: str, tmp_path: Path) -> None:
    """Slice 3: Open-wrist biped cage + 5-finger hand cage -> --audit-hands -> splice_parts --mode weld -> watertight."""
    rig_spec = CONFIGS_LANDMARKS / "biped_humanoid.example.json"
    body_open_blend = tmp_path / "body_open_wrist.blend"
    hands_blend = tmp_path / "hands_open.blend"
    hand_audit_json = tmp_path / "hand_audit.json"
    welded_blend = tmp_path / "body_hands_welded.blend"
    welded_audit_json = tmp_path / "welded_audit.json"

    _run_blender(
        blender_bin,
        [
            "-P",
            str(SCRIPTS_LOCAL / "build_biped_cage.py"),
            "--",
            "--rig-spec",
            str(rig_spec),
            "--open-wrist",
            "--out",
            str(body_open_blend),
            "--name",
            "Character_Body",
        ],
    )
    _run_blender(
        blender_bin,
        [
            "-P",
            str(SCRIPTS_LOCAL / "build_hand_cage.py"),
            "--",
            "--rig-spec",
            str(rig_spec),
            "--wrist-mode",
            "open",
            "--out",
            str(hands_blend),
            "--name",
            "Character_Hands",
        ],
    )

    _run_blender(
        blender_bin,
        [
            "-P",
            str(SCRIPTS_LOCAL / "audit_topology.py"),
            "--",
            "--in",
            str(hands_blend),
            "--rig-spec",
            str(rig_spec),
            "--audit-hands",
            "--wrist-mode",
            "open",
            "--strict-joints",
            "--json-out",
            str(hand_audit_json),
        ],
    )
    assert json.loads(hand_audit_json.read_text(encoding="utf-8"))["status"] == "PASS"

    _run_blender(
        blender_bin,
        [
            "-P",
            str(SCRIPTS_LOCAL / "splice_parts.py"),
            "--",
            "--blend-in",
            str(body_open_blend),
            "--detail-blend",
            str(hands_blend),
            "--blend-out",
            str(welded_blend),
            "--mode",
            "weld",
            "--base",
            "Character_Body",
            "--detail",
            "Character_Hands",
        ],
    )
    assert welded_blend.is_file()

    _run_blender(
        blender_bin,
        [
            "-P",
            str(SCRIPTS_LOCAL / "audit_topology.py"),
            "--",
            "--in",
            str(welded_blend),
            "--expect-watertight",
            "--rig-spec",
            str(rig_spec),
            "--audit-hands",
            "--wrist-mode",
            "closed-stub",
            "--strict-joints",
            "--json-out",
            str(welded_audit_json),
        ],
    )
    welded_rep = json.loads(welded_audit_json.read_text(encoding="utf-8"))
    assert welded_rep["status"] == "PASS"
    assert len(welded_rep["meshes"]) == 1
    m0 = welded_rep["meshes"][0]
    assert m0["is_watertight"] is True
    assert m0["connected_components"] == 1
    assert m0["quad_ratio_pct"] == 100.0


def test_cycles_cpu_emit_bake_orm_and_raw_glb_geometry_audit(blender_bin: str, tmp_path: Path) -> None:
    """Slice 4: Cycles CPU EMIT bake + internal ORM packing (`retopo_bake_core.py`) + `audit_raw_glbs.py --no-render`."""
    scene_blend = tmp_path / "bake_fixture.blend"
    prop_glb = tmp_path / "ci_prop.glb"
    tex_dir = tmp_path / "textures"
    baked_blend = tmp_path / "baked.blend"
    audit_dir = tmp_path / "raw_audit"

    setup_py = tmp_path / "make_bake_fixture.py"
    setup_py.write_text(
        "\n".join(
            [
                "import bpy, sys",
                "argv = sys.argv[sys.argv.index('--') + 1:]",
                "blend_out, glb_out = argv[0], argv[1]",
                "bpy.ops.wm.read_factory_settings(use_empty=True)",
                "bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=0.5, location=(0, 0, 0.5))",
                "hi = bpy.context.active_object",
                "hi.name = 'High_Sphere'",
                "mat = bpy.data.materials.new('High_Mat')",
                "mat.use_nodes = True",
                "bsdf = mat.node_tree.nodes['Principled BSDF']",
                "bsdf.inputs['Base Color'].default_value = (0.75, 0.25, 0.15, 1.0)",
                "bsdf.inputs['Roughness'].default_value = 0.6",
                "hi.data.materials.append(mat)",
                "bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=8, radius=0.5, location=(0, 0, 0.5))",
                "lo = bpy.context.active_object",
                "lo.name = 'Low_Sphere'",
                "bpy.ops.wm.save_as_mainfile(filepath=blend_out)",
                "bpy.ops.object.select_all(action='DESELECT')",
                "hi.select_set(True)",
                "bpy.ops.export_scene.gltf(filepath=glb_out, export_format='GLB', use_selection=True)",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    _run_blender(blender_bin, ["-P", str(setup_py), "--", str(scene_blend), str(prop_glb)])
    assert scene_blend.is_file()
    assert prop_glb.is_file()

    # 1. Tiny 64x64 Cycles CPU EMIT bake + ORM channel pack
    _run_blender(
        blender_bin,
        [
            "-P",
            str(SCRIPTS_LOCAL / "retopo_bake_core.py"),
            "--",
            "--blend-in",
            str(scene_blend),
            "--high",
            "High_Sphere",
            "--low",
            "Low_Sphere",
            "--tex-prefix",
            "ci_smoke",
            "--tex-dir",
            str(tex_dir),
            "--blend-out",
            str(baked_blend),
            "--res",
            "64",
            "--samples",
            "2",
            "--bake-margin",
            "4",
        ],
    )
    assert baked_blend.is_file()
    baked_arrays: dict[str, np.ndarray] = {}
    for suffix in ("albedo", "normal", "orm"):
        tex_p = tex_dir / f"ci_smoke_{suffix}.png"
        assert tex_p.is_file(), f"Missing baked map: {tex_p}"
        with Image.open(tex_p) as im:
            assert im.size == (64, 64)
            baked_arrays[suffix] = np.asarray(im.convert("RGB"), dtype=np.float32)

    # Pixel-level contract assertions on mapped UV island pixels (catches ray misses, broken EMIT wiring, or zeroed ORM)
    baked_mask = baked_arrays["albedo"].sum(axis=-1) > 10.0
    assert float(baked_mask.mean()) > 0.50, f"Too few baked UV pixels: {baked_mask.mean():.2%}"

    albedo_mean = baked_arrays["albedo"][baked_mask].mean(axis=0)
    assert albedo_mean[0] > 150.0, f"Baked albedo unexpectedly dark/missing: {albedo_mean}"
    assert albedo_mean[0] > albedo_mean[1] > albedo_mean[2], f"Expected terracotta R>G>B albedo, got {albedo_mean}"

    normal_mean = baked_arrays["normal"][baked_mask].mean(axis=0)
    assert normal_mean[2] > 220.0, f"Baked tangent-space normal not blue-dominant: {normal_mean}"
    assert 110.0 <= normal_mean[0] <= 145.0 and 110.0 <= normal_mean[1] <= 145.0, (
        f"Baked tangent-space normal XY off-center: {normal_mean}"
    )

    orm_mean = baked_arrays["orm"][baked_mask].mean(axis=0)
    assert orm_mean[0] > 180.0, f"ORM R (AO) unexpectedly dark: {orm_mean}"
    assert 140.0 <= orm_mean[1] <= 168.0, f"ORM G (Roughness~0.6 => ~153) out of range: {orm_mean}"
    assert orm_mean[2] <= 5.0, f"ORM B (Metallic=0) unexpectedly non-zero: {orm_mean}"

    # 2. Gate-2 raw GLB geometry audit in headless CPU mode (--no-render)
    _run_blender(
        blender_bin,
        [
            "-P",
            str(SCRIPTS_LOCAL / "audit_raw_glbs.py"),
            "--",
            "--glb",
            str(prop_glb),
            "--name",
            "ci_prop",
            "--asset-role",
            "prop",
            "--target-height",
            "1.0",
            "--out-dir",
            str(audit_dir),
            "--no-render",
        ],
    )
    audit_json = audit_dir / "gate2_blender_audit.json"
    assert audit_json.is_file()
    audit_data = json.loads(audit_json.read_text(encoding="utf-8"))
    assert "ci_prop" in audit_data
    assert audit_data["ci_prop"]["tris"] > 0
    assert max(audit_data["ci_prop"]["extents_m"]) == pytest.approx(1.0, abs=0.05)

    # 3. Fail-closed checks for audit_raw_glbs.py (Issue #38 Slice 2):
    #    (a) --glb without --target-height must fail closed
    fail_no_h = _run_blender(
        blender_bin,
        [
            "-P",
            str(SCRIPTS_LOCAL / "audit_raw_glbs.py"),
            "--",
            "--glb",
            str(prop_glb),
            "--name",
            "ci_prop",
            "--asset-role",
            "prop",
            "--out-dir",
            str(tmp_path / "fail_no_h"),
            "--no-render",
        ],
        check=False,
    )
    assert fail_no_h.returncode != 0
    assert "--target-height" in (fail_no_h.stdout + fail_no_h.stderr)

    #    (b) --manifest combined with --target-height must fail closed
    raw_dir = tmp_path / "raw_manifest_dir"
    raw_dir.mkdir()
    (raw_dir / "ci_prop.glb").write_bytes(prop_glb.read_bytes())
    valid_manifest = tmp_path / "valid_manifest.json"
    valid_manifest.write_text(
        json.dumps({"jobs": [{"name": "ci_prop", "asset_role": "prop", "target_height_m": 1.2}]}),
        encoding="utf-8",
    )
    fail_conflict = _run_blender(
        blender_bin,
        [
            "-P",
            str(SCRIPTS_LOCAL / "audit_raw_glbs.py"),
            "--",
            "--manifest",
            str(valid_manifest),
            "--raw-dir",
            str(raw_dir),
            "--target-height",
            "1.0",
            "--out-dir",
            str(tmp_path / "fail_conflict"),
            "--no-render",
        ],
        check=False,
    )
    assert fail_conflict.returncode != 0
    assert "--target-height" in (fail_conflict.stdout + fail_conflict.stderr)

    #    (c) --manifest missing target_height_m must fail closed
    bad_manifest = tmp_path / "missing_h_manifest.json"
    bad_manifest.write_text(
        json.dumps({"jobs": [{"name": "ci_prop", "asset_role": "prop"}]}),
        encoding="utf-8",
    )
    fail_missing_m = _run_blender(
        blender_bin,
        [
            "-P",
            str(SCRIPTS_LOCAL / "audit_raw_glbs.py"),
            "--",
            "--manifest",
            str(bad_manifest),
            "--raw-dir",
            str(raw_dir),
            "--out-dir",
            str(tmp_path / "fail_missing_m"),
            "--no-render",
        ],
        check=False,
    )
    assert fail_missing_m.returncode != 0
    assert "target_height_m" in (fail_missing_m.stdout + fail_missing_m.stderr)

    #    (d) Valid --manifest reads target_height_m cleanly without --target-height
    manifest_audit_dir = tmp_path / "manifest_audit"
    _run_blender(
        blender_bin,
        [
            "-P",
            str(SCRIPTS_LOCAL / "audit_raw_glbs.py"),
            "--",
            "--manifest",
            str(valid_manifest),
            "--raw-dir",
            str(raw_dir),
            "--out-dir",
            str(manifest_audit_dir),
            "--no-render",
        ],
    )
    m_audit_data = json.loads((manifest_audit_dir / "gate2_blender_audit.json").read_text(encoding="utf-8"))
    assert max(m_audit_data["ci_prop"]["extents_m"]) == pytest.approx(1.2, abs=0.05)
