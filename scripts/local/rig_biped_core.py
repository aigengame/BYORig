#!/usr/bin/env python3
"""BYORig — Stage 5 Biped Dual-Layer Rig Archetype (`rig_biped_core.py`).

Landmark-driven 64-bone Pure-`DEF-*` + `CTRL/MCH` Weapon-Driven IK Rig Builder for Blender 5.2 LTS+:
  1. Clavicle Auto-Follow (`MCH-clavicle_auto` -> `DEF-clavicle.L/R`)
  2. Upper-Arm Reverse Twist Isolation (`DEF-upper_arm_twist.01.L/R` child of `DEF-clavicle`)
  3. Forearm 0% Elbow Twist + 2-Segment `Swing and Y Twist` Drivers (0.45 / 0.85)
  4. Scale-Proportional Push Helper Bones (`DEF-shoulder_helper.L/R` & `DEF-elbow_helper.L/R`)
  5. Optional Weapon Socket (`DEF-weapon_root` child of `DEF-spine.001`) + Dynamic Weapon-Driven IK Rail
  6. Procedural 30-finger bone generator (zero external .blend dependency) OR optional external DEF donor
  7. Pluggable `SkinningStrategy` & `Gate3AContract` (`--plugin`), dynamic `RigProfile` emission,
     unified Gate-3A `ROM_Test` audit, and decoupled `--glb-out` export.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Euler, Matrix, Vector

SCRIPT_DIR = str(Path(__file__).resolve().parent)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import audit_topology as topo_mod  # noqa: E402
import rig_contract as rc  # noqa: E402

# Blender viewport display length constants for `MCH-grip` helper bones (visual only; never exported)
MCH_GRIP_DISPLAY_LEN_MIN_M = 0.05  # Minimum helper bone display length (m)
MCH_GRIP_DISPLAY_LEN_MAX_M = 0.12  # Maximum helper bone display length (m)
MCH_GRIP_DISPLAY_LEN_RATIO = 0.08  # Helper bone display length relative to weapon_spec.length_m
MCH_GRIP_DISPLAY_LEN_DECIMALS = 4  # Rounding precision for viewport helper bone length

# Biped edit-bone, anatomical ratio, and 4-mechanism deformation constants (asset-independent)
MIN_EDIT_BONE_LEN_M = 1e-4  # Minimum non-degenerate Blender EditBone length (m)
FALLBACK_EDIT_BONE_LEN_M = 0.05  # Fallback +Z tail offset (m) if head == tail
EXPECTED_FINGER_BONE_COUNT = 30  # Canonical 15-per-hand (5 fingers x 3 phalanges x L/R) DEF finger count
MIN_ARM_LEN_M = 0.15  # Lower bound (m) on arm span for proportional helper sizing & Gate-3A floors
HAND_TIP_LEN_RATIO = 0.21  # Hand bone length relative to total arm span
ELBOW_HELPER_OFF_RATIO = 0.057  # Posterior elbow olecranon helper offset relative to arm span
ELBOW_HELPER_LEN_RATIO = 0.080  # Elbow olecranon helper display length relative to arm span
SHOULDER_PUSH_RATIO = 0.0215  # Max shoulder bisect helper push amplitude relative to arm span
ELBOW_PUSH_RATIO = 0.0268  # Max elbow olecranon helper push amplitude relative to arm span
HELPER_PUSH_DECIMALS = 4  # Rounding precision (m) for helper push driver amplitudes
ELBOW_BEND_VEC_EPS_M = 1e-5  # Minimum bend-plane vector norm before falling back to +Y
SHOULDER_HELPER_LEN_FRAC = 0.35  # Shoulder helper tail fraction along shoulder->elbow
UPPER_ARM_TWIST_LEN_FRAC = 0.50  # Upper-arm reverse-twist tail fraction along shoulder->elbow
FOREARM_TWIST_01_START_FRAC = 0.33  # Start fraction of DEF-forearm_twist.01 along elbow->wrist
FOREARM_TWIST_01_END_FRAC = 0.67  # Split fraction between forearm_twist.01 and forearm_twist.02
ELBOW_POLE_OFFSET_X_M = 0.08  # Lateral offset (m) for IK elbow pole target
ELBOW_POLE_OFFSET_Y_M = 0.42  # Posterior offset (m) for IK elbow pole target
ELBOW_POLE_OFFSET_Z_M = -0.05  # Vertical offset (m) for IK elbow pole target
ELBOW_POLE_DISPLAY_LEN_M = 0.08  # Viewport display length (m) of IK elbow pole control bone
ARM_IK_POLE_ANGLE_DEG = 90.0  # Pole angle (deg) aligning local +Z with posterior +Y pole target on L & R
ARM_IK_CHAIN_COUNT = 2  # 2-bone IK chain (upper_arm + forearm)
CLAVICLE_AUTO_INFLUENCE = 0.36  # Clavicle auto-follow Copy Rotation influence
CLAVICLE_LIMIT_MIN_X_DEG = -6.0  # Max clavicle depression limit (deg)
CLAVICLE_LIMIT_MAX_X_DEG = 42.0  # Max clavicle elevation limit (deg)
CLAVICLE_LIMIT_PROTRACT_DEG = 26.0  # Max clavicle forward protraction limit (deg)
CLAVICLE_LIMIT_RETRACT_DEG = 14.0  # Max clavicle backward retraction limit (deg)
FOREARM_TWIST_DRIVER_FACTORS: tuple[tuple[str, float], ...] = (
    ("01", 0.45),  # Mid-forearm twist share (45% of wrist Y twist)
    ("02", 0.85),  # Distal-forearm twist share (85% of wrist Y twist)
)
SHOULDER_BISECT_INFLUENCE = 0.50  # 50% midpoint bisect rotation between clavicle and upper_arm_twist.01
SHOULDER_PUSH_RAMP_START_RAD = 0.28  # Clavicle |ROT_X| (rad) where shoulder helper push activates
SHOULDER_PUSH_RAMP_SPAN_RAD = 0.42  # Clavicle |ROT_X| ramp span (rad) to full shoulder push
ELBOW_PUSH_RAMP_START_RAD = 0.85  # Forearm |ROT_X| (rad) where elbow olecranon push activates
ELBOW_PUSH_RAMP_SPAN_RAD = 1.45  # Forearm |ROT_X| ramp span (rad) to full elbow push

# Standardized 120-frame Gate-3A Biped `ROM_Test` timeline, stress pose angles, and metric floors
METERS_TO_CM = 100.0  # Metric unit conversion (m -> cm)
ROM_TEST_FPS = 60  # Standardized Gate-3A ROM evaluation frame rate
ROM_TEST_FRAME_START = 1  # Gate-3A ROM first frame
ROM_TEST_FRAME_END = 120  # Gate-3A ROM last frame
ROM_SEG1_OVERHEAD_END_FR = 30  # End frame of Segment 1 (overhead raise)
ROM_SEG2_HUG_END_FR = 60  # End frame of Segment 2 (horizontal chest hug)
ROM_SEG2_STAGGER_START_FR = 46  # Frame where L/R arm height stagger begins to prevent arm collision
ROM_SEG3_ELBOW_END_FR = 90  # End frame of Segment 3 (135 deg extreme elbow flexion)
ROM_SEG4_TWIST_POS_FR = 105  # Peak +90 deg forearm twist frame
ROM_OVERHEAD_RAISE_DEG = 105.0  # Segment 1 arm raise delta from 45 deg A-pose to 150 deg overhead
ROM_HUG_BASE_UP_DEG = 34.0  # Segment 2 base arm raise angle during chest hug
ROM_HUG_STAGGER_UP_DEG = 11.0  # Segment 2 vertical L/R stagger offset (deg)
ROM_HUG_BASE_FW_DEG = 76.0  # Segment 2 forward cross-chest sweep angle (deg)
ROM_HUG_STAGGER_FW_DEG = 2.0  # Segment 2 forward L/R stagger offset (deg)
ROM_HUG_ELBOW_FLEX_DEG = -55.0  # Segment 2 elbow flexion angle (deg)
ROM_ELBOW_SEG_TARGET_UP_DEG = 18.0  # Segment 3 upper-arm elevation target (deg)
ROM_ELBOW_SEG_TARGET_FW_DEG = 12.0  # Segment 3 upper-arm forward sweep target (deg)
ROM_ELBOW_EXTREME_FLEX_DEG = -125.0  # Segment 3 peak elbow flexion angle (deg)
ROM_TWIST_POS_DEG = 90.0  # Segment 4 peak +90 deg supination/pronation target
ROM_TWIST_SWEEP_DEG = 180.0  # Segment 4 full sweep from +90 deg to -90 deg
ROM_TWIST_ARM_FW_DEG = 28.0  # Segment 4 neutral upper-arm forward angle (deg)
ROM_TWIST_ARM_UP_DEG = 18.0  # Segment 4 neutral upper-arm elevation angle (deg)
ROM_TWIST_ELBOW_FLEX_DEG = -75.0  # Segment 4 flexed elbow posture during forearm twist (deg)
BIPED_ROM_MILESTONES: tuple[tuple[int, str], ...] = (
    (10, "RAISE_f10"),
    (29, "OVERHEAD_f29"),
    (40, "TPOSE_f40"),
    (55, "CHEST_HUG_f55"),
    (90, "ELBOW_135"),
    (105, "TWIST_+90"),
    (120, "TWIST_-90"),
)
BIPED_SYMMETRY_FRAMES: frozenset[int] = frozenset({10, 29, 40})
GATE3A_HAND_DZ_FLOOR_CM = 0.10  # Minimum hand L/R dZ tolerance (cm) for small rigs
GATE3A_SHOULDER_PUSH_FLOOR_CM = 0.05  # Minimum shoulder helper push floor (cm) for small rigs
GATE3A_ELBOW_PUSH_FLOOR_CM = 0.10  # Minimum elbow helper push floor (cm) for small rigs

BIPED_RIG_REQUIRED_LANDMARKS: tuple[str, ...] = (
    "root_head",
    "root_tail",
    "hips",
    "spine_001",
    "spine_002",
    "spine_003",
    "neck",
    "head_base",
    "head_top",
    "clavicle_l_head",
    "shoulder_l",
    "elbow_l",
    "wrist_l",
    "hip_l",
    "knee_l",
    "ankle_l",
    "toe_l",
    "toe_tip_l",
)


def mir_x(v: Vector, sgn: float) -> Vector:
    return Vector(rc.mirror_x(v)) if sgn < 0.0 else v.copy()


def load_biped_rig_spec(path: str | Path) -> dict:
    """Validate and load a biped `RigSpec` JSON through `audit_topology.load_biped_landmarks` + full rig keys."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"Biped RigSpec file not found: {p}")
    raw = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Biped RigSpec must be a JSON object: {p}")
    if raw.get("archetype") == "quadruped":
        raise ValueError("rig_biped_core.py received archetype='quadruped'; use rig_quadruped_core.py instead.")
    rc.validate_weapon_spec_keys(raw.get("weapon_spec"), source=str(p))
    # Enforce canonical coordinate & ordering invariants via shared validator
    topo_mod.load_biped_landmarks(p)
    lm = raw.get("landmarks") or {}
    missing = [k for k in BIPED_RIG_REQUIRED_LANDMARKS if k not in lm]
    if missing:
        raise ValueError(f"Biped RigSpec {p} missing required landmarks: {missing}")
    return raw


