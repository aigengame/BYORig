"""BYORig — Asset-Agnostic Rig & Export Contract Layer (`rig_contract.py`).

Defines the universal handoff contract between BYORig (geometry/rigging upstream),
BYOMocap (motion upstream), and downstream game engines (Godot 4 / Unity / Unreal):
  - Pure `DEF-*` deformation hierarchy verification (works for humanoids, quadrupeds, articulated props)
  - Pure-LBS skinning enforcement (`use_deform_preserve_volume = False`, `max_weights <= 4`)
  - Automatic `rig_profile.json` emission (100% compatible with BYOMocap `configs/rig_profiles/*.json`)
  - Decoupled glTF 2.0 exporters for BOTH rigged characters/creatures AND standalone static props/weapons.

Pure-Python contract helpers (`build_byomocap_rig_profile`, `write_rig_profile`) work without `bpy`.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

DEFAULT_PURE_LBS_MAX_WEIGHTS = 4

DEFAULT_SMPL_TO_CTRL = {
    "0": "CTRL-hips",
    "3": "CTRL-spine.001",
    "6": "CTRL-spine.002",
    "9": "CTRL-spine.003",
    "12": "CTRL-neck",
    "15": "CTRL-head",
    "1": "CTRL-thigh.L",
    "4": "CTRL-shin.L",
    "7": "CTRL-foot.L",
    "10": "CTRL-toe.L",
    "2": "CTRL-thigh.R",
    "5": "CTRL-shin.R",
    "8": "CTRL-foot.R",
    "11": "CTRL-toe.R",
    "16": "CTRL-upper_arm.L",
    "18": "CTRL-forearm.L",
    "20": "CTRL-hand.L",
    "17": "CTRL-upper_arm.R",
    "19": "CTRL-forearm.R",
    "21": "CTRL-hand.R",
}

DEFAULT_BIPED_DEF_BONES = {
    "hips": "DEF-hips",
    "chest": "DEF-spine.002",
    "upper_arm.L": "DEF-upper_arm.L",
    "forearm.L": "DEF-forearm.L",
    "hand.L": "DEF-hand.L",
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

DEFAULT_QUADRUPED_DEF_BONES = {
    "root": "DEF-root",
    "hips": "DEF-spine",
    "spine.001": "DEF-spine.001",
    "spine.002": "DEF-spine.002",
    "chest": "DEF-spine.003",
    "neck": "DEF-spine.004",
    "head": "DEF-spine.007",
    "shoulder.L": "DEF-shoulder.L",
    "upper_arm.L": "DEF-upper_arm.L",
    "forearm.L": "DEF-forearm.L",
    "hand.L": "DEF-hand.L",
    "f_toe.L": "DEF-f_toe.L",
    "shoulder.R": "DEF-shoulder.R",
    "upper_arm.R": "DEF-upper_arm.R",
    "forearm.R": "DEF-forearm.R",
    "hand.R": "DEF-hand.R",
    "f_toe.R": "DEF-f_toe.R",
    "pelvis.L": "DEF-pelvis.L",
    "thigh.L": "DEF-thigh.L",
    "shin.L": "DEF-shin.L",
    "foot.L": "DEF-foot.L",
    "r_toe.L": "DEF-r_toe.L",
    "pelvis.R": "DEF-pelvis.R",
    "thigh.R": "DEF-thigh.R",
    "shin.R": "DEF-shin.R",
    "foot.R": "DEF-foot.R",
    "r_toe.R": "DEF-r_toe.R",
}


def build_byomocap_rig_profile(
    name: str,
    armature_name: str,
    character_mesh_prefix: str = "",
    weapon_mesh_name: str = "",
    footwear_meshes: dict[str, str] | None = None,
    weapon_spec: dict | None = None,
    archetype: str = "biped_weapon",
    description: str = "",
) -> dict:
    """Build a BYOMocap-compatible `rig_profile.json` dictionary from a BYORig character spec.

    Includes an advisory `engine_contract` metadata block recording Pure-LBS invariants,
    weapon socket name, and Godot 4 import hints (additive metadata; non-breaking for BYOMocap
    and not enforced by `verify_glbs.py`).
    """
    ws = weapon_spec or {}
    weapon_enabled = ws.get("enabled")
    if weapon_enabled is None:
        weapon_enabled = archetype == "biped_weapon" or bool(weapon_mesh_name)
    weapon_bone = (ws.get("weapon_bone") or "DEF-weapon_root") if weapon_enabled else ""
    profile: dict = {
        "name": name,
        "archetype": archetype,
        "description": description or f"Auto-emitted BYORig rig profile ({archetype}) for BYOMocap handoff.",
        "armature_name": armature_name,
        "weapon_mesh_name": weapon_mesh_name if weapon_enabled else "",
        "character_mesh_prefix": character_mesh_prefix,
        "footwear_meshes": footwear_meshes or {"L": "", "R": ""},
        "ctrl_prefixes": {
            "finger_ctrl": "CTRL-",
            "finger_def": "DEF-",
        },
    }
    if weapon_enabled:
        profile["weapon_spec"] = {
            "enabled": True,
            "weapon_bone": weapon_bone,
            "parent_bone": ws.get("parent_bone") or "DEF-spine.001",
            "length_m": float(ws.get("length_m", 2.14)),
            "grip_radius_m": float(ws.get("grip_radius_m", 0.019)),
            "grip_l_rest_offset_y": float(ws.get("grip_l_rest_offset_y", 0.28)),
            "ctrl_weapon_bone": ws.get("ctrl_weapon_bone") or "CTRL-weapon",
            "mch_grip_r_bone": ws.get("mch_grip_r_bone") or "MCH-grip.R",
            "mch_grip_l_bone": ws.get("mch_grip_l_bone") or "MCH-grip.L",
        }
    else:
        profile["weapon_spec"] = {"enabled": False}
    engine_contract: dict = {
        "pure_lbs_preserve_volume": False,
        "pure_lbs_max_weights": DEFAULT_PURE_LBS_MAX_WEIGHTS,
        "weapon_socket": weapon_bone,
    }
    if archetype.startswith("biped"):
        profile["smpl_to_ctrl"] = dict(DEFAULT_SMPL_TO_CTRL)
        profile["def_bones"] = dict(DEFAULT_BIPED_DEF_BONES)
        engine_contract["animations_importer"] = "animation_library"
        engine_contract["godot_humanoid_retarget"] = False
    elif archetype == "quadruped":
        profile["def_bones"] = dict(DEFAULT_QUADRUPED_DEF_BONES)
        engine_contract["animations_importer"] = "scene"
    else:
        engine_contract["animations_importer"] = "scene"
    profile["engine_contract"] = engine_contract
    return profile


def write_rig_profile(profile: dict, out_path: str | Path) -> Path:
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(profile, indent=2) + "\n", encoding="utf-8")
    return p


def verify_pure_def_tree(arm_obj, def_prefix: str = "DEF-", ctrl_prefixes: tuple[str, ...] = ("CTRL-", "MCH-")) -> dict:
    """Verify strict pure-DEF deformation tree invariant on ANY Blender armature (humanoid, creature, or prop)."""
    def_bones = []
    ctrl_bones = []
    for b in arm_obj.data.bones:
        if b.use_deform:
            if def_prefix and not b.name.startswith(def_prefix):
                raise AssertionError(f"Non-{def_prefix}* bone marked deform: {b.name}")
            if b.parent and not b.parent.use_deform:
                raise AssertionError(f"DEF bone {b.name} has non-DEF parent {b.parent.name}!")
            def_bones.append(b.name)
        else:
            if ctrl_prefixes and not b.name.startswith(ctrl_prefixes):
                raise AssertionError(f"Non-CTRL/MCH bone unmarked deform: {b.name}")
            ctrl_bones.append(b.name)
    return {
        "armature": arm_obj.name,
        "def_count": len(def_bones),
        "ctrl_mch_count": len(ctrl_bones),
        "def_bones": def_bones,
    }


def enforce_pure_lbs_modifiers(
    meshes: list,
    arm_obj=None,
    max_weights: int = DEFAULT_PURE_LBS_MAX_WEIGHTS,
    clean_threshold: float = 0.01,
) -> None:
    """Enforce Pure-LBS (`use_deform_preserve_volume = False`) and <=4 weights/vert for game-engine parity."""
    import bpy

    for obj in meshes:
        if obj.type != "MESH":
            continue
        for mod in obj.modifiers:
            if mod.type == "ARMATURE":
                mod.use_deform_preserve_volume = False
                if arm_obj is not None:
                    mod.object = arm_obj
        has_arm = any(mod.type == "ARMATURE" and mod.object is not None for mod in obj.modifiers)
        if obj.vertex_groups:
            obj.hide_viewport = False
            bpy.ops.object.select_all(action="DESELECT")
            obj.select_set(True)
            bpy.context.view_layer.objects.active = obj
            sel_mode = "BONE_DEFORM" if has_arm else "ALL"
            bpy.ops.object.mode_set(mode="WEIGHT_PAINT")
            bpy.ops.object.vertex_group_clean(group_select_mode=sel_mode, limit=clean_threshold, keep_single=True)
            bpy.ops.object.vertex_group_limit_total(group_select_mode=sel_mode, limit=max_weights)
            bpy.ops.object.vertex_group_normalize_all(group_select_mode=sel_mode, lock_active=False)
            bpy.ops.object.mode_set(mode="OBJECT")


def export_rigged_model_glb(
    arm_obj,
    meshes: list,
    out_path: str | Path,
    *,
    export_animations: bool = False,
) -> Path:
    """Export rigged model `.glb` (meshes + pure `DEF-*` skeleton, tangents enabled).

    Defaults to `export_animations=False` (decoupled model + separate `BYOMocap` animation library).
    Pass `export_animations=True` for bundled-animation creature exports verified with
    `verify_glbs.py --allow-animations`.
    """
    import bpy

    out_p = Path(out_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    arm_obj.hide_viewport = False
    arm_obj.hide_render = False
    bpy.ops.object.select_all(action="DESELECT")
    arm_obj.select_set(True)
    for m in meshes:
        m.hide_viewport = False
        m.hide_render = False
        m.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.export_scene.gltf(
        filepath=str(out_p),
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_apply=False,
        export_texcoords=True,
        export_normals=True,
        export_tangents=True,
        export_materials="EXPORT",
        export_skins=True,
        export_all_influences=False,
        export_def_bones=True,
        export_animations=bool(export_animations),
    )
    print(f"[EXPORT-RIGGED] {out_p} ({os.path.getsize(out_p) / 1e6:.2f} MB)", flush=True)
    return out_p


def export_static_prop_glb(objs: list, out_path: str | Path, apply_modifiers: bool = True) -> Path:
    """Export a standalone non-humanoid / static prop or weapon `.glb` (Y-up, PBR materials + tangents)."""
    import bpy

    if not objs:
        raise ValueError("export_static_prop_glb requires at least one object")
    out_p = Path(out_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.hide_viewport = False
        o.hide_render = False
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.export_scene.gltf(
        filepath=str(out_p),
        export_format="GLB",
        use_selection=True,
        export_yup=True,
        export_apply=apply_modifiers,
        export_texcoords=True,
        export_normals=True,
        export_tangents=True,
        export_materials="EXPORT",
        export_skins=False,
        export_animations=False,
    )
    print(f"[EXPORT-PROP] {out_p} ({os.path.getsize(out_p) / 1e6:.2f} MB)", flush=True)
    return out_p
