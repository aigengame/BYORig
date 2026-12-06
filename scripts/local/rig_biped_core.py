#!/usr/bin/env python3
"""BYORig — Stage 5 Biped Dual-Layer Rig Archetype (`rig_biped_core.py`).

Landmark-driven 64-bone Pure-`DEF-*` + `CTRL/MCH` Weapon-Driven IK Rig Builder for Blender 5.2 LTS+:
  1. Clavicle Auto-Follow (`MCH-clavicle_auto` -> `DEF-clavicle.L/R`)
  2. Upper-Arm Reverse Twist Isolation (`DEF-upper_arm_twist.01.L/R` child of `DEF-clavicle`)
  3. Forearm 0% Elbow Twist + 2-Segment `Swing and Y Twist` Drivers (0.45 / 0.85)
  4. Local Push Helper Bones (`DEF-shoulder_helper.L/R` & `DEF-elbow_helper.L/R`)
  5. Optional Weapon Spine Root (`DEF-weapon_root` child of `DEF-spine.001`) + Weapon-Driven IK Rail (`CTRL-weapon`, `MCH-grip.L/R`)
  6. Procedural 30-finger bone generator (zero external .blend dependency) OR optional external donor reader
  7. Auto-emits BYOMocap-compatible `rig_profile.json` + optional 120-frame `ROM_Test` action!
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

import rig_contract as rc  # noqa: E402


def check_blender_version() -> None:
    if bpy.app.version < (5, 2, 0):
        raise RuntimeError(
            f"BYORig requires Blender 5.2 LTS+ (verified on 5.2.1 LTS), got {bpy.app.version_string}."
        )


def mir_x(v: Vector, sgn: float) -> Vector:
    return Vector((v.x * sgn, v.y, v.z))


def add_edit_bone(ebones, name: str, head: Vector, tail: Vector, parent_name: str | None = None, use_deform: bool = True, roll: float = 0.0, connected: bool = False):
    eb = ebones.new(name)
    eb.head = head.copy()
    eb.tail = tail.copy()
    if (eb.tail - eb.head).length < 1e-4:
        eb.tail = eb.head + Vector((0.0, 0.0, 0.05))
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
    """Generate clean anatomical 30-finger DEF bone transforms (15/hand) purely from wrist/elbow landmarks."""
    data_bones: dict = {}
    finger_layout = [
        # (name, palm_fwd, palm_lat, palm_up, seg_lengths)
        ("thumb",  0.032, -0.022,  0.024, (0.034, 0.028, 0.024)),
        ("index",  0.088, -0.008,  0.026, (0.036, 0.024, 0.020)),
        ("middle", 0.092, -0.004,  0.008, (0.040, 0.026, 0.021)),
        ("ring",   0.088,  0.000, -0.010, (0.036, 0.024, 0.020)),
        ("pinky",  0.080,  0.005, -0.026, (0.030, 0.020, 0.017)),
    ]
    for side, sgn in (("L", +1.0), ("R", -1.0)):
        E = mir_x(elbow_l, sgn)
        W = mir_x(wrist_l, sgn)
        fwd = (W - E).normalized()
        up = Vector((0.0, 0.0, 1.0))
        lat = fwd.cross(up)
        if lat.length < 1e-4:
            lat = Vector((sgn, 0.0, 0.0))
        lat.normalize()
        # Ensure lat points toward dorsal/outer side cleanly
        if lat.dot(Vector((sgn, 0.0, 0.0))) < 0:
            lat = -lat
        palm_up = lat.cross(fwd).normalized()
        if palm_up.z < 0:
            palm_up = -palm_up

        for fn, pf, pl, pu, lens in finger_layout:
            f_dir = (fwd + (palm_up * 0.35 - lat * 0.25 if fn == "thumb" else Vector((0, 0, 0)))).normalized()
            cur = W + fwd * (pf * hand_scale) + lat * (pl * hand_scale) + palm_up * (pu * hand_scale)
            z_ax = (-lat if fn != "thumb" else (palm_up - lat).normalized()).normalized()
            for seg_i, slen in enumerate(lens, start=1):
                nxt = cur + f_dir * (slen * hand_scale)
                def_nm = f"DEF-{fn}.0{seg_i}.{side}"
                par_nm = f"DEF-hand.{side}" if seg_i == 1 else f"DEF-{fn}.0{seg_i - 1}.{side}"
                data_bones[def_nm] = {
                    "head": cur.copy(),
                    "tail": nxt.copy(),
                    "z_axis": z_ax.copy(),
                    "parent": par_nm,
                    "side": side,
                }
                cur = nxt
    return data_bones


def read_finger_bones_from_arp_donor(donor_blend: str | Path, wrist_l: Vector, donor_wrist_l: Vector) -> dict:
    """Optional bridge: read exact 30 ARP finger bone rest transforms from a legacy donor `.blend`."""
    data_bones: dict = {}
    dl = wrist_l - donor_wrist_l
    dr = Vector((-dl.x, dl.y, dl.z))

    with bpy.data.libraries.load(str(donor_blend), link=False) as (df, dt):
        dt.armatures = list(df.armatures)

    src_arm_data = next((a for a in dt.armatures if a is not None), None)
    if src_arm_data is None:
        raise RuntimeError(f"Could not load donor armature from {donor_blend}")

    for side_low, side_up in (("l", "L"), ("r", "R")):
        shift = dl if side_up == "L" else dr
        for fn in ("thumb", "index", "middle", "ring", "pinky"):
            for seg_i, src_nm in ((1, f"{fn}1.{side_low}"), (2, f"c_{fn}2.{side_low}"), (3, f"c_{fn}3.{side_low}")):
                b = src_arm_data.bones.get(src_nm)
                if b is None:
                    continue
                def_nm = f"DEF-{fn}.0{seg_i}.{side_up}"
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
    if len(data_bones) != 30:
        raise RuntimeError(f"Expected 30 donor finger bones, got {len(data_bones)}")
    return data_bones


def build_dual_layer_biped_armature(spec: dict, finger_bones: dict | None = None):
    """Build landmark-driven Dual-Layer Biped Armature (`DEF-*` pure tree + `CTRL/MCH` control/IK layer)."""
    lm = {k: Vector(v) for k, v in spec["landmarks"].items()}
    ws = spec.get("weapon_spec", {})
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
    if finger_bones is None:
        finger_bones = build_procedural_finger_bones(wrist_l, elbow_l, hand_scale=float(spec.get("hand_scale", 1.0)))

    arm_data = bpy.data.armatures.new(arm_data_name)
    arm_obj = bpy.data.objects.new(arm_name, arm_data)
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

    if weapon_enabled:
        w_parent = ws.get("parent_bone", "DEF-spine.001")
        w_bone = ws.get("weapon_bone", "DEF-weapon_root")
        w_head = Vector(ws.get("rest_head", [-0.26, -0.25, 1.00]))
        w_tail = Vector(ws.get("rest_tail", [-0.26, -0.55, 1.05]))
        add_edit_bone(eb, w_bone, w_head, w_tail, w_parent, True)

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
        H_T = W + (W - E).normalized() * 0.12
        elbow_vec = E - S.lerp(W, 0.5)
        elbow_out = elbow_vec.normalized() if elbow_vec.length > 1e-5 else Vector((0.0, 1.0, 0.0))

        b_cl = add_edit_bone(eb, f"DEF-clavicle.{side}", CL_H, S, "DEF-spine.003", True)
        align_bone_z_axis(b_cl, Vector((0.0, 0.0, 1.0)))

        b_shh = add_edit_bone(eb, f"DEF-shoulder_helper.{side}", S, S.lerp(E, 0.35), f"DEF-clavicle.{side}", True)
        align_bone_z_axis(b_shh, elbow_out)

        b_ut1 = add_edit_bone(eb, f"DEF-upper_arm_twist.01.{side}", S, S.lerp(E, 0.50), f"DEF-clavicle.{side}", True)
        align_bone_z_axis(b_ut1, elbow_out)

        b_ua = add_edit_bone(eb, f"DEF-upper_arm.{side}", S, E, f"DEF-clavicle.{side}", True)
        align_bone_z_axis(b_ua, elbow_out)

        b_fa = add_edit_bone(eb, f"DEF-forearm.{side}", E, W, f"DEF-upper_arm.{side}", True)
        align_bone_z_axis(b_fa, elbow_out)

        eh_h = E + elbow_out * 0.032
        b_eh = add_edit_bone(eb, f"DEF-elbow_helper.{side}", eh_h, eh_h + elbow_out * 0.045, f"DEF-forearm.{side}", True)
        align_bone_z_axis(b_eh, Vector((0.0, 0.0, 1.0)))

        b_ft1 = add_edit_bone(eb, f"DEF-forearm_twist.01.{side}", E.lerp(W, 0.33), E.lerp(W, 0.67), f"DEF-forearm.{side}", True)
        align_bone_z_axis(b_ft1, elbow_out)
        b_ft2 = add_edit_bone(eb, f"DEF-forearm_twist.02.{side}", E.lerp(W, 0.67), W, f"DEF-forearm.{side}", True)
        align_bone_z_axis(b_ft2, elbow_out)

        b_hd = add_edit_bone(eb, f"DEF-hand.{side}", W, H_T, f"DEF-forearm.{side}", True)
        align_bone_z_axis(b_hd, elbow_out)

    for fn in sorted(finger_bones.keys()):
        fb = finger_bones[fn]
        ef = add_edit_bone(eb, fn, fb["head"], fb["tail"], fb["parent"], True)
        ef.align_roll(fb["z_axis"])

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
        w_bone = ws.get("weapon_bone", "DEF-weapon_root")
        grip_l_off = float(ws.get("grip_l_rest_offset_y", 0.28))
        add_edit_bone(eb, "CTRL-weapon", eb[w_bone].head, eb[w_bone].tail, "CTRL-root", False)
        w_ctr = eb["CTRL-weapon"].head
        w_ax = (eb["CTRL-weapon"].tail - eb["CTRL-weapon"].head).normalized()
        add_edit_bone(eb, "MCH-grip.R", w_ctr, w_ctr + w_ax * 0.12, "CTRL-weapon", False)
        add_edit_bone(eb, "MCH-grip.L", w_ctr + w_ax * grip_l_off, w_ctr + w_ax * (grip_l_off + 0.12), "CTRL-weapon", False)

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
        pole_p = dfa.head + Vector((0.08 * sgn, +0.42, -0.05))
        add_edit_bone(eb, f"CTRL-elbow_pole.{side}", pole_p, pole_p + Vector((0.0, +0.08, 0.0)), "CTRL-spine.001", False)

    for fn in sorted(finger_bones.keys()):
        fb = finger_bones[fn]
        cf = add_edit_bone(eb, fn.replace("DEF-", "CTRL-", 1), fb["head"], fb["tail"], fb["parent"].replace("DEF-", "CTRL-", 1), False)
        cf.align_roll(fb["z_axis"])

    bpy.ops.object.mode_set(mode="OBJECT")
    verify_res = rc.verify_pure_def_tree(arm_obj)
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
        copy_transforms(ws.get("weapon_bone", "DEF-weapon_root"), "CTRL-weapon")
        for side in ("L", "R"):
            c_lim = pb[f"MCH-grip.{side}"].constraints.new("LIMIT_LOCATION")
            c_lim.use_min_x = c_lim.use_max_x = True
            c_lim.min_x = c_lim.max_x = 0.0
            c_lim.use_min_z = c_lim.use_max_z = True
            c_lim.min_z = c_lim.max_z = 0.0
            c_lim.use_min_y = c_lim.use_max_y = True
            c_lim.min_y = -0.95
            c_lim.max_y = +0.95
            c_lim.owner_space = "LOCAL"
            c_co = pb[f"CTRL-hand_IK.{side}"].constraints.new("CHILD_OF")
            c_co.name = "WeaponGripAttach"
            c_co.target = arm_obj
            c_co.subtarget = f"MCH-grip.{side}"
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
        c_ik.pole_angle = math.radians(90.0)
        c_ik.chain_count = 2
        c_ik.influence = 0.0

        # Mechanism 1: Clavicle Auto-Follow
        c_cl = pb[f"MCH-clavicle_auto.{side}"].constraints.new("COPY_ROTATION")
        c_cl.name = "ClavicleAutoFollow"
        c_cl.target = arm_obj
        c_cl.subtarget = f"MCH-arm_dir.{side}"
        c_cl.mix_mode = "REPLACE"
        c_cl.target_space = "WORLD"
        c_cl.owner_space = "WORLD"
        c_cl.influence = 0.36
        c_clim = pb[f"MCH-clavicle_auto.{side}"].constraints.new("LIMIT_ROTATION")
        c_clim.owner_space = "LOCAL"
        c_clim.use_limit_y = True
        c_clim.min_y = 0.0
        c_clim.max_y = 0.0
        c_clim.use_limit_x = True
        c_clim.use_limit_z = True
        c_clim.min_x = math.radians(-6.0)
        c_clim.max_x = math.radians(42.0)
        if side == "L":
            c_clim.min_z = math.radians(-26.0)
            c_clim.max_z = math.radians(14.0)
        else:
            c_clim.min_z = math.radians(-14.0)
            c_clim.max_z = math.radians(26.0)

        # Mechanism 2: Upper-Arm Reverse Twist Isolation
        c_loc = pb[f"DEF-upper_arm_twist.01.{side}"].constraints.new("COPY_LOCATION")
        c_loc.target = arm_obj
        c_loc.subtarget = f"DEF-upper_arm.{side}"
        c_dt = pb[f"DEF-upper_arm_twist.01.{side}"].constraints.new("DAMPED_TRACK")
        c_dt.target = arm_obj
        c_dt.subtarget = f"DEF-forearm.{side}"
        c_dt.track_axis = "TRACK_Y"

        # Mechanism 3: Forearm 2-Segment Swing & Y Twist Drivers
        for seg_idx, factor in (("01", 0.45), ("02", 0.85)):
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
        c_sh_rot.influence = 0.50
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
        drv.expression = f"{sgn_s} * max(0.0, min(1.0, (abs(clx) - 0.28) / 0.42)) * 0.012"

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
        drv.expression = "max(0.0, min(1.0, (abs(el) - 0.85) / 1.45)) * 0.015"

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
    scene.render.fps = 60
    scene.frame_start = 1
    scene.frame_end = 120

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

    for fr in range(1, 121):
        scene.frame_set(fr)
        for bn in ctrl_bones:
            pb[bn].rotation_euler = (0.0, 0.0, 0.0)
        bpy.context.view_layer.update()

        if fr <= 30:
            k = ss((fr - 1) / 29.0)
            for side, sgn in (("L", +1.0), ("R", -1.0)):
                R_d = Matrix.Rotation(math.radians(-sgn * 105.0 * k), 3, "Y")
                set_world_rot_local(pb[f"CTRL-upper_arm.{side}"], R_d)
        elif fr <= 60:
            k = ss((fr - 30) / 30.0)
            k_stag = ss((fr - 46) / 14.0) if fr > 46 else 0.0
            for side, sgn in (("L", +1.0), ("R", -1.0)):
                base_up = 105.0 * (1.0 - k) + 34.0 * k
                ang_up = base_up + (11.0 * k_stag if side == "L" else -11.0 * k_stag)
                ang_fw = 76.0 * k + (2.0 * k_stag if side == "L" else -2.0 * k_stag)
                elb_fl = -55.0 * k
                R_d = Matrix.Rotation(math.radians(-sgn * ang_fw), 3, "Z") @ Matrix.Rotation(math.radians(-sgn * ang_up), 3, "Y")
                set_world_rot_local(pb[f"CTRL-upper_arm.{side}"], R_d)
                pb[f"CTRL-forearm.{side}"].rotation_euler = Euler((math.radians(elb_fl), 0.0, 0.0), "XYZ")
        elif fr <= 90:
            k = ss((fr - 60) / 30.0)
            for side, sgn in (("L", +1.0), ("R", -1.0)):
                start_up = 45.0 if side == "L" else 23.0
                start_fw = 78.0 if side == "L" else 74.0
                ang_up = start_up * (1.0 - k) + 18.0 * k
                ang_fw = start_fw * (1.0 - k) + 12.0 * k
                R_d = Matrix.Rotation(math.radians(-sgn * ang_fw), 3, "Z") @ Matrix.Rotation(math.radians(-sgn * ang_up), 3, "Y")
                set_world_rot_local(pb[f"CTRL-upper_arm.{side}"], R_d)
                elb_flex = -55.0 * (1.0 - k) - 125.0 * k
                pb[f"CTRL-forearm.{side}"].rotation_euler = Euler((math.radians(elb_flex), 0.0, 0.0), "XYZ")
        else:
            k1 = ss((fr - 90) / 15.0) if fr <= 105 else 1.0
            k2 = ss((fr - 105) / 15.0) if fr > 105 else 0.0
            tw_deg = 90.0 * k1 - 180.0 * k2
            for side, sgn in (("L", +1.0), ("R", -1.0)):
                R_d = Matrix.Rotation(math.radians(-sgn * 28.0), 3, "Z") @ Matrix.Rotation(math.radians(-sgn * 18.0), 3, "Y")
                set_world_rot_local(pb[f"CTRL-upper_arm.{side}"], R_d)
                pb[f"CTRL-forearm.{side}"].rotation_euler = Euler((math.radians(-75.0), 0.0, 0.0), "XYZ")
                pb[f"CTRL-hand.{side}"].rotation_euler = Euler((0.0, math.radians(tw_deg * sgn), 0.0), "XYZ")

        for bn in ctrl_bones:
            pb[bn].keyframe_insert(data_path="rotation_euler", frame=fr)

    print("[GATE3A-ROM] Built 120-frame ROM_Test stress action!", flush=True)
    return act


def audit_rom_gate3a(
    arm_obj,
    mesh_prefix: str = "",
    metrics_out: str | Path | None = None,
    strict: bool = True,
) -> dict:
    """Run quantitative Gate-3A Pure-LBS & 4-Mechanism ROM audit on a biped armature."""
    scene = bpy.context.scene
    mw = arm_obj.matrix_world
    pb = arm_obj.pose.bones

    if not arm_obj.animation_data or arm_obj.animation_data.action is None or arm_obj.animation_data.action.name != "ROM_Test":
        rom_act = bpy.data.actions.get("ROM_Test") or build_rom_test_action(arm_obj)
        if not arm_obj.animation_data:
            arm_obj.animation_data_create()
        arm_obj.animation_data.use_nla = False
        arm_obj.animation_data.action = rom_act

    metrics: dict = {
        "gate": "Gate-3A_ROM",
        "armature": arm_obj.name,
        "preserve_volume_all_off": True,
        "max_influences_all_le_4": True,
        "def_bone_count": sum(1 for b in arm_obj.data.bones if b.use_deform),
        "audited_meshes": 0,
        "frames": {},
        "checks": {},
    }

    def_names = {b.name for b in arm_obj.data.bones if b.use_deform}
    for o in bpy.data.objects:
        if o.type != "MESH" or o.hide_render:
            continue
        if mesh_prefix and not o.name.startswith(mesh_prefix):
            continue
        has_arm = any(m.type == "ARMATURE" and m.object == arm_obj for m in o.modifiers)
        if not has_arm:
            continue
        metrics["audited_meshes"] += 1
        for m in o.modifiers:
            if m.type == "ARMATURE" and m.use_deform_preserve_volume:
                metrics["preserve_volume_all_off"] = False
        deform_vg_idxs = {vg.index for vg in o.vertex_groups if vg.name in def_names}
        mx = max(
            (sum(1 for g in v.groups if g.group in deform_vg_idxs and g.weight > 1e-4) for v in o.data.vertices),
            default=0,
        )
        if mx > 4:
            metrics["max_influences_all_le_4"] = False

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

    milestones = [
        (10, "RAISE_f10"),
        (29, "OVERHEAD_f29"),
        (40, "TPOSE_f40"),
        (55, "CHEST_HUG_f55"),
        (90, "ELBOW_135"),
        (105, "TWIST_+90"),
        (120, "TWIST_-90"),
    ]
    failures: list[str] = []
    if mesh_prefix and metrics["audited_meshes"] == 0:
        failures.append(f"No rigged meshes matched mesh_prefix={mesh_prefix!r}")

    for fr, lbl in milestones:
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
        sh_push_l = pb["DEF-shoulder_helper.L"].location.x * 100.0
        sh_push_r = -pb["DEF-shoulder_helper.R"].location.x * 100.0
        eh_push_l = pb["DEF-elbow_helper.L"].location.y * 100.0
        eh_push_r = pb["DEF-elbow_helper.R"].location.y * 100.0
        u_v = ((mw @ pb["DEF-upper_arm.L"].tail) - (mw @ pb["DEF-upper_arm.L"].head)).normalized()
        f_v = ((mw @ pb["DEF-forearm.L"].tail) - (mw @ pb["DEF-forearm.L"].head)).normalized()
        elb_deg = math.degrees(u_v.angle(f_v))
        h_l = mw @ pb["DEF-hand.L"].tail
        h_r = mw @ pb["DEF-hand.R"].tail
        hand_gap_cm = (h_l - h_r).length * 100.0
        dz_cm = abs(h_l.z - h_r.z) * 100.0

        if fr in (10, 29, 40):
            if abs(cl_deg - cr_deg) >= 0.25:
                failures.append(f"f{fr} clavicle L/R asymmetry: {cl_deg:.2f} vs {cr_deg:.2f} deg")
            if dz_cm >= 0.25:
                failures.append(f"f{fr} hand height L/R asymmetry: dZ={dz_cm:.2f} cm")
        if abs(elb_tw_l) >= 0.5 or abs(elb_tw_r) >= 0.5:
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

    f29 = metrics["frames"]["f029_OVERHEAD_f29"]
    f90 = metrics["frames"]["f090_ELBOW_135"]
    f105 = metrics["frames"]["f105_TWIST_+90"]
    f120 = metrics["frames"]["f120_TWIST_-90"]
    if (
        f29["clavicle_L_deg"] < 15.0
        or f29["clavicle_R_deg"] < 15.0
        or f29["shoulder_helper_push_cm"] <= 0.1
        or f29["shoulder_helper_push_R_cm"] <= 0.1
    ):
        failures.append("Overhead mechanism inactive (clavicle auto-follow or shoulder helper push missing on L/R)")
    if f90["elbow_helper_push_cm"] <= 0.5 or f90["elbow_helper_push_R_cm"] <= 0.5:
        failures.append(f"Elbow helper push too small at f90: L={f90['elbow_helper_push_cm']} R={f90['elbow_helper_push_R_cm']} cm")
    if abs(f105["forearm_twist_01_deg"] - 40.5) > 1.0 or abs(f105["forearm_twist_02_deg"] - 76.5) > 1.0:
        failures.append(f"f105 +90 twist split mismatch (L): {f105['forearm_twist_01_deg']}/{f105['forearm_twist_02_deg']}")
    if abs(f105["forearm_twist_01_R_deg"] + 40.5) > 1.0 or abs(f105["forearm_twist_02_R_deg"] + 76.5) > 1.0:
        failures.append(f"f105 mirrored twist split mismatch (R): {f105['forearm_twist_01_R_deg']}/{f105['forearm_twist_02_R_deg']}")
    if abs(f120["forearm_twist_01_deg"] + 40.5) > 1.0 or abs(f120["forearm_twist_02_deg"] + 76.5) > 1.0:
        failures.append(f"f120 -90 twist split mismatch (L): {f120['forearm_twist_01_deg']}/{f120['forearm_twist_02_deg']}")
    if abs(f120["forearm_twist_01_R_deg"] - 40.5) > 1.0 or abs(f120["forearm_twist_02_R_deg"] - 76.5) > 1.0:
        failures.append(f"f120 mirrored twist split mismatch (R): {f120['forearm_twist_01_R_deg']}/{f120['forearm_twist_02_R_deg']}")
    # Mechanism 2: Upper-arm twist isolation check — DEF-upper_arm_twist.01 tracks forearm via DAMPED_TRACK
    if abs(f29["upper_arm_twist_L_deg"]) >= 15.0 or abs(f29["upper_arm_twist_R_deg"]) >= 15.0:
        failures.append(
            f"f29 upper-arm reverse-twist isolation drifted: L={f29['upper_arm_twist_L_deg']} R={f29['upper_arm_twist_R_deg']} deg"
        )
    if not metrics["preserve_volume_all_off"]:
        failures.append("Preserve Volume must be OFF on all armature modifiers (Pure-LBS required)")
    if not metrics["max_influences_all_le_4"]:
        failures.append("Vertex weight influences exceeded 4 on at least one skinned mesh")

    metrics["checks"] = {"failures": failures, "status": "PASS" if not failures else "FAIL"}
    if metrics_out:
        out_p = Path(metrics_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
        print(f"GATE3A_ROM_METRICS={out_p}", flush=True)

    if strict and failures:
        raise AssertionError("Gate-3A ROM audit FAILED:\n  - " + "\n  - ".join(failures))
    print(f"GATE3A_ROM_AUDIT={metrics['checks']['status']}", flush=True)
    return metrics


def main() -> None:
    check_blender_version()
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description="BYORig — Stage 5 Landmark-Driven Biped Rig Builder & Gate-3A ROM Auditor")
    ap.add_argument("--landmarks", default="", help="JSON landmark & rig spec (configs/landmarks/*.json)")
    ap.add_argument("--blend-in", default="", help="Optional input .blend (meshes to rig, or existing rigged .blend with --audit-rom-only)")
    ap.add_argument("--blend-out", default="", help="Output rigged .blend path")
    ap.add_argument("--profile-out", default="", help="Optional output path for auto-emitted BYOMocap rig_profile.json")
    ap.add_argument("--finger-donor-blend", default="", help="Optional legacy ARP .blend donor for 30 finger bones")
    ap.add_argument("--donor-wrist-l", default="0.490,0.020,0.922", help="Donor left wrist rest coords x,y,z")
    ap.add_argument("--rom-test", action="store_true", help="Build 120f ROM_Test action and run Gate-3A deformation audit")
    ap.add_argument("--audit-rom-only", action="store_true", help="Open existing rigged --blend-in and run Gate-3A ROM audit only")
    ap.add_argument("--armature-name", default="", help="Armature object name (used with --audit-rom-only)")
    ap.add_argument("--mesh-prefix", default="", help="Optional skinned mesh prefix filter for Gate-3A Pure-LBS audit")
    ap.add_argument("--rom-metrics-out", default="", help="Optional output path for Gate-3A ROM metrics JSON")
    args = ap.parse_args(argv)

    if args.audit_rom_only:
        if not args.blend_in:
            ap.error("--audit-rom-only requires --blend-in")
        bpy.ops.wm.open_mainfile(filepath=args.blend_in)
        arm_obj = (
            bpy.data.objects.get(args.armature_name)
            if args.armature_name
            else next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
        )
        if arm_obj is None:
            raise RuntimeError(f"No armature found in {args.blend_in}")
        audit_rom_gate3a(arm_obj, mesh_prefix=args.mesh_prefix, metrics_out=args.rom_metrics_out or None, strict=True)
        print("BYORIG_BIPED_BUILD=OK", flush=True)
        return

    if not args.landmarks or not args.blend_out:
        ap.error("--landmarks and --blend-out are required unless --audit-rom-only is set")

    spec = json.loads(Path(args.landmarks).read_text(encoding="utf-8"))
    if args.blend_in:
        bpy.ops.wm.open_mainfile(filepath=args.blend_in)
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)

    finger_bones = None
    if args.finger_donor_blend:
        coords = [float(x) for x in args.donor_wrist_l.split(",")]
        if len(coords) != 3:
            raise ValueError(f"--donor-wrist-l requires 3 comma-separated floats, got {args.donor_wrist_l!r}")
        dw = Vector(coords)
        finger_bones = read_finger_bones_from_arp_donor(args.finger_donor_blend, Vector(spec["landmarks"]["wrist_l"]), dw)

    arm_obj = build_dual_layer_biped_armature(spec, finger_bones=finger_bones)

    if args.rom_test or args.rom_metrics_out:
        build_rom_test_action(arm_obj)
        audit_rom_gate3a(
            arm_obj,
            mesh_prefix=args.mesh_prefix or spec.get("character_mesh_prefix", ""),
            metrics_out=args.rom_metrics_out or None,
            strict=True,
        )
        bpy.context.scene.frame_set(1)

    if args.profile_out:
        prof = rc.build_byomocap_rig_profile(
            name=Path(args.profile_out).stem,
            armature_name=arm_obj.name,
            character_mesh_prefix=spec.get("character_mesh_prefix", ""),
            weapon_mesh_name=spec.get("weapon_mesh_name", ""),
            footwear_meshes=spec.get("footwear_meshes"),
            weapon_spec=spec.get("weapon_spec"),
            archetype=spec.get("archetype", "biped_weapon"),
        )
        rc.write_rig_profile(prof, args.profile_out)
        print(f"EMITTED_RIG_PROFILE={args.profile_out}", flush=True)

    out_p = Path(args.blend_out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out_p))
    print(f"SAVED_RIG_BLEND={out_p}", flush=True)
    print("BYORIG_BIPED_BUILD=OK", flush=True)


if __name__ == "__main__":
    main()