def add_edit_bone(ebones, name: str, head: Vector, tail: Vector, parent_name: str | None = None, use_deform: bool = True, roll: float = 0.0, connected: bool = False):
    eb = ebones.new(name)
    eb.head = head.copy()
    eb.tail = tail.copy()
    if (eb.tail - eb.head).length < MIN_EDIT_BONE_LEN_M:
        eb.tail = eb.head + Vector((0.0, 0.0, FALLBACK_EDIT_BONE_LEN_M))
    eb.roll = roll
    eb.use_deform = use_deform
    if parent_name:
        if parent_name not in ebones:
            raise ValueError(f"Parent bone {parent_name!r} not found when creating {name!r}")
        eb.parent = ebones[parent_name]
        eb.use_connect = connected
    return eb


def align_bone_z_axis(eb, target_z_world: Vector) -> None:
    eb.align_roll(target_z_world)


def build_procedural_finger_bones(wrist_l: Vector, elbow_l: Vector, hand_scale: float = 1.0) -> dict:
    """Generate clean anatomical 30-finger DEF bone transforms (15/hand) purely from wrist/elbow landmarks,
    delegating to the shared pure-Python SSOT (`audit_topology.compute_biped_finger_layout`)."""
    layout = topo_mod.compute_biped_finger_layout(
        (float(wrist_l.x), float(wrist_l.y), float(wrist_l.z)),
        (float(elbow_l.x), float(elbow_l.y), float(elbow_l.z)),
        hand_scale=float(hand_scale),
        sides=("L", "R"),
    )
    data_bones: dict = {}
    for def_nm, info in layout["bones"].items():
        data_bones[def_nm] = {
            "head": Vector(info["head"]),
            "tail": Vector(info["tail"]),
            "z_axis": Vector(info["z_axis"]),
            "parent": info["parent"],
            "side": info["side"],
        }
    return data_bones


def read_finger_bones_from_donor(donor_blend: str | Path, wrist_l: Vector, donor_wrist_l: Vector) -> dict:
    """Optional bridge: read 30 `DEF-{finger}.01..03.L/R` rest transforms from a rigged donor `.blend`."""
    data_bones: dict = {}
    dl = wrist_l - donor_wrist_l
    dr = Vector((-dl.x, dl.y, dl.z))

    with bpy.data.libraries.load(str(donor_blend), link=False) as (df, dt):
        dt.armatures = list(df.armatures)

    src_arm_data = next((a for a in dt.armatures if a is not None), None)
    if src_arm_data is None:
        raise RuntimeError(f"Could not load donor armature from {donor_blend}")

    for side_up in ("L", "R"):
        shift = dl if side_up == "L" else dr
        for fn in ("thumb", "index", "middle", "ring", "pinky"):
            for seg_i in (1, 2, 3):
                def_nm = f"DEF-{fn}.0{seg_i}.{side_up}"
                b = src_arm_data.bones.get(def_nm)
                if b is None:
                    continue
                par_nm = f"DEF-hand.{side_up}" if seg_i == 1 else f"DEF-{fn}.0{seg_i - 1}.{side_up}"
                data_bones[def_nm] = {
                    "head": (b.head_local + shift).copy(),
                    "tail": (b.tail_local + shift).copy(),
                    "z_axis": b.matrix_local.to_3x3().col[2].normalized(),
                    "parent": par_nm,
                    "side": side_up,
                }
    for a in dt.armatures:
        if a is not None:
            bpy.data.armatures.remove(a)
    if len(data_bones) != EXPECTED_FINGER_BONE_COUNT:
        raise RuntimeError(f"Expected {EXPECTED_FINGER_BONE_COUNT} DEF-* donor finger bones, got {len(data_bones)}")
    return data_bones


