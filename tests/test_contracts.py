from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts" / "local"))
sys.path.insert(0, str(REPO_ROOT / "scripts" / "colab"))

import pack_pbr_orm as orm  # noqa: E402
import prepare_views as pv  # noqa: E402
import rig_contract as rc  # noqa: E402
import run_multiview_3d as rm3d  # noqa: E402


def test_rig_profile_contract_matches_byomocap_schema() -> None:
    prof = rc.build_byomocap_rig_profile(
        name="warrior_arp_staff",
        armature_name="Warrior_Rig",
        character_mesh_prefix="Warrior_",
        weapon_mesh_name="Weapon_Staff",
        footwear_meshes={"L": "Warrior_Footwear_L", "R": "Warrior_Footwear_R"},
        weapon_spec={"length_m": 2.14, "grip_radius_m": 0.019, "grip_l_rest_offset_y": 0.28},
        archetype="biped_weapon",
    )
    required_top_keys = {
        "name",
        "armature_name",
        "weapon_mesh_name",
        "character_mesh_prefix",
        "footwear_meshes",
        "weapon_spec",
        "smpl_to_ctrl",
        "def_bones",
        "ctrl_prefixes",
    }
    assert required_top_keys.issubset(prof.keys())
    assert len(prof["smpl_to_ctrl"]) == 20
    assert prof["weapon_spec"]["ctrl_weapon_bone"] == "CTRL-weapon"

    # Non-humanoid archetype omits SMPL mapping cleanly
    q_prof = rc.build_byomocap_rig_profile(
        name="tiger_quadruped",
        armature_name="Tiger_Rig",
        archetype="quadruped",
    )
    assert "smpl_to_ctrl" not in q_prof
    assert q_prof["archetype"] == "quadruped"


def test_prepare_views_splits_prop_and_humanoid_sheets(tmp_path: Path) -> None:
    # Synthetic 3-view prop turnaround on neutral grey background
    img = np.full((300, 960, 3), 200, dtype=np.uint8)
    for cx in (160, 480, 800):
        img[60:240, cx - 60 : cx + 60] = (40, 80, 140)
    sheet_p = tmp_path / "prop_sheet.png"
    Image.fromarray(img).save(sheet_p)

    out_dir = tmp_path / "prop_views"
    metrics = pv.split_turnaround_sheet(
        sheet_path=sheet_p,
        out_dir=out_dir,
        view_names=["prop_front.png", "prop_back.png", "prop_side.png"],
        asset_type="prop",
        size=256,
        min_width_px=40,
    )
    assert metrics["anchor"] == "center"
    assert "armpit_3seg_slices" not in metrics
    assert metrics["top_alignment_spread_pct"] == 0.0
    for nm in ("prop_front.png", "prop_back.png", "prop_side.png"):
        p = out_dir / nm
        assert p.exists()
        assert Image.open(p).size == (256, 256)


def test_stage2_unet_selection_and_manifest_prompt() -> None:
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
    arr = np.asarray(Image.open(out_p))
    assert arr.shape == (64, 64, 3)
    assert abs(int(arr[0, 0, 0]) - 204) <= 1  # R = AO
    assert abs(int(arr[0, 0, 1]) - 128) <= 1  # G = Roughness clamped to 0.50
    assert abs(int(arr[0, 0, 2]) - 128) <= 1  # B = Metallic
