from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "local"))
sys.path.insert(0, str(REPO_ROOT / "scripts" / "colab"))

import audit_topology as topo_mod  # noqa: E402
import build_biped_cage as cage_mod  # noqa: E402
import build_hand_cage as hand_mod  # noqa: E402
import build_quadruped_cage as quad_mod  # noqa: E402
import contract_schemas as cs  # noqa: E402
import pack_pbr_orm as orm  # noqa: E402
import prepare_views as pv  # noqa: E402
import rig_contract as rc  # noqa: E402
import run_multiview_3d as rm3d  # noqa: E402
import unwrap_uv as uv_mod  # noqa: E402


EXPECTED_BIPED_CTRL_BONES = {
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

EXPECTED_BIPED_DEF_BONES = {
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


def test_rig_profile_contract_matches_byomocap_schema() -> None:
    # Load bundled example RigSpec JSON as SSOT (zero duplicated staff literals)
    example_spec = json.loads((REPO_ROOT / "configs" / "landmarks" / "biped_humanoid.example.json").read_text(encoding="utf-8"))
    example_ws = example_spec["weapon_spec"]
    prof = rc.build_byomocap_rig_profile(
        name="hero_biped_weapon",
        armature_name="Hero_Rig",
        character_mesh_prefix="Hero_",
        weapon_mesh_name="Weapon_Staff",
        footwear_meshes={"L": "Hero_Footwear_L", "R": "Hero_Footwear_R"},
        weapon_spec=example_ws,
        archetype="biped_weapon",
        export_names={"model": "chr_hero_base.glb", "anims": "anim_hero_combat.glb"},
    ).to_json_dict()
    required_top_keys = {
        "name",
        "archetype",
        "armature_name",
        "weapon_mesh_name",
        "character_mesh_prefix",
        "root_ctrl",
        "footwear_meshes",
        "weapon_spec",
        "ctrl_bones",
        "def_bones",
        "clavicle_auto_bones",
        "ctrl_prefixes",
        "export_names",
        "engine_contract",
    }
    assert required_top_keys.issubset(prof.keys())
    assert "smpl_to_ctrl" not in prof
    assert prof["root_ctrl"] == "CTRL-root"
    assert prof["ctrl_bones"] == EXPECTED_BIPED_CTRL_BONES
    assert list(prof["ctrl_bones"].keys()) == list(EXPECTED_BIPED_CTRL_BONES.keys())
    assert prof["def_bones"] == EXPECTED_BIPED_DEF_BONES
    assert list(prof["def_bones"].keys()) == list(EXPECTED_BIPED_DEF_BONES.keys())
    assert prof["clavicle_auto_bones"] == {"L": "MCH-clavicle_auto.L", "R": "MCH-clavicle_auto.R"}
    assert prof["ctrl_prefixes"] == {"body_ctrl": "CTRL-", "finger_ctrl": "CTRL-", "finger_def": "DEF-"}
    assert prof["export_names"] == {"model": "chr_hero_base.glb", "anims": "anim_hero_combat.glb"}
    assert prof["weapon_spec"]["weapon_socket"] == example_ws["weapon_socket"]
    assert prof["weapon_spec"]["length_m"] == example_ws["length_m"]
    assert prof["weapon_spec"]["grip_radius_m"] == example_ws["grip_radius_m"]
    assert prof["weapon_spec"]["grip_l_rest_offset_y"] == example_ws["grip_l_rest_offset_y"]
    assert prof["weapon_spec"]["rail_bounds_y"] == example_ws["rail_bounds_y"]
    assert "rail_slide_ratio" not in prof["weapon_spec"]
    assert "rest_head" not in prof["weapon_spec"]
    assert "rest_tail" not in prof["weapon_spec"]
    assert "weapon_bone" not in prof["weapon_spec"]
    assert prof["weapon_spec"]["ctrl_weapon_bone"] == "CTRL-weapon"
    assert prof["engine_contract"] == {
        "def_prefix": "DEF-",
        "pure_lbs_preserve_volume": False,
        "pure_lbs_max_weights": rc.DEFAULT_PURE_LBS_MAX_WEIGHTS,
        "weapon_socket": example_ws["weapon_socket"],
        "animations_importer": "animation_library",
        "godot_humanoid_retarget": False,
    }

    # Legacy weapon_spec.weapon_bone must fail closed (direct contract switch)
    with pytest.raises(ValueError, match="weapon_socket"):
        rc.build_byomocap_rig_profile(
            name="legacy_bone",
            armature_name="Legacy_Rig",
            archetype="biped_weapon",
            weapon_spec={"enabled": True, "weapon_bone": "DEF-weapon_root"},
        )

    # Path traversal in export_names must fail fast
    with pytest.raises(ValueError, match="single-segment"):
        rc.build_byomocap_rig_profile(
            name="bad_export",
            armature_name="Hero_Rig",
            archetype="biped_unarmed",
            export_names={"model": "../escape.glb"},
        )

    # Unarmed biped & custom/None weapon_socket normalization
    unarmed = rc.build_byomocap_rig_profile(
        name="citizen_unarmed",
        armature_name="Citizen_Rig",
        archetype="biped_unarmed",
        weapon_spec={"enabled": False},
    ).to_json_dict()
    assert unarmed["weapon_spec"] == {"enabled": False}
    assert unarmed["engine_contract"]["weapon_socket"] == ""
    assert unarmed["engine_contract"]["animations_importer"] == "animation_library"

    base_ws = {"enabled": True, "length_m": 2.14, "grip_radius_m": 0.019, "grip_l_rest_offset_y": 0.28}
    null_bone = rc.build_byomocap_rig_profile(
        name="guard_null_bone",
        armature_name="Guard_Rig",
        archetype="biped_weapon",
        weapon_spec={**base_ws, "weapon_socket": None},
    ).to_json_dict()
    assert null_bone["engine_contract"]["weapon_socket"] == "DEF-weapon_root"

    custom_bone = rc.build_byomocap_rig_profile(
        name="knight_sword",
        armature_name="Knight_Rig",
        archetype="biped_weapon",
        weapon_spec={**base_ws, "weapon_socket": "DEF-weapon_r"},
    ).to_json_dict()
    assert custom_bone["weapon_spec"]["weapon_socket"] == "DEF-weapon_r"
    assert custom_bone["engine_contract"]["weapon_socket"] == "DEF-weapon_r"

    # Custom ctrl_bones override and clavicle_auto_bones validation (whitespace strip, bilateral L/R, non-dict, non-biped)
    custom_ctrl = {**EXPECTED_BIPED_CTRL_BONES, "hips": "FK_Hips"}
    custom_prof = rc.build_byomocap_rig_profile(
        name="custom_ctrl_biped",
        armature_name="Custom_Rig",
        archetype="biped_unarmed",
        ctrl_bones=custom_ctrl,
        clavicle_auto_bones={"L": "  MCH-clavicle_auto.L  ", "R": "\tMCH-clavicle_auto.R\n"},
    ).to_json_dict()
    assert custom_prof["ctrl_bones"]["hips"] == "FK_Hips"
    assert custom_prof["clavicle_auto_bones"] == {"L": "MCH-clavicle_auto.L", "R": "MCH-clavicle_auto.R"}

    no_auto = rc.build_byomocap_rig_profile(
        name="manual_clav",
        armature_name="Manual_Rig",
        archetype="biped_weapon",
        weapon_spec=base_ws,
        clavicle_auto_bones={},
    ).to_json_dict()
    assert "clavicle_auto_bones" not in no_auto
    for bad_clav in (
        ["MCH-clavicle_auto.L", "MCH-clavicle_auto.R"],
        {"C": "MCH-clavicle_auto.C"},
        {"L": "", "R": "MCH-clavicle_auto.R"},
        {"L": "   ", "R": "MCH-clavicle_auto.R"},
        {"L": 123, "R": "MCH-clavicle_auto.R"},
        {"L": "MCH-clavicle_auto.L"},
        {"R": "MCH-clavicle_auto.R"},
    ):
        with pytest.raises(ValueError, match="clavicle_auto_bones"):
            rc.build_byomocap_rig_profile(
                name="bad_clav",
                armature_name="Bad_Rig",
                archetype="biped_weapon",
                weapon_spec=base_ws,
                clavicle_auto_bones=bad_clav,  # type: ignore[arg-type]
            )

    # Non-empty clavicle_auto_bones must fail closed on quadruped; empty dict omits cleanly
    with pytest.raises(ValueError, match="biped"):
        rc.build_byomocap_rig_profile(
            name="bad_quad_clav",
            armature_name="Quadruped_Rig",
            archetype="quadruped",
            clavicle_auto_bones={"L": "MCH-clavicle_auto.L", "R": "MCH-clavicle_auto.R"},
        )
    q_empty_clav = rc.build_byomocap_rig_profile(
        name="quad_empty_clav",
        armature_name="Quadruped_Rig",
        archetype="quadruped",
        clavicle_auto_bones={},
    ).to_json_dict()
    assert "clavicle_auto_bones" not in q_empty_clav

    # Quadruped omits humanoid fields (smpl_to_ctrl, footwear_meshes, ctrl_prefixes, clavicle_auto_bones)
    q_prof = rc.build_byomocap_rig_profile(
        name="feline_quadruped",
        armature_name="Quadruped_Rig",
        archetype="quadruped",
        stance="digitigrade",
        tail_segments=6,
    ).to_json_dict()
    assert "smpl_to_ctrl" not in q_prof
    assert "footwear_meshes" not in q_prof
    assert "ctrl_prefixes" not in q_prof
    assert "clavicle_auto_bones" not in q_prof
    assert q_prof["root_ctrl"] == "root"
    assert q_prof["ctrl_bones"]["torso"] == "torso"
    assert q_prof["stance"] == "digitigrade"
    assert q_prof["tail_segments"] == 6
    assert q_prof["archetype"] == "quadruped"
    assert q_prof["weapon_spec"] == {"enabled": False}
    assert q_prof["engine_contract"] == {
        "def_prefix": "DEF-",
        "pure_lbs_preserve_volume": False,
        "pure_lbs_max_weights": rc.DEFAULT_PURE_LBS_MAX_WEIGHTS,
        "weapon_socket": "",
        "animations_importer": "scene",
    }


def test_rig_registry_and_plugin_loader_dataclass_and_dedupe(tmp_path: Path) -> None:
    reg = rc.create_default_rig_registry()
    assert set(reg.list_skinning_strategies()) == set(rc.BUILTIN_SKINNING_STRATEGIES)
    assert set(reg.list_gate3a_contracts()) == set(rc.BUILTIN_GATE3A_CONTRACTS)

    custom_c = reg.resolve_gate3a_contract({"preset": "biped", "max_clavicle_asym_deg": 0.5})
    assert isinstance(custom_c, cs.BipedGate3AContract)
    assert custom_c.max_clavicle_asym_deg == 0.5
    assert custom_c.max_elbow_twist_deg == 0.5

    inline_c = reg.resolve_gate3a_contract({"name": "inline_rom", "min_overhead_clav_deg": 10.0})
    assert isinstance(inline_c, cs.BipedGate3AContract)
    assert inline_c.name == "inline_rom"
    assert inline_c.min_overhead_clav_deg == 10.0

    plugin_py = tmp_path / "custom_rig_plugin.py"
    plugin_py.write_text(
        """from __future__ import annotations
from dataclasses import dataclass
import rig_contract as rc

@dataclass
class ArmorSkinCfg:
    tag: str = "plate"

def _armor_skin(arm, meshes, spec, ctx):
    return {"strategy": "game:armor_skin", "tag": ArmorSkinCfg().tag}

def register(registry: rc.RigRegistry) -> None:
    registry.register_skinning_strategy("game:armor_skin", _armor_skin)
    registry.register_gate3a_contract("game:boss_biped", {"preset": "biped", "max_clavicle_asym_deg": 1.0})
""",
        encoding="utf-8",
    )
    # Duplicate plugin path must deduplicate cleanly
    reg2 = rc.create_default_rig_registry(plugins=[plugin_py, plugin_py])
    res = reg2.get_skinning_strategy("game:armor_skin")(None, [], {}, {})
    assert res == {"strategy": "game:armor_skin", "tag": "plate"}
    boss_c = reg2.resolve_gate3a_contract("game:boss_biped")
    assert isinstance(boss_c, cs.BipedGate3AContract)
    assert boss_c.max_clavicle_asym_deg == 1.0

    # Inheriting from a previously registered custom contract must preserve its overrides; unknown preset must fail closed
    reg2.register_gate3a_contract("game:boss_biped_v2", {"preset": "game:boss_biped", "max_elbow_twist_deg": 1.2})
    boss_v2 = reg2.resolve_gate3a_contract("game:boss_biped_v2")
    assert isinstance(boss_v2, cs.BipedGate3AContract)
    assert boss_v2.max_clavicle_asym_deg == 1.0
    assert boss_v2.max_elbow_twist_deg == 1.2
    with pytest.raises(ValueError, match="Unknown base gate3a_contract preset"):
        reg2.register_gate3a_contract("game:broken", {"preset": "nonexistent_preset"})

    # resolve_skinning_arg must fail closed with FileNotFoundError for missing .json files
    with pytest.raises(FileNotFoundError):
        rc.resolve_skinning_arg(str(tmp_path / "missing_skin.json"))
    skin_json = tmp_path / "skin_plan.json"
    skin_json.write_text(json.dumps({"default": "auto_heat", "rules": []}), encoding="utf-8")
    assert rc.resolve_skinning_arg(str(skin_json)) == {"default": "auto_heat", "rules": []}
    assert rc.resolve_skinning_arg('{"default": "rigid_bone"}') == {"default": "rigid_bone"}
    assert rc.resolve_skinning_arg("auto_heat") == "auto_heat"

    # AssetManifestJob.from_dict must reject legacy asset_type and unknown asset_role values
    assert cs.AssetManifestJob.from_dict({"name": "hero", "asset_role": "body", "target_height_m": 1.8}).asset_role == "body"
    assert cs.AssetManifestJob.from_dict({"name": "crate", "target_height_m": 0.5}).asset_role == "prop"
    with pytest.raises(ValueError, match="asset_type"):
        cs.AssetManifestJob.from_dict({"name": "old", "asset_type": "humanoid_body", "target_height_m": 1.8})
    with pytest.raises(ValueError, match="Invalid asset_role"):
        cs.AssetManifestJob.from_dict({"name": "typo", "asset_role": "humanoid", "target_height_m": 1.8})

    # REV-5: RigRegistry fail-closed preset/name checks & quadruped plugin inference without "quadruped" in name
    reg2.register_gate3a_contract("mygame:boss_feline", {"min_pounce_spine_deg": 10.0})
    feline_c = reg2.resolve_gate3a_contract("mygame:boss_feline")
    assert isinstance(feline_c, cs.QuadrupedGate3AContract)
    assert feline_c.min_pounce_spine_deg == 10.0
    for bad_reg_spec in (
        {"preset": None},
        {"preset": ""},
        {"preset": False},
        {"min_pounce_spine_deg": 10.0, "max_clavicle_asym_deg": 0.5},
    ):
        with pytest.raises(ValueError):
            reg2.register_gate3a_contract("mygame:bad_reg", bad_reg_spec)
    for bad_res_spec in (
        {"preset": None},
        {"preset": ""},
        {"preset": False},
        {"name": 123},
        {"name": True},
        {"name": "   "},
    ):
        with pytest.raises(ValueError):
            reg2.resolve_gate3a_contract(bad_res_spec)

    # REV-4: rig_contract.__all__ exposes core public functions as well as schema re-exports
    for pub_sym in (
        "build_byomocap_rig_profile",
        "extract_armature_rig_profile",
        "write_rig_profile",
        "load_rig_profile",
        "resolve_audit_rom_context",
        "create_default_rig_registry",
        "verify_pure_def_tree",
        "audit_pure_lbs_meshes",
        "enforce_pure_lbs_modifiers",
        "skin_auto_heat",
        "skin_surface_transfer",
        "skin_rigid_bone",
        "apply_skinning_plan",
        "export_rigged_model_glb",
        "export_static_prop_glb",
        "mirror_x",
        "check_blender_version",
    ):
        assert pub_sym in rc.__all__

    with pytest.raises(FileNotFoundError):
        reg2.load_plugin(tmp_path / "missing_plugin.py")
    bad_p = tmp_path / "no_register.py"
    bad_p.write_text("VALUE = 1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="register"):
        reg2.load_plugin(bad_p)


def test_extract_armature_rig_profile_quadruped_dynamic_and_bake_profile_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import ModuleType, SimpleNamespace

    # 1. Dynamic quadruped RigProfile extraction (split .001 limbs, tail.001..006, jaw, ears, helpers, ctrl_bones)
    bones = [
        SimpleNamespace(name="DEF-root", use_deform=True),
        SimpleNamespace(name="DEF-spine", use_deform=True),
        SimpleNamespace(name="DEF-spine.003", use_deform=True),
        SimpleNamespace(name="DEF-upper_arm.L", use_deform=True),
        SimpleNamespace(name="DEF-upper_arm.L.001", use_deform=True),
        SimpleNamespace(name="DEF-tail.001", use_deform=True),
        SimpleNamespace(name="DEF-tail.006", use_deform=True),
        SimpleNamespace(name="DEF-jaw", use_deform=True),
        SimpleNamespace(name="DEF-ear.L", use_deform=True),
        SimpleNamespace(name="DEF-elbow_helper.L", use_deform=True),
        SimpleNamespace(name="root", use_deform=False),
        SimpleNamespace(name="torso", use_deform=False),
        SimpleNamespace(name="tail.001", use_deform=False),
        SimpleNamespace(name="jaw", use_deform=False),
    ]
    mock_arm = SimpleNamespace(name="Quadruped_Rig", data=SimpleNamespace(bones=bones))
    q_prof = rc.extract_armature_rig_profile(
        mock_arm,
        name="tiger_dyn",
        archetype="quadruped",
        character_mesh_prefix="Tiger_",
        stance="digitigrade",
        tail_segments=6,
    ).to_json_dict()
    assert q_prof["deform_bone_count"] == 10
    assert q_prof["root_ctrl"] == "root"
    assert q_prof["def_bones"]["upper_arm.L.001"] == "DEF-upper_arm.L.001"
    assert q_prof["def_bones"]["tail.006"] == "DEF-tail.006"
    assert q_prof["def_bones"]["jaw"] == "DEF-jaw"
    assert q_prof["def_bones"]["ear.L"] == "DEF-ear.L"
    assert q_prof["def_bones"]["elbow_helper.L"] == "DEF-elbow_helper.L"
    assert q_prof["ctrl_bones"]["tail.001"] == "tail.001"
    assert q_prof["ctrl_bones"]["jaw"] == "jaw"
    assert q_prof["engine_contract"]["def_prefix"] == "DEF-"
    assert "smpl_to_ctrl" not in q_prof
    assert "footwear_meshes" not in q_prof
    assert "ctrl_prefixes" not in q_prof
    assert "clavicle_auto_bones" not in q_prof

    # 1a. Dynamic biped RigProfile extraction (literal 22-key ctrl_bones, 17-key def_bones, conditional bilateral clavicle_auto_bones)
    biped_base_bones = [
        *(SimpleNamespace(name=bn, use_deform=True) for bn in EXPECTED_BIPED_DEF_BONES.values()),
        *(SimpleNamespace(name=bn, use_deform=False) for bn in EXPECTED_BIPED_CTRL_BONES.values()),
        SimpleNamespace(name="CTRL-root", use_deform=False),
    ]
    biped_with_auto = SimpleNamespace(
        name="BYORig_Arm",
        data=SimpleNamespace(
            bones=[
                *biped_base_bones,
                SimpleNamespace(name="MCH-clavicle_auto.L", use_deform=False),
                SimpleNamespace(name="MCH-clavicle_auto.R", use_deform=False),
            ]
        ),
    )
    dyn_ws = json.loads((REPO_ROOT / "configs" / "landmarks" / "biped_humanoid.example.json").read_text(encoding="utf-8"))["weapon_spec"]
    b_prof = rc.extract_armature_rig_profile(
        biped_with_auto, name="hero_dyn", archetype="biped_weapon", weapon_spec=dyn_ws
    ).to_json_dict()
    assert "smpl_to_ctrl" not in b_prof
    assert b_prof["ctrl_bones"] == EXPECTED_BIPED_CTRL_BONES
    assert list(b_prof["ctrl_bones"].keys()) == list(EXPECTED_BIPED_CTRL_BONES.keys())
    assert b_prof["def_bones"] == EXPECTED_BIPED_DEF_BONES
    assert list(b_prof["def_bones"].keys()) == list(EXPECTED_BIPED_DEF_BONES.keys())
    assert b_prof["clavicle_auto_bones"] == {"L": "MCH-clavicle_auto.L", "R": "MCH-clavicle_auto.R"}
    assert b_prof["weapon_spec"]["rail_bounds_y"] == dyn_ws["rail_bounds_y"]

    biped_no_auto = SimpleNamespace(name="TestRig_Arm", data=SimpleNamespace(bones=biped_base_bones))
    b_no_auto_prof = rc.extract_armature_rig_profile(
        biped_no_auto, name="test_dyn", archetype="biped_weapon", weapon_spec=dyn_ws
    ).to_json_dict()
    assert "smpl_to_ctrl" not in b_no_auto_prof
    assert b_no_auto_prof["ctrl_bones"] == EXPECTED_BIPED_CTRL_BONES
    assert b_no_auto_prof["def_bones"] == EXPECTED_BIPED_DEF_BONES
    assert "clavicle_auto_bones" not in b_no_auto_prof

    biped_partial_auto = SimpleNamespace(
        name="Asym_Arm",
        data=SimpleNamespace(
            bones=[*biped_base_bones, SimpleNamespace(name="MCH-clavicle_auto.L", use_deform=False)]
        ),
    )
    with pytest.raises(ValueError, match="both 'L' and 'R'"):
        rc.extract_armature_rig_profile(
            biped_partial_auto, name="asym_dyn", archetype="biped_weapon", weapon_spec=dyn_ws
        )

    # 1b. resolve_audit_rom_context precedence (CLI > RigProfile > RigSpec) & legacy weapon_bone rejection
    rp_file = tmp_path / "hero_prof.json"
    rp_file.write_text(
        json.dumps(
            {
                "name": "hero",
                "archetype": "biped_weapon",
                "armature_name": "Hero_Rig",
                "character_mesh_prefix": "Hero_",
                "weapon_mesh_name": "Hero_Staff",
                "weapon_spec": {"enabled": True, "weapon_socket": "DEF-weapon_root", "length_m": 2.14},
                "export_names": {"model": "chr_hero_base.glb"},
            }
        ),
        encoding="utf-8",
    )
    ctx_prof = rc.resolve_audit_rom_context(default_archetype="biped_weapon", rig_profile_path=rp_file)
    assert isinstance(ctx_prof, cs.AuditRomContext)
    assert ctx_prof.armature_name == "Hero_Rig"
    assert ctx_prof.mesh_prefix == "Hero_"
    assert ctx_prof.weapon_mesh_name == "Hero_Staff"
    assert ctx_prof.export_names == {"model": "chr_hero_base.glb"}

    ctx_override = rc.resolve_audit_rom_context(
        default_archetype="biped_weapon",
        rig_profile_path=rp_file,
        rig_spec={
            "archetype": "biped_weapon",
            "armature_name": "Spec_Rig",
            "character_mesh_prefix": "Spec_",
            "weapon_mesh_name": "Spec_Staff",
            "weapon_spec": {"enabled": True, "weapon_socket": "DEF-weapon_r", "length_m": 1.8},
        },
        armature_name="CLI_Rig",
        mesh_prefix="CLI_",
    )
    assert ctx_override.armature_name == "CLI_Rig"
    assert ctx_override.mesh_prefix == "CLI_"
    assert ctx_override.weapon_mesh_name == "Spec_Staff"
    assert ctx_override.weapon_spec is not None and ctx_override.weapon_spec["weapon_socket"] == "DEF-weapon_r"

    # Isolated RigProfile > RigSpec lookup precedence (no CLI override) & biped_unarmed does not inherit armed weapon_spec
    ctx_prec = rc.resolve_audit_rom_context(
        default_archetype="biped_weapon",
        rig_profile_path=rp_file,
        rig_spec={
            "archetype": "biped_unarmed",
            "armature_name": "Spec_Rig",
            "character_mesh_prefix": "Spec_",
        },
    )
    assert ctx_prec.armature_name == "Hero_Rig"
    assert ctx_prec.mesh_prefix == "Hero_"
    assert ctx_prec.archetype == "biped_unarmed"
    assert ctx_prec.weapon_spec == {"enabled": False}
    assert ctx_prec.weapon_mesh_name == ""

    # Quadruped stance/tail_segments & RigSpec legacy weapon_bone rejection
    ctx_quad = rc.resolve_audit_rom_context(
        default_archetype="quadruped",
        rig_spec={
            "archetype": "quadruped",
            "armature_name": "Tiger_Rig",
            "character_mesh_prefix": "Tiger_",
            "stance": "plantigrade",
            "tail_segments": 4,
        },
    )
    assert ctx_quad.armature_name == "Tiger_Rig"
    assert ctx_quad.stance == "plantigrade"
    assert ctx_quad.tail_segments == 4

    with pytest.raises(ValueError, match="weapon_socket"):
        rc.resolve_audit_rom_context(
            default_archetype="biped_weapon",
            rig_spec={"weapon_spec": {"enabled": True, "weapon_bone": "DEF-weapon_root"}},
        )

    # Bundled biped RigSpec example conforms strictly to weapon_socket (zero weapon_bone)
    biped_ex = json.loads((REPO_ROOT / "configs/landmarks/biped_humanoid.example.json").read_text(encoding="utf-8"))
    assert "weapon_bone" not in biped_ex["weapon_spec"]
    assert biped_ex["weapon_spec"]["weapon_socket"] == "DEF-weapon_root"
    cs.WeaponSpec.validate_raw_dict(biped_ex["weapon_spec"])

    legacy_rp = tmp_path / "legacy_prof.json"
    legacy_rp.write_text(
        json.dumps({"weapon_spec": {"enabled": True, "weapon_bone": "DEF-weapon_root"}}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="weapon_socket"):
        rc.load_rig_profile(legacy_rp)

    legacy_smpl_rp = tmp_path / "legacy_smpl_prof.json"
    legacy_smpl_rp.write_text(
        json.dumps({"name": "old", "smpl_to_ctrl": {"pelvis": "CTRL-hips"}}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="smpl_to_ctrl"):
        rc.load_rig_profile(legacy_smpl_rp)

    # 2. load_bake_profile rejects nulls, string 3-tuples, and out-of-bounds values
    for mod_name in ("bpy", "bmesh", "mathutils"):
        stub = ModuleType(mod_name)
        if mod_name == "mathutils":
            stub.Vector = object  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, mod_name, stub)
    sys.modules.pop("retopo_bake_core", None)
    import retopo_bake_core as rbc

    valid_bp = tmp_path / "valid_bp.json"
    valid_bp.write_text(
        json.dumps(
            {
                "res": 1024,
                "samples": 4,
                "bake_margin": 8,
                "color_gain": [1.0, 0.95, 0.9],
                "color_gamma": 1.05,
                "roughness_range": [0.4, 0.85],
                "specular_ior": 0.3,
                "keep_materials": True,
            }
        ),
        encoding="utf-8",
    )
    parsed = rbc.load_bake_profile(valid_bp)
    assert isinstance(parsed, cs.BakeProfile)
    assert parsed.color_gain == (1.0, 0.95, 0.9)
    assert parsed.roughness_range == (0.4, 0.85)

    for idx, bad_payload in enumerate(
        [
            {"unknown_key": 1},
            {"res": None},
            {"samples": None},
            {"color_gain": None},
            {"color_gain": "123"},
            {"color_gamma": 0.0},
            {"samples": 0},
            {"bake_margin": -1},
            {"roughness_range": [0.9, 0.2]},
            {"roughness_range": [-0.1, 0.5]},
            {"specular_ior": 1.5},
        ]
    ):
        bp_p = tmp_path / f"bad_bp_{idx}.json"
        bp_p.write_text(json.dumps(bad_payload), encoding="utf-8")
        with pytest.raises(ValueError):
            rbc.load_bake_profile(bp_p)
    # REV-1: top-level null JSON file must fail closed on BakeProfile.from_json_file / load_bake_profile
    null_bp = tmp_path / "null_bp.json"
    null_bp.write_text("null\n", encoding="utf-8")
    with pytest.raises(ValueError):
        rbc.load_bake_profile(null_bp)
    with pytest.raises(ValueError):
        cs.BakeProfile.from_dict(None)
    sys.modules.pop("retopo_bake_core", None)


def test_prepare_views_splits_prop_and_humanoid_sheets(tmp_path: Path) -> None:
    # Synthetic 3-view prop turnaround on neutral grey background with dark border excluded by crop_roi
    img = np.full((340, 960, 3), 200, dtype=np.uint8)
    img[:20, :] = 10  # top header strip that crop_roi excludes
    for cx in (160, 480, 800):
        img[80:260, cx - 60 : cx + 60] = (40, 80, 140)
    sheet_p = tmp_path / "prop_sheet.png"
    Image.fromarray(img).save(sheet_p)

    out_dir = tmp_path / "prop_views"
    metrics = pv.split_turnaround_sheet(
        sheet_path=sheet_p,
        out_dir=out_dir,
        view_names=["prop_front.png", "prop_back.png", "prop_side.png"],
        asset_role="prop",
        size=256,
        min_width_px=40,
        crop_roi=(0.10, 0.95, 0.0, 1.0),
    )
    assert metrics["asset_role"] == "prop"
    assert metrics["anchor"] == "center"
    assert "armpit_3seg_slices" not in metrics
    assert metrics["top_alignment_spread_pct"] == 0.0
    for nm in ("prop_front.png", "prop_back.png", "prop_side.png"):
        p = out_dir / nm
        assert p.exists()
        with Image.open(p) as im:
            assert im.size == (256, 256)

    # Humanoid turnaround with A-Pose arms (exercises measure_humanoid_front_apose)
    h_metrics = pv.split_turnaround_sheet(
        sheet_path=REPO_ROOT / "showcase/humanoid/warrior_4view_input.png",
        out_dir=tmp_path / "humanoid_views",
        view_names=["body_front.png", "body_left.png", "body_back.png", "body_right.png"],
        asset_role="body",
        size=256,
    )
    assert h_metrics["asset_role"] == "body"
    assert h_metrics["anchor"] == "bottom"
    assert h_metrics["armpit_3seg_slices"] >= 10
    assert h_metrics["arm_abduction_deg_left"] is not None
    assert h_metrics["arm_abduction_deg_right"] is not None


def test_stage3_isolation_non_colliding_glb_match_and_context_ssot(tmp_path: Path) -> None:
    # Verify CONTEXT.md SSOT glossary exists and defines canonical terms
    ctx_text = (REPO_ROOT / "CONTEXT.md").read_text(encoding="utf-8")
    for term in (
        "**AssetRole**:",
        "**Archetype**:",
        "**RigSpec**:",
        "**RigProfile**:",
        "**BakeProfile**:",
        "**Gate3AContract**:",
        "**Pure-DEF**:",
        "**Pure-LBS**:",
        "**SkinningStrategy**:",
        "**RigPlugin**:",
    ):
        assert term in ctx_text, f"Missing canonical term {term} in CONTEXT.md"

    # Verify example manifests use canonical asset_role (zero asset_type drift)
    for m_path in (
        REPO_ROOT / "configs/manifests/biped_character.example.json",
        REPO_ROOT / "configs/manifests/prop_or_creature.example.json",
    ):
        data = json.loads(m_path.read_text(encoding="utf-8"))
        for job in data["jobs"]:
            assert "asset_type" not in job
            assert job["asset_role"] in rc.VALID_ASSET_ROLES

    # Verify stage_inputs copies ONLY referenced view images
    in_dir = tmp_path / "views"
    in_dir.mkdir()
    comfy_dir = tmp_path / "comfy"
    for nm in ("a_front.png", "a_left.png", "a_back.png", "unrelated_junk.png"):
        Image.new("RGB", (8, 8), (128, 128, 128)).save(in_dir / nm)
    jobs = [
        cs.AssetManifestJob.from_dict(
            {
                "name": "hero",
                "target_height_m": 1.80,
                "views": ["a_front.png", "a_left.png", "a_back.png", "a_right.png"],
                "mirror_from": {"a_right.png": "a_left.png"},
            },
            require_views=True,
        )
    ]
    staged = rm3d.stage_inputs(comfy_dir, in_dir, jobs)
    assert set(staged) == {"a_front.png", "a_left.png", "a_back.png", "a_right.png"}
    assert not (comfy_dir / "input" / "unrelated_junk.png").exists()

    # Verify find_fresh_job_glb never collides `hero` with `hero_tunic`, and matches ComfyUI `*_00001_.glb`
    out_3d = comfy_dir / "output" / "byorig_3d"
    out_3d.mkdir(parents=True)
    (out_3d / "hero_tunic_00001_.glb").write_bytes(b"TUNIC")
    assert rm3d.find_fresh_job_glb(out_3d, "hero", 0.0) is None
    (out_3d / "hero_00001_.glb").write_bytes(b"HERO")
    found = rm3d.find_fresh_job_glb(out_3d, "hero", 0.0)
    assert found is not None and found.name == "hero_00001_.glb"


def test_stage3_unet_selection_and_manifest_prompt() -> None:
    assert rm3d.select_unet_name(48000) == "pixal3d_multiview_bf16.safetensors"
    assert rm3d.select_unet_name(24576) == "pixal3d_multiview_int8_convrot.safetensors"
    assert rm3d.select_unet_name(24576, "custom.safetensors") == "custom.safetensors"

    manifest = json.loads((REPO_ROOT / "configs/manifests/prop_or_creature.example.json").read_text(encoding="utf-8"))
    job = manifest["jobs"][0]
    prompt = rm3d.build_pixal3d_multiview_prompt(
        node_sigs={},
        unet_name="pixal3d_multiview_bf16.safetensors",
        views=job["views"],
        out_prefix=job["name"],
        target_faces=job["target_faces"],
        tex_size=job["tex_size"],
    )
    assert prompt["324"]["class_type"] == "Pixal3DMultiViewConditioning"
    assert prompt["401"]["inputs"]["image"] == "tiger_front.png"
    assert prompt["233"]["inputs"]["resolution"] == 2048
    assert prompt["372"]["inputs"]["filename_prefix"] == "byorig_3d/raw_quadruped_tiger"


def test_pack_pbr_orm_channels_and_clamping(tmp_path: Path) -> None:
    ao_p = tmp_path / "ao.png"
    rough_p = tmp_path / "rough.png"
    metal_p = tmp_path / "metal.png"
    Image.fromarray(np.full((64, 64), 204, dtype=np.uint8), mode="L").save(ao_p)     # 0.80
    Image.fromarray(np.full((32, 32), 25, dtype=np.uint8), mode="L").save(rough_p)   # ~0.10 -> clamped to 0.50
    Image.fromarray(np.full((64, 64), 128, dtype=np.uint8), mode="L").save(metal_p)  # 0.50

    out_p = tmp_path / "asset_orm.png"
    orm.pack_orm_files(
        out_path=out_p,
        ao_path=ao_p,
        roughness_path=rough_p,
        metallic_path=metal_p,
        size=64,
        roughness_range=(0.50, 0.90),
    )
    with Image.open(out_p) as im_out:
        arr = np.asarray(im_out)
    assert arr.shape == (64, 64, 3)
    assert abs(int(arr[0, 0, 0]) - 204) <= 1  # R = AO
    assert abs(int(arr[0, 0, 1]) - 128) <= 1  # G = Roughness clamped to 0.50
    assert abs(int(arr[0, 0, 2]) - 128) <= 1  # B = Metallic

    # Missing explicit input file must raise FileNotFoundError (fail closed)
    with pytest.raises(FileNotFoundError):
        orm.pack_orm_files(out_path=tmp_path / "fail.png", ao_path=tmp_path / "nonexistent.png")

    # pack_orm_arrays infers shape from provided array when size is omitted
    inferred = orm.pack_orm_arrays(ao=np.full((32, 48), 0.5, dtype=np.float32))
    assert inferred.shape == (32, 48, 3)


def test_unwrap_uv_pure_python_metrics_and_validation() -> None:
    # Two separated square UV islands (each 0.4 x 0.4 = 0.16 area -> 32.0% coverage), 0 OOB, 0 degen
    island_a_f1 = [(0.05, 0.05), (0.45, 0.05), (0.45, 0.25), (0.05, 0.25)]
    island_a_f2 = [(0.05, 0.25), (0.45, 0.25), (0.45, 0.45), (0.05, 0.45)]  # shares edge with f1 -> 1 island
    island_b_f1 = [(0.55, 0.55), (0.95, 0.55), (0.95, 0.95), (0.55, 0.95)]  # separate island
    m = uv_mod.compute_uv_metrics_from_polygons([island_a_f1, island_a_f2, island_b_f1])
    assert m["faces"] == 3
    assert m["uv_islands"] == 2
    assert m["coverage_pct"] == 32.0
    assert m["out_of_bounds_loops"] == 0
    assert m["degenerate_uv_faces"] == 0
    assert m["u_range"] == [0.05, 0.95]
    assert m["v_range"] == [0.05, 0.95]

    # Single-corner touching squares must stay 2 distinct islands (edge-based connectivity)
    corner_a = [(0.1, 0.1), (0.5, 0.1), (0.5, 0.5), (0.1, 0.5)]
    corner_b = [(0.5, 0.5), (0.9, 0.5), (0.9, 0.9), (0.5, 0.9)]
    m_corner = uv_mod.compute_uv_metrics_from_polygons([corner_a, corner_b])
    assert m_corner["uv_islands"] == 2

    # Detect out-of-bounds UV loop & degenerate zero-area face
    bad_oob = [(0.1, 0.1), (1.05, 0.1), (0.5, 0.5)]
    bad_degen = [(0.2, 0.2), (0.2, 0.2), (0.4, 0.4)]
    m_bad = uv_mod.compute_uv_metrics_from_polygons([bad_oob, bad_degen])
    assert m_bad["out_of_bounds_loops"] == 1
    assert m_bad["degenerate_uv_faces"] == 1

    # Non-finite UV values (NaN / Inf) and empty polygons must not crash or emit non-JSON Infinity
    bad_nan = [(0.0, 0.0), (float("nan"), 0.5), (0.5, 0.5)]
    bad_inf = [(0.0, 0.0), (float("inf"), 0.5), (0.5, 0.5)]
    m_nonfinite = uv_mod.compute_uv_metrics_from_polygons([bad_nan, bad_inf])
    assert m_nonfinite["out_of_bounds_loops"] == 2
    assert m_nonfinite["degenerate_uv_faces"] == 2
    json.dumps(m_nonfinite, allow_nan=False)

    m_empty_poly = uv_mod.compute_uv_metrics_from_polygons([[]])
    assert m_empty_poly["u_range"] == [0.0, 0.0]
    assert m_empty_poly["v_range"] == [0.0, 0.0]
    json.dumps(m_empty_poly, allow_nan=False)

    # Empty mesh edge case
    m_empty = uv_mod.compute_uv_metrics_from_polygons([])
    assert m_empty["faces"] == 0
    assert m_empty["uv_islands"] == 0
    assert m_empty["coverage_pct"] == 0.0

    # Pure-Python parameter validation (runs before `import bpy` inside unwrap_mesh_uv)
    uv_mod.validate_unwrap_params(method="smart", angle_limit_deg=66.0, margin=0.008, uv_v_max=0.9)
    uv_mod.validate_unwrap_params(method="seam", auto_seam_angle_deg=50.0, margin=0.0, uv_v_max=1.0)
    for bad_kwargs in [
        {"method": "invalid"},
        {"margin": -0.01},
        {"margin": 0.5},
        {"margin": float("nan")},
        {"uv_v_max": 0.0},
        {"uv_v_max": 1.1},
        {"uv_v_max": float("nan")},
        {"angle_limit_deg": 0.0},
        {"angle_limit_deg": 90.0},
        {"angle_limit_deg": float("nan")},
        {"method": "smart", "auto_seam_angle_deg": 45.0},
        {"method": "seam", "auto_seam_angle_deg": 0.0},
        {"method": "seam", "auto_seam_angle_deg": 181.0},
        {"method": "seam", "auto_seam_angle_deg": float("nan")},
    ]:
        with pytest.raises(ValueError):
            uv_mod.unwrap_mesh_uv(None, **bad_kwargs)


def test_biped_cage_8zone_pure_quad_invariants_and_joint_audit(tmp_path: Path) -> None:
    lm_path = REPO_ROOT / "configs" / "landmarks" / "biped_humanoid.example.json"
    landmarks = cage_mod.load_biped_landmarks(lm_path)
    verts, quads, meta = cage_mod.build_biped_cage_mesh_data(landmarks, forearm_rings=6, shin_rings=4)

    # 1. Global pure-quad, watertight, consistent winding, positive volume, zero asymmetry
    chk = cage_mod.verify_pure_quad_watertight(verts, quads)
    assert chk["quad_ratio_pct"] == 100.0
    assert chk["is_watertight"] is True
    assert chk["boundary_edges"] == 0
    assert chk["non_manifold_edges"] == 0
    assert chk["non_manifold_verts"] == 0
    assert chk["flipped_shared_edges"] == 0
    assert chk["loose_verts"] == 0
    assert chk["degenerate_faces"] == 0
    assert chk["connected_components"] == 1
    assert chk["asymmetric_verts"] == 0
    assert chk["signed_volume_m3"] > 0.0

    # 1b. Scale invariance (0.9m child, 2.7m giant, shifted root Z) & Rodrigues >90 deg handedness
    for scale, dz in ((0.5, 0.0), (1.5, 0.0), (1.0, 1.0)):
        scaled_lm = {k: (v[0] * scale, v[1] * scale, v[2] * scale + dz) for k, v in landmarks.items()}
        sv, sq, _ = cage_mod.build_biped_cage_mesh_data(scaled_lm)
        schk = cage_mod.verify_pure_quad_watertight(sv, sq)
        assert schk["is_watertight"] and schk["flipped_shared_edges"] == 0 and schk["asymmetric_verts"] == 0
        assert schk["signed_volume_m3"] > 0.0
    u1, v1, t1n = cage_mod._transport_frame((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (0.0, -1.0, -0.5))
    assert abs(cage_mod._vdot(cage_mod._vcross(u1, v1), t1n) - 1.0) < 1e-6

    # 2. Verify TRUE 3-outside / 1-inside diamond hinge invariants at elbows & knees
    adj: dict[int, set[int]] = {}
    for q in quads:
        for i in range(4):
            u, v = q[i], q[(i + 1) % 4]
            adj.setdefault(u, set()).add(v)
            adj.setdefault(v, set()).add(u)

    for side in ("L", "R"):
        elbow = meta["arms"][side]["elbow_hinge"]
        knee = meta["legs"][side]["knee_hinge"]
        assert elbow["outer_rings"] == 3 and elbow["inner_rings"] == 1
        assert len(elbow["outer_apex_chain"]) == 5 and len(elbow["inner_crease_chain"]) == 3
        assert knee["outer_rings"] == 3 and knee["inner_rings"] == 1
        assert len(knee["outer_apex_chain"]) == 5 and len(knee["inner_crease_chain"]) == 3
        for pole_vi in elbow["diamond_poles"] + knee["diamond_poles"]:
            assert len(adj[pole_vi]) == 5
        assert meta["arms"][side]["armpit_buffer_rings"] == 3
        assert meta["arms"][side]["forearm_twist_rings"] == 6
        assert meta["legs"][side]["oblique_hip_rings"] == 3
        assert meta["legs"][side]["shin_rings"] == 4

    # 3. Standalone hinge limb primitive is strictly watertight & pure quad
    v_limb, q_limb, _ = cage_mod.build_hinge_limb_mesh_data(
        landmarks["shoulder_l"], landmarks["elbow_l"], landmarks["wrist_l"], outer_dir=(0.0, 1.0, 0.0)
    )
    chk_limb = cage_mod.verify_pure_quad_watertight(v_limb, q_limb)
    assert chk_limb["is_watertight"] is True
    assert chk_limb["flipped_shared_edges"] == 0
    assert chk_limb["quad_ratio_pct"] == 100.0

    # 4. Landmark-aware joint topology audit PASSES on generated cage & FAILS on defects
    edges = list({(min(q[i], q[(i + 1) % 4]), max(q[i], q[(i + 1) % 4])) for q in quads for i in range(4)})
    jrep_ok = topo_mod.audit_biped_joint_topology(verts, edges, landmarks)
    assert jrep_ok["status"] == "PASS"
    assert jrep_ok["failures"] == []
    json.dumps(jrep_ok, allow_nan=False)

    # Straddling cross-joint edge (+/-1.05r through elbow_l) must FAIL
    el = landmarks["elbow_l"]
    el_r = cage_mod._vlen(cage_mod._vsub(landmarks["wrist_l"], el)) * 0.32
    v_straddle = [*verts, (el[0], el[1], el[2] - 1.05 * el_r), (el[0], el[1], el[2] + 1.05 * el_r)]
    e_straddle = [*edges, (len(verts), len(verts) + 1)]
    jrep_straddle = topo_mod.audit_biped_joint_topology(v_straddle, e_straddle, landmarks)
    assert jrep_straddle["status"] == "FAIL"
    assert any("elbow.L" in f for f in jrep_straddle["failures"])

    # Non-finite NaN vertex must FAIL closed
    jrep_nan = topo_mod.audit_biped_joint_topology([(float("nan"), 0.0, 1.0), *verts[1:]], edges, landmarks)
    assert jrep_nan["status"] == "FAIL"

    # Coarse 8-vertex cube covering the same bounding box must FAIL joint readiness checks
    cube_verts = [(x, y, z) for x in (-0.5, 0.5) for y in (-0.2, 0.2) for z in (0.0, 1.8)]
    cube_edges = [(0, 1), (1, 3), (3, 2), (2, 0), (4, 5), (5, 7), (7, 6), (6, 4), (0, 4), (1, 5), (2, 6), (3, 7)]
    jrep_bad = topo_mod.audit_biped_joint_topology(cube_verts, cube_edges, landmarks)
    assert jrep_bad["status"] == "FAIL"
    assert len(jrep_bad["failures"]) > 0

    # 5. Parameter & SSOT landmark validation
    with pytest.raises(ValueError):
        cage_mod.build_biped_cage_mesh_data(landmarks, forearm_rings=2)
    with pytest.raises(ValueError):
        cage_mod.build_biped_cage_mesh_data(landmarks, shin_rings=3)
    bad_lm_path = tmp_path / "bad_lm.json"
    bad_lm_path.write_text(json.dumps({"landmarks": {"hips": [0.0, 0.0, 1.0]}}), encoding="utf-8")
    with pytest.raises(ValueError):
        cage_mod.load_biped_landmarks(bad_lm_path)
    with pytest.raises(ValueError):
        topo_mod.load_biped_landmarks(bad_lm_path)
    zero_x_lm = {k: list(v) for k, v in landmarks.items()}
    zero_x_lm["shoulder_l"][0] = 0.0
    zero_x_path = tmp_path / "zero_x_lm.json"
    zero_x_path.write_text(json.dumps({"landmarks": zero_x_lm}), encoding="utf-8")
    with pytest.raises(ValueError):
        topo_mod.load_biped_landmarks(zero_x_path)


def test_quadruped_cage_topology_audit_and_rig_profile(tmp_path: Path):
    """Pure-Python contract verification for v0.2 quadruped landmarks, pure-quad cage
    (digitigrade, plantigrade, tailless, scale/translation invariant), joint audit, and rig_profile."""
    import copy
    import math

    example_path = REPO_ROOT / "configs" / "landmarks" / "quadruped_feline.example.json"
    spec = topo_mod.load_quadruped_spec(example_path)
    assert spec["archetype"] == "quadruped"
    assert spec["stance"] == "digitigrade"
    assert spec["tail_segments"] == 6

    def _quads_to_edges(quads):
        es = set()
        for a, b, c, d in quads:
            for u, v in ((a, b), (b, c), (c, d), (d, a)):
                es.add((u, v) if u < v else (v, u))
        return sorted(es)

    def _max_quad_angle(verts, quads) -> float:
        worst = 0.0
        for q in quads:
            pts = [verts[i] for i in q]
            for k in range(4):
                a, b, c = pts[(k - 1) % 4], pts[k], pts[(k + 1) % 4]
                u = (a[0] - b[0], a[1] - b[1], a[2] - b[2])
                v = (c[0] - b[0], c[1] - b[1], c[2] - b[2])
                lu = math.sqrt(sum(x * x for x in u))
                lv = math.sqrt(sum(x * x for x in v))
                dot = max(-1.0, min(1.0, sum(x * y for x, y in zip(u, v, strict=True)) / (lu * lv)))
                worst = max(worst, math.degrees(math.acos(dot)))
        return worst

    def _scale_spec(s: dict, factor: float, dz: float = 0.0) -> dict:
        out = copy.deepcopy(s)
        for k, v in out["landmarks"].items():
            out["landmarks"][k] = (v[0] * factor, v[1] * factor, v[2] * factor + dz)
        out["tail_points"] = [(p[0] * factor, p[1] * factor, p[2] * factor + dz) for p in out["tail_points"]]
        return out

    plantigrade = copy.deepcopy(spec)
    plantigrade["stance"] = "plantigrade"
    plantigrade["landmarks"]["hock_l"] = (0.15, 0.42, 0.09)
    plantigrade["landmarks"]["hind_paw_l"] = (0.15, 0.34, 0.05)
    plantigrade["landmarks"]["hind_toe_l"] = (0.15, 0.24, 0.02)

    tailless = copy.deepcopy(spec)
    tailless["tail_segments"] = 0

    curved_tail = copy.deepcopy(spec)
    curved_tail["tail_points"] = [(0.0, 0.62, 0.78), (0.0, 0.85, 0.92), (0.0, 0.82, 1.18), (0.0, 0.58, 1.24)]

    short_2seg_tail = _scale_spec(spec, 0.2)
    short_2seg_tail["tail_segments"] = 2

    vols: dict[str, float] = {}
    for label, sp in (
        ("digitigrade_1x", spec),
        ("digitigrade_0.5x", _scale_spec(spec, 0.5)),
        ("digitigrade_1.5x", _scale_spec(spec, 1.5)),
        ("digitigrade_dz1", _scale_spec(spec, 1.0, dz=1.0)),
        ("plantigrade", plantigrade),
        ("tailless", tailless),
        ("curved_tail", curved_tail),
        ("short_2seg_0.2x", short_2seg_tail),
    ):
        verts, quads, meta = quad_mod.build_quadruped_cage_mesh_data(sp)
        st = cage_mod.verify_pure_quad_watertight(verts, quads)
        assert st["quad_ratio_pct"] == 100.0, label
        assert st["is_watertight"] is True, label
        assert st["boundary_edges"] == 0, label
        assert st["non_manifold_edges"] == 0, label
        assert st["non_manifold_verts"] == 0, label
        assert st["flipped_shared_edges"] == 0, label
        assert st["loose_verts"] == 0, label
        assert st["degenerate_faces"] == 0, label
        assert st["connected_components"] == 1, label
        assert st["asymmetric_verts"] == 0, label
        assert st["signed_volume_m3"] > 0.0, label
        assert _max_quad_angle(verts, quads) < 175.0, label
        vols[label] = st["signed_volume_m3"]

        # Verify diamond hinge metadata & tail rings
        for side in ("L", "R"):
            assert meta["forelimbs"][side]["elbow_hinge"]["outer_rings"] == 3
            assert meta["forelimbs"][side]["elbow_hinge"]["inner_rings"] == 1
            assert meta["hindlimbs"][side]["stifle_hinge"]["outer_rings"] == 3
            assert meta["hindlimbs"][side]["stifle_hinge"]["inner_rings"] == 1
            if sp["stance"] == "digitigrade":
                assert meta["hindlimbs"][side]["hock_hinge"]["outer_rings"] == 3
                assert meta["hindlimbs"][side]["hock_hinge"]["inner_rings"] == 1
            else:
                assert meta["hindlimbs"][side]["hock_hinge"] is None
        assert meta["tail_rings"] == sp["tail_segments"] * 2

        au = topo_mod.audit_quadruped_joint_topology(verts, _quads_to_edges(quads), sp)
        assert au["status"] == "PASS", (label, au["failures"])
        assert au["failures"] == [], label

    # Exact cubic volume scaling & Z-translation invariance
    assert abs(vols["digitigrade_0.5x"] - vols["digitigrade_1x"] * 0.125) < 1e-4
    assert abs(vols["digitigrade_1.5x"] - vols["digitigrade_1x"] * 3.375) < 1e-3
    assert abs(vols["digitigrade_dz1"] - vols["digitigrade_1x"]) < 1e-5

    # Coarse 8-vertex cube MUST fail quadruped joint topology audit
    cube_v = [(x, y, z) for x in (-0.5, 0.5) for y in (-1.0, 1.0) for z in (0.0, 1.0)]
    cube_e = [(0, 1), (0, 2), (0, 4), (7, 6), (7, 5), (7, 3)]
    bad_au = topo_mod.audit_quadruped_joint_topology(cube_v, cube_e, spec)
    assert bad_au["status"] == "FAIL"
    assert len(bad_au["failures"]) >= 4

    # Deleting mid-spine OR mid-upper_arm MUST fail quadruped joint topology audit (REV-7)
    base_v, base_q, _ = quad_mod.build_quadruped_cage_mesh_data(spec)
    base_e = _quads_to_edges(base_q)
    # Remove vertices in mid-spine (y in [-0.30, +0.20])
    keep_spine = {i for i, p in enumerate(base_v) if not (-0.30 <= p[1] <= 0.20)}
    spine_map = {old: new for new, old in enumerate(sorted(keep_spine))}
    sv = [base_v[i] for i in sorted(keep_spine)]
    se = [(spine_map[u], spine_map[v]) for u, v in base_e if u in spine_map and v in spine_map]
    bad_spine = topo_mod.audit_quadruped_joint_topology(sv, se, spec)
    assert bad_spine["status"] == "FAIL"
    assert any("spine" in f for f in bad_spine["failures"])

    # Remove vertices in mid-upper_arm.L (x > 0.05, y in [-0.62, -0.46], z in [0.49, 0.68])
    keep_ua = {i for i, p in enumerate(base_v) if not (p[0] > 0.05 and -0.66 <= p[1] <= -0.40 and 0.49 <= p[2] <= 0.68)}
    ua_map = {old: new for new, old in enumerate(sorted(keep_ua))}
    uv = [base_v[i] for i in sorted(keep_ua)]
    ue = [(ua_map[u], ua_map[v]) for u, v in base_e if u in ua_map and v in ua_map]
    bad_ua = topo_mod.audit_quadruped_joint_topology(uv, ue, spec)
    assert bad_ua["status"] == "FAIL"
    assert any("upper_arm.L" in f for f in bad_ua["failures"])

    # Validation errors on malformed quadruped specs
    raw = json.loads(example_path.read_text(encoding="utf-8"))
    for mut_name, mut_fn in (
        ("bad_archetype", lambda d: d.__setitem__("archetype", "biped")),
        ("unguligrade_out_of_scope", lambda d: d.__setitem__("stance", "unguligrade")),
        ("tail_segments_1", lambda d: d.__setitem__("tail_segments", 1)),
        ("tail_segments_11", lambda d: d.__setitem__("tail_segments", 11)),
        ("missing_hock", lambda d: d["landmarks"].pop("hock_l")),
        ("zero_x_elbow", lambda d: d["landmarks"]["elbow_l"].__setitem__(0, 0.0)),
        ("short_tail_poly", lambda d: d.__setitem__("tail_points", [[0.0, 0.6, 0.78]])),
    ):
        d = copy.deepcopy(raw)
        mut_fn(d)
        p = tmp_path / f"{mut_name}.json"
        p.write_text(json.dumps(d), encoding="utf-8")
        with pytest.raises(ValueError):
            topo_mod.load_quadruped_spec(p)

    # Quadruped rig_profile contract verification
    prof = rc.build_byomocap_rig_profile(
        name="quadruped_feline",
        armature_name="Quadruped_Rig",
        character_mesh_prefix="Quadruped_",
        archetype="quadruped",
    ).to_json_dict()
    assert prof["archetype"] == "quadruped"
    assert prof["weapon_spec"] == {"enabled": False}
    assert prof["engine_contract"]["pure_lbs_preserve_volume"] is False
    assert prof["engine_contract"]["pure_lbs_max_weights"] == 4
    assert prof["engine_contract"]["animations_importer"] == "scene"
    assert "godot_humanoid_retarget" not in prof["engine_contract"]
    assert "smpl_to_ctrl" not in prof
    for k in ("root", "hips", "chest", "neck", "head", "upper_arm.L", "thigh.L", "f_toe.L", "r_toe.L"):
        assert prof["def_bones"][k].startswith("DEF-")


def test_articulated_hand_cage_wrist_weld_and_audit() -> None:
    """Pure-Python contract verification for articulated 5-finger hands (15 bones/hand),
    exact 16-vert wrist matching against build_biped_cage --open-wrist, and hand joint audit."""
    import math

    lm = topo_mod.load_biped_landmarks(REPO_ROOT / "configs" / "landmarks" / "biped_humanoid.example.json")

    # 1. SSOT finger layout invariants (30 bones = 15/hand, exact X-mirror)
    layout = topo_mod.compute_biped_finger_layout(lm["wrist_l"], lm["elbow_l"], hand_scale=1.0, sides=("L", "R"))
    assert len(layout["bones"]) == 30
    for fn in ("thumb", "index", "middle", "ring", "pinky"):
        for seg in (1, 2, 3):
            bl = layout["bones"][f"DEF-{fn}.0{seg}.L"]
            br = layout["bones"][f"DEF-{fn}.0{seg}.R"]
            assert abs(bl["head"][0] + br["head"][0]) < 1e-9
            assert abs(bl["head"][1] - br["head"][1]) < 1e-9
            assert abs(bl["head"][2] - br["head"][2]) < 1e-9

    def _q2e(quads):
        es = set()
        for a, b, c, d in quads:
            for u, v in ((a, b), (b, c), (c, d), (d, a)):
                es.add((u, v) if u < v else (v, u))
        return sorted(es)

    def _max_ang(verts, quads) -> float:
        worst = 0.0
        for q in quads:
            pts = [verts[i] for i in q]
            for k in range(4):
                a, b, c = pts[(k - 1) % 4], pts[k], pts[(k + 1) % 4]
                u = (a[0] - b[0], a[1] - b[1], a[2] - b[2])
                v = (c[0] - b[0], c[1] - b[1], c[2] - b[2])
                lu = math.sqrt(sum(x * x for x in u))
                lv = math.sqrt(sum(x * x for x in v))
                dot = max(-1.0, min(1.0, sum(x * y for x, y in zip(u, v, strict=True)) / (lu * lv)))
                worst = max(worst, math.degrees(math.acos(dot)))
        return worst

    # 2. Verify open (16-vert weld boundary) & closed-stub (watertight conceal) hands across sides & scales
    for side, wm, h_scale in (
        ("both", "open", 1.0),
        ("both", "closed-stub", 1.0),
        ("L", "open", 1.0),
        ("R", "closed-stub", 1.0),
        ("both", "open", 0.85),
        ("both", "closed-stub", 1.15),
    ):
        verts, quads, meta = hand_mod.build_hand_cage_mesh_data(lm, side=side, wrist_mode=wm, hand_scale=h_scale)
        st = cage_mod.verify_pure_quad_watertight(verts, quads)
        n_hands = 2 if side == "both" else 1
        assert st["quad_ratio_pct"] == 100.0
        assert st["flipped_shared_edges"] == 0
        assert st["non_manifold_edges"] == 0
        assert st["non_manifold_verts"] == 0
        assert st["loose_verts"] == 0
        assert st["degenerate_faces"] == 0
        assert st["connected_components"] == n_hands
        assert _max_ang(verts, quads) < 175.0
        if side == "both":
            assert st["asymmetric_verts"] == 0
        if wm == "closed-stub":
            assert st["is_watertight"] is True
            assert st["boundary_edges"] == 0
            assert st["signed_volume_m3"] > 0.0
            bl = 0
        else:
            assert st["boundary_edges"] == 16 * n_hands
            bl = n_hands

        # Verify diamond hinges on all 5 fingers (MCP, PIP & DIP on fingers 2-5; MCP & IP on thumb)
        for s_key in (("L", "R") if side == "both" else (side,)):
            for fn in ("thumb", "index", "middle", "ring", "pinky"):
                if fn != "thumb":
                    assert meta["hands"][s_key]["fingers"][fn]["mcp_hinge"]["outer_rings"] == 3
                    assert meta["hands"][s_key]["fingers"][fn]["mcp_hinge"]["inner_rings"] == 1
                assert meta["hands"][s_key]["fingers"][fn]["pip_hinge"]["outer_rings"] == 3
                assert meta["hands"][s_key]["fingers"][fn]["pip_hinge"]["inner_rings"] == 1
                assert meta["hands"][s_key]["fingers"][fn]["dip_hinge"]["outer_rings"] == 3
                assert meta["hands"][s_key]["fingers"][fn]["dip_hinge"]["inner_rings"] == 1

        au = topo_mod.audit_hand_joint_topology(
            verts,
            _q2e(quads),
            lm,
            side=side,
            hand_scale=h_scale,
            wrist_mode=wm,
            boundary_loops=bl,
            boundary_edges=st["boundary_edges"],
            boundary_loop_edge_counts=[16] * n_hands if wm == "open" else [],
        )
        assert au["status"] == "PASS", (side, wm, h_scale, au["failures"])

    # 2b. Planar A-pose (elbow_l.y == wrist_l.y) & backward-wrist (wrist_l.y > elbow_l.y) dorsal +Y mirror invariance (REV-1)
    for el_y, wr_y in ((0.0, 0.0), (-0.02, 0.05)):
        lm_pose = dict(lm)
        lm_pose["elbow_l"] = (lm["elbow_l"][0], el_y, lm["elbow_l"][2])
        lm_pose["wrist_l"] = (lm["wrist_l"][0], wr_y, lm["wrist_l"][2])
        lay_p = topo_mod.compute_biped_finger_layout(lm_pose["wrist_l"], lm_pose["elbow_l"], sides=("L", "R"))
        lat_l, lat_r = lay_p["frames"]["L"]["lat"], lay_p["frames"]["R"]["lat"]
        assert lat_l[1] > 0.0 and lat_r[1] > 0.0
        assert abs(lat_l[0] + lat_r[0]) < 1e-9 and abs(lat_l[1] - lat_r[1]) < 1e-9
        pv, pq, _ = hand_mod.build_hand_cage_mesh_data(lm_pose, side="both", wrist_mode="open")
        pst = cage_mod.verify_pure_quad_watertight(pv, pq)
        assert pst["quad_ratio_pct"] == 100.0 and pst["asymmetric_verts"] == 0 and pst["boundary_edges"] == 32
        pau = topo_mod.audit_hand_joint_topology(
            pv, _q2e(pq), lm_pose, side="both", wrist_mode="open", boundary_loop_edge_counts=[16, 16]
        )
        assert pau["status"] == "PASS", (el_y, wr_y, pau["failures"])

    # 3. Exact vertex-for-vertex 16-vert wrist match between build_biped_cage(open_wrist=True) & build_hand_cage(open)
    bv, bq, bmeta = cage_mod.build_biped_cage_mesh_data(lm, open_wrist=True)
    bst = cage_mod.verify_pure_quad_watertight(bv, bq)
    assert bst["boundary_edges"] == 32
    assert bst["non_manifold_edges"] == 0
    hv, _, _ = hand_mod.build_hand_cage_mesh_data(lm, side="both", wrist_mode="open")
    hv_quant = {(round(p[0] * 10000), round(p[1] * 10000), round(p[2] * 10000)) for p in hv}
    for s_key in ("L", "R"):
        for wp in bmeta["arms"][s_key]["wrist_ring_verts"]:
            assert (round(wp[0] * 10000), round(wp[1] * 10000), round(wp[2] * 10000)) in hv_quant

    # 4. Mitten-only biped cage MUST fail articulated hand audit (missing all 30 finger segments)
    mv, mq, _ = cage_mod.build_biped_cage_mesh_data(lm, open_wrist=False)
    mitten_au = topo_mod.audit_hand_joint_topology(mv, _q2e(mq), lm, side="both", wrist_mode="closed-stub", boundary_loops=0, boundary_edges=0)
    assert mitten_au["status"] == "FAIL"
    assert len(mitten_au["failures"]) >= 20

    # 5. Wrist boundary contract mismatches MUST fail (mode mismatch, asymmetric 14+18 loops, off-wrist centroid, omitted counts)
    ov, oq, _ = hand_mod.build_hand_cage_mesh_data(lm, side="both", wrist_mode="open")
    bad_wm = topo_mod.audit_hand_joint_topology(ov, _q2e(oq), lm, side="both", wrist_mode="closed-stub", boundary_loops=2, boundary_edges=32)
    assert bad_wm["status"] == "FAIL"
    assert bad_wm["wrist_contract"]["pass"] is False

    bad_asym = topo_mod.audit_hand_joint_topology(
        ov, _q2e(oq), lm, side="both", wrist_mode="open", boundary_loop_edge_counts=[14, 18]
    )
    assert bad_asym["status"] == "FAIL"
    assert bad_asym["wrist_contract"]["pass"] is False

    bad_centroid = topo_mod.audit_hand_joint_topology(
        ov, _q2e(oq), lm, side="both", wrist_mode="open",
        boundary_loop_edge_counts=[16, 16],
        boundary_loop_centroids=[lm["wrist_l"], (0.0, 0.0, 0.0)],
    )
    assert bad_centroid["status"] == "FAIL"
    assert bad_centroid["wrist_contract"]["pass"] is False

    bad_omitted = topo_mod.audit_hand_joint_topology(ov, _q2e(oq), lm, side="both", wrist_mode="open")
    assert bad_omitted["status"] == "FAIL"
    assert bad_omitted["wrist_contract"]["pass"] is False

    # 6. Invalid parameter rejection
    with pytest.raises(ValueError):
        hand_mod.build_hand_cage_mesh_data(lm, side="middle")
    with pytest.raises(ValueError):
        hand_mod.build_hand_cage_mesh_data(lm, wrist_mode="invalid")
    with pytest.raises(ValueError):
        topo_mod.compute_biped_finger_layout(lm["wrist_l"], lm["elbow_l"], hand_scale=-1.0)


def test_weapon_rail_bounds_and_numeric_validation() -> None:
    # 0. Bundled example RigSpec JSON SSOT round-trip (zero copied asset literals)
    ex_ws = json.loads(
        (REPO_ROOT / "configs" / "landmarks" / "biped_humanoid.example.json").read_text(encoding="utf-8")
    )["weapon_spec"]
    assert cs.WeaponSpec.validate_rest_axis(ex_ws) == (tuple(ex_ws["rest_head"]), tuple(ex_ws["rest_tail"]))
    ex_bounds = cs.WeaponSpec.resolve_rail_bounds(ex_ws)
    assert list(ex_bounds) == ex_ws["rail_bounds_y"]

    # 1. Clean synthetic math cases: symmetric, tight sword hilt, asymmetric polearm, and exact span == length_m
    sym_ws = {"length_m": 2.00, "grip_radius_m": 0.02, "grip_l_rest_offset_y": 0.25, "rail_bounds_y": [-0.90, 0.90]}
    assert cs.WeaponSpec.resolve_rail_bounds(sym_ws) == (-0.90, 0.90)
    assert cs.compute_grip_local_y_bounds((-0.90, 0.90), 0.0) == (-0.90, 0.90)
    assert cs.compute_grip_local_y_bounds((-0.90, 0.90), 0.25) == (-1.15, 0.65)
    assert cs.compute_grip_local_y_bounds((-0.90, 0.90), -0.35) == (-0.55, 1.25)

    # Tight sword hilt inside blade length
    sword_ws = {"length_m": 1.10, "grip_radius_m": 0.016, "grip_l_rest_offset_y": -0.14, "rail_bounds_y": [-0.18, 0.05]}
    assert cs.WeaponSpec.resolve_rail_bounds(sword_ws) == (-0.18, 0.05)
    assert cs.compute_grip_local_y_bounds((-0.18, 0.05), -0.14) == (-0.04, 0.19)

    # Asymmetric polearm (front +1.50 m > length_m/2=1.0 m, total span 1.90 <= 2.0 m)
    spear_ws = {"length_m": 2.00, "grip_radius_m": 0.018, "grip_l_rest_offset_y": 0.55, "rail_bounds_y": [-0.40, 1.50]}
    assert cs.WeaponSpec.resolve_rail_bounds(spear_ws) == (-0.40, 1.50)
    assert cs.compute_grip_local_y_bounds((-0.40, 1.50), 0.55) == (-0.95, 0.95)

    # Exact span == length_m boundary (float-safe with WEAPON_RAIL_SPAN_EPS_M)
    assert cs.WeaponSpec.resolve_rail_bounds(
        {"length_m": 0.30, "grip_l_rest_offset_y": 0.10, "rail_bounds_y": [-0.10, 0.20]}
    ) == (-0.10, 0.20)

    # 2. Ratio-derived rail_bounds_y (floor-quantized to 0.1 mm so 2 * half <= length_m always round-trips; REV-1)
    assert cs.WeaponSpec.resolve_rail_bounds({"length_m": 2.00, "grip_l_rest_offset_y": 0.25}) == (-0.90, 0.90)
    assert cs.WeaponSpec.resolve_rail_bounds(
        {"length_m": 0.40, "grip_l_rest_offset_y": 0.10, "rail_slide_ratio": 0.30}
    ) == (-0.12, 0.12)
    assert cs.WeaponSpec.resolve_rail_bounds({"length_m": 0.25, "grip_l_rest_offset_y": 0.05}) == (-0.1125, 0.1125)

    # REV-1 regression guard: rail_slide_ratio=0.50 on odd-4th-decimal lengths must never round up past length_m
    for odd_len, exp_half in ((0.8507, 0.4253), (0.3503, 0.1751), (0.2503, 0.1251)):
        prof_rt1 = rc.build_byomocap_rig_profile(
            name="rt1",
            armature_name="Rig",
            archetype="biped_weapon",
            weapon_spec={
                "enabled": True,
                "length_m": odd_len,
                "grip_radius_m": 0.015,
                "grip_l_rest_offset_y": 0.0,
                "rail_slide_ratio": 0.50,
            },
        ).to_json_dict()
        assert prof_rt1["weapon_spec"]["rail_bounds_y"] == [-exp_half, exp_half]
        # Re-ingesting BYORig's own emitted RigProfile["weapon_spec"] must round-trip cleanly!
        prof_rt2 = rc.build_byomocap_rig_profile(
            name="rt2",
            armature_name="Rig",
            archetype="biped_weapon",
            weapon_spec=prof_rt1["weapon_spec"],
        ).to_json_dict()
        assert prof_rt2["weapon_spec"] == prof_rt1["weapon_spec"]

    # 3. Fail-closed validation: missing required fields, mutual exclusion, null, invalid types/bounds, span > length_m
    for bad_ws in (
        None,
        "not_a_dict",
        {"grip_l_rest_offset_y": 0.25},
        {"length_m": 2.00},
        {"length_m": None, "grip_l_rest_offset_y": 0.25},
        {"length_m": 2.00, "grip_l_rest_offset_y": None},
        {"length_m": 2.00, "grip_l_rest_offset_y": 0.25, "rail_bounds_y": [-0.9, 0.9], "rail_slide_ratio": 0.45},
        {"length_m": 2.00, "grip_l_rest_offset_y": 0.25, "rail_bounds_y": None, "rail_slide_ratio": None},
        {"length_m": 2.00, "grip_l_rest_offset_y": 0.25, "rail_bounds_y": None},
        {"length_m": 2.00, "grip_l_rest_offset_y": 0.25, "rail_slide_ratio": None},
        {"length_m": 2.00, "grip_l_rest_offset_y": 0.0, "rail_bounds_y": [-0.5]},
        {"length_m": 2.00, "grip_l_rest_offset_y": 0.0, "rail_bounds_y": [-0.5, 0.0, 0.5]},
        {"length_m": 2.00, "grip_l_rest_offset_y": 0.0, "rail_bounds_y": [False, True]},
        {"length_m": 2.00, "grip_l_rest_offset_y": 0.0, "rail_bounds_y": ["-0.5", "0.5"]},
        {"length_m": 2.00, "grip_l_rest_offset_y": 0.0, "rail_bounds_y": [float("nan"), 0.5]},
        {"length_m": 2.00, "grip_l_rest_offset_y": 0.0, "rail_bounds_y": [0.0, 0.0]},
        {"length_m": 2.00, "grip_l_rest_offset_y": 0.0, "rail_bounds_y": [0.5, -0.5]},
        {"length_m": 2.00, "grip_l_rest_offset_y": 0.25, "rail_bounds_y": [0.1, 0.9]},
        {"length_m": 2.00, "grip_l_rest_offset_y": 0.95, "rail_bounds_y": [-0.5, 0.5]},
        {"length_m": 1.00, "grip_l_rest_offset_y": 0.20, "rail_bounds_y": [-0.6, 0.6]},
        {"length_m": 0.40, "grip_l_rest_offset_y": 0.28},
        {"length_m": 0.00011, "grip_l_rest_offset_y": 0.0, "rail_slide_ratio": 0.50},
        {"length_m": 2.00, "grip_l_rest_offset_y": 0.25, "rail_slide_ratio": 0.0},
        {"length_m": 2.00, "grip_l_rest_offset_y": 0.25, "rail_slide_ratio": 0.55},
        {"length_m": 2.00, "grip_l_rest_offset_y": 0.25, "rail_slide_ratio": True},
        {"length_m": 0.0, "grip_l_rest_offset_y": 0.0},
        {"length_m": float("nan"), "grip_l_rest_offset_y": 0.0},
        {"length_m": True, "grip_l_rest_offset_y": 0.0},
        {"length_m": 2.00, "grip_l_rest_offset_y": float("inf")},
        {"length_m": 2.00, "grip_l_rest_offset_y": False},
    ):
        with pytest.raises(ValueError):
            cs.WeaponSpec.resolve_rail_bounds(bad_ws)

    # 3b. compute_grip_local_y_bounds negative & overflow guards (REV-3 & REV-4)
    for bad_bounds, bad_off in (
        ([-0.5], 0.0),
        ([-0.5, 0.0, 0.5], 0.0),
        ([0.5, -0.5], 0.0),
        ([0.0, 0.0], 0.0),
        ([False, 0.5], 0.0),
        (["-0.5", 0.5], 0.0),
        ([float("nan"), 0.5], 0.0),
        ([-0.5, 0.5], float("inf")),
        ([-0.5, 0.5], True),
        ([-1e308, 1e308], 1e308),
    ):
        with pytest.raises(ValueError):
            cs.compute_grip_local_y_bounds(bad_bounds, bad_off)  # type: ignore[arg-type]

    # 4. RigSpec-only rest_head / rest_tail validation (including degenerate < 1e-3 m, 1e200 overflow, None; REV-3)
    h, t = cs.WeaponSpec.validate_rest_axis({"rest_head": [0.0, -0.2, 1.0], "rest_tail": [0.0, -0.6, 1.0]})
    assert h == (0.0, -0.2, 1.0)
    assert t == (0.0, -0.6, 1.0)
    for bad_axis in (
        None,
        "bad",
        {"rest_tail": [0.0, 1.0, 0.0]},
        {"rest_head": [0.0, 0.0, 0.0]},
        {"rest_head": [0.0, 0.0, 0.0], "rest_tail": [0.0, 0.0, 0.0]},
        {"rest_head": [0.0, 0.0, 0.0], "rest_tail": [0.0, 0.0, 0.0005]},
        {"rest_head": [0.0, float("nan"), 0.0], "rest_tail": [0.0, 1.0, 0.0]},
        {"rest_head": [-1e308, 0.0, 0.0], "rest_tail": [1e308, 0.0, 0.0]},
        {"rest_head": [True, 0.0, 0.0], "rest_tail": [0.0, 1.0, 0.0]},
        {"rest_head": [0.0, 0.0], "rest_tail": [0.0, 1.0, 0.0]},
    ):
        with pytest.raises(ValueError):
            cs.WeaponSpec.validate_rest_axis(bad_axis)

    # 5. build_byomocap_rig_profile fails closed on missing/bad armed weapon_spec and omits rail_slide_ratio/rest_*
    valid_ws = {"enabled": True, "length_m": 1.20, "grip_radius_m": 0.016, "grip_l_rest_offset_y": 0.15, "rail_slide_ratio": 0.40}
    prof_ratio = rc.build_byomocap_rig_profile(
        name="sword_hero",
        armature_name="Rig",
        character_mesh_prefix="Hero_",
        weapon_spec={**valid_ws, "rest_head": [0.0, 0.0, 1.0], "rest_tail": [0.0, -0.5, 1.0]},
        archetype="biped_weapon",
    ).to_json_dict()
    assert prof_ratio["weapon_spec"]["rail_bounds_y"] == [-0.48, 0.48]
    assert "rail_slide_ratio" not in prof_ratio["weapon_spec"]
    assert "rest_head" not in prof_ratio["weapon_spec"]
    assert "rest_tail" not in prof_ratio["weapon_spec"]

    for bad_profile_ws in (
        None,
        {"enabled": True},
        {"enabled": True, "length_m": 2.00, "grip_radius_m": 0.02},
        {"enabled": True, "length_m": 2.00, "grip_l_rest_offset_y": 0.25},
        {"enabled": True, "length_m": float("nan"), "grip_radius_m": 0.02, "grip_l_rest_offset_y": 0.25},
        {"enabled": True, "length_m": 2.00, "grip_radius_m": float("inf"), "grip_l_rest_offset_y": 0.25},
        {"enabled": True, "length_m": 2.00, "grip_radius_m": False, "grip_l_rest_offset_y": 0.25},
        {"enabled": "yes", "length_m": 2.00, "grip_radius_m": 0.02, "grip_l_rest_offset_y": 0.25},
    ):
        with pytest.raises(ValueError):
            rc.build_byomocap_rig_profile(
                name="bad_w",
                armature_name="Rig",
                character_mesh_prefix="Hero_",
                weapon_spec=bad_profile_ws,
                archetype="biped_weapon",
            )

    # Disabled weapon_spec ignores null numeric fields cleanly
    unarmed = rc.build_byomocap_rig_profile(
        name="unarmed_hero",
        armature_name="Rig",
        character_mesh_prefix="Hero_",
        weapon_spec={"enabled": False, "length_m": None, "grip_l_rest_offset_y": None},
        archetype="biped_unarmed",
    ).to_json_dict()
    assert unarmed["weapon_spec"] == {"enabled": False}


def test_stage3_manifest_target_height_and_quadruped_gate3a_defaults(tmp_path: Path) -> None:
    """Issue #38 Slice 2: AssetManifestJob dataclass + public validator + quadruped Gate3AContract helper ratio SSOT."""
    # 1. All bundled example manifests parse cleanly into typed AssetManifestJob instances
    for m_path in (
        REPO_ROOT / "configs/manifests/biped_character.example.json",
        REPO_ROOT / "configs/manifests/prop_or_creature.example.json",
    ):
        data = json.loads(m_path.read_text(encoding="utf-8"))
        for job in data["jobs"]:
            parsed_job = cs.AssetManifestJob.from_dict(job, require_views=True, source=str(m_path))
            assert parsed_job.target_height_m == float(job["target_height_m"])
            assert parsed_job.target_height_m > 0.0

    # 2. Fail-closed on missing/null/non-positive/bool/non-finite target_height_m and malformed views/mirror_from (REV-3)
    for bad_job in (
        {"name": "no_height", "asset_role": "body"},
        {"name": "null_height", "asset_role": "prop", "target_height_m": None},
        {"name": "zero_height", "asset_role": "prop", "target_height_m": 0.0},
        {"name": "neg_height", "asset_role": "body", "target_height_m": -1.8},
        {"name": "bool_height", "asset_role": "body", "target_height_m": True},
        {"name": "str_height", "asset_role": "body", "target_height_m": "1.80"},
        {"name": "nan_height", "asset_role": "creature", "target_height_m": float("nan")},
        {"name": "inf_height", "asset_role": "garment", "target_height_m": float("inf")},
        {"name": "null_views", "target_height_m": 1.0, "views": None},
        {"name": "null_mirror", "target_height_m": 1.0, "mirror_from": None},
        {"name": "list_mirror", "target_height_m": 1.0, "mirror_from": []},
        {"name": "str_mirror", "target_height_m": 1.0, "mirror_from": ""},
        {"name": "bool_mirror", "target_height_m": 1.0, "mirror_from": False},
        {"name": "zero_mirror", "target_height_m": 1.0, "mirror_from": 0},
        {"name": "blank_mirror", "target_height_m": 1.0, "mirror_from": {"   ": "a.png"}},
    ):
        with pytest.raises(ValueError):
            cs.AssetManifestJob.from_dict(bad_job)

    dummy_glb = tmp_path / "dummy.glb"
    for bad_h in (0.0, -0.5, True, False, "1.0", float("nan"), float("inf")):
        with pytest.raises(ValueError, match="target_height_m"):
            rm3d.audit_glb(dummy_glb, asset_role="prop", target_height_m=bad_h)  # type: ignore[arg-type]

    # 3. Public cs.validate_finite_float contract
    assert cs.validate_finite_float(-2.5, "x") == -2.5
    assert cs.validate_finite_float(1.25, "x", positive=True) == 1.25
    for bad_val, pos in ((0.0, True), (-1.0, True), (True, False), (False, True), ("1.0", False), (float("nan"), False)):
        with pytest.raises(ValueError):
            cs.validate_finite_float(bad_val, "x", positive=pos)

    # 4. Typed QuadrupedGate3AContract SSOT includes dimensionless helper segment ratios
    q_defaults = cs.DEFAULT_GATE3A_CONTRACTS["quadruped"]
    assert isinstance(q_defaults, cs.QuadrupedGate3AContract)
    for ratio in (
        q_defaults.min_elbow_helper_seg_ratio,
        q_defaults.min_stifle_helper_seg_ratio,
        q_defaults.min_hock_helper_seg_ratio,
    ):
        assert 0.0 < ratio < 0.1

    # 5. verify_glbs returns typed Gate3BContract matching DEFAULT_PROP_EXTENT_TOL_RATIO
    import verify_glbs as vg

    prof_p = tmp_path / "tol_prof.json"
    prof_p.write_text(
        json.dumps(
            {
                "name": "tol_test",
                "weapon_spec": {"enabled": True, "length_m": 2.0},
            }
        ),
        encoding="utf-8",
    )
    derived = vg.resolve_contract_from_rig_profile(prof_p)
    assert isinstance(derived, cs.Gate3BContract)
    assert derived.min_max_extent_m == round(2.0 * (1.0 - vg.DEFAULT_PROP_EXTENT_TOL_RATIO), vg.PROP_EXTENT_DECIMALS)
    assert derived.max_max_extent_m == round(2.0 * (1.0 + vg.DEFAULT_PROP_EXTENT_TOL_RATIO), vg.PROP_EXTENT_DECIMALS)


def test_rig_mechanics_contract_resolution_and_fail_closed() -> None:
    """Issue #38 Slice 2: frozen dataclass SSOT for RigSpec['rig_mechanics'], BakeProfile, and example JSON parity."""
    # 1. Omitted / empty resolves to exact frozen dataclass SSOT defaults; explicit null fails closed (REV-1)
    assert cs.BipedRigMechanics.from_rig_spec({}) == cs.BipedRigMechanics()
    assert cs.BipedRigMechanics.from_dict({}) == cs.BipedRigMechanics()
    assert cs.QuadrupedRigMechanics.from_rig_spec({}) == cs.QuadrupedRigMechanics()
    assert cs.QuadrupedRigMechanics.from_dict({}) == cs.QuadrupedRigMechanics()
    with pytest.raises(ValueError):
        cs.BipedRigMechanics.from_dict(None)
    with pytest.raises(ValueError):
        cs.BipedRigMechanics.from_rig_spec({"rig_mechanics": None})
    with pytest.raises(ValueError):
        cs.QuadrupedRigMechanics.from_dict(None)
    with pytest.raises(ValueError):
        cs.QuadrupedRigMechanics.from_rig_spec({"rig_mechanics": None})

    # 2. Partial data-driven overrides preserve untouched defaults
    biped_ovr = cs.BipedRigMechanics.from_dict(
        {
            "clavicle_auto_influence": 0.22,
            "clavicle_limit_max_x_deg": 24.0,
            "forearm_twist_factors": [0.35, 0.75],
            "shoulder_push_ratio": 0.032,
            "elbow_pole_offset_ratio": [0.20, 0.90, -0.08],
        }
    )
    assert biped_ovr.clavicle_auto_influence == 0.22
    assert biped_ovr.clavicle_limit_max_x_deg == 24.0
    assert biped_ovr.forearm_twist_factors == (0.35, 0.75)
    assert biped_ovr.shoulder_push_ratio == 0.032
    assert biped_ovr.elbow_pole_offset_ratio == (0.20, 0.90, -0.08)
    assert biped_ovr.elbow_push_ratio == cs.BipedRigMechanics().elbow_push_ratio

    quad_ovr = cs.QuadrupedRigMechanics.from_dict(
        {
            "pelvis_head_x_ratio": 0.30,
            "joint_helper_push_gain_ratio": 0.12,
        }
    )
    assert quad_ovr.pelvis_head_x_ratio == 0.30
    assert quad_ovr.joint_helper_push_gain_ratio == 0.12
    assert quad_ovr.joint_helper_len_ratio == cs.QuadrupedRigMechanics().joint_helper_len_ratio

    # 3. Fail-closed on unknown keys, null values, wrong types, bools, NaN/Inf, out-of-range values
    for bad_biped in (
        "bad",
        [],
        {"unknown_knob": 1.0},
        {"clavicle_auto_influence": None},
        {"clavicle_auto_influence": True},
        {"clavicle_auto_influence": -0.01},
        {"clavicle_auto_influence": 1.05},
        {"shoulder_bisect_influence": 1.5},
        {"clavicle_limit_min_x_deg": 5.0},
        {"clavicle_limit_min_x_deg": -95.0},
        {"clavicle_limit_max_x_deg": -1.0},
        {"clavicle_limit_max_x_deg": 95.0},
        {"clavicle_limit_protract_deg": -2.0},
        {"clavicle_limit_retract_deg": 91.0},
        {"forearm_twist_factors": [0.45]},
        {"forearm_twist_factors": [0.45, 1.2]},
        {"forearm_twist_factors": [False, 0.85]},
        {"elbow_pole_offset_ratio": [0.1, 0.2]},
        {"elbow_pole_offset_ratio": [0.1, float("nan"), 0.0]},
        {"shoulder_push_ratio": -0.001},
        {"elbow_push_ratio": float("inf")},
        {"shoulder_push_ramp_span_rad": 0.0},
        {"elbow_push_ramp_span_rad": -0.5},
        {"hand_tip_len_ratio": 0.0},
        {"elbow_helper_len_ratio": 0.0},
    ):
        with pytest.raises(ValueError):
            cs.BipedRigMechanics.from_dict(bad_biped)

    for bad_quad in (
        "bad",
        [],
        {"unknown_knob": 0.5},
        {"pelvis_head_x_ratio": None},
        {"pelvis_head_x_ratio": -0.1},
        {"pelvis_head_x_ratio": 1.0},
        {"pelvis_head_x_ratio": True},
        {"joint_helper_off_ratio": -0.05},
        {"joint_helper_len_ratio": 0.0},
        {"joint_helper_push_gain_ratio": -0.01},
        {"joint_helper_push_gain_ratio": float("nan")},
    ):
        with pytest.raises(ValueError):
            cs.QuadrupedRigMechanics.from_dict(bad_quad)

    # 4. Bidirectional SSOT parity lock: ALL bundled example JSONs (RigSpec, AssetManifest, BakeProfile) match dataclass defaults
    biped_ex = json.loads((REPO_ROOT / "configs/landmarks/biped_humanoid.example.json").read_text(encoding="utf-8"))
    assert biped_ex["rig_mechanics"] == cs.BipedRigMechanics().to_json_dict()

    quad_ex = json.loads((REPO_ROOT / "configs/landmarks/quadruped_feline.example.json").read_text(encoding="utf-8"))
    assert quad_ex["rig_mechanics"] == cs.QuadrupedRigMechanics().to_json_dict()

    bake_ex_path = REPO_ROOT / "configs/bake_profiles/default.example.json"
    bake_ex_raw = json.loads(bake_ex_path.read_text(encoding="utf-8"))
    bake_ex_parsed = cs.BakeProfile.from_json_file(bake_ex_path)
    assert bake_ex_parsed.to_json_dict() == cs.BakeProfile().to_json_dict()
    assert {k: v for k, v in bake_ex_raw.items() if k not in ("name", "description")} == cs.BakeProfile().to_json_dict()

    for m_path in (
        REPO_ROOT / "configs/manifests/biped_character.example.json",
        REPO_ROOT / "configs/manifests/prop_or_creature.example.json",
    ):
        m_data = json.loads(m_path.read_text(encoding="utf-8"))
        for job in m_data["jobs"]:
            assert job.get("fov") == cs.DEFAULT_MANIFEST_FOV_DEG
            assert job.get("seed") == cs.DEFAULT_MANIFEST_SEED

    # 5. REV-6 regression guards: direct __post_init__ checks, WeaponSpec null/whitespace guards, immutable frozen maps
    with pytest.raises(ValueError):
        cs.BakeProfile(pack_orm="no")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        cs.BakeProfile(bake_ao=1)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        cs.AssetManifestJob(name="x", target_height_m=1.0, views="not_a_tuple")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        cs.EngineContract(pure_lbs_max_weights=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        cs.EngineContract(pure_lbs_preserve_volume="no")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        cs.Gate3BContract(min_max_extent_m=float("nan"))
    with pytest.raises(ValueError):
        cs.Gate3BContract(expected_joints=True)  # type: ignore[arg-type]

    base_armed = {"enabled": True, "length_m": 2.0, "grip_radius_m": 0.02, "grip_l_rest_offset_y": 0.2}
    for bad_ws in (
        {**base_armed, "enabled": None},
        {**base_armed, "rest_head": None, "rest_tail": None},
        {**base_armed, "weapon_socket": "   "},
        {**base_armed, "weapon_socket": 123},
        {**base_armed, "parent_bone": ""},
    ):
        with pytest.raises(ValueError):
            cs.WeaponSpec.from_dict(bad_ws)

    # Frozen RigProfile and AuditRomContext must not allow in-place dict mutation or caller aliasing
    rp = rc.build_byomocap_rig_profile(
        name="immut_hero",
        armature_name="Immut_Rig",
        archetype="biped_unarmed",
        weapon_spec={"enabled": False},
    )
    assert rp.def_bones is not None
    with pytest.raises(TypeError):
        rp.def_bones["root"] = "MUTATED"  # type: ignore[index]

    caller_spec = {
        "archetype": "biped_weapon",
        "footwear_meshes": {"L": "Shoe_L", "R": "Shoe_R"},
        "weapon_spec": {"enabled": True, "weapon_socket": "DEF-weapon_root", "length_m": 2.0},
    }
    audit_ctx = rc.resolve_audit_rom_context(default_archetype="biped_weapon", rig_spec=caller_spec)
    caller_spec["footwear_meshes"]["L"] = "CHANGED"  # type: ignore[index]
    assert audit_ctx.footwear_meshes is not None and audit_ctx.footwear_meshes["L"] == "Shoe_L"
    with pytest.raises(TypeError):
        audit_ctx.footwear_meshes["L"] = "MUTATED"  # type: ignore[index]

    with pytest.raises(ValueError):
        rc.build_byomocap_rig_profile(
            name="bad_tail_bool",
            armature_name="Quad_Rig",
            archetype="quadruped",
            tail_segments=True,  # type: ignore[arg-type]
        )