def build_dual_layer_biped_armature(spec: dict, finger_bones: dict | None = None):
    """Build landmark-driven Dual-Layer Biped Armature (`DEF-*` pure tree + `CTRL/MCH` control/IK layer)."""
    lm = {k: Vector(v) for k, v in spec["landmarks"].items()}
    ws = rc.validate_weapon_spec_keys(spec.get("weapon_spec"), source="RigSpec")
    archetype = spec.get("archetype", "biped_weapon")
    weapon_enabled = ws.get("enabled")
    if weapon_enabled is None:
        weapon_enabled = archetype == "biped_weapon" or bool(spec.get("weapon_mesh_name"))
    weapon_enabled = bool(weapon_enabled)
    arm_name = spec.get("armature_name", "Character_Rig")
    arm_data_name = spec.get("armature_data_name", f"{arm_name}_Armature")

    shoulder_l = lm["shoulder_l"]
    elbow_l = lm["elbow_l"]
    wrist_l = lm["wrist_l"]
    arm_len = max(MIN_ARM_LEN_M, (elbow_l - shoulder_l).length + (wrist_l - elbow_l).length)
    hand_tip_len = arm_len * HAND_TIP_LEN_RATIO
    elbow_helper_off = arm_len * ELBOW_HELPER_OFF_RATIO
    elbow_helper_len = arm_len * ELBOW_HELPER_LEN_RATIO
    shoulder_push_m = round(arm_len * SHOULDER_PUSH_RATIO, HELPER_PUSH_DECIMALS)
    elbow_push_m = round(arm_len * ELBOW_PUSH_RATIO, HELPER_PUSH_DECIMALS)

    w_bone = str(ws.get("weapon_socket") or "DEF-weapon_root")
    w_parent = str(ws.get("parent_bone") or "DEF-spine.001")
    ctrl_weapon_bn = str(ws.get("ctrl_weapon_bone") or "CTRL-weapon")
    mch_grip_r_bn = str(ws.get("mch_grip_r_bone") or "MCH-grip.R")
    mch_grip_l_bn = str(ws.get("mch_grip_l_bone") or "MCH-grip.L")
    weapon_len_m = 0.0
    grip_l_off = 0.0
    grip_vis_len = 0.0
    rail_bounds_y: tuple[float, float] = (0.0, 0.0)
    weapon_rest_head: tuple[float, float, float] | None = None
    weapon_rest_tail: tuple[float, float, float] | None = None
    if weapon_enabled:
        armed = rc.resolve_armed_weapon_spec(ws, source="RigSpec")
        weapon_len_m = armed["length_m"]
        grip_l_off = armed["grip_l_rest_offset_y"]
        rail_bounds_y = armed["rail_bounds_y"]
        weapon_rest_head, weapon_rest_tail = rc.validate_weapon_rest_axis(ws, source="RigSpec")
        grip_vis_len = round(
            min(
                MCH_GRIP_DISPLAY_LEN_MAX_M,
                max(MCH_GRIP_DISPLAY_LEN_MIN_M, weapon_len_m * MCH_GRIP_DISPLAY_LEN_RATIO),
            ),
            MCH_GRIP_DISPLAY_LEN_DECIMALS,
        )

    if finger_bones is None:
        finger_bones = build_procedural_finger_bones(wrist_l, elbow_l, hand_scale=float(spec.get("hand_scale", 1.0)))

    arm_data = bpy.data.armatures.new(arm_data_name)
    arm_obj = bpy.data.objects.new(arm_name, arm_data)
    arm_obj["byorig_archetype"] = archetype
    if weapon_enabled:
        arm_obj["byorig_weapon_socket"] = w_bone
    bpy.context.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    arm_obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm_data.edit_bones

    # LAYER 1: STRICT PURE `DEF-*` DEFORMATION TREE
    add_edit_bone(eb, "DEF-root", lm["root_head"], lm["root_tail"], None, True)
    add_edit_bone(eb, "DEF-hips", lm["hips"], lm["spine_001"], "DEF-root", True)
    add_edit_bone(eb, "DEF-spine.001", lm["spine_001"], lm["spine_002"], "DEF-hips", True)
    add_edit_bone(eb, "DEF-spine.002", lm["spine_002"], lm["spine_003"], "DEF-spine.001", True)
    add_edit_bone(eb, "DEF-spine.003", lm["spine_003"], lm["neck"], "DEF-spine.002", True)
    add_edit_bone(eb, "DEF-neck", lm["neck"], lm["head_base"], "DEF-spine.003", True)
    add_edit_bone(eb, "DEF-head", lm["head_base"], lm["head_top"], "DEF-neck", True)

    for side, sgn in (("L", +1.0), ("R", -1.0)):
        hip_p = mir_x(lm["hip_l"], sgn)
        knee_p = mir_x(lm["knee_l"], sgn)
        ankle_p = mir_x(lm["ankle_l"], sgn)
        toe_p = mir_x(lm["toe_l"], sgn)
        toe_tip = mir_x(lm["toe_tip_l"], sgn)

        b_th = add_edit_bone(eb, f"DEF-thigh.{side}", hip_p, knee_p, "DEF-hips", True)
        align_bone_z_axis(b_th, Vector((0.0, -1.0, 0.0)))
        b_sh = add_edit_bone(eb, f"DEF-shin.{side}", knee_p, ankle_p, f"DEF-thigh.{side}", True)
        align_bone_z_axis(b_sh, Vector((0.0, -1.0, 0.0)))
        b_ft = add_edit_bone(eb, f"DEF-foot.{side}", ankle_p, toe_p, f"DEF-shin.{side}", True)
        align_bone_z_axis(b_ft, Vector((0.0, 0.0, 1.0)))
        b_to = add_edit_bone(eb, f"DEF-toe.{side}", toe_p, toe_tip, f"DEF-foot.{side}", True)
        align_bone_z_axis(b_to, Vector((0.0, 0.0, 1.0)))

    for side, sgn in (("L", +1.0), ("R", -1.0)):
        CL_H = mir_x(lm["clavicle_l_head"], sgn)
        S = mir_x(shoulder_l, sgn)
        E = mir_x(elbow_l, sgn)
        W = mir_x(wrist_l, sgn)
        H_T = W + (W - E).normalized() * hand_tip_len
        elbow_vec = E - S.lerp(W, 0.5)
        elbow_out = elbow_vec.normalized() if elbow_vec.length > ELBOW_BEND_VEC_EPS_M else Vector((0.0, 1.0, 0.0))

        b_cl = add_edit_bone(eb, f"DEF-clavicle.{side}", CL_H, S, "DEF-spine.003", True)
        align_bone_z_axis(b_cl, Vector((0.0, 0.0, 1.0)))

        b_shh = add_edit_bone(
            eb, f"DEF-shoulder_helper.{side}", S, S.lerp(E, SHOULDER_HELPER_LEN_FRAC), f"DEF-clavicle.{side}", True
        )
        align_bone_z_axis(b_shh, elbow_out)

        b_ut1 = add_edit_bone(
            eb, f"DEF-upper_arm_twist.01.{side}", S, S.lerp(E, UPPER_ARM_TWIST_LEN_FRAC), f"DEF-clavicle.{side}", True
        )
        align_bone_z_axis(b_ut1, elbow_out)

        b_ua = add_edit_bone(eb, f"DEF-upper_arm.{side}", S, E, f"DEF-clavicle.{side}", True)
        align_bone_z_axis(b_ua, elbow_out)

        b_fa = add_edit_bone(eb, f"DEF-forearm.{side}", E, W, f"DEF-upper_arm.{side}", True)
        align_bone_z_axis(b_fa, elbow_out)

        eh_h = E + elbow_out * elbow_helper_off
        b_eh = add_edit_bone(eb, f"DEF-elbow_helper.{side}", eh_h, eh_h + elbow_out * elbow_helper_len, f"DEF-forearm.{side}", True)
        align_bone_z_axis(b_eh, Vector((0.0, 0.0, 1.0)))

        b_ft1 = add_edit_bone(
            eb,
            f"DEF-forearm_twist.01.{side}",
            E.lerp(W, FOREARM_TWIST_01_START_FRAC),
            E.lerp(W, FOREARM_TWIST_01_END_FRAC),
            f"DEF-forearm.{side}",
            True,
        )
        align_bone_z_axis(b_ft1, elbow_out)
        b_ft2 = add_edit_bone(
            eb,
            f"DEF-forearm_twist.02.{side}",
            E.lerp(W, FOREARM_TWIST_01_END_FRAC),
            W,
            f"DEF-forearm.{side}",
            True,
        )
        align_bone_z_axis(b_ft2, elbow_out)

        b_hd = add_edit_bone(eb, f"DEF-hand.{side}", W, H_T, f"DEF-forearm.{side}", True)
        align_bone_z_axis(b_hd, elbow_out)

    for fn in sorted(finger_bones.keys()):
        fb = finger_bones[fn]
        ef = add_edit_bone(eb, fn, fb["head"], fb["tail"], fb["parent"], True)
        ef.align_roll(fb["z_axis"])

    # Create optional WeaponSocket bone AFTER all anatomical DEF-* bones exist so any parent_bone (e.g. DEF-hand.R) works
    if weapon_enabled:
        assert weapon_rest_head is not None and weapon_rest_tail is not None
        add_edit_bone(eb, w_bone, Vector(weapon_rest_head), Vector(weapon_rest_tail), w_parent, True)

    # LAYER 2: `CTRL-*` & `MCH-*` CONTROL & MECHANISM LAYER (`use_deform = False`)
    for bn, par in (
        ("root", None),
        ("hips", "CTRL-root"),
        ("spine.001", "CTRL-hips"),
        ("spine.002", "CTRL-spine.001"),
        ("spine.003", "CTRL-spine.002"),
        ("neck", "CTRL-spine.003"),
        ("head", "CTRL-neck"),
    ):
        add_edit_bone(eb, f"CTRL-{bn}", eb[f"DEF-{bn}"].head, eb[f"DEF-{bn}"].tail, par, False)

    if weapon_enabled:
        add_edit_bone(eb, ctrl_weapon_bn, eb[w_bone].head, eb[w_bone].tail, "CTRL-root", False)
        w_ctr = eb[ctrl_weapon_bn].head
        w_ax = (eb[ctrl_weapon_bn].tail - eb[ctrl_weapon_bn].head).normalized()
        add_edit_bone(eb, mch_grip_r_bn, w_ctr, w_ctr + w_ax * grip_vis_len, ctrl_weapon_bn, False)
        add_edit_bone(eb, mch_grip_l_bn, w_ctr + w_ax * grip_l_off, w_ctr + w_ax * (grip_l_off + grip_vis_len), ctrl_weapon_bn, False)

    for side, sgn in (("L", +1.0), ("R", -1.0)):
        for seg, par in (("thigh", "CTRL-hips"), ("shin", f"CTRL-thigh.{side}"), ("foot", f"CTRL-shin.{side}"), ("toe", f"CTRL-foot.{side}")):
            d = eb[f"DEF-{seg}.{side}"]
            add_edit_bone(eb, f"CTRL-{seg}.{side}", d.head, d.tail, par, False, roll=d.roll)

        dcl = eb[f"DEF-clavicle.{side}"]
        add_edit_bone(eb, f"MCH-clavicle_auto.{side}", dcl.head, dcl.tail, "CTRL-spine.003", False, roll=dcl.roll)
        add_edit_bone(eb, f"CTRL-clavicle.{side}", dcl.head, dcl.tail, f"MCH-clavicle_auto.{side}", False, roll=dcl.roll)

        dua = eb[f"DEF-upper_arm.{side}"]
        dfa = eb[f"DEF-forearm.{side}"]
        dhd = eb[f"DEF-hand.{side}"]
        add_edit_bone(eb, f"CTRL-upper_arm.{side}", dua.head, dua.tail, "CTRL-spine.003", False, roll=dua.roll)
        add_edit_bone(eb, f"MCH-arm_dir.{side}", dcl.head, dcl.tail, f"CTRL-upper_arm.{side}", False, roll=dcl.roll)
        add_edit_bone(eb, f"CTRL-forearm.{side}", dfa.head, dfa.tail, f"CTRL-upper_arm.{side}", False, roll=dfa.roll)
        add_edit_bone(eb, f"CTRL-hand.{side}", dhd.head, dhd.tail, f"CTRL-forearm.{side}", False, roll=dhd.roll)

        add_edit_bone(eb, f"CTRL-hand_IK.{side}", dhd.head, dhd.tail, "CTRL-root", False, roll=dhd.roll)
        pole_p = dfa.head + Vector((ELBOW_POLE_OFFSET_X_M * sgn, ELBOW_POLE_OFFSET_Y_M, ELBOW_POLE_OFFSET_Z_M))
        add_edit_bone(
            eb,
            f"CTRL-elbow_pole.{side}",
            pole_p,
            pole_p + Vector((0.0, ELBOW_POLE_DISPLAY_LEN_M, 0.0)),
            "CTRL-spine.001",
            False,
        )

    for fn in sorted(finger_bones.keys()):
        fb = finger_bones[fn]
        cf = add_edit_bone(eb, fn.replace("DEF-", "CTRL-", 1), fb["head"], fb["tail"], fb["parent"].replace("DEF-", "CTRL-", 1), False)
        cf.align_roll(fb["z_axis"])

    bpy.ops.object.mode_set(mode="OBJECT")
    allowed_ctrl_prefixes = ("CTRL-", "MCH-")
    if weapon_enabled:
        extra_ctrls = [b for b in (ctrl_weapon_bn, mch_grip_r_bn, mch_grip_l_bn) if not b.startswith(("CTRL-", "MCH-"))]
        if extra_ctrls:
            arm_obj["byorig_extra_ctrl_bones"] = json.dumps(extra_ctrls)
            allowed_ctrl_prefixes = (*allowed_ctrl_prefixes, *extra_ctrls)
    verify_res = rc.verify_pure_def_tree(arm_obj, ctrl_prefixes=allowed_ctrl_prefixes)
    print(f"[BYORIG-BIPED] Pure DEF-* tree verified: {verify_res['def_count']} DEF / {verify_res['ctrl_mch_count']} CTRL+MCH", flush=True)

    # WIRE CONSTRAINTS & DRIVERS (4 Deformation Mechanisms + Optional Weapon Rail)
    bpy.ops.object.mode_set(mode="POSE")
    pb = arm_obj.pose.bones
    for b in pb:
        b.rotation_mode = "XYZ"

    def copy_transforms(dst: str, src: str):
        c = pb[dst].constraints.new("COPY_TRANSFORMS")
        c.target = arm_obj
        c.subtarget = src
        return c

    for bn in ("root", "hips", "spine.001", "spine.002", "spine.003", "neck", "head"):
        copy_transforms(f"DEF-{bn}", f"CTRL-{bn}")

    if weapon_enabled:
        copy_transforms(w_bone, ctrl_weapon_bn)
        for side, mch_bn, rest_y_off in (("L", mch_grip_l_bn, grip_l_off), ("R", mch_grip_r_bn, 0.0)):
            min_y, max_y = rc.compute_grip_local_y_bounds(rail_bounds_y, rest_y_off)
            c_lim = pb[mch_bn].constraints.new("LIMIT_LOCATION")
            c_lim.use_min_x = c_lim.use_max_x = True
            c_lim.min_x = c_lim.max_x = 0.0
            c_lim.use_min_z = c_lim.use_max_z = True
            c_lim.min_z = c_lim.max_z = 0.0
            c_lim.use_min_y = c_lim.use_max_y = True
            c_lim.min_y = min_y
            c_lim.max_y = max_y
            c_lim.owner_space = "LOCAL"
            c_co = pb[f"CTRL-hand_IK.{side}"].constraints.new("CHILD_OF")
            c_co.name = "WeaponGripAttach"
            c_co.target = arm_obj
            c_co.subtarget = mch_bn
            c_co.influence = 0.0

    for side in ("L", "R"):
        for seg in ("thigh", "shin", "foot", "toe"):
            copy_transforms(f"DEF-{seg}.{side}", f"CTRL-{seg}.{side}")

        copy_transforms(f"DEF-clavicle.{side}", f"CTRL-clavicle.{side}")
        c_ua = pb[f"DEF-upper_arm.{side}"].constraints.new("COPY_ROTATION")
        c_ua.target = arm_obj
        c_ua.subtarget = f"CTRL-upper_arm.{side}"
        c_ua.target_space = "WORLD"
        c_ua.owner_space = "WORLD"
        c_fa = pb[f"DEF-forearm.{side}"].constraints.new("COPY_ROTATION")
        c_fa.target = arm_obj
        c_fa.subtarget = f"CTRL-forearm.{side}"
        c_fa.target_space = "LOCAL"
        c_fa.owner_space = "LOCAL"
        c_hd = pb[f"DEF-hand.{side}"].constraints.new("COPY_ROTATION")
        c_hd.target = arm_obj
        c_hd.subtarget = f"CTRL-hand.{side}"
        c_hd.target_space = "LOCAL"
        c_hd.owner_space = "LOCAL"

        c_ik = pb[f"CTRL-forearm.{side}"].constraints.new("IK")
        c_ik.name = "ArmIK"
        c_ik.target = arm_obj
        c_ik.subtarget = f"CTRL-hand_IK.{side}"
        c_ik.pole_target = arm_obj
        c_ik.pole_subtarget = f"CTRL-elbow_pole.{side}"
        # Both DEF/CTRL upper_arm.+Z align with +elbow_out (posterior +Y toward CTRL-elbow_pole).
        # In Blender's IK solver, pole_angle = +90 deg aligns local +Z with the pole target on BOTH L and R.
        c_ik.pole_angle = math.radians(ARM_IK_POLE_ANGLE_DEG)
        c_ik.chain_count = ARM_IK_CHAIN_COUNT
        c_ik.influence = 0.0

        # Mechanism 1: Clavicle Auto-Follow
        c_cl = pb[f"MCH-clavicle_auto.{side}"].constraints.new("COPY_ROTATION")
        c_cl.name = "ClavicleAutoFollow"
        c_cl.target = arm_obj
        c_cl.subtarget = f"MCH-arm_dir.{side}"
        c_cl.mix_mode = "REPLACE"
        c_cl.target_space = "WORLD"
        c_cl.owner_space = "WORLD"
        c_cl.influence = CLAVICLE_AUTO_INFLUENCE
        c_clim = pb[f"MCH-clavicle_auto.{side}"].constraints.new("LIMIT_ROTATION")
        c_clim.owner_space = "LOCAL"
        c_clim.use_limit_y = True
        c_clim.min_y = 0.0
        c_clim.max_y = 0.0
        c_clim.use_limit_x = True
        c_clim.use_limit_z = True
        c_clim.min_x = math.radians(CLAVICLE_LIMIT_MIN_X_DEG)
        c_clim.max_x = math.radians(CLAVICLE_LIMIT_MAX_X_DEG)
        if side == "L":
            c_clim.min_z = math.radians(-CLAVICLE_LIMIT_PROTRACT_DEG)
            c_clim.max_z = math.radians(CLAVICLE_LIMIT_RETRACT_DEG)
        else:
            c_clim.min_z = math.radians(-CLAVICLE_LIMIT_RETRACT_DEG)
            c_clim.max_z = math.radians(CLAVICLE_LIMIT_PROTRACT_DEG)

        # Mechanism 2: Upper-Arm Reverse Twist Isolation
        c_loc = pb[f"DEF-upper_arm_twist.01.{side}"].constraints.new("COPY_LOCATION")
        c_loc.target = arm_obj
        c_loc.subtarget = f"DEF-upper_arm.{side}"
        c_dt = pb[f"DEF-upper_arm_twist.01.{side}"].constraints.new("DAMPED_TRACK")
        c_dt.target = arm_obj
        c_dt.subtarget = f"DEF-forearm.{side}"
        c_dt.track_axis = "TRACK_Y"

        # Mechanism 3: Forearm 2-Segment Swing & Y Twist Drivers
        for seg_idx, factor in FOREARM_TWIST_DRIVER_FACTORS:
            t_bone = pb[f"DEF-forearm_twist.{seg_idx}.{side}"]
            drv = t_bone.driver_add("rotation_euler", 1).driver
            drv.type = "SCRIPTED"
            var = drv.variables.new()
            var.name = "tw"
            var.type = "TRANSFORMS"
            tgt = var.targets[0]
            tgt.id = arm_obj
            tgt.bone_target = f"DEF-hand.{side}"
            tgt.transform_type = "ROT_Y"
            tgt.rotation_mode = "SWING_TWIST_Y"
            tgt.transform_space = "LOCAL_SPACE"
            drv.expression = f"tw * {factor}"

        # Mechanism 4A: Shoulder Midpoint Bisect Helper
        sh_b = pb[f"DEF-shoulder_helper.{side}"]
        c_sh_rot = sh_b.constraints.new("COPY_ROTATION")
        c_sh_rot.name = "ShoulderBisect50"
        c_sh_rot.target = arm_obj
        c_sh_rot.subtarget = f"DEF-upper_arm_twist.01.{side}"
        c_sh_rot.mix_mode = "REPLACE"
        c_sh_rot.target_space = "WORLD"
        c_sh_rot.owner_space = "WORLD"
        c_sh_rot.influence = SHOULDER_BISECT_INFLUENCE
        drv = sh_b.driver_add("location", 0).driver
        drv.type = "SCRIPTED"
        v_el = drv.variables.new()
        v_el.name = "clx"
        v_el.type = "TRANSFORMS"
        t_el = v_el.targets[0]
        t_el.id = arm_obj
        t_el.bone_target = f"DEF-clavicle.{side}"
        t_el.transform_type = "ROT_X"
        t_el.rotation_mode = "XYZ"
        t_el.transform_space = "LOCAL_SPACE"
        sgn_s = "+1.0" if side == "L" else "-1.0"
        drv.expression = (
            f"{sgn_s} * max(0.0, min(1.0, (abs(clx) - {SHOULDER_PUSH_RAMP_START_RAD}) / {SHOULDER_PUSH_RAMP_SPAN_RAD}))"
            f" * {shoulder_push_m}"
        )

        # Mechanism 4B: Elbow Olecranon Push Helper
        eh_b = pb[f"DEF-elbow_helper.{side}"]
        drv = eh_b.driver_add("location", 1).driver
        drv.type = "SCRIPTED"
        v = drv.variables.new()
        v.name = "el"
        v.type = "TRANSFORMS"
        t = v.targets[0]
        t.id = arm_obj
        t.bone_target = f"DEF-forearm.{side}"
        t.transform_type = "ROT_X"
        t.rotation_mode = "AUTO"
        t.transform_space = "LOCAL_SPACE"
        drv.expression = (
            f"max(0.0, min(1.0, (abs(el) - {ELBOW_PUSH_RAMP_START_RAD}) / {ELBOW_PUSH_RAMP_SPAN_RAD})) * {elbow_push_m}"
        )

    for fn in sorted(finger_bones.keys()):
        cf = pb[fn].constraints.new("COPY_ROTATION")
        cf.target = arm_obj
        cf.subtarget = fn.replace("DEF-", "CTRL-", 1)
        cf.target_space = "LOCAL"
        cf.owner_space = "LOCAL"

    bpy.ops.object.mode_set(mode="OBJECT")
    if hasattr(arm_data, "collections"):
        col_def = arm_data.collections.new("DEF_Deform")
        col_ctrl = arm_data.collections.new("CTRL_Anim")
        col_mch = arm_data.collections.new("MCH_Mechanism")
        col_def.is_visible = True
        col_ctrl.is_visible = False
        col_mch.is_visible = False
        for b in arm_data.bones:
            if b.name.startswith("DEF-"):
                col_def.assign(b)
            elif b.name.startswith("CTRL-"):
                col_ctrl.assign(b)
            else:
                col_mch.assign(b)
    return arm_obj


