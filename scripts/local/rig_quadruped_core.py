#!/usr/bin/env python3
"""BYORig — Stage 5 Hybrid Rigify Quadruped Archetype CLI (`rig_quadruped_core.py`).

Landmark-driven, game-engine-ready quadruped rig builder & Gate-3A ROM auditor for Blender 5.2 LTS+:
  1. Procedural Rigify Meta-Rig built directly from validated `configs/landmarks/quadruped_*.json`
     (`spines.basic_spine`, `spines.super_head`, optional `spines.basic_tail`, `basic.super_copy`
     scapula/pelvis/jaw/ear, `limbs.front_paw`, `limbs.rear_paw`) using Blender's built-in
     `addons_core/rigify` (zero external downloads, zero binary `.blend` templates in Git).
  2. BYORig Game-Ready Post-Process:
       - Injects `DEF-root` (`COPY_TRANSFORMS -> root`) and reparents EVERY `DEF-*` bone into a
         100% pure `DEF-*` hierarchy (preserving Rigify driving constraints via `COPY_TRANSFORMS`
         so zero `ORG-*`/`MCH-*`/`root` bones leak into glTF 2.0 `export_def_bones=True`).
       - Disables `IK_Stretch = 0.0` on all 4 limbs and forces `bbone_segments = 1` on all `DEF-*`
         bones for 1:1 Pure-LBS parity between Blender and Godot 4 / Unity / Unreal.
       - Injects Pure-LBS anti-collapse local push helpers (`DEF-elbow_helper.L/R`,
         `DEF-stifle_helper.L/R`, and `DEF-hock_helper.L/R` for `digitigrade` stance) driven by
         joint flexion via `ROTATION_DIFF`.
  3. Automatic mesh skinning + Pure-LBS enforcement (`Preserve Volume = False`, `<= 4` weights/vert).
  4. 120-frame Gate-3A Quadruped `ROM_Test` (pounce arch, gallop crouch + helper activation,
     lateral spine sway + tail whip, optional jaw/ear test, symmetry & Pure-LBS/Pure-DEF checks).
  5. Auto-emits BYOMocap-compatible `rig_profile.json` (`archetype: "quadruped"`) and optional
     game-ready `.glb` via `rig_contract.export_rigged_model_glb()`.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Euler, Vector

SCRIPT_DIR = str(Path(__file__).resolve().parent)
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import audit_topology as topo_mod  # noqa: E402
import rig_contract as rc  # noqa: E402
from build_quadruped_cage import _sample_polyline  # noqa: E402

# Quadruped metarig & Pure-LBS structural constants (policy defaults live in `rig_contract.py`)
MIN_EDIT_BONE_LEN_M = 1e-4  # Minimum non-degenerate Blender EditBone length (m)
FALLBACK_EDIT_BONE_LEN_M = 0.05  # Fallback -Y tail offset (m) if head == tail
MIN_TORSO_LEN_M = 0.2  # Lower bound (m) on torso span for fallback DEF-root sizing
FALLBACK_ROOT_LEN_RATIO = 0.22  # Fallback DEF-root length relative to torso span when Rigify root is absent
MIN_LIMB_SEG_LEN_M = 0.05  # Lower bound (m) on limb segment length for helper sizing

# Standardized 120-frame Gate-3A Quadruped `ROM_Test` timeline, pose deltas, and metric floors
METERS_TO_CM = 100.0  # Metric unit conversion (m -> cm)
ROM_TEST_FPS = 60  # Standardized Gate-3A ROM evaluation frame rate
ROM_TEST_FRAME_START = 1  # Gate-3A ROM first frame (rest stance)
ROM_TEST_FRAME_END = 120  # Gate-3A ROM last frame (final rest return)
ROM_FRAME_POUNCE = 25  # Pounce arch milestone frame
ROM_FRAME_REST_1 = 35  # Return-to-rest frame after pounce
ROM_FRAME_CROUCH = 50  # Deep gallop crouch milestone frame
ROM_FRAME_REST_2 = 65  # Return-to-rest frame after crouch
ROM_FRAME_TAIL = 78  # Lateral spine sway + tail whip milestone frame
ROM_FRAME_REST_3 = 95  # Return-to-rest frame after tail whip
ROM_FRAME_ROAR = 110  # Jaw open + ear swivel milestone frame
ROM_CROUCH_DROP_RATIO = 0.34  # Gallop crouch torso drop relative to min(fore_len, hind_len)
ROM_PAW_REACH_FWD_RATIO = 0.16  # Pounce forepaw forward reach relative to fore_len
ROM_PAW_REACH_LIFT_RATIO = 0.25  # Pounce forepaw upward lift relative to reach_fwd
ROM_POUNCE_CHEST_PITCH_DEG = -14.0  # Pounce arch chest pitch delta (deg)
ROM_POUNCE_HIPS_PITCH_DEG = 12.0  # Pounce arch hips pitch delta (deg)
ROM_POUNCE_NECK_PITCH_DEG = 14.0  # Pounce arch neck counter-pitch delta (deg)
ROM_POUNCE_SHOULDER_PITCH_DEG = -12.0  # Pounce arch scapula protraction delta (deg)
ROM_SWAY_SPINE1_YAW_DEG = 16.0  # Lateral spine sway yaw on spine_fk.001 (deg)
ROM_SWAY_SPINE2_YAW_DEG = 14.0  # Lateral spine sway yaw on spine_fk.002 (deg)
ROM_SWAY_HEAD_YAW_DEG = -18.0  # Lateral head counter-yaw during spine sway (deg)
ROM_TAIL_PROX_YAW_DEG = 24.0  # Proximal tail whip yaw angle (deg)
ROM_TAIL_DIST_YAW_DEG = -18.0  # Distal tail counter-whip yaw angle (deg)
ROM_ROAR_HEAD_PITCH_DEG = -10.0  # Roar head pitch delta (deg)
ROM_ROAR_JAW_OPEN_DEG = 32.0  # Roar jaw opening pitch delta (deg)
ROM_ROAR_EAR_PITCH_DEG = -24.0  # Roar ear flatten/swivel pitch delta (deg)
QUADRUPED_ROM_MILESTONES: tuple[tuple[int, str], ...] = (
    (ROM_TEST_FRAME_START, "REST_f001"),
    (ROM_FRAME_POUNCE, "POUNCE_ARCH"),
    (ROM_FRAME_CROUCH, "GALLOP_CROUCH"),
    (ROM_FRAME_TAIL, "LATERAL_TAIL"),
    (ROM_FRAME_ROAR, "ROAR_EARS"),
)
IK_STRETCH_ZERO_EPS = 1e-5  # Tolerance verifying IK_Stretch == 0.0 on all 4 limbs
MIN_SEG_AUDIT_LEN_M = 1e-3  # Lower bound (m) on rest segment length during Gate-3A audit
GATE3A_REST_HEAD_FLOOR_CM = 0.25  # Minimum f001 rest-vs-eval head drift tolerance (cm)
GATE3A_PAW_DZ_FLOOR_CM = 0.05  # Minimum symmetric paw height asymmetry tolerance (cm)
GATE3A_HELPER_PUSH_FLOOR_CM = 0.01  # Minimum joint helper push activation floor (cm)
GATE3A_TAIL_DISP_FLOOR_CM = 0.2  # Minimum tail tip displacement floor (cm)


def ensure_rigify_enabled() -> None:
    """Enable Blender 5.2 LTS built-in `rigify` add-on safely under `--factory-startup -b`."""
    if "rigify" not in bpy.context.preferences.addons:
        bpy.ops.preferences.addon_enable(module="rigify")


def _mir_x(v: Vector, sgn: float) -> Vector:
    return Vector(rc.mirror_x(v)) if sgn < 0.0 else v.copy()


def build_quadruped_metarig(spec: dict):
    """Build a clean procedural Rigify Meta-Rig directly from a validated quadruped spec dict."""
    lm = {k: Vector(v) for k, v in spec["landmarks"].items()}
    mech = rc.resolve_quadruped_rig_mechanics(spec.get("rig_mechanics"), source="RigSpec")
    tail_segs = int(spec["tail_segments"])

    arm_data = bpy.data.armatures.new("BYORig_QuadMeta")
    meta = bpy.data.objects.new("BYORig_QuadMeta", arm_data)
    bpy.context.scene.collection.objects.link(meta)
    bpy.ops.object.select_all(action="DESELECT")
    meta.select_set(True)
    bpy.context.view_layer.objects.active = meta

    # Blender 5.2 Rigify requires bone collections with UI rows assigned
    colls: dict[str, object] = {}
    for row, cname in enumerate(("Torso", "Head", "Tail", "Front Legs", "Rear Legs"), start=1):
        c = arm_data.collections.new(cname)
        c.rigify_ui_row = row
        colls[cname] = c

    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm_data.edit_bones

    def mk(name: str, head: Vector, tail: Vector, coll_name: str, parent: str | None = None, connect: bool = False):
        b = eb.new(name)
        b.head = head.copy()
        b.tail = tail.copy()
        if (b.tail - b.head).length < MIN_EDIT_BONE_LEN_M:
            b.tail = b.head + Vector((0.0, -FALLBACK_EDIT_BONE_LEN_M, 0.0))
        if parent is not None:
            b.parent = eb[parent]
            b.use_connect = connect
        colls[coll_name].assign(b)
        return b

    # 1. Spine (4 segments: hips -> spine_001 -> spine_002 -> spine_003 -> chest_front)
    mk("spine", lm["hips"], lm["spine_001"], "Torso")
    mk("spine.001", lm["spine_001"], lm["spine_002"], "Torso", "spine", True)
    mk("spine.002", lm["spine_002"], lm["spine_003"], "Torso", "spine.001", True)
    mk("spine.003", lm["spine_003"], lm["chest_front"], "Torso", "spine.002", True)

    # 2. Neck + Head (4 segments: disconnected at spine.004 so basic_spine stops at spine.003)
    mk("spine.004", lm["chest_front"], lm["neck_001"], "Head", "spine.003", False)
    mk("spine.005", lm["neck_001"], lm["neck_002"], "Head", "spine.004", True)
    mk("spine.006", lm["neck_002"], lm["head_base"], "Head", "spine.005", True)
    mk("spine.007", lm["head_base"], lm["head_tip"], "Head", "spine.006", True)

    # 3. Configurable Multi-Segment Tail (0 for tailless, or 2..10 segments along tail_points polyline)
    if tail_segs > 0:
        tpts = [Vector(p) for p in spec["tail_points"]]
        samples = _sample_polyline(spec["tail_points"], tail_segs)
        prev_pt = tpts[0]
        prev_bn = "spine"
        for i, (pos, _) in enumerate(samples, start=1):
            bn = f"tail.{i:03d}"
            mk(bn, prev_pt, Vector(pos), "Tail", prev_bn, connect=(i > 1))
            prev_pt = Vector(pos)
            prev_bn = bn

    # 4. Optional Jaw (enabled automatically whenever jaw_base & jaw_tip exist in landmarks)
    has_jaw = "jaw_base" in lm and "jaw_tip" in lm
    if has_jaw:
        mk("jaw", lm["jaw_base"], lm["jaw_tip"], "Head", "spine.007", False)

    # 5. Mirrored L/R Forelimbs, Hindlimbs, and optional Ears
    has_ears = "ear_l_base" in lm and "ear_l_tip" in lm
    for side, sgn in (("L", +1.0), ("R", -1.0)):
        sh, el, wr, fp, ft = (_mir_x(lm[k], sgn) for k in ("shoulder_l", "elbow_l", "wrist_l", "fore_paw_l", "fore_toe_l"))
        sc_head = _mir_x(lm["scapula_l"], sgn)
        mk(f"shoulder.{side}", sc_head, sh, "Front Legs", "spine.003", False)
        mk(f"upper_arm.{side}", sh, el, "Front Legs", f"shoulder.{side}", False)
        mk(f"forearm.{side}", el, wr, "Front Legs", f"upper_arm.{side}", True)
        mk(f"hand.{side}", wr, fp, "Front Legs", f"forearm.{side}", True)
        mk(f"f_toe.{side}", fp, ft, "Front Legs", f"hand.{side}", True)

        hp, st, hk, rp, rt = (_mir_x(lm[k], sgn) for k in ("hip_l", "stifle_l", "hock_l", "hind_paw_l", "hind_toe_l"))
        pv_head = Vector((hp.x * mech["pelvis_head_x_ratio"], lm["hips"].y, lm["hips"].z))
        mk(f"pelvis.{side}", pv_head, hp, "Rear Legs", "spine", False)
        mk(f"thigh.{side}", hp, st, "Rear Legs", f"pelvis.{side}", False)
        mk(f"shin.{side}", st, hk, "Rear Legs", f"thigh.{side}", True)
        mk(f"foot.{side}", hk, rp, "Rear Legs", f"shin.{side}", True)
        mk(f"r_toe.{side}", rp, rt, "Rear Legs", f"foot.{side}", True)

        if has_ears:
            mk(f"ear.{side}", _mir_x(lm["ear_l_base"], sgn), _mir_x(lm["ear_l_tip"], sgn), "Head", "spine.007", False)

    # Align limb bone rolls to sagittal plane (+Y) so primary hinge bend is cleanly along local +X
    limb_prefixes = ("upper_arm.", "forearm.", "hand.", "f_toe.", "thigh.", "shin.", "foot.", "r_toe.")
    for b in eb:
        if b.name.startswith(limb_prefixes):
            b.align_roll(Vector((0.0, 1.0, 0.0)))

    # Configure Rigify rig types in Pose Mode
    bpy.ops.object.mode_set(mode="POSE")
    pb = meta.pose.bones
    pb["spine"].rigify_type = "spines.basic_spine"
    pb["spine.004"].rigify_type = "spines.super_head"
    pb["spine.004"].rigify_parameters.connect_chain = True
    if tail_segs > 0:
        pb["tail.001"].rigify_type = "spines.basic_tail"
        pb["tail.001"].rigify_parameters.connect_chain = False
    if has_jaw:
        pb["jaw"].rigify_type = "basic.super_copy"
        pb["jaw"].rigify_parameters.super_copy_widget_type = "jaw"

    for side in ("L", "R"):
        pb[f"shoulder.{side}"].rigify_type = "basic.super_copy"
        pb[f"pelvis.{side}"].rigify_type = "basic.super_copy"
        pb[f"upper_arm.{side}"].rigify_type = "limbs.front_paw"
        pb[f"upper_arm.{side}"].rigify_parameters.rotation_axis = "x"
        pb[f"thigh.{side}"].rigify_type = "limbs.rear_paw"
        pb[f"thigh.{side}"].rigify_parameters.rotation_axis = "x"
        if has_ears:
            pb[f"ear.{side}"].rigify_type = "basic.super_copy"

    bpy.ops.object.mode_set(mode="OBJECT")
    return meta


def _nearest_def_ancestor(bone, def_set: set[str]) -> str:
    """Resolve the nearest `DEF-*` ancestor for a Rigify `DEF-*` bone currently parented to `ORG-*`/`MCH-*`/`root`."""
    explicit_map = {
        "DEF-spine": "DEF-root",
        "DEF-tail.001": "DEF-spine",
        "DEF-pelvis.L": "DEF-spine",
        "DEF-pelvis.R": "DEF-spine",
        "DEF-thigh.L": "DEF-pelvis.L",
        "DEF-thigh.R": "DEF-pelvis.R",
        "DEF-shoulder.L": "DEF-spine.003",
        "DEF-shoulder.R": "DEF-spine.003",
        "DEF-upper_arm.L": "DEF-shoulder.L",
        "DEF-upper_arm.R": "DEF-shoulder.R",
        "DEF-jaw": "DEF-spine.007",
        "DEF-ear.L": "DEF-spine.007",
        "DEF-ear.R": "DEF-spine.007",
    }
    if bone.name in explicit_map and explicit_map[bone.name] in def_set:
        return explicit_map[bone.name]
    cur = bone.parent
    while cur is not None:
        if cur.name in def_set:
            return cur.name
        for pref in ("ORG-", "MCH-"):
            if cur.name.startswith(pref):
                cand = "DEF-" + cur.name[len(pref) :]
                if cand in def_set and cand != bone.name:
                    return cand
        cur = cur.parent
    return "DEF-root"


def _add_rot_diff_push_driver(
    arm_obj,
    helper_name: str,
    prox_bone: str,
    dist_bone: str,
    rest_angle_rad: float,
    push_gain_m_per_rad: float,
) -> None:
    """Drive local `+Y` push of a Pure-LBS helper bone from 3D flexion angle increase (`ROTATION_DIFF`)
    between `prox_bone` and `dist_bone` (axis-agnostic, gimbal-free, works identically in IK and FK)."""
    pbone = arm_obj.pose.bones[helper_name]
    pbone.driver_remove("location", 1)
    fcurve = pbone.driver_add("location", 1)
    drv = fcurve.driver
    drv.type = "SCRIPTED"
    var = drv.variables.new()
    var.name = "ang"
    var.type = "ROTATION_DIFF"
    var.targets[0].id = arm_obj
    var.targets[0].bone_target = prox_bone
    var.targets[1].id = arm_obj
    var.targets[1].bone_target = dist_bone
    drv.expression = f"max(0.0, ang - {rest_angle_rad:.6f}) * {push_gain_m_per_rad:.6f}"


def postprocess_quadruped_rig(rig, spec: dict) -> dict:
    """Convert raw Rigify output into a 100% Pure-DEF, Pure-LBS game-ready quadruped armature."""
    lm = {k: Vector(v) for k, v in spec["landmarks"].items()}
    mech = rc.resolve_quadruped_rig_mechanics(spec.get("rig_mechanics"), source="RigSpec")
    stance = spec["stance"]
    torso_len = max(MIN_TORSO_LEN_M, (lm["hips"] - lm["chest_front"]).length)
    root_z = lm.get("root_head", Vector((0.0, 0.0, 0.0))).z

    bpy.ops.object.select_all(action="DESELECT")
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig

    # Record non-DEF parents that must be preserved via COPY_TRANSFORMS (e.g. super_copy ORG-* bones)
    needs_copy_transform: dict[str, str] = {}
    reparent_plan: dict[str, str] = {}
    def_set = {b.name for b in rig.data.bones if b.use_deform} | {"DEF-root"}
    for b in rig.data.bones:
        if not b.use_deform:
            continue
        if b.parent is None or not b.parent.use_deform:
            pbone = rig.pose.bones[b.name]
            has_transform_driver = any(c.type == "COPY_TRANSFORMS" for c in pbone.constraints)
            if not has_transform_driver and b.parent is not None:
                needs_copy_transform[b.name] = b.parent.name
            reparent_plan[b.name] = _nearest_def_ancestor(b, def_set)

    # Edit Mode: insert DEF-root matching Rigify root orientation, reparent non-DEF-parented DEF bones, and add helpers
    bpy.ops.object.mode_set(mode="EDIT")
    eb = rig.data.edit_bones

    def_root = eb.new("DEF-root")
    if "root" in eb:
        def_root.head = eb["root"].head.copy()
        def_root.tail = eb["root"].tail.copy()
        def_root.roll = eb["root"].roll
    else:
        def_root.head = Vector((0.0, 0.0, root_z))
        def_root.tail = Vector((0.0, torso_len * FALLBACK_ROOT_LEN_RATIO, root_z))
    def_root.use_deform = True
    def_root.parent = None
    if "DEF" in rig.data.collections:
        rig.data.collections["DEF"].assign(def_root)

    for bn, new_par in reparent_plan.items():
        eb[bn].use_connect = False
        eb[bn].parent = eb[new_par]

    # Inject Pure-LBS anti-collapse joint push helper bones (proportional to limb length)
    helper_specs: list[tuple[str, str, str, str, Vector, Vector, float]] = []
    fore_seg = max(MIN_LIMB_SEG_LEN_M, (lm["elbow_l"] - lm["shoulder_l"]).length)
    hind_seg = max(MIN_LIMB_SEG_LEN_M, (lm["stifle_l"] - lm["hip_l"]).length)
    hock_seg = max(MIN_LIMB_SEG_LEN_M, (lm["hock_l"] - lm["stifle_l"]).length)

    for side, sgn in (("L", +1.0), ("R", -1.0)):
        el = _mir_x(lm["elbow_l"], sgn)
        st = _mir_x(lm["stifle_l"], sgn)
        hk = _mir_x(lm["hock_l"], sgn)

        # Elbow helper (posterior olecranon apex +Y)
        el_prox = f"DEF-upper_arm.{side}.001" if f"DEF-upper_arm.{side}.001" in eb else f"DEF-upper_arm.{side}"
        el_dist = f"DEF-forearm.{side}"
        helper_specs.append((
            f"DEF-elbow_helper.{side}",
            el_dist,
            el_prox,
            el_dist,
            el + Vector((0.0, fore_seg * mech["joint_helper_off_ratio"], 0.0)),
            Vector((0.0, 1.0, 0.0)),
            fore_seg,
        ))

        # Stifle helper (anterior patella apex -Y)
        st_prox = f"DEF-thigh.{side}.001" if f"DEF-thigh.{side}.001" in eb else f"DEF-thigh.{side}"
        st_dist = f"DEF-shin.{side}"
        helper_specs.append((
            f"DEF-stifle_helper.{side}",
            st_dist,
            st_prox,
            st_dist,
            st + Vector((0.0, -hind_seg * mech["joint_helper_off_ratio"], 0.0)),
            Vector((0.0, -1.0, 0.0)),
            hind_seg,
        ))

        # Digitigrade hock helper (posterior calcaneus apex +Y)
        if stance == "digitigrade":
            hk_prox = f"DEF-shin.{side}.001" if f"DEF-shin.{side}.001" in eb else f"DEF-shin.{side}"
            hk_dist = f"DEF-foot.{side}"
            helper_specs.append((
                f"DEF-hock_helper.{side}",
                hk_dist,
                hk_prox,
                hk_dist,
                hk + Vector((0.0, hock_seg * mech["joint_helper_off_ratio"], 0.0)),
                Vector((0.0, 1.0, 0.0)),
                hock_seg,
            ))

    for hname, par_name, _, _, head_pt, push_dir, seg_len in helper_specs:
        hb = eb.new(hname)
        hb.head = head_pt.copy()
        hb.tail = head_pt + push_dir.normalized() * (seg_len * mech["joint_helper_len_ratio"])
        hb.use_deform = True
        hb.parent = eb[par_name]
        hb.use_connect = False
        if "DEF" in rig.data.collections:
            rig.data.collections["DEF"].assign(hb)

    bpy.ops.object.mode_set(mode="OBJECT")

    # Force bbone_segments = 1 on every DEF-* bone (1:1 WYSIWYG Pure-LBS parity)
    for db in rig.data.bones:
        if db.use_deform:
            db.bbone_segments = 1

    # Pose Mode: attach COPY_TRANSFORMS for DEF-root & reparented super_copy bones, disable IK_Stretch, attach helper drivers
    bpy.ops.object.mode_set(mode="POSE")
    pb = rig.pose.bones

    c_root = pb["DEF-root"].constraints.new("COPY_TRANSFORMS")
    c_root.target = rig
    c_root.subtarget = "root"

    for bn, orig_par in needs_copy_transform.items():
        c = pb[bn].constraints.new("COPY_TRANSFORMS")
        c.target = rig
        c.subtarget = orig_par

    # Disable IK_Stretch on all 4 limbs (rigid game-engine bone lengths) & default to IK (IK_FK = 0.0)
    for limb_ctrl in ("upper_arm_parent.L", "upper_arm_parent.R", "thigh_parent.L", "thigh_parent.R"):
        if limb_ctrl in pb:
            if "IK_Stretch" in pb[limb_ctrl]:
                pb[limb_ctrl]["IK_Stretch"] = 0.0
            if "IK_FK" in pb[limb_ctrl]:
                pb[limb_ctrl]["IK_FK"] = 0.0

    # Evaluate rest pose first so ROTATION_DIFF helper rest baselines match evaluated IK frame 1 (0.00 cm at rest!)
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.context.view_layer.update()
    bpy.ops.object.mode_set(mode="POSE")
    pb = rig.pose.bones

    # Attach ROTATION_DIFF push drivers to Pure-LBS helper bones using evaluated orthonormal rest-pose angle
    helper_names: list[str] = []
    for hname, _, prox_bn, dist_bn, _, _, seg_len in helper_specs:
        q1 = pb[prox_bn].matrix.to_3x3().normalized().to_quaternion()
        q2 = pb[dist_bn].matrix.to_3x3().normalized().to_quaternion()
        rest_ang = q1.rotation_difference(q2).angle
        push_gain = seg_len * mech["joint_helper_push_gain_ratio"]
        _add_rot_diff_push_driver(rig, hname, prox_bn, dist_bn, rest_ang, push_gain)
        helper_names.append(hname)

    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.context.view_layer.update()

    # Hard verification of Pure-DEF hierarchy invariant (0 non-DEF parents!)
    tree_info = rc.verify_pure_def_tree(rig, def_prefix="DEF-", ctrl_prefixes=())
    tree_info["helper_bones"] = helper_names
    tree_info["stance"] = stance
    return tree_info


def build_hybrid_quadruped_rig(spec: dict):
    """Build complete Hybrid Rigify + BYORig Game-Ready quadruped rig from validated spec."""
    ensure_rigify_enabled()
    arm_name = spec.get("armature_name", "Quadruped_Rig")
    arm_data_name = spec.get("armature_data_name", f"{arm_name}_Armature")

    meta = build_quadruped_metarig(spec)
    bpy.ops.object.select_all(action="DESELECT")
    meta.select_set(True)
    bpy.context.view_layer.objects.active = meta

    before_objs = set(bpy.data.objects)
    bpy.ops.pose.rigify_generate()
    after_objs = set(bpy.data.objects)
    new_arms = [o for o in (after_objs - before_objs) if o.type == "ARMATURE"]
    rig = new_arms[0] if new_arms else bpy.data.objects.get("RIG-BYORig_QuadMeta")
    if rig is None:
        raise RuntimeError("Rigify failed to produce a generated quadruped rig object.")

    # Remove temporary metarig object & data so scene stays clean
    meta_data = meta.data
    bpy.data.objects.remove(meta, do_unlink=True)
    if meta_data and meta_data.users == 0:
        bpy.data.armatures.remove(meta_data)

    # Rename generated rig & armature datablock cleanly
    if arm_name in bpy.data.objects and bpy.data.objects[arm_name] != rig:
        bpy.data.objects.remove(bpy.data.objects[arm_name], do_unlink=True)
    rig.name = arm_name
    rig.data.name = arm_data_name
    rig["byorig_archetype"] = "quadruped"
    rig["byorig_stance"] = spec["stance"]
    rig["byorig_tail_segments"] = int(spec["tail_segments"])

    info = postprocess_quadruped_rig(rig, spec)
    print(
        f"[QUAD-RIG] Built {rig.name}: stance={spec['stance']} def_bones={info['def_count']} "
        f"helpers={len(info['helper_bones'])} tail_segments={spec['tail_segments']}",
        flush=True,
    )
    return rig, info


def bind_meshes_to_quadruped_rig(
    rig,
    meshes: list,
    *,
    skinning_spec: str | dict = "auto_heat",
    spec: dict | None = None,
    registry: rc.RigRegistry | None = None,
) -> int:
    """Bind scene meshes to `rig` via `RigRegistry` `SkinningStrategy` (default: `auto_heat`) + Pure-LBS enforcement."""
    target_meshes = [o for o in meshes if o.type == "MESH" and not o.hide_render]
    if not target_meshes:
        return 0
    rc.apply_skinning_plan(rig, target_meshes, skinning_spec, spec or {}, registry=registry)
    return len(target_meshes)


def build_quadruped_rom_action(rig, spec: dict):
    """Create 120-frame Gate-3A Quadruped `ROM_Test` action exercising spine, IK limbs, helpers, tail, and jaw/ears."""
    lm = {k: Vector(v) for k, v in spec["landmarks"].items()}
    fore_len = (lm["elbow_l"] - lm["shoulder_l"]).length + (lm["wrist_l"] - lm["elbow_l"]).length
    hind_len = (lm["stifle_l"] - lm["hip_l"]).length + (lm["hock_l"] - lm["stifle_l"]).length
    crouch_drop = min(fore_len, hind_len) * ROM_CROUCH_DROP_RATIO
    reach_fwd = fore_len * ROM_PAW_REACH_FWD_RATIO

    prev_active, prev_mode, prev_selected = rc.save_blender_selection_state()
    prev_frame = bpy.context.scene.frame_current
    try:
        if bpy.context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        bpy.ops.object.select_all(action="DESELECT")
        rig.select_set(True)
        bpy.context.view_layer.objects.active = rig
        bpy.ops.object.mode_set(mode="POSE")
        pb = rig.pose.bones

        if rig.animation_data is None:
            rig.animation_data_create()
        # Recreate ROM_Test cleanly (Blender 5.2 slotted Action API has no top-level act.fcurves.clear())
        old_act = bpy.data.actions.get("ROM_Test")
        if old_act is not None:
            if rig.animation_data.action == old_act:
                rig.animation_data.action = None
            bpy.data.actions.remove(old_act)
        act = bpy.data.actions.new("ROM_Test")
        rig.animation_data.action = act

        for limb_ctrl in ("upper_arm_parent.L", "upper_arm_parent.R", "thigh_parent.L", "thigh_parent.R"):
            if limb_ctrl in pb:
                pb[limb_ctrl]["IK_Stretch"] = 0.0
                pb[limb_ctrl]["IK_FK"] = 0.0

        key_ctrls = [
            "root", "torso", "hips", "chest", "spine_fk.001", "spine_fk.002", "neck", "head",
            "shoulder.L", "shoulder.R", "hand_ik.L", "hand_ik.R", "foot_ik.L", "foot_ik.R",
        ]
        if "jaw" in pb:
            key_ctrls.append("jaw")
        for s in ("L", "R"):
            if f"ear.{s}" in pb:
                key_ctrls.append(f"ear.{s}")
        tail_ctrls = sorted(
            [b.name for b in pb if b.name.startswith("tail.") and b.name[5:].isdigit()],
        )
        key_ctrls.extend(tail_ctrls)

        # Only configure rotation_mode on explicit animator controls (NEVER clobber Rigify MCH-* rest quaternions!)
        for cn in key_ctrls:
            if cn in pb:
                pb[cn].rotation_mode = "XYZ"
                pb[cn].location = (0.0, 0.0, 0.0)
                pb[cn].rotation_euler = (0.0, 0.0, 0.0)
                pb[cn].scale = (1.0, 1.0, 1.0)

        def _kf_all(frame: int) -> None:
            for cn in key_ctrls:
                if cn not in pb:
                    continue
                b = pb[cn]
                b.keyframe_insert(data_path="location", frame=frame)
                b.keyframe_insert(data_path="rotation_euler", frame=frame)

        def _reset_pose() -> None:
            for cn in key_ctrls:
                if cn not in pb:
                    continue
                pb[cn].location = (0.0, 0.0, 0.0)
                pb[cn].rotation_euler = Euler((0.0, 0.0, 0.0), "XYZ")

        # Frame 1: Neutral rest stance
        _reset_pose()
        _kf_all(ROM_TEST_FRAME_START)

        # Frame 25: Pounce arch (chest pitch + scapula protraction + slight forepaw reach)
        _reset_pose()
        if "chest" in pb:
            pb["chest"].rotation_euler = Euler((math.radians(ROM_POUNCE_CHEST_PITCH_DEG), 0.0, 0.0), "XYZ")
        if "hips" in pb:
            pb["hips"].rotation_euler = Euler((math.radians(ROM_POUNCE_HIPS_PITCH_DEG), 0.0, 0.0), "XYZ")
        if "neck" in pb:
            pb["neck"].rotation_euler = Euler((math.radians(ROM_POUNCE_NECK_PITCH_DEG), 0.0, 0.0), "XYZ")
        for side in ("L", "R"):
            if f"shoulder.{side}" in pb:
                pb[f"shoulder.{side}"].rotation_euler = Euler((math.radians(ROM_POUNCE_SHOULDER_PITCH_DEG), 0.0, 0.0), "XYZ")
            if f"hand_ik.{side}" in pb:
                pb[f"hand_ik.{side}"].location = Vector((0.0, -reach_fwd, reach_fwd * ROM_PAW_REACH_LIFT_RATIO))
        _kf_all(ROM_FRAME_POUNCE)

        # Frame 35: Return to rest
        _reset_pose()
        _kf_all(ROM_FRAME_REST_1)

        # Frame 50: Deep gallop crouch (drop torso in world -Z via torso bone local space while paws stay planted!)
        _reset_pose()
        if "torso" in pb:
            # Convert world (0, 0, -crouch_drop) into torso bone local space cleanly
            torso_mat_inv = rig.data.bones["torso"].matrix_local.to_3x3().inverted()
            pb["torso"].location = torso_mat_inv @ Vector((0.0, 0.0, -crouch_drop))
        _kf_all(ROM_FRAME_CROUCH)

        # Frame 65: Return to rest
        _reset_pose()
        _kf_all(ROM_FRAME_REST_2)

        # Frame 78: Lateral spine sway + sinusoidal tail whip
        _reset_pose()
        if "spine_fk.001" in pb:
            pb["spine_fk.001"].rotation_euler = Euler((0.0, 0.0, math.radians(ROM_SWAY_SPINE1_YAW_DEG)), "XYZ")
        if "spine_fk.002" in pb:
            pb["spine_fk.002"].rotation_euler = Euler((0.0, 0.0, math.radians(ROM_SWAY_SPINE2_YAW_DEG)), "XYZ")
        if "head" in pb:
            pb["head"].rotation_euler = Euler((0.0, 0.0, math.radians(ROM_SWAY_HEAD_YAW_DEG)), "XYZ")
        for idx, tbn in enumerate(tail_ctrls):
            ang = math.radians(ROM_TAIL_PROX_YAW_DEG if idx < max(1, len(tail_ctrls) // 2) else ROM_TAIL_DIST_YAW_DEG)
            pb[tbn].rotation_euler = Euler((0.0, 0.0, ang), "XYZ")
        _kf_all(ROM_FRAME_TAIL)

        # Frame 95: Return to rest
        _reset_pose()
        _kf_all(ROM_FRAME_REST_3)

        # Frame 110: Roar (jaw open) + ear swivel/flatten (when optional bones are present)
        _reset_pose()
        if "head" in pb:
            pb["head"].rotation_euler = Euler((math.radians(ROM_ROAR_HEAD_PITCH_DEG), 0.0, 0.0), "XYZ")
        if "jaw" in pb:
            pb["jaw"].rotation_euler = Euler((math.radians(ROM_ROAR_JAW_OPEN_DEG), 0.0, 0.0), "XYZ")
        for side in ("L", "R"):
            if f"ear.{side}" in pb:
                pb[f"ear.{side}"].rotation_euler = Euler((math.radians(ROM_ROAR_EAR_PITCH_DEG), 0.0, 0.0), "XYZ")
        _kf_all(ROM_FRAME_ROAR)

        # Frame 120: Final rest return
        _reset_pose()
        _kf_all(ROM_TEST_FRAME_END)

        bpy.context.scene.render.fps = ROM_TEST_FPS
        bpy.context.scene.frame_start = ROM_TEST_FRAME_START
        bpy.context.scene.frame_end = ROM_TEST_FRAME_END
    finally:
        bpy.context.scene.frame_set(prev_frame)
        rc.restore_blender_selection_state(prev_active, prev_mode, prev_selected)
    return act


def audit_quadruped_rom_gate3a(
    rig,
    *,
    mesh_prefix: str = "",
    require_meshes: bool = False,
    metrics_out: str | Path | None = None,
    strict: bool = True,
    contract: str | dict | None = None,
    registry: rc.RigRegistry | None = None,
) -> dict:
    """Audit Gate-3A Quadruped ROM invariants: Pure-DEF tree, IK_Stretch=0, bbone_segments=1,
    Pure-LBS modifiers & <=4 weights/vert, L/R symmetry, joint helper push activation, tail whip & jaw/ears."""
    reg = registry if registry is not None else rc.create_default_rig_registry()
    c = reg.resolve_gate3a_contract(contract, default_name="quadruped")
    scene = bpy.context.scene
    prev_frame = scene.frame_current
    prev_fps = scene.render.fps
    prev_frame_start = scene.frame_start
    prev_frame_end = scene.frame_end
    prev_active, prev_mode, prev_selected = rc.save_blender_selection_state()
    pb = rig.pose.bones
    mw = rig.matrix_world
    stance = str(rig.get("byorig_stance", "digitigrade"))
    tail_segs = int(rig.get("byorig_tail_segments", 0))
    has_jaw = "DEF-jaw" in rig.data.bones
    has_ears = "DEF-ear.L" in rig.data.bones and "DEF-ear.R" in rig.data.bones

    failures: list[str] = []

    # 1. Pure-DEF hierarchy audit
    try:
        tree_info = rc.verify_pure_def_tree(rig, def_prefix="DEF-", ctrl_prefixes=())
        pure_def_ok = True
    except AssertionError as exc:
        tree_info = {"def_count": 0, "ctrl_mch_count": 0}
        pure_def_ok = False
        failures.append(f"Pure-DEF hierarchy violation: {exc}")

    # 2. IK_Stretch == 0.0 and bbone_segments == 1 checks
    ik_stretch_all_zero = True
    for ctrl in ("upper_arm_parent.L", "upper_arm_parent.R", "thigh_parent.L", "thigh_parent.R"):
        if ctrl in pb and abs(float(pb[ctrl].get("IK_Stretch", 0.0))) > IK_STRETCH_ZERO_EPS:
            ik_stretch_all_zero = False
            failures.append(f"{ctrl} IK_Stretch is non-zero ({pb[ctrl]['IK_Stretch']})")

    bbone_all_one = all(b.bbone_segments == 1 for b in rig.data.bones if b.use_deform)
    if not bbone_all_one:
        failures.append("At least one DEF-* bone has bbone_segments != 1 (breaks Pure-LBS WYSIWYG parity)")

    # 3. Skinned mesh Pure-LBS modifier + <=max_w deform weight influences audit (shared primitive)
    quad_defaults = rc.DEFAULT_GATE3A_CONTRACTS["quadruped"]
    def_names = {b.name for b in rig.data.bones if b.use_deform}
    candidate_meshes = [
        o for o in bpy.data.objects
        if o.type == "MESH" and not o.hide_render and (not mesh_prefix or o.name.startswith(mesh_prefix))
        and any(m.type == "ARMATURE" and m.object == rig for m in o.modifiers)
    ]
    max_w = int(c.get("max_weights_per_vert", quad_defaults["max_weights_per_vert"]))
    lbs_res = rc.audit_pure_lbs_meshes(candidate_meshes, arm_obj=rig, max_weights=max_w)
    audited_meshes = lbs_res["meshes_checked"]
    preserve_volume_all_off = lbs_res["preserve_volume_all_false"]
    max_influences_all_le_4 = lbs_res["max_weights_per_vert"] <= rc.DEFAULT_PURE_LBS_MAX_WEIGHTS
    max_influences_within_limit = lbs_res["max_weights_per_vert"] <= max_w
    if (require_meshes or mesh_prefix) and audited_meshes == 0:
        failures.append(f"No rigged meshes matched mesh_prefix={mesh_prefix!r}")
    if bool(c.get("require_preserve_volume_false", quad_defaults["require_preserve_volume_false"])) and not preserve_volume_all_off:
        failures.append("Preserve Volume must be OFF on all armature modifiers (Pure-LBS required)")
    if not max_influences_within_limit:
        failures.append(f"Vertex weight influences exceeded {max_w} on at least one skinned mesh")

    def _joint_bend_deg(b_prox: str, b_dist: str) -> float:
        p1 = ((mw @ pb[b_prox].tail) - (mw @ pb[b_prox].head)).normalized()
        p2 = ((mw @ pb[b_dist].tail) - (mw @ pb[b_dist].head)).normalized()
        return math.degrees(p1.angle(p2))

    def _bone_rot_delta_deg(bn: str, *, local_to_parent: bool = False) -> float:
        pbone = pb[bn]
        dbone = rig.data.bones[bn]
        if local_to_parent and pbone.parent is not None and dbone.parent is not None:
            r_rest = (dbone.parent.matrix_local.inverted() @ dbone.matrix_local).to_3x3()
            r_now = (pbone.parent.matrix.inverted() @ pbone.matrix).to_3x3()
        else:
            r_now = (mw @ pbone.matrix).to_3x3()
            r_rest = (mw @ dbone.matrix_local).to_3x3()
        return math.degrees((r_rest.transposed() @ r_now).to_quaternion().angle)

    try:
        # Record rest tail tip, scale-proportional reference lengths, and verify f001 rest integrity
        scene.frame_set(ROM_TEST_FRAME_START)
        bpy.context.view_layer.update()
        tail_bones = [f"DEF-tail.{i:03d}" for i in range(1, tail_segs + 1) if f"DEF-tail.{i:03d}" in rig.data.bones]
        tail_tip_bone = tail_bones[-1] if tail_bones else ""
        rest_tail_tip = (mw @ pb[tail_tip_bone].tail).copy() if tail_tip_bone else Vector((0.0, 0.0, 0.0))
        tail_arc_len = sum(rig.data.bones[bn].length for bn in tail_bones)
        fore_seg_len = max(
            MIN_SEG_AUDIT_LEN_M,
            sum(
                rig.data.bones[bn].length
                for bn in ("DEF-upper_arm.L", "DEF-upper_arm.L.001")
                if bn in rig.data.bones
            ),
        )
        hind_seg_len = max(
            MIN_SEG_AUDIT_LEN_M,
            sum(
                rig.data.bones[bn].length
                for bn in ("DEF-thigh.L", "DEF-thigh.L.001")
                if bn in rig.data.bones
            ),
        )
        hock_seg_len = max(
            MIN_SEG_AUDIT_LEN_M,
            sum(
                rig.data.bones[bn].length
                for bn in ("DEF-shin.L", "DEF-shin.L.001")
                if bn in rig.data.bones
            ),
        )
        limb_scale = min(fore_seg_len, hind_seg_len)

        # Check rest-pose alignment at f001 across all DEF-* bones (catches Rigify MCH clobber or root flip!)
        max_rest_head_cm = 0.0
        max_rest_ang_deg = 0.0
        worst_rest_bone = ""
        for db in rig.data.bones:
            if not db.use_deform:
                continue
            pbone = pb[db.name]
            h_err_cm = ((mw @ pbone.head) - (mw @ db.head_local)).length * METERS_TO_CM
            r_now = (mw @ pbone.matrix).to_3x3().normalized()
            r_rest = (mw @ db.matrix_local).to_3x3().normalized()
            a_err_deg = math.degrees((r_rest.transposed() @ r_now).to_quaternion().angle)
            if h_err_cm > max_rest_head_cm:
                max_rest_head_cm = h_err_cm
                worst_rest_bone = db.name
            if a_err_deg > max_rest_ang_deg:
                max_rest_ang_deg = a_err_deg
                worst_rest_bone = db.name
        rest_head_tol_cm = max(
            GATE3A_REST_HEAD_FLOOR_CM,
            limb_scale * METERS_TO_CM * float(c.get("max_rest_disp_ratio", quad_defaults["max_rest_disp_ratio"])),
        )
        rest_rot_tol_deg = float(c.get("max_rest_rot_deg", quad_defaults["max_rest_rot_deg"]))
        if max_rest_head_cm > rest_head_tol_cm or max_rest_ang_deg > rest_rot_tol_deg:
            failures.append(
                f"f001 rest-vs-eval drift on {worst_rest_bone}: "
                f"max_head_err={max_rest_head_cm:.2f}cm (tol {rest_head_tol_cm:.2f}cm), "
                f"max_ang_err={max_rest_ang_deg:.2f}deg (tol {rest_rot_tol_deg:.2f}deg)"
            )

        metrics: dict = {
            "gate": "Gate-3A_ROM",
            "archetype": "quadruped",
            "contract": c["name"],
            "armature": rig.name,
            "stance": stance,
            "tail_segments": tail_segs,
            "def_count": tree_info["def_count"],
            "pure_def_tree_ok": pure_def_ok,
            "ik_stretch_all_zero": ik_stretch_all_zero,
            "bbone_segments_all_one": bbone_all_one,
            "audited_meshes": audited_meshes,
            "preserve_volume_all_off": preserve_volume_all_off,
            "max_influences_all_le_4": max_influences_all_le_4,
            "max_influences_within_limit": max_influences_within_limit,
            "max_weights_per_vert": lbs_res["max_weights_per_vert"],
            "pure_lbs": lbs_res,
            "f001_max_rest_head_err_cm": round(max_rest_head_cm, 3),
            "f001_max_rest_ang_err_deg": round(max_rest_ang_deg, 3),
            "frames": {},
            "checks": {},
        }

        for fr, lbl in QUADRUPED_ROM_MILESTONES:
            scene.frame_set(fr)
            bpy.context.view_layer.update()
            # Verify finite (!NaN/Inf) pose matrices across all DEF-* bones
            for bn in def_names:
                mat = pb[bn].matrix
                if not all(math.isfinite(mat[r][c]) for r in range(4) for c in range(4)):
                    failures.append(f"f{fr:03d} non-finite pose matrix on {bn}")
                    break

            el_prox_l = "DEF-upper_arm.L.001" if "DEF-upper_arm.L.001" in pb else "DEF-upper_arm.L"
            el_prox_r = "DEF-upper_arm.R.001" if "DEF-upper_arm.R.001" in pb else "DEF-upper_arm.R"
            st_prox_l = "DEF-thigh.L.001" if "DEF-thigh.L.001" in pb else "DEF-thigh.L"
            st_prox_r = "DEF-thigh.R.001" if "DEF-thigh.R.001" in pb else "DEF-thigh.R"
            hk_prox_l = "DEF-shin.L.001" if "DEF-shin.L.001" in pb else "DEF-shin.L"
            hk_prox_r = "DEF-shin.R.001" if "DEF-shin.R.001" in pb else "DEF-shin.R"

            el_l_deg = _joint_bend_deg(el_prox_l, "DEF-forearm.L")
            el_r_deg = _joint_bend_deg(el_prox_r, "DEF-forearm.R")
            st_l_deg = _joint_bend_deg(st_prox_l, "DEF-shin.L")
            st_r_deg = _joint_bend_deg(st_prox_r, "DEF-shin.R")
            hk_l_deg = _joint_bend_deg(hk_prox_l, "DEF-foot.L")
            hk_r_deg = _joint_bend_deg(hk_prox_r, "DEF-foot.R")

            eh_l_cm = pb["DEF-elbow_helper.L"].location.y * METERS_TO_CM
            eh_r_cm = pb["DEF-elbow_helper.R"].location.y * METERS_TO_CM
            sh_l_cm = pb["DEF-stifle_helper.L"].location.y * METERS_TO_CM
            sh_r_cm = pb["DEF-stifle_helper.R"].location.y * METERS_TO_CM
            hh_l_cm = pb["DEF-hock_helper.L"].location.y * METERS_TO_CM if "DEF-hock_helper.L" in pb else 0.0
            hh_r_cm = pb["DEF-hock_helper.R"].location.y * METERS_TO_CM if "DEF-hock_helper.R" in pb else 0.0

            fp_dz_cm = abs((mw @ pb["DEF-f_toe.L"].head).z - (mw @ pb["DEF-f_toe.R"].head).z) * METERS_TO_CM
            rp_dz_cm = abs((mw @ pb["DEF-r_toe.L"].head).z - (mw @ pb["DEF-r_toe.R"].head).z) * METERS_TO_CM
            spine_deg = _bone_rot_delta_deg("DEF-spine.003")
            tail_disp_cm = ((mw @ pb[tail_tip_bone].tail) - rest_tail_tip).length * METERS_TO_CM if tail_tip_bone else 0.0
            jaw_deg = _bone_rot_delta_deg("DEF-jaw", local_to_parent=True) if has_jaw else 0.0
            ear_l_deg = _bone_rot_delta_deg("DEF-ear.L", local_to_parent=True) if has_ears else 0.0
            ear_r_deg = _bone_rot_delta_deg("DEF-ear.R", local_to_parent=True) if has_ears else 0.0

            frame_rec = {
                "spine_chest_delta_deg": round(spine_deg, 2),
                "elbow_L_deg": round(el_l_deg, 2),
                "elbow_R_deg": round(el_r_deg, 2),
                "stifle_L_deg": round(st_l_deg, 2),
                "stifle_R_deg": round(st_r_deg, 2),
                "hock_L_deg": round(hk_l_deg, 2),
                "hock_R_deg": round(hk_r_deg, 2),
                "elbow_helper_L_cm": round(eh_l_cm, 2),
                "elbow_helper_R_cm": round(eh_r_cm, 2),
                "stifle_helper_L_cm": round(sh_l_cm, 2),
                "stifle_helper_R_cm": round(sh_r_cm, 2),
                "hock_helper_L_cm": round(hh_l_cm, 2),
                "hock_helper_R_cm": round(hh_r_cm, 2),
                "fore_paw_L_R_dZ_cm": round(fp_dz_cm, 2),
                "hind_paw_L_R_dZ_cm": round(rp_dz_cm, 2),
                "tail_tip_disp_cm": round(tail_disp_cm, 2),
                "jaw_delta_deg": round(jaw_deg, 2),
                "ear_L_delta_deg": round(ear_l_deg, 2),
                "ear_R_delta_deg": round(ear_r_deg, 2),
            }
            metrics["frames"][f"f{fr:03d}_{lbl}"] = frame_rec
            print(
                f"  f{fr:03d} {lbl:13s}: spine={spine_deg:5.1f}deg | "
                f"elb L/R={el_l_deg:5.1f}/{el_r_deg:5.1f} (h={eh_l_cm:4.2f}/{eh_r_cm:4.2f}cm) | "
                f"stf L/R={st_l_deg:5.1f}/{st_r_deg:5.1f} (h={sh_l_cm:4.2f}/{sh_r_cm:4.2f}cm) | "
                f"hck L/R={hk_l_deg:5.1f}/{hk_r_deg:5.1f} (h={hh_l_cm:4.2f}/{hh_r_cm:4.2f}cm) | "
                f"tail={tail_disp_cm:5.1f}cm jaw={jaw_deg:4.1f}deg",
                flush=True,
            )
    finally:
        scene.render.fps = prev_fps
        scene.frame_start = prev_frame_start
        scene.frame_end = prev_frame_end
        scene.frame_set(prev_frame)
        rc.restore_blender_selection_state(prev_active, prev_mode, prev_selected)

    # Evaluate Gate-3A quantitative thresholds (strictly scale-proportional to rest bone lengths!)
    f01 = metrics["frames"]["f001_REST_f001"]
    f25 = metrics["frames"]["f025_POUNCE_ARCH"]
    f50 = metrics["frames"]["f050_GALLOP_CROUCH"]
    f78 = metrics["frames"]["f078_LATERAL_TAIL"]
    f110 = metrics["frames"]["f110_ROAR_EARS"]

    paw_dz_max_cm = max(
        GATE3A_PAW_DZ_FLOOR_CM,
        limb_scale * METERS_TO_CM * float(c.get("max_paw_dz_ratio", quad_defaults["max_paw_dz_ratio"])),
    )
    el_helper_min_cm = max(
        GATE3A_HELPER_PUSH_FLOOR_CM,
        fore_seg_len * METERS_TO_CM * float(c.get("min_elbow_helper_seg_ratio", quad_defaults["min_elbow_helper_seg_ratio"])),
    )
    st_helper_min_cm = max(
        GATE3A_HELPER_PUSH_FLOOR_CM,
        hind_seg_len * METERS_TO_CM * float(c.get("min_stifle_helper_seg_ratio", quad_defaults["min_stifle_helper_seg_ratio"])),
    )
    hk_helper_min_cm = max(
        GATE3A_HELPER_PUSH_FLOOR_CM,
        hock_seg_len * METERS_TO_CM * float(c.get("min_hock_helper_seg_ratio", quad_defaults["min_hock_helper_seg_ratio"])),
    )
    tail_min_cm = max(
        GATE3A_TAIL_DISP_FLOOR_CM,
        tail_arc_len * METERS_TO_CM * float(c.get("min_tail_disp_ratio", quad_defaults["min_tail_disp_ratio"])),
    )
    rest_helper_max = float(c.get("max_rest_helper_disp_cm", quad_defaults["max_rest_helper_disp_cm"]))
    pounce_min = float(c.get("min_pounce_spine_deg", quad_defaults["min_pounce_spine_deg"]))
    lr_asym_max = float(c.get("max_lr_asym_deg", quad_defaults["max_lr_asym_deg"]))
    el_flex_min = float(c.get("min_elbow_flex_deg", quad_defaults["min_elbow_flex_deg"]))
    st_flex_min = float(c.get("min_stifle_flex_deg", quad_defaults["min_stifle_flex_deg"]))
    hk_flex_min = float(c.get("min_hock_flex_deg", quad_defaults["min_hock_flex_deg"]))
    jaw_min = float(c.get("min_jaw_deg", quad_defaults["min_jaw_deg"]))
    ear_min = float(c.get("min_ear_deg", quad_defaults["min_ear_deg"]))

    # Rest-pose helper push must be ~0.00 cm
    if (
        abs(f01["elbow_helper_L_cm"]) > rest_helper_max
        or abs(f01["elbow_helper_R_cm"]) > rest_helper_max
        or abs(f01["stifle_helper_L_cm"]) > rest_helper_max
        or abs(f01["stifle_helper_R_cm"]) > rest_helper_max
        or abs(f01["hock_helper_L_cm"]) > rest_helper_max
        or abs(f01["hock_helper_R_cm"]) > rest_helper_max
    ):
        failures.append(
            f"f001 rest helper push non-zero: elbow={f01['elbow_helper_L_cm']}/{f01['elbow_helper_R_cm']}cm "
            f"stifle={f01['stifle_helper_L_cm']}/{f01['stifle_helper_R_cm']}cm "
            f"hock={f01['hock_helper_L_cm']}/{f01['hock_helper_R_cm']}cm"
        )
    if f25["spine_chest_delta_deg"] < pounce_min:
        failures.append(f"f025 pounce spine arch too small: {f25['spine_chest_delta_deg']} deg < {pounce_min}")
    if (
        f25["fore_paw_L_R_dZ_cm"] >= paw_dz_max_cm
        or f50["fore_paw_L_R_dZ_cm"] >= paw_dz_max_cm
        or f50["hind_paw_L_R_dZ_cm"] >= paw_dz_max_cm
    ):
        failures.append(
            f"Symmetric pose paw height asymmetry (>= {paw_dz_max_cm:.2f}cm): f25_fore={f25['fore_paw_L_R_dZ_cm']}cm "
            f"f50_fore={f50['fore_paw_L_R_dZ_cm']}cm f50_hind={f50['hind_paw_L_R_dZ_cm']}cm"
        )
    if abs(f50["elbow_L_deg"] - f50["elbow_R_deg"]) >= lr_asym_max or abs(f50["stifle_L_deg"] - f50["stifle_R_deg"]) >= lr_asym_max:
        failures.append(
            f"f050 gallop crouch L/R joint asymmetry: elbow={f50['elbow_L_deg']}/{f50['elbow_R_deg']} "
            f"stifle={f50['stifle_L_deg']}/{f50['stifle_R_deg']}"
        )
    if (
        f50["elbow_L_deg"] - f01["elbow_L_deg"] < el_flex_min
        or f50["elbow_helper_L_cm"] <= el_helper_min_cm
        or f50["elbow_helper_R_cm"] <= el_helper_min_cm
    ):
        failures.append(
            f"f050 elbow flexion/helper inactive: d_bend={f50['elbow_L_deg'] - f01['elbow_L_deg']:.1f}deg "
            f"helper L/R={f50['elbow_helper_L_cm']}/{f50['elbow_helper_R_cm']}cm (min {el_helper_min_cm:.2f}cm)"
        )
    if (
        f50["stifle_L_deg"] - f01["stifle_L_deg"] < st_flex_min
        or f50["stifle_helper_L_cm"] <= st_helper_min_cm
        or f50["stifle_helper_R_cm"] <= st_helper_min_cm
    ):
        failures.append(
            f"f050 stifle flexion/helper inactive: d_bend={f50['stifle_L_deg'] - f01['stifle_L_deg']:.1f}deg "
            f"helper L/R={f50['stifle_helper_L_cm']}/{f50['stifle_helper_R_cm']}cm (min {st_helper_min_cm:.2f}cm)"
        )
    if stance == "digitigrade" and (
        f50["hock_L_deg"] - f01["hock_L_deg"] < hk_flex_min
        or f50["hock_helper_L_cm"] <= hk_helper_min_cm
        or f50["hock_helper_R_cm"] <= hk_helper_min_cm
    ):
        failures.append(
            f"f050 digitigrade hock flexion/helper inactive: d_bend={f50['hock_L_deg'] - f01['hock_L_deg']:.1f}deg "
            f"helper L/R={f50['hock_helper_L_cm']}/{f50['hock_helper_R_cm']}cm (min {hk_helper_min_cm:.2f}cm)"
        )
    if tail_segs > 0 and f78["tail_tip_disp_cm"] < tail_min_cm:
        failures.append(f"f078 tail whip tip displacement too small: {f78['tail_tip_disp_cm']}cm < {tail_min_cm:.2f}cm")
    if has_jaw and f110["jaw_delta_deg"] < jaw_min:
        failures.append(f"f110 jaw opening delta too small: {f110['jaw_delta_deg']}deg < {jaw_min}deg")
    if has_ears and (f110["ear_L_delta_deg"] < ear_min or f110["ear_R_delta_deg"] < ear_min):
        failures.append(f"f110 ear rotation too small: L={f110['ear_L_delta_deg']} R={f110['ear_R_delta_deg']}deg")

    metrics["pass"] = len(failures) == 0
    metrics["checks"] = {"failures": failures, "status": "PASS" if not failures else "FAIL"}
    if metrics_out:
        out_p = Path(metrics_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(metrics, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(f"GATE3A_ROM_METRICS={out_p}", flush=True)

    print(f"GATE3A_ROM_AUDIT={metrics['checks']['status']}", flush=True)
    if strict and failures:
        print("Gate-3A Quadruped ROM audit FAILED:\n  - " + "\n  - ".join(failures), file=sys.stderr, flush=True)
        raise SystemExit(1)
    return metrics


def main() -> None:
    rc.check_blender_version()
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(
        description="BYORig — Stage 5 Hybrid Rigify Quadruped Rig Builder & Gate-3A ROM Auditor"
    )
    ap.add_argument("--rig-spec", default="", help="Quadruped RigSpec JSON (configs/landmarks/quadruped_*.json)")
    ap.add_argument("--rig-profile", default="", help="Optional RigProfile JSON (derives armature/mesh prefix and metadata in --audit-rom-only)")
    ap.add_argument("--blend-in", default="", help="Optional input .blend (quadruped cage/mesh to skin, or rigged .blend for --audit-rom-only)")
    ap.add_argument("--blend-out", default="", help="Output rigged .blend path")
    ap.add_argument("--glb-out", default="", help="Optional output game-ready .glb path (pure DEF-* skeleton)")
    ap.add_argument(
        "--bundle-animations",
        action="store_true",
        help="Bundle rig animations (e.g. ROM_Test / creature clips) into --glb-out (for verify_glbs.py --allow-animations)",
    )
    ap.add_argument("--profile-out", default="", help="Optional output path for dynamically extracted RigProfile JSON")
    ap.add_argument("--plugin", action="append", default=[], help="Optional RigPlugin .py path registering custom SkinningStrategy / Gate3AContract")
    ap.add_argument("--skinning", default=None, help="SkinningStrategy name (`auto_heat`, `surface_transfer`, `rigid_bone`, plugin key), `none`, or per-mesh rules JSON (overrides RigSpec `skinning`)")
    ap.add_argument("--gate3a-contract", default="quadruped", help="Gate3AContract preset name (default: quadruped) or registered --plugin contract")
    ap.add_argument("--rom-test", action="store_true", help="Build 120f ROM_Test action and run Gate-3A quadruped audit")
    ap.add_argument(
        "--audit-rom-only",
        action="store_true",
        help="Open existing rigged --blend-in and run Gate-3A quadruped audit (optionally refreshing RigProfile via --profile-out)",
    )
    ap.add_argument("--armature-name", default="", help="Armature object name (used with --audit-rom-only)")
    ap.add_argument("--mesh-prefix", default="", help="Optional skinned mesh prefix filter")
    ap.add_argument("--no-auto-bind", action="store_true", help="Skip automatic mesh skinning when --blend-in has meshes")
    ap.add_argument("--rom-metrics-out", default="", help="Optional output path for Gate-3A ROM metrics JSON")
    args = ap.parse_args(argv)

    registry = rc.create_default_rig_registry(plugins=args.plugin)

    if args.audit_rom_only:
        if not args.blend_in:
            ap.error("--audit-rom-only requires --blend-in")
        spec_for_audit = topo_mod.load_quadruped_spec(args.rig_spec) if args.rig_spec else None
        if spec_for_audit is not None:
            rc.resolve_quadruped_rig_mechanics(spec_for_audit.get("rig_mechanics"), source=str(args.rig_spec))
        audit_ctx = rc.resolve_audit_rom_context(
            default_archetype="quadruped",
            rig_profile_path=args.rig_profile or None,
            rig_spec=spec_for_audit,
            armature_name=args.armature_name,
            mesh_prefix=args.mesh_prefix,
        )
        if audit_ctx["archetype"] != "quadruped":
            raise ValueError(
                f"rig_quadruped_core.py --audit-rom-only requires archetype='quadruped', got {audit_ctx['archetype']!r}; "
                "use rig_biped_core.py for bipeds."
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
        audit_quadruped_rom_gate3a(
            arm_obj,
            mesh_prefix=audit_mesh_prefix,
            require_meshes=bool(args.mesh_prefix or has_bound_meshes),
            metrics_out=args.rom_metrics_out or None,
            strict=True,
            contract=args.gate3a_contract,
            registry=registry,
        )
        if args.profile_out:
            stance_val = audit_ctx["stance"]
            if stance_val is None and arm_obj.get("byorig_stance") is not None:
                stance_val = str(arm_obj["byorig_stance"])
            tail_segs = audit_ctx["tail_segments"]
            if tail_segs is None and arm_obj.get("byorig_tail_segments") is not None:
                tail_segs = int(arm_obj["byorig_tail_segments"])
            desc = (
                f"Auto-emitted BYORig Hybrid Rigify quadruped RigProfile "
                f"(stance={stance_val}, tail_segments={tail_segs})."
                if stance_val is not None and tail_segs is not None
                else ""
            )
            prof = rc.extract_armature_rig_profile(
                arm_obj,
                name=Path(args.profile_out).stem,
                archetype=audit_ctx["archetype"],
                character_mesh_prefix=audit_ctx["mesh_prefix"],
                export_names=audit_ctx["export_names"],
                stance=stance_val,
                tail_segments=tail_segs,
                description=desc,
            )
            rc.write_rig_profile(prof, args.profile_out)
            print(f"EMITTED_RIG_PROFILE={args.profile_out}", flush=True)
        print("BYORIG_QUADRUPED_BUILD=OK", flush=True)
        return

    if not args.rig_spec or not args.blend_out:
        ap.error("--rig-spec and --blend-out are required unless --audit-rom-only is set")
    if Path(args.blend_out).suffix.lower() != ".blend":
        raise ValueError(f"--blend-out must end with .blend, got {Path(args.blend_out).suffix!r}")
    if args.glb_out and Path(args.glb_out).suffix.lower() != ".glb":
        raise ValueError(f"--glb-out must end with .glb, got {Path(args.glb_out).suffix!r}")

    spec = topo_mod.load_quadruped_spec(args.rig_spec)
    rc.resolve_quadruped_rig_mechanics(spec.get("rig_mechanics"), source=str(args.rig_spec))
    if args.blend_in:
        bpy.ops.wm.open_mainfile(filepath=args.blend_in)
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)

    mesh_prefix = args.mesh_prefix or spec.get("character_mesh_prefix", "")
    scene_meshes = [
        o for o in bpy.data.objects
        if o.type == "MESH" and not o.hide_render and (not mesh_prefix or o.name.startswith(mesh_prefix))
    ]

    rig, _ = build_hybrid_quadruped_rig(spec)
    bound_n = 0
    cli_skin = args.skinning.strip() if args.skinning is not None else None
    if scene_meshes and not args.no_auto_bind and (cli_skin is None or cli_skin.lower() != "none"):
        skin_spec = rc.resolve_skinning_arg(cli_skin) if cli_skin is not None else (spec.get("skinning") or "auto_heat")
        bound_n = bind_meshes_to_quadruped_rig(rig, scene_meshes, skinning_spec=skin_spec, spec=spec, registry=registry)
        print(f"[QUAD-SKIN] Bound {bound_n} mesh(es) via {skin_spec!r} with Pure-LBS enforcement", flush=True)

    if args.rom_test or args.rom_metrics_out:
        build_quadruped_rom_action(rig, spec)
        audit_quadruped_rom_gate3a(
            rig,
            mesh_prefix=mesh_prefix if (args.mesh_prefix or bound_n > 0) else "",
            require_meshes=bool(args.mesh_prefix or bound_n > 0),
            metrics_out=args.rom_metrics_out or None,
            strict=True,
            contract=args.gate3a_contract,
            registry=registry,
        )
        bpy.context.scene.frame_set(ROM_TEST_FRAME_START)

    if args.profile_out:
        prof = rc.extract_armature_rig_profile(
            rig,
            name=Path(args.profile_out).stem,
            archetype="quadruped",
            character_mesh_prefix=mesh_prefix,
            export_names=spec.get("export_names"),
            stance=spec["stance"],
            tail_segments=spec["tail_segments"],
            description=(
                f"Auto-emitted BYORig Hybrid Rigify quadruped RigProfile "
                f"(stance={spec['stance']}, tail_segments={spec['tail_segments']})."
            ),
        )
        rc.write_rig_profile(prof, args.profile_out)
        print(f"EMITTED_RIG_PROFILE={args.profile_out}", flush=True)

    if args.glb_out:
        export_meshes = [
            o for o in bpy.data.objects
            if o.type == "MESH" and not o.hide_render
            and any(m.type == "ARMATURE" and m.object == rig for m in o.modifiers)
        ]
        if not export_meshes:
            raise RuntimeError("--glb-out requested but no skinned meshes are bound to the quadruped rig.")
        rc.export_rigged_model_glb(rig, export_meshes, args.glb_out, export_animations=args.bundle_animations)

    out_p = Path(args.blend_out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out_p))
    print(f"SAVED_RIG_BLEND={out_p}", flush=True)
    print("BYORIG_QUADRUPED_BUILD=OK", flush=True)


if __name__ == "__main__":
    main()