def build_rom_test_action(arm_obj):
    """Build standardized 120-frame Gate-3A `ROM_Test` stress action for any BYORig biped armature:
      - f001..f030: 45° A-Pose -> 150° Overhead Raise (tests Clavicle Auto-Follow + Shoulder Bisect Helper)
      - f031..f060: T-Pose -> Horizontal Chest Hug (tests Upper-Arm Reverse Twist Isolation + armpit fold)
      - f061..f090: 135° Extreme Elbow Flexion (tests Elbow Olecranon Push Helper + 0.0° elbow hinge)
      - f091..f120: ±90° Forearm Pronation/Supination Twist (tests 2-Segment Swing & Y Twist 45%/85%)
    """
    scene = bpy.context.scene
    prev_active, prev_mode, prev_selected = rc.save_blender_selection_state()
    prev_frame = scene.frame_current
    scene.render.fps = ROM_TEST_FPS
    scene.frame_start = ROM_TEST_FRAME_START
    scene.frame_end = ROM_TEST_FRAME_END

    old = bpy.data.actions.get("ROM_Test")
    if old is not None:
        bpy.data.actions.remove(old)
    act = bpy.data.actions.new("ROM_Test")
    if not arm_obj.animation_data:
        arm_obj.animation_data_create()
    arm_obj.animation_data.use_nla = False
    arm_obj.animation_data.action = act

    pb = arm_obj.pose.bones
    ctrl_bones = [
        "CTRL-upper_arm.L",
        "CTRL-upper_arm.R",
        "CTRL-forearm.L",
        "CTRL-forearm.R",
        "CTRL-hand.L",
        "CTRL-hand.R",
    ]

    def ss(t: float) -> float:
        t = max(0.0, min(1.0, t))
        return t * t * (3.0 - 2.0 * t)

    def set_world_rot_local(b, R_delta_world: Matrix) -> None:
        b.rotation_euler = (0.0, 0.0, 0.0)
        bpy.context.view_layer.update()
        R_rest = (arm_obj.matrix_world @ b.matrix).to_3x3()
        R_target = R_delta_world @ R_rest
        R_par = (arm_obj.matrix_world @ b.parent.matrix).to_3x3() if b.parent else Matrix.Identity(3)
        R_rest_local = (
            b.bone.parent.matrix_local.to_3x3().transposed() @ b.bone.matrix_local.to_3x3()
            if b.bone.parent
            else b.bone.matrix_local.to_3x3()
        )
        R_loc = R_rest_local.transposed() @ (R_par.transposed() @ R_target)
        b.rotation_euler = R_loc.to_euler("XYZ")

    seg1_span = float(ROM_SEG1_OVERHEAD_END_FR - ROM_TEST_FRAME_START)
    seg2_span = float(ROM_SEG2_HUG_END_FR - ROM_SEG1_OVERHEAD_END_FR)
    seg2_stag_span = float(ROM_SEG2_HUG_END_FR - ROM_SEG2_STAGGER_START_FR)
    seg3_span = float(ROM_SEG3_ELBOW_END_FR - ROM_SEG2_HUG_END_FR)
    seg4_pos_span = float(ROM_SEG4_TWIST_POS_FR - ROM_SEG3_ELBOW_END_FR)
    seg4_neg_span = float(ROM_TEST_FRAME_END - ROM_SEG4_TWIST_POS_FR)

    try:
        for fr in range(ROM_TEST_FRAME_START, ROM_TEST_FRAME_END + 1):
            scene.frame_set(fr)
            for bn in ctrl_bones:
                pb[bn].rotation_euler = (0.0, 0.0, 0.0)
            bpy.context.view_layer.update()

            if fr <= ROM_SEG1_OVERHEAD_END_FR:
                k = ss((fr - ROM_TEST_FRAME_START) / seg1_span)
                for side, sgn in (("L", +1.0), ("R", -1.0)):
                    R_d = Matrix.Rotation(math.radians(-sgn * ROM_OVERHEAD_RAISE_DEG * k), 3, "Y")
                    set_world_rot_local(pb[f"CTRL-upper_arm.{side}"], R_d)
            elif fr <= ROM_SEG2_HUG_END_FR:
                k = ss((fr - ROM_SEG1_OVERHEAD_END_FR) / seg2_span)
                k_stag = ss((fr - ROM_SEG2_STAGGER_START_FR) / seg2_stag_span) if fr > ROM_SEG2_STAGGER_START_FR else 0.0
                for side, sgn in (("L", +1.0), ("R", -1.0)):
                    base_up = ROM_OVERHEAD_RAISE_DEG * (1.0 - k) + ROM_HUG_BASE_UP_DEG * k
                    ang_up = base_up + (ROM_HUG_STAGGER_UP_DEG * k_stag if side == "L" else -ROM_HUG_STAGGER_UP_DEG * k_stag)
                    ang_fw = ROM_HUG_BASE_FW_DEG * k + (ROM_HUG_STAGGER_FW_DEG * k_stag if side == "L" else -ROM_HUG_STAGGER_FW_DEG * k_stag)
                    elb_fl = ROM_HUG_ELBOW_FLEX_DEG * k
                    R_d = Matrix.Rotation(math.radians(-sgn * ang_fw), 3, "Z") @ Matrix.Rotation(math.radians(-sgn * ang_up), 3, "Y")
                    set_world_rot_local(pb[f"CTRL-upper_arm.{side}"], R_d)
                    pb[f"CTRL-forearm.{side}"].rotation_euler = Euler((math.radians(elb_fl), 0.0, 0.0), "XYZ")
            elif fr <= ROM_SEG3_ELBOW_END_FR:
                k = ss((fr - ROM_SEG2_HUG_END_FR) / seg3_span)
                for side, sgn in (("L", +1.0), ("R", -1.0)):
                    start_up = ROM_HUG_BASE_UP_DEG + (ROM_HUG_STAGGER_UP_DEG if side == "L" else -ROM_HUG_STAGGER_UP_DEG)
                    start_fw = ROM_HUG_BASE_FW_DEG + (ROM_HUG_STAGGER_FW_DEG if side == "L" else -ROM_HUG_STAGGER_FW_DEG)
                    ang_up = start_up * (1.0 - k) + ROM_ELBOW_SEG_TARGET_UP_DEG * k
                    ang_fw = start_fw * (1.0 - k) + ROM_ELBOW_SEG_TARGET_FW_DEG * k
                    R_d = Matrix.Rotation(math.radians(-sgn * ang_fw), 3, "Z") @ Matrix.Rotation(math.radians(-sgn * ang_up), 3, "Y")
                    set_world_rot_local(pb[f"CTRL-upper_arm.{side}"], R_d)
                    elb_flex = ROM_HUG_ELBOW_FLEX_DEG * (1.0 - k) + ROM_ELBOW_EXTREME_FLEX_DEG * k
                    pb[f"CTRL-forearm.{side}"].rotation_euler = Euler((math.radians(elb_flex), 0.0, 0.0), "XYZ")
            else:
                k1 = ss((fr - ROM_SEG3_ELBOW_END_FR) / seg4_pos_span) if fr <= ROM_SEG4_TWIST_POS_FR else 1.0
                k2 = ss((fr - ROM_SEG4_TWIST_POS_FR) / seg4_neg_span) if fr > ROM_SEG4_TWIST_POS_FR else 0.0
                tw_deg = ROM_TWIST_POS_DEG * k1 - ROM_TWIST_SWEEP_DEG * k2
                for side, sgn in (("L", +1.0), ("R", -1.0)):
                    R_d = Matrix.Rotation(math.radians(-sgn * ROM_TWIST_ARM_FW_DEG), 3, "Z") @ Matrix.Rotation(
                        math.radians(-sgn * ROM_TWIST_ARM_UP_DEG), 3, "Y"
                    )
                    set_world_rot_local(pb[f"CTRL-upper_arm.{side}"], R_d)
                    pb[f"CTRL-forearm.{side}"].rotation_euler = Euler((math.radians(ROM_TWIST_ELBOW_FLEX_DEG), 0.0, 0.0), "XYZ")
                    pb[f"CTRL-hand.{side}"].rotation_euler = Euler((0.0, math.radians(tw_deg * sgn), 0.0), "XYZ")

            for bn in ctrl_bones:
                pb[bn].keyframe_insert(data_path="rotation_euler", frame=fr)
    finally:
        scene.frame_set(prev_frame)
        rc.restore_blender_selection_state(prev_active, prev_mode, prev_selected)

    print("[GATE3A-ROM] Built 120-frame ROM_Test stress action!", flush=True)
    return act


def audit_rom_gate3a(
    arm_obj,
    mesh_prefix: str = "",
    metrics_out: str | Path | None = None,
    strict: bool = True,
    *,
    contract: str | dict | None = None,
    registry: rc.RigRegistry | None = None,
    require_meshes: bool = False,
) -> dict:
    """Run quantitative scale-proportional Gate-3A Pure-LBS & 4-Mechanism ROM audit on a biped armature."""
    reg = registry if registry is not None else rc.create_default_rig_registry()
    c = reg.resolve_gate3a_contract(contract, default_name="biped")
    scene = bpy.context.scene
    prev_frame = scene.frame_current
    prev_fps = scene.render.fps
    prev_frame_start = scene.frame_start
    prev_frame_end = scene.frame_end
    prev_active, prev_mode, prev_selected = rc.save_blender_selection_state()
    mw = arm_obj.matrix_world
    pb = arm_obj.pose.bones
    archetype = str(arm_obj.get("byorig_archetype", "biped_weapon"))

    extra_ctrl_raw = arm_obj.get("byorig_extra_ctrl_bones")
    extra_ctrls = tuple(json.loads(extra_ctrl_raw)) if extra_ctrl_raw else ()
    allowed_ctrl_prefixes = ("CTRL-", "MCH-", *extra_ctrls)

    failures: list[str] = []
    try:
        if not arm_obj.animation_data or arm_obj.animation_data.action is None or arm_obj.animation_data.action.name != "ROM_Test":
            rom_act = bpy.data.actions.get("ROM_Test") or build_rom_test_action(arm_obj)
            if not arm_obj.animation_data:
                arm_obj.animation_data_create()
            arm_obj.animation_data.use_nla = False
            arm_obj.animation_data.action = rom_act

        try:
            tree_info = rc.verify_pure_def_tree(arm_obj, ctrl_prefixes=allowed_ctrl_prefixes)
            pure_def_ok = True
        except AssertionError as exc:
            tree_info = {"def_count": sum(1 for b in arm_obj.data.bones if b.use_deform), "ctrl_mch_count": 0}
            pure_def_ok = False
            failures.append(f"Pure-DEF hierarchy violation: {exc}")

        candidate_meshes = [
            o for o in bpy.data.objects
            if o.type == "MESH" and not o.hide_render and (not mesh_prefix or o.name.startswith(mesh_prefix))
            and any(m.type == "ARMATURE" and m.object == arm_obj for m in o.modifiers)
        ]
        biped_defaults = rc.DEFAULT_GATE3A_CONTRACTS["biped"]
        max_w = int(c.get("max_weights_per_vert", biped_defaults["max_weights_per_vert"]))
        lbs_res = rc.audit_pure_lbs_meshes(candidate_meshes, arm_obj=arm_obj, max_weights=max_w)

        arm_len = max(
            MIN_ARM_LEN_M,
            arm_obj.data.bones["DEF-upper_arm.L"].length + arm_obj.data.bones["DEF-forearm.L"].length,
        )
        clav_asym_max = float(c.get("max_clavicle_asym_deg", biped_defaults["max_clavicle_asym_deg"]))
        hand_dz_max_cm = max(
            GATE3A_HAND_DZ_FLOOR_CM,
            arm_len * METERS_TO_CM * float(c.get("max_hand_dz_asym_ratio", biped_defaults["max_hand_dz_asym_ratio"])),
        )
        elb_tw_max = float(c.get("max_elbow_twist_deg", biped_defaults["max_elbow_twist_deg"]))
        ov_clav_min = float(c.get("min_overhead_clav_deg", biped_defaults["min_overhead_clav_deg"]))
        sh_push_min_cm = max(
            GATE3A_SHOULDER_PUSH_FLOOR_CM,
            arm_len * METERS_TO_CM * float(c.get("min_shoulder_push_ratio", biped_defaults["min_shoulder_push_ratio"])),
        )
        eh_push_min_cm = max(
            GATE3A_ELBOW_PUSH_FLOOR_CM,
            arm_len * METERS_TO_CM * float(c.get("min_elbow_push_ratio", biped_defaults["min_elbow_push_ratio"])),
        )
        tw01_tgt = float(c.get("twist_target_01_deg", biped_defaults["twist_target_01_deg"]))
        tw02_tgt = float(c.get("twist_target_02_deg", biped_defaults["twist_target_02_deg"]))
        tw_tol = float(c.get("twist_tol_deg", biped_defaults["twist_tol_deg"]))
        ut_drift_max = float(c.get("max_upper_arm_twist_drift_deg", biped_defaults["max_upper_arm_twist_drift_deg"]))

        metrics: dict = {
            "gate": "Gate-3A_ROM",
            "archetype": archetype,
            "contract": c["name"],
            "armature": arm_obj.name,
            "def_count": tree_info["def_count"],
            "pure_def_tree_ok": pure_def_ok,
            "audited_meshes": lbs_res["meshes_checked"],
            "preserve_volume_all_off": lbs_res["preserve_volume_all_false"],
            "max_influences_all_le_4": lbs_res["max_weights_per_vert"] <= rc.DEFAULT_PURE_LBS_MAX_WEIGHTS,
            "max_influences_within_limit": lbs_res["max_weights_per_vert"] <= max_w,
            "max_weights_per_vert": lbs_res["max_weights_per_vert"],
            "pure_lbs": lbs_res,
            "frames": {},
            "checks": {},
        }

        def _constrained_local_delta_euler(bone_name: str):
            pbone = pb[bone_name]
            dbone = arm_obj.data.bones[bone_name]
            if pbone.parent is not None and dbone.parent is not None:
                rest_local = dbone.parent.matrix_local.inverted() @ dbone.matrix_local
                pose_local = pbone.parent.matrix.inverted() @ pbone.matrix
            else:
                rest_local = dbone.matrix_local
                pose_local = pbone.matrix
            return (rest_local.inverted() @ pose_local).to_euler("XYZ")

        if (require_meshes or mesh_prefix) and metrics["audited_meshes"] == 0:
            failures.append(f"No rigged meshes matched mesh_prefix={mesh_prefix!r}")

        for fr, lbl in BIPED_ROM_MILESTONES:
            scene.frame_set(fr)
            bpy.context.view_layer.update()
            R_cl = (mw @ pb["DEF-clavicle.L"].matrix).to_3x3()
            R_cl0 = (mw @ arm_obj.data.bones["DEF-clavicle.L"].matrix_local).to_3x3()
            cl_deg = math.degrees((R_cl0.transposed() @ R_cl).to_quaternion().angle)
            R_cr = (mw @ pb["DEF-clavicle.R"].matrix).to_3x3()
            R_cr0 = (mw @ arm_obj.data.bones["DEF-clavicle.R"].matrix_local).to_3x3()
            cr_deg = math.degrees((R_cr0.transposed() @ R_cr).to_quaternion().angle)

            elb_tw_l = math.degrees(_constrained_local_delta_euler("DEF-forearm.L").y)
            elb_tw_r = math.degrees(_constrained_local_delta_euler("DEF-forearm.R").y)
            ut_tw_l = math.degrees(_constrained_local_delta_euler("DEF-upper_arm_twist.01.L").y)
            ut_tw_r = math.degrees(_constrained_local_delta_euler("DEF-upper_arm_twist.01.R").y)
            ft1_l = math.degrees(pb["DEF-forearm_twist.01.L"].rotation_euler.y)
            ft2_l = math.degrees(pb["DEF-forearm_twist.02.L"].rotation_euler.y)
            ft1_r = math.degrees(pb["DEF-forearm_twist.01.R"].rotation_euler.y)
            ft2_r = math.degrees(pb["DEF-forearm_twist.02.R"].rotation_euler.y)
            sh_push_l = pb["DEF-shoulder_helper.L"].location.x * METERS_TO_CM
            sh_push_r = -pb["DEF-shoulder_helper.R"].location.x * METERS_TO_CM
            eh_push_l = pb["DEF-elbow_helper.L"].location.y * METERS_TO_CM
            eh_push_r = pb["DEF-elbow_helper.R"].location.y * METERS_TO_CM
            u_v = ((mw @ pb["DEF-upper_arm.L"].tail) - (mw @ pb["DEF-upper_arm.L"].head)).normalized()
            f_v = ((mw @ pb["DEF-forearm.L"].tail) - (mw @ pb["DEF-forearm.L"].head)).normalized()
            elb_deg = math.degrees(u_v.angle(f_v))
            h_l = mw @ pb["DEF-hand.L"].tail
            h_r = mw @ pb["DEF-hand.R"].tail
            hand_gap_cm = (h_l - h_r).length * METERS_TO_CM
            dz_cm = abs(h_l.z - h_r.z) * METERS_TO_CM

            if fr in BIPED_SYMMETRY_FRAMES:
                if abs(cl_deg - cr_deg) >= clav_asym_max:
                    failures.append(f"f{fr} clavicle L/R asymmetry: {cl_deg:.2f} vs {cr_deg:.2f} deg")
                if dz_cm >= hand_dz_max_cm:
                    failures.append(f"f{fr} hand height L/R asymmetry: dZ={dz_cm:.2f} cm (max {hand_dz_max_cm:.2f} cm)")
            if abs(elb_tw_l) >= elb_tw_max or abs(elb_tw_r) >= elb_tw_max:
                failures.append(f"f{fr} non-zero constrained elbow axial twist: L={elb_tw_l:.2f}, R={elb_tw_r:.2f} deg")

            metrics["frames"][f"f{fr:03d}_{lbl}"] = {
                "clavicle_L_deg": round(cl_deg, 2),
                "clavicle_R_deg": round(cr_deg, 2),
                "hand_L_R_dZ_cm": round(dz_cm, 2),
                "shoulder_helper_push_cm": round(sh_push_l, 2),
                "shoulder_helper_push_R_cm": round(sh_push_r, 2),
                "upper_arm_twist_L_deg": round(ut_tw_l, 2),
                "upper_arm_twist_R_deg": round(ut_tw_r, 2),
                "elbow_bend_deg": round(elb_deg, 2),
                "elbow_axial_twist_deg": round(elb_tw_l, 2),
                "elbow_axial_twist_R_deg": round(elb_tw_r, 2),
                "elbow_helper_push_cm": round(eh_push_l, 2),
                "elbow_helper_push_R_cm": round(eh_push_r, 2),
                "forearm_twist_01_deg": round(ft1_l, 2),
                "forearm_twist_02_deg": round(ft2_l, 2),
                "forearm_twist_01_R_deg": round(ft1_r, 2),
                "forearm_twist_02_R_deg": round(ft2_r, 2),
                "hand_to_hand_gap_cm": round(hand_gap_cm, 2),
            }
            print(
                f"  f{fr:03d} {lbl:13s}: clav L/R={cl_deg:5.1f}/{cr_deg:5.1f}deg (dZ={dz_cm:4.2f}cm) | "
                f"sh_push L/R={sh_push_l:4.2f}/{sh_push_r:4.2f}cm | elb={elb_deg:5.1f}deg "
                f"(tw L/R={elb_tw_l:+4.1f}/{elb_tw_r:+4.1f}, eh={eh_push_l:4.2f}/{eh_push_r:4.2f}cm) | "
                f"tw.01={ft1_l:+6.1f} tw.02={ft2_l:+6.1f}",
                flush=True,
            )
    finally:
        scene.render.fps = prev_fps
        scene.frame_start = prev_frame_start
        scene.frame_end = prev_frame_end
        scene.frame_set(prev_frame)
        rc.restore_blender_selection_state(prev_active, prev_mode, prev_selected)

    f29 = metrics["frames"]["f029_OVERHEAD_f29"]
    f90 = metrics["frames"]["f090_ELBOW_135"]
    f105 = metrics["frames"]["f105_TWIST_+90"]
    f120 = metrics["frames"]["f120_TWIST_-90"]
    if (
        f29["clavicle_L_deg"] < ov_clav_min
        or f29["clavicle_R_deg"] < ov_clav_min
        or f29["shoulder_helper_push_cm"] <= sh_push_min_cm
        or f29["shoulder_helper_push_R_cm"] <= sh_push_min_cm
    ):
        failures.append("Overhead mechanism inactive (clavicle auto-follow or shoulder helper push missing on L/R)")
    if f90["elbow_helper_push_cm"] <= eh_push_min_cm or f90["elbow_helper_push_R_cm"] <= eh_push_min_cm:
        failures.append(
            f"Elbow helper push too small at f90: L={f90['elbow_helper_push_cm']} R={f90['elbow_helper_push_R_cm']} cm (min {eh_push_min_cm:.2f} cm)"
        )
    if abs(f105["forearm_twist_01_deg"] - tw01_tgt) > tw_tol or abs(f105["forearm_twist_02_deg"] - tw02_tgt) > tw_tol:
        failures.append(f"f105 +90 twist split mismatch (L): {f105['forearm_twist_01_deg']}/{f105['forearm_twist_02_deg']}")
    if abs(f105["forearm_twist_01_R_deg"] + tw01_tgt) > tw_tol or abs(f105["forearm_twist_02_R_deg"] + tw02_tgt) > tw_tol:
        failures.append(f"f105 mirrored twist split mismatch (R): {f105['forearm_twist_01_R_deg']}/{f105['forearm_twist_02_R_deg']}")
    if abs(f120["forearm_twist_01_deg"] + tw01_tgt) > tw_tol or abs(f120["forearm_twist_02_deg"] + tw02_tgt) > tw_tol:
        failures.append(f"f120 -90 twist split mismatch (L): {f120['forearm_twist_01_deg']}/{f120['forearm_twist_02_deg']}")
    if abs(f120["forearm_twist_01_R_deg"] - tw01_tgt) > tw_tol or abs(f120["forearm_twist_02_R_deg"] - tw02_tgt) > tw_tol:
        failures.append(f"f120 mirrored twist split mismatch (R): {f120['forearm_twist_01_R_deg']}/{f120['forearm_twist_02_R_deg']}")
    if abs(f29["upper_arm_twist_L_deg"]) >= ut_drift_max or abs(f29["upper_arm_twist_R_deg"]) >= ut_drift_max:
        failures.append(
            f"f29 upper-arm reverse-twist isolation drifted: L={f29['upper_arm_twist_L_deg']} R={f29['upper_arm_twist_R_deg']} deg"
        )
    if bool(c.get("require_preserve_volume_false", biped_defaults["require_preserve_volume_false"])) and not metrics["preserve_volume_all_off"]:
        failures.append("Preserve Volume must be OFF on all armature modifiers (Pure-LBS required)")
    if not metrics["max_influences_within_limit"]:
        failures.append(f"Vertex weight influences exceeded {max_w} on at least one skinned mesh")

    metrics["pass"] = len(failures) == 0
    metrics["checks"] = {"failures": failures, "status": "PASS" if not failures else "FAIL"}
    if metrics_out:
        out_p = Path(metrics_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(metrics, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(f"GATE3A_ROM_METRICS={out_p}", flush=True)

    print(f"GATE3A_ROM_AUDIT={metrics['checks']['status']}", flush=True)
    if strict and failures:
        print("Gate-3A Biped ROM audit FAILED:\n  - " + "\n  - ".join(failures), file=sys.stderr, flush=True)
        raise SystemExit(1)
    return metrics


def main() -> None:
    rc.check_blender_version()
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description="BYORig — Stage 5 RigSpec-Driven Biped Rig Builder & Gate-3A ROM Auditor")
    ap.add_argument("--rig-spec", default="", help="Biped RigSpec JSON (configs/landmarks/*.json)")
    ap.add_argument("--rig-profile", default="", help="Optional RigProfile JSON (derives armature/mesh prefix and metadata in --audit-rom-only)")
    ap.add_argument("--blend-in", default="", help="Optional input .blend (meshes to rig, or existing rigged .blend with --audit-rom-only)")
    ap.add_argument("--blend-out", default="", help="Output rigged .blend path")
    ap.add_argument("--glb-out", default="", help="Optional output game-ready .glb path (pure DEF-* skeleton)")
    ap.add_argument("--bundle-animations", action="store_true", help="Bundle rig animations into --glb-out (default: decoupled 0-anim model)")
    ap.add_argument("--profile-out", default="", help="Optional output path for auto-emitted RigProfile JSON")
    ap.add_argument("--plugin", action="append", default=[], help="Optional RigPlugin .py path registering custom SkinningStrategy / Gate3AContract")
    ap.add_argument("--skinning", default=None, help="SkinningStrategy name (`auto_heat`, `surface_transfer`, `rigid_bone`, plugin key), `none`, or per-mesh rules JSON (overrides RigSpec `skinning`)")
    ap.add_argument("--no-auto-bind", action="store_true", help="Skip automatic mesh skinning when --blend-in has meshes")
    ap.add_argument("--gate3a-contract", default="biped", help="Gate3AContract preset name (default: biped) or registered --plugin contract")
    ap.add_argument("--finger-donor-blend", default="", help="Optional donor .blend containing 30 DEF-* finger bones")
    ap.add_argument("--donor-wrist-l", default="", help="Donor left wrist rest coords x,y,z (required when --finger-donor-blend is set)")
    ap.add_argument("--rom-test", action="store_true", help="Build 120f ROM_Test action and run Gate-3A deformation audit")
    ap.add_argument(
        "--audit-rom-only",
        action="store_true",
        help="Open existing rigged --blend-in and run Gate-3A ROM audit (optionally refreshing RigProfile via --profile-out)",
    )
    ap.add_argument("--armature-name", default="", help="Armature object name (used with --audit-rom-only)")
    ap.add_argument("--mesh-prefix", default="", help="Optional skinned mesh prefix filter for skinning & Gate-3A Pure-LBS audit")
    ap.add_argument("--rom-metrics-out", default="", help="Optional output path for Gate-3A ROM metrics JSON")
    args = ap.parse_args(argv)

    registry = rc.create_default_rig_registry(plugins=args.plugin)

    if args.audit_rom_only:
        if not args.blend_in:
            ap.error("--audit-rom-only requires --blend-in")
        spec_for_audit = load_biped_rig_spec(args.rig_spec) if args.rig_spec else None
        audit_ctx = rc.resolve_audit_rom_context(
            default_archetype="biped_weapon",
            rig_profile_path=args.rig_profile or None,
            rig_spec=spec_for_audit,
            armature_name=args.armature_name,
            mesh_prefix=args.mesh_prefix,
        )
        if not audit_ctx["archetype"].startswith("biped"):
            raise ValueError(
                f"rig_biped_core.py --audit-rom-only requires a biped archetype, got {audit_ctx['archetype']!r}; "
                "use rig_quadruped_core.py for quadrupeds."
            )
        bpy.ops.wm.open_mainfile(filepath=args.blend_in)
        arm_obj = (
            bpy.data.objects.get(audit_ctx["armature_name"])
            if audit_ctx["armature_name"]
            else next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
        )
        if arm_obj is None:
            raise RuntimeError(
                f"No armature found in {args.blend_in}"
                + (f" matching {audit_ctx['armature_name']!r}" if audit_ctx["armature_name"] else "")
            )
        has_bound_meshes = any(
            o.type == "MESH"
            and not o.hide_render
            and any(m.type == "ARMATURE" and m.object == arm_obj for m in o.modifiers)
            for o in bpy.data.objects
        )
        audit_mesh_prefix = audit_ctx["mesh_prefix"] if (args.mesh_prefix or has_bound_meshes) else ""
        audit_rom_gate3a(
            arm_obj,
            mesh_prefix=audit_mesh_prefix,
            metrics_out=args.rom_metrics_out or None,
            strict=True,
            contract=args.gate3a_contract,
            registry=registry,
            require_meshes=bool(args.mesh_prefix or has_bound_meshes),
        )
        if args.profile_out:
            ws_meta = audit_ctx["weapon_spec"]
            archetype = audit_ctx["archetype"]
            if ws_meta is None:
                stored_sock = str(arm_obj.get("byorig_weapon_socket") or "").strip()
                stored_arch = str(arm_obj.get("byorig_archetype") or "").strip()
                probe_sock = stored_sock or "DEF-weapon_root"
                has_weapon_sock = any(b.name == probe_sock and b.use_deform for b in arm_obj.data.bones)
                if has_weapon_sock:
                    raise ValueError(
                        f"Armed armature {arm_obj.name!r} (weapon socket {probe_sock!r}) requires weapon_spec "
                        f"via --rig-profile or --rig-spec when emitting RigProfile via --audit-rom-only --profile-out."
                    )
                archetype = stored_arch if stored_arch.startswith("biped") else "biped_unarmed"
                ws_meta = {"enabled": False}
            prof = rc.extract_armature_rig_profile(
                arm_obj,
                name=Path(args.profile_out).stem,
                archetype=archetype,
                character_mesh_prefix=audit_ctx["mesh_prefix"],
                weapon_mesh_name=audit_ctx["weapon_mesh_name"],
                footwear_meshes=audit_ctx["footwear_meshes"],
                weapon_spec=ws_meta,
                export_names=audit_ctx["export_names"],
            )
            rc.write_rig_profile(prof, args.profile_out)
            print(f"EMITTED_RIG_PROFILE={args.profile_out}", flush=True)
        print("BYORIG_BIPED_BUILD=OK", flush=True)
        return

    if not args.rig_spec or not args.blend_out:
        ap.error("--rig-spec and --blend-out are required unless --audit-rom-only is set")
    if Path(args.blend_out).suffix.lower() != ".blend":
        raise ValueError(f"--blend-out must end with .blend, got {Path(args.blend_out).suffix!r}")
    if args.glb_out and Path(args.glb_out).suffix.lower() != ".glb":
        raise ValueError(f"--glb-out must end with .glb, got {Path(args.glb_out).suffix!r}")

    spec = load_biped_rig_spec(args.rig_spec)
    if args.blend_in:
        bpy.ops.wm.open_mainfile(filepath=args.blend_in)
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)

    finger_bones = None
    if args.finger_donor_blend:
        if not args.donor_wrist_l.strip():
            ap.error("--donor-wrist-l is required when --finger-donor-blend is set")
        coords = [float(x) for x in args.donor_wrist_l.split(",")]
        if len(coords) != 3:
            raise ValueError(f"--donor-wrist-l requires 3 comma-separated floats, got {args.donor_wrist_l!r}")
        dw = Vector(coords)
        finger_bones = read_finger_bones_from_donor(args.finger_donor_blend, Vector(spec["landmarks"]["wrist_l"]), dw)

    mesh_prefix = args.mesh_prefix or spec.get("character_mesh_prefix", "")
    scene_meshes = [
        o for o in bpy.data.objects
        if o.type == "MESH" and not o.hide_render and (not mesh_prefix or o.name.startswith(mesh_prefix))
    ]

    arm_obj = build_dual_layer_biped_armature(spec, finger_bones=finger_bones)

    bound_n = 0
    cli_skin = args.skinning.strip() if args.skinning is not None else None
    if scene_meshes and not args.no_auto_bind and (cli_skin is None or cli_skin.lower() != "none"):
        skin_spec = rc.resolve_skinning_arg(cli_skin) if cli_skin is not None else (spec.get("skinning") or "auto_heat")
        rc.apply_skinning_plan(arm_obj, scene_meshes, skin_spec, spec, registry=registry)
        bound_n = len(scene_meshes)
        print(f"[BIPED-SKIN] Bound {bound_n} mesh(es) via {skin_spec!r} with Pure-LBS enforcement", flush=True)

    if args.rom_test or args.rom_metrics_out:
        build_rom_test_action(arm_obj)
        audit_rom_gate3a(
            arm_obj,
            mesh_prefix=mesh_prefix if (args.mesh_prefix or bound_n > 0) else "",
            metrics_out=args.rom_metrics_out or None,
            strict=True,
            contract=args.gate3a_contract,
            registry=registry,
            require_meshes=bool(args.mesh_prefix or bound_n > 0),
        )
        bpy.context.scene.frame_set(ROM_TEST_FRAME_START)

    if args.profile_out:
        prof = rc.extract_armature_rig_profile(
            arm_obj,
            name=Path(args.profile_out).stem,
            archetype=spec.get("archetype", "biped_weapon"),
            character_mesh_prefix=mesh_prefix,
            weapon_mesh_name=spec.get("weapon_mesh_name", ""),
            footwear_meshes=spec.get("footwear_meshes"),
            weapon_spec=spec.get("weapon_spec"),
            export_names=spec.get("export_names"),
        )
        rc.write_rig_profile(prof, args.profile_out)
        print(f"EMITTED_RIG_PROFILE={args.profile_out}", flush=True)

    if args.glb_out:
        export_meshes = [
            o for o in bpy.data.objects
            if o.type == "MESH" and not o.hide_render
            and any(m.type == "ARMATURE" and m.object == arm_obj for m in o.modifiers)
        ]
        if not export_meshes:
            raise RuntimeError("--glb-out requested but no skinned meshes are bound to the biped rig.")
        rc.export_rigged_model_glb(arm_obj, export_meshes, args.glb_out, export_animations=args.bundle_animations)

    out_p = Path(args.blend_out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out_p))
    print(f"SAVED_RIG_BLEND={out_p}", flush=True)
    print("BYORIG_BIPED_BUILD=OK", flush=True)


if __name__ == "__main__":
    main()
