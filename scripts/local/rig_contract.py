"""BYORig — Asset-Agnostic Rig, Skinning Registry & Export Contract Layer (`rig_contract.py`).

Defines the universal handoff contract between BYORig (geometry/rigging upstream),
BYOMocap (motion upstream), and downstream game engines (Godot 4 / Unity / Unreal):
  - Pure `DEF-*` deformation hierarchy verification (humanoids, quadrupeds, articulated props)
  - Pure-LBS skinning enforcement & audit (`use_deform_preserve_volume = False`, `max_weights <= 4`)
  - Complete BYOMocap-compatible `RigProfile` emission (static & dynamic armature extraction)
  - Pure-Python `RigRegistry` + `--plugin` loader (`register(registry)`) for Stage 5
    `SkinningStrategy` and `Gate3AContract` injection
  - Decoupled glTF 2.0 exporters for rigged models, bundled creatures, and static props.

Pure-Python contract helpers (`build_byomocap_rig_profile`, `write_rig_profile`,
`RigRegistry`, `create_default_rig_registry`, `mirror_x`) work without `bpy`.
"""
from __future__ import annotations

from collections.abc import Mapping
import contextlib
from dataclasses import fields
import importlib.util
import json
import os
import sys
from pathlib import Path
from typing import Any, Callable, Sequence

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

import contract_schemas as cs  # noqa: E402
from contract_schemas import (  # noqa: E402
    AssetManifestJob,
    AuditRomContext,
    BakeProfile,
    BipedGate3AContract,
    BipedRigMechanics,
    BUILTIN_GATE3A_CONTRACTS,
    BUILTIN_SKINNING_STRATEGIES,
    DEFAULT_BIPED_CLAVICLE_AUTO_BONES,
    DEFAULT_BIPED_CTRL_BONES,
    DEFAULT_BIPED_DEF_BONES,
    DEFAULT_GATE3A_CONTRACTS,
    DEFAULT_PURE_LBS_MAX_WEIGHTS,
    DEFAULT_QUADRUPED_CTRL_BONES,
    DEFAULT_QUADRUPED_DEF_BONES,
    DEFAULT_WEAPON_RAIL_SLIDE_RATIO,
    EngineContract,
    Gate3AContract,
    Gate3BContract,
    MAX_WEAPON_RAIL_SLIDE_RATIO,
    MIN_WEAPON_REST_AXIS_LEN_M,
    QuadrupedGate3AContract,
    QuadrupedRigMechanics,
    RigProfile,
    VALID_ARCHETYPES,
    VALID_ASSET_ROLES,
    WEAPON_RAIL_DERIVED_QUANT,
    WEAPON_RAIL_LOCAL_DECIMALS,
    WEAPON_RAIL_SPAN_EPS_M,
    WeaponSpec,
    compute_grip_local_y_bounds,
    validate_finite_float,
    validate_single_segment_filename,
)

__all__ = [
    "BUILTIN_GATE3A_CONTRACTS",
    "BUILTIN_SKINNING_STRATEGIES",
    "BYTES_PER_MB",
    "DEFAULT_BIPED_CLAVICLE_AUTO_BONES",
    "DEFAULT_BIPED_CTRL_BONES",
    "DEFAULT_BIPED_DEF_BONES",
    "DEFAULT_GATE3A_CONTRACTS",
    "DEFAULT_PURE_LBS_MAX_WEIGHTS",
    "DEFAULT_QUADRUPED_CTRL_BONES",
    "DEFAULT_QUADRUPED_DEF_BONES",
    "DEFAULT_WEAPON_RAIL_SLIDE_RATIO",
    "DEFAULT_WEIGHT_CLEAN_THRESHOLD",
    "DEFAULT_WEIGHT_EPS",
    "HELPER_APEX_BACK_PROJ_MULT",
    "HELPER_APEX_FALLOFF_EXP",
    "HELPER_APEX_MIN_WEIGHT",
    "HELPER_APEX_PEAK_WEIGHT",
    "HELPER_APEX_RADIUS_MULT",
    "MAX_WEAPON_RAIL_SLIDE_RATIO",
    "MIN_BLENDER_VERSION",
    "MIN_HELPER_BONE_LEN_M",
    "MIN_HELPER_DIR_LEN_M",
    "MIN_WEAPON_REST_AXIS_LEN_M",
    "TRANSFER_WEIGHT_SUM_EPS",
    "VALID_ARCHETYPES",
    "VALID_ASSET_ROLES",
    "WEAPON_RAIL_DERIVED_QUANT",
    "WEAPON_RAIL_LOCAL_DECIMALS",
    "WEAPON_RAIL_SPAN_EPS_M",
    "AssetManifestJob",
    "AuditRomContext",
    "BakeProfile",
    "BipedGate3AContract",
    "BipedRigMechanics",
    "EngineContract",
    "Gate3AContract",
    "Gate3BContract",
    "QuadrupedGate3AContract",
    "QuadrupedRigMechanics",
    "RigProfile",
    "RigRegistry",
    "SkinningStrategyFn",
    "WeaponSpec",
    "apply_skinning_plan",
    "audit_pure_lbs_meshes",
    "build_byomocap_rig_profile",
    "check_blender_version",
    "compute_grip_local_y_bounds",
    "create_default_rig_registry",
    "enforce_pure_lbs_modifiers",
    "export_rigged_model_glb",
    "export_static_prop_glb",
    "extract_armature_rig_profile",
    "load_rig_profile",
    "mirror_x",
    "resolve_audit_rom_context",
    "resolve_skinning_arg",
    "restore_blender_selection_state",
    "save_blender_selection_state",
    "skin_auto_heat",
    "skin_rigid_bone",
    "skin_surface_transfer",
    "validate_finite_float",
    "validate_single_segment_filename",
    "verify_pure_def_tree",
    "write_rig_profile",
]

# Blender minimum version, Pure-LBS weight hygiene, helper-apex skinning, and GLB telemetry constants
MIN_BLENDER_VERSION: tuple[int, int, int] = (5, 2, 0)  # Minimum supported Blender version (verified on 5.2.1 LTS)
DEFAULT_WEIGHT_EPS = 1e-4  # Minimum vertex weight treated as non-zero during Pure-LBS audit and transfer
DEFAULT_WEIGHT_CLEAN_THRESHOLD = 0.01  # Weight prune floor applied by vertex_group_clean before 4-bone cap
MIN_HELPER_BONE_LEN_M = 0.03  # Minimum helper bone length (m) for radial apex falloff sizing
MIN_HELPER_DIR_LEN_M = 1e-6  # Minimum helper axis length (m) before falling back to +Z
HELPER_APEX_RADIUS_MULT = 2.2  # Radial hemisphere influence radius relative to helper bone length
HELPER_APEX_BACK_PROJ_MULT = 0.35  # Posterior cutoff along helper axis (multiples of helper length)
HELPER_APEX_PEAK_WEIGHT = 0.30  # Peak Pure-LBS anti-collapse helper vertex weight at bone head
HELPER_APEX_FALLOFF_EXP = 1.5  # Radial falloff exponent for helper apex weights
HELPER_APEX_MIN_WEIGHT = 0.02  # Minimum helper apex weight written to a vertex group
TRANSFER_WEIGHT_SUM_EPS = 1e-6  # Minimum summed weight floor before normalizing transferred weights
BYTES_PER_MB = 1e6  # Decimal megabyte divisor for exported GLB size telemetry

_BIPED_GATE3A_ONLY_FIELDS: frozenset[str] = frozenset(f.name for f in fields(BipedGate3AContract)) - frozenset(
    f.name for f in fields(QuadrupedGate3AContract)
)
_QUADRUPED_GATE3A_ONLY_FIELDS: frozenset[str] = frozenset(f.name for f in fields(QuadrupedGate3AContract)) - frozenset(
    f.name for f in fields(BipedGate3AContract)
)

SkinningStrategyFn = Callable[[Any, list[Any], dict[str, Any], dict[str, Any]], dict[str, Any]]


def mirror_x(pt: Sequence[float]) -> tuple[float, float, float]:
    """Mirror a 3D coordinate across the bilateral symmetry plane `X = 0`."""
    return (-float(pt[0]), float(pt[1]), float(pt[2]))


def check_blender_version(min_version: tuple[int, int, int] = MIN_BLENDER_VERSION) -> None:
    """Fail fast when executed under an unsupported Blender version."""
    import bpy

    if bpy.app.version < min_version:
        min_s = ".".join(str(v) for v in min_version)
        raise RuntimeError(
            f"BYORig requires Blender {min_s}+ (verified on 5.2.1 LTS), got {bpy.app.version_string}."
        )


def build_byomocap_rig_profile(
    name: str,
    armature_name: str,
    character_mesh_prefix: str = "",
    weapon_mesh_name: str = "",
    footwear_meshes: Mapping[str, str] | None = None,
    weapon_spec: WeaponSpec | Mapping[str, Any] | None = None,
    archetype: str = "biped_weapon",
    description: str = "",
    *,
    export_names: Mapping[str, str] | None = None,
    def_bones: Mapping[str, str] | None = None,
    ctrl_bones: Mapping[str, str] | None = None,
    clavicle_auto_bones: Mapping[str, str] | None = None,
    root_ctrl: str | None = None,
    stance: str | None = None,
    tail_segments: int | None = None,
    deform_bone_count: int | None = None,
) -> RigProfile:
    """Build a typed BYOMocap- & Gate-3B-compatible `RigProfile` dataclass from a BYORig `RigSpec`."""
    default_enabled = archetype == "biped_weapon" or bool(weapon_mesh_name)
    ws_obj = (
        weapon_spec
        if isinstance(weapon_spec, WeaponSpec)
        else WeaponSpec.from_dict(weapon_spec, default_enabled=default_enabled, source="RigProfile")
    )
    weapon_socket = ws_obj.weapon_socket if ws_obj.enabled else ""
    is_biped = archetype.startswith("biped")

    clean_export: dict[str, str] | None = None
    if export_names:
        tmp_exp: dict[str, str] = {}
        for k in ("model", "anims", "prop"):
            if export_names.get(k):
                tmp_exp[k] = validate_single_segment_filename(export_names[k], f"export_names.{k}")
        if tmp_exp:
            clean_export = tmp_exp

    if clavicle_auto_bones is not None:
        if not isinstance(clavicle_auto_bones, Mapping):
            raise ValueError(f"clavicle_auto_bones must be a dict, got {type(clavicle_auto_bones).__name__}")
        clean_clav_auto: dict[str, str] = {}
        for side_k, bone_v in clavicle_auto_bones.items():
            if side_k not in ("L", "R"):
                raise ValueError(f"clavicle_auto_bones keys must be 'L' or 'R', got {side_k!r}")
            if not isinstance(bone_v, str) or not bone_v.strip():
                raise ValueError(f"clavicle_auto_bones[{side_k!r}] must be a non-empty bone name, got {bone_v!r}")
            clean_clav_auto[side_k] = bone_v.strip()
        if clean_clav_auto:
            if not is_biped:
                raise ValueError(
                    f"clavicle_auto_bones is only supported for biped archetypes, got archetype={archetype!r}"
                )
            if set(clean_clav_auto) != {"L", "R"}:
                raise ValueError(
                    f"clavicle_auto_bones must specify both 'L' and 'R' when non-empty, got {sorted(clean_clav_auto)}"
                )
    else:
        clean_clav_auto = dict(DEFAULT_BIPED_CLAVICLE_AUTO_BONES) if is_biped else {}

    if is_biped:
        resolved_ctrl = dict(ctrl_bones) if ctrl_bones else dict(DEFAULT_BIPED_CTRL_BONES)
        resolved_def = dict(def_bones) if def_bones else dict(DEFAULT_BIPED_DEF_BONES)
        engine_contract = EngineContract(
            def_prefix="DEF-",
            pure_lbs_preserve_volume=False,
            pure_lbs_max_weights=DEFAULT_PURE_LBS_MAX_WEIGHTS,
            weapon_socket=weapon_socket,
            animations_importer="animation_library",
            godot_humanoid_retarget=False,
        )
        return RigProfile(
            name=name,
            archetype=archetype,
            description=description or f"Auto-emitted BYORig RigProfile ({archetype}) for BYOMocap & Gate-3B handoff.",
            armature_name=armature_name,
            weapon_mesh_name=weapon_mesh_name if ws_obj.enabled else "",
            character_mesh_prefix=character_mesh_prefix,
            root_ctrl=root_ctrl or "CTRL-root",
            footwear_meshes=dict(footwear_meshes) if footwear_meshes else {"L": "", "R": ""},
            ctrl_prefixes={"body_ctrl": "CTRL-", "finger_ctrl": "CTRL-", "finger_def": "DEF-"},
            weapon_spec=ws_obj,
            export_names=clean_export,
            ctrl_bones=resolved_ctrl,
            def_bones=resolved_def,
            clavicle_auto_bones=clean_clav_auto or None,
            engine_contract=engine_contract,
            deform_bone_count=deform_bone_count,
        )

    if archetype == "quadruped":
        resolved_def = dict(def_bones) if def_bones else dict(DEFAULT_QUADRUPED_DEF_BONES)
        resolved_ctrl = dict(ctrl_bones) if ctrl_bones else dict(DEFAULT_QUADRUPED_CTRL_BONES)
    else:
        resolved_def = dict(def_bones) if def_bones else None
        resolved_ctrl = dict(ctrl_bones) if ctrl_bones else None

    engine_contract = EngineContract(
        def_prefix="DEF-",
        pure_lbs_preserve_volume=False,
        pure_lbs_max_weights=DEFAULT_PURE_LBS_MAX_WEIGHTS,
        weapon_socket=weapon_socket,
        animations_importer="scene",
        godot_humanoid_retarget=None,
    )
    return RigProfile(
        name=name,
        archetype=archetype,
        description=description or f"Auto-emitted BYORig RigProfile ({archetype}) for BYOMocap & Gate-3B handoff.",
        armature_name=armature_name,
        weapon_mesh_name=weapon_mesh_name if ws_obj.enabled else "",
        character_mesh_prefix=character_mesh_prefix,
        root_ctrl=root_ctrl or "root",
        weapon_spec=ws_obj,
        export_names=clean_export,
        def_bones=resolved_def,
        ctrl_bones=resolved_ctrl,
        stance=str(stance) if (archetype == "quadruped" and stance) else None,
        tail_segments=(
            cs.validate_int(tail_segments, "tail_segments", min_value=0)
            if (archetype == "quadruped" and tail_segments is not None)
            else None
        ),
        engine_contract=engine_contract,
        deform_bone_count=deform_bone_count,
    )


def extract_armature_rig_profile(
    arm_obj,
    *,
    name: str,
    archetype: str,
    character_mesh_prefix: str = "",
    weapon_mesh_name: str = "",
    footwear_meshes: Mapping[str, str] | None = None,
    weapon_spec: WeaponSpec | Mapping[str, Any] | None = None,
    export_names: Mapping[str, str] | None = None,
    stance: str | None = None,
    tail_segments: int | None = None,
    description: str = "",
) -> RigProfile:
    """Extract a typed dynamic `RigProfile` directly from a live Blender armature's actual `DEF-*` & control bones."""
    all_bones = {b.name: b for b in arm_obj.data.bones}
    deform_names = sorted(b.name for b in arm_obj.data.bones if b.use_deform)
    is_biped = archetype.startswith("biped")

    clav_auto_map: dict[str, str] | None = None
    if is_biped:
        def_map = {k: v for k, v in DEFAULT_BIPED_DEF_BONES.items() if v in all_bones}
        if not def_map:
            def_map = dict(DEFAULT_BIPED_DEF_BONES)
        ctrl_map = {k: v for k, v in DEFAULT_BIPED_CTRL_BONES.items() if v in all_bones}
        if not ctrl_map:
            ctrl_map = dict(DEFAULT_BIPED_CTRL_BONES)
        clav_auto_map = {k: v for k, v in DEFAULT_BIPED_CLAVICLE_AUTO_BONES.items() if v in all_bones}
        root_ctrl = "CTRL-root" if "CTRL-root" in all_bones else "root"
    elif archetype == "quadruped":
        def_map = {k: v for k, v in DEFAULT_QUADRUPED_DEF_BONES.items() if v in all_bones}
        for bn in deform_names:
            if bn not in def_map.values():
                sem_key = bn[4:] if bn.startswith("DEF-") else bn
                def_map[sem_key] = bn
        ctrl_map = {k: v for k, v in DEFAULT_QUADRUPED_CTRL_BONES.items() if v in all_bones}
        for bn in sorted(all_bones):
            if bn.startswith("tail.") and not all_bones[bn].use_deform:
                ctrl_map[bn] = bn
        root_ctrl = "root" if "root" in all_bones else ("CTRL-root" if "CTRL-root" in all_bones else "")
    else:
        def_map = {(bn[4:] if bn.startswith("DEF-") else bn): bn for bn in deform_names}
        ctrl_map = {
            b.name: b.name
            for b in arm_obj.data.bones
            if not b.use_deform and not b.name.startswith(("MCH-", "ORG-", "WGT-"))
        }
        root_ctrl = "CTRL-root" if "CTRL-root" in all_bones else ("root" if "root" in all_bones else "")

    return build_byomocap_rig_profile(
        name=name,
        armature_name=arm_obj.name,
        character_mesh_prefix=character_mesh_prefix,
        weapon_mesh_name=weapon_mesh_name,
        footwear_meshes=footwear_meshes,
        weapon_spec=weapon_spec,
        archetype=archetype,
        description=description,
        export_names=export_names,
        def_bones=def_map,
        ctrl_bones=ctrl_map,
        clavicle_auto_bones=clav_auto_map,
        root_ctrl=root_ctrl or None,
        stance=stance,
        tail_segments=tail_segments,
        deform_bone_count=len(deform_names),
    )


def write_rig_profile(profile: RigProfile | dict[str, Any], out_path: str | Path) -> Path:
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = profile.to_json_dict() if isinstance(profile, RigProfile) else profile
    p.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return p


def load_rig_profile(profile_path: str | Path) -> dict[str, Any]:
    """Load a `RigProfile` JSON and reject legacy `smpl_to_ctrl` / `weapon_spec.weapon_bone` keys fail-closed."""
    p = Path(profile_path)
    if not p.is_file():
        raise FileNotFoundError(f"RigProfile not found: {p}")
    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"RigProfile must be a JSON object: {p}")
    if "smpl_to_ctrl" in data:
        raise ValueError(
            f"Legacy key 'smpl_to_ctrl' in {p} is no longer supported; use 22-key canonical 'ctrl_bones'."
        )
    WeaponSpec.validate_raw_dict(data.get("weapon_spec"), source=str(p))
    return data


def resolve_audit_rom_context(
    *,
    default_archetype: str,
    rig_profile_path: str | Path | None = None,
    rig_spec: dict[str, Any] | None = None,
    armature_name: str = "",
    mesh_prefix: str = "",
) -> AuditRomContext:
    """Resolve `--audit-rom-only` armature/mesh selection and `--profile-out` metadata as a typed `AuditRomContext`.

    Precedence for lookup targets: explicit CLI flags > `RigProfile` > `RigSpec` > empty.
    Precedence for emitted metadata: `RigSpec` > `RigProfile` > defaults.
    """
    prof = load_rig_profile(rig_profile_path) if rig_profile_path else {}
    spec = rig_spec if isinstance(rig_spec, dict) else {}
    WeaponSpec.validate_raw_dict(spec.get("weapon_spec"), source="RigSpec")

    resolved_armature = (
        str(armature_name).strip()
        or str(prof.get("armature_name") or "").strip()
        or str(spec.get("armature_name") or "").strip()
    )
    resolved_mesh_prefix = (
        str(mesh_prefix).strip()
        or str(prof.get("character_mesh_prefix") or "").strip()
        or str(spec.get("character_mesh_prefix") or "").strip()
    )
    resolved_archetype = str(spec.get("archetype") or prof.get("archetype") or default_archetype).strip()

    if "weapon_spec" in spec:
        weapon_spec = spec.get("weapon_spec")
    elif spec.get("archetype") == "biped_unarmed":
        weapon_spec = {"enabled": False}
    else:
        weapon_spec = prof.get("weapon_spec")
    weapon_mesh_name = (
        str(spec.get("weapon_mesh_name") or "")
        if "weapon_mesh_name" in spec
        else ("" if spec.get("archetype") == "biped_unarmed" else str(prof.get("weapon_mesh_name") or ""))
    )
    footwear_meshes = spec.get("footwear_meshes") if "footwear_meshes" in spec else prof.get("footwear_meshes")
    export_names = spec.get("export_names") if "export_names" in spec else prof.get("export_names")
    stance = spec.get("stance") if "stance" in spec else prof.get("stance")
    tail_segments = spec.get("tail_segments") if "tail_segments" in spec else prof.get("tail_segments")

    return AuditRomContext(
        armature_name=resolved_armature,
        mesh_prefix=resolved_mesh_prefix,
        archetype=resolved_archetype,
        weapon_mesh_name=weapon_mesh_name,
        footwear_meshes=footwear_meshes,
        weapon_spec=weapon_spec,
        export_names=export_names,
        stance=stance,
        tail_segments=tail_segments,
    )


# ---------------------------------------------------------------------------
# Pure-Python Stage 5 Registry & `--plugin` Loader (Symmetric with BYOMocap)
# ---------------------------------------------------------------------------


def _build_gate3a_contract(
    raw: Gate3AContract | dict[str, Any],
    base: Gate3AContract,
    *,
    name_override: str | None = None,
    source: str = "Gate3AContract",
) -> Gate3AContract:
    if isinstance(raw, (BipedGate3AContract, QuadrupedGate3AContract)):
        if name_override is None or raw.name == name_override:
            return raw
        payload = raw.to_json_dict()
        payload["name"] = name_override
        return type(raw).from_dict(payload, source=source)
    payload = dict(raw)
    if name_override is not None:
        payload["name"] = name_override
    if isinstance(base, QuadrupedGate3AContract):
        return QuadrupedGate3AContract.from_dict(payload, base=base, source=source)
    return BipedGate3AContract.from_dict(payload, base=base, source=source)


class RigRegistry:
    """Stateless-per-run registry for Stage 5 `SkinningStrategy` and typed `Gate3AContract` entries."""

    def __init__(self) -> None:
        self._skinning_strategies: dict[str, SkinningStrategyFn] = {}
        self._gate3a_contracts: dict[str, Gate3AContract] = {}
        self._loaded_plugins: set[Path] = set()

    def register_skinning_strategy(self, name: str, fn: SkinningStrategyFn, *, overwrite: bool = False) -> None:
        key = str(name).strip()
        if not key:
            raise ValueError("skinning_strategy name must be a non-empty string.")
        if not callable(fn):
            raise ValueError(f"skinning_strategy {key!r} must be callable.")
        if key in self._skinning_strategies and not overwrite:
            raise ValueError(f"skinning_strategy {key!r} is already registered (pass overwrite=True to replace).")
        self._skinning_strategies[key] = fn

    def get_skinning_strategy(self, name: str) -> SkinningStrategyFn:
        key = str(name).strip()
        if key not in self._skinning_strategies:
            avail = ", ".join(sorted(self._skinning_strategies))
            raise ValueError(f"Unknown skinning_strategy={key!r}; available: [{avail}]")
        return self._skinning_strategies[key]

    def list_skinning_strategies(self) -> tuple[str, ...]:
        return tuple(self._skinning_strategies.keys())

    def register_gate3a_contract(
        self,
        name: str,
        contract: Gate3AContract | dict[str, Any],
        *,
        overwrite: bool = False,
    ) -> None:
        key = str(name).strip()
        if not key:
            raise ValueError("gate3a_contract name must be a non-empty string.")
        if not isinstance(contract, (dict, BipedGate3AContract, QuadrupedGate3AContract)):
            raise ValueError(f"gate3a_contract {key!r} must be a Gate3AContract or dict.")
        if key in self._gate3a_contracts and not overwrite:
            raise ValueError(f"gate3a_contract {key!r} is already registered (pass overwrite=True to replace).")
        if isinstance(contract, (BipedGate3AContract, QuadrupedGate3AContract)):
            self._gate3a_contracts[key] = _build_gate3a_contract(contract, contract, name_override=key, source=key)
            return
        if "preset" in contract:
            raw_preset = contract["preset"]
            if not isinstance(raw_preset, str) or not raw_preset.strip():
                raise ValueError(f"gate3a_contract {key!r} preset must be a non-empty string, got {raw_preset!r}")
            base_key = raw_preset.strip()
            if base_key not in self._gate3a_contracts:
                avail = ", ".join(sorted(self._gate3a_contracts))
                raise ValueError(f"Unknown base gate3a_contract preset={base_key!r}; available: [{avail}]")
            base_obj = self._gate3a_contracts[base_key]
        else:
            contract_keys = set(contract.keys())
            has_biped_only = bool(contract_keys & _BIPED_GATE3A_ONLY_FIELDS)
            has_quad_only = bool(contract_keys & _QUADRUPED_GATE3A_ONLY_FIELDS)
            if has_biped_only and has_quad_only:
                raise ValueError(
                    f"gate3a_contract {key!r} mixes biped and quadruped keys: {sorted(contract_keys)}"
                )
            if has_quad_only:
                base_key = "quadruped"
            elif has_biped_only:
                base_key = "biped"
            else:
                base_key = "quadruped" if "quadruped" in key else "biped"
            base_obj = self._gate3a_contracts.get(base_key, DEFAULT_GATE3A_CONTRACTS[base_key])
        self._gate3a_contracts[key] = _build_gate3a_contract(contract, base_obj, name_override=key, source=key)

    def list_gate3a_contracts(self) -> tuple[str, ...]:
        return tuple(self._gate3a_contracts.keys())

    def resolve_gate3a_contract(
        self,
        spec: str | Gate3AContract | dict[str, Any] | None,
        *,
        default_name: str = "biped",
    ) -> Gate3AContract:
        if isinstance(spec, (BipedGate3AContract, QuadrupedGate3AContract)):
            return spec
        if spec is None or (isinstance(spec, str) and not spec.strip()):
            if default_name not in self._gate3a_contracts:
                avail = ", ".join(sorted(self._gate3a_contracts))
                raise ValueError(f"Unknown default gate3a_contract={default_name!r}; available: [{avail}]")
            return self._gate3a_contracts[default_name]
        if isinstance(spec, str):
            key = spec.strip()
            if key not in self._gate3a_contracts:
                avail = ", ".join(sorted(self._gate3a_contracts))
                raise ValueError(f"Unknown gate3a_contract={key!r}; available: [{avail}]")
            return self._gate3a_contracts[key]
        if isinstance(spec, dict):
            if "preset" in spec:
                raw_preset = spec["preset"]
                if not isinstance(raw_preset, str) or not raw_preset.strip():
                    raise ValueError(f"gate3a_contract preset must be a non-empty string, got {raw_preset!r}")
                base_name = raw_preset.strip()
            elif "name" in spec:
                raw_name = spec["name"]
                if not isinstance(raw_name, str) or not raw_name.strip():
                    raise ValueError(f"gate3a_contract name must be a non-empty string, got {raw_name!r}")
                cand_name = raw_name.strip()
                base_name = cand_name if cand_name in self._gate3a_contracts else default_name
            else:
                base_name = default_name
            if base_name not in self._gate3a_contracts:
                avail = ", ".join(sorted(self._gate3a_contracts))
                raise ValueError(f"Unknown base gate3a_contract={base_name!r}; available: [{avail}]")
            base_obj = self._gate3a_contracts[base_name]
            return _build_gate3a_contract(spec, base_obj, source=base_name)
        raise ValueError(f"gate3a_contract must be a preset name, Gate3AContract, or dict, got {type(spec).__name__}")

    def load_plugin(self, plugin_path: str | Path) -> Path:
        """Load a downstream `RigPlugin` `.py` module and invoke its `register(registry)` entry point."""
        p = Path(plugin_path).expanduser().resolve()
        if not p.is_file():
            raise FileNotFoundError(f"RigPlugin file not found: {p}")
        if p in self._loaded_plugins:
            return p
        local_dir = str(Path(__file__).resolve().parent)
        if local_dir not in sys.path:
            sys.path.insert(0, local_dir)
        mod_name = f"byorig_plugin_{p.stem}_{abs(hash(str(p)))}"
        spec = importlib.util.spec_from_file_location(mod_name, p)
        if spec is None or spec.loader is None:
            raise ValueError(f"Could not create module spec for RigPlugin: {p}")
        mod = importlib.util.module_from_spec(spec)
        # Register before exec_module so @dataclass + `from __future__ import annotations` works cleanly
        sys.modules[mod_name] = mod
        try:
            spec.loader.exec_module(mod)
            register_fn = getattr(mod, "register", None)
            if not callable(register_fn):
                raise ValueError(f"RigPlugin {p} must define a callable `register(registry)` function.")
            register_fn(self)
        except Exception:
            sys.modules.pop(mod_name, None)
            raise
        self._loaded_plugins.add(p)
        return p


def create_default_rig_registry(plugins: Sequence[str | Path] = ()) -> RigRegistry:
    """Create a fresh `RigRegistry` populated with built-in skinning strategies, Gate-3A contracts, and `--plugin`s."""
    reg = RigRegistry()
    reg.register_skinning_strategy("auto_heat", skin_auto_heat)
    reg.register_skinning_strategy("surface_transfer", skin_surface_transfer)
    reg.register_skinning_strategy("rigid_bone", skin_rigid_bone)
    for cname, cobj in DEFAULT_GATE3A_CONTRACTS.items():
        reg.register_gate3a_contract(cname, cobj)
    for plugin_path in plugins:
        if str(plugin_path).strip():
            reg.load_plugin(plugin_path)
    return reg


# ---------------------------------------------------------------------------
# Blender 5.2 LTS+ Pure-DEF, Pure-LBS, Skinning Strategies & Export Primitives
# ---------------------------------------------------------------------------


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


def audit_pure_lbs_meshes(
    meshes: Sequence[Any],
    arm_obj=None,
    *,
    max_weights: int = DEFAULT_PURE_LBS_MAX_WEIGHTS,
    weight_eps: float = DEFAULT_WEIGHT_EPS,
) -> dict[str, Any]:
    """Audit Pure-LBS invariants (`Preserve Volume = False`, `<= max_weights` deform bones/vert) across skinned meshes."""
    deform_names: set[str] | None = None
    if arm_obj is not None:
        deform_names = {b.name for b in arm_obj.data.bones if b.use_deform}

    checked = 0
    pv_all_false = True
    max_w_seen = 0
    over_limit_verts = 0
    per_mesh: list[dict[str, Any]] = []

    for obj in meshes:
        if obj.type != "MESH":
            continue
        arm_mods = [m for m in obj.modifiers if m.type == "ARMATURE"]
        if not arm_mods:
            continue
        checked += 1
        pv_ok = all(not m.use_deform_preserve_volume for m in arm_mods)
        if not pv_ok:
            pv_all_false = False

        if deform_names is not None:
            def_vgs = {vg.index for vg in obj.vertex_groups if vg.name in deform_names}
        else:
            def_vgs = {vg.index for vg in obj.vertex_groups if vg.name.startswith("DEF-")}

        mesh_max_w = 0
        mesh_over = 0
        for v in obj.data.vertices:
            cnt = sum(1 for g in v.groups if g.group in def_vgs and g.weight > weight_eps)
            if cnt > mesh_max_w:
                mesh_max_w = cnt
            if cnt > max_weights:
                mesh_over += 1
        max_w_seen = max(max_w_seen, mesh_max_w)
        over_limit_verts += mesh_over
        per_mesh.append(
            {
                "name": obj.name,
                "preserve_volume_false": pv_ok,
                "max_weights_per_vert": mesh_max_w,
                "over_limit_verts": mesh_over,
            }
        )

    return {
        "meshes_checked": checked,
        "preserve_volume_all_false": pv_all_false,
        "max_weights_per_vert": max_w_seen,
        "max_allowed_weights": max_weights,
        "over_limit_verts": over_limit_verts,
        "per_mesh": per_mesh,
        "pass": bool(pv_all_false and max_w_seen <= max_weights),
    }


def resolve_skinning_arg(raw: str) -> str | dict[str, Any]:
    """Parse a CLI `--skinning` argument (strategy name, inline JSON object, or `.json` file path)."""
    s = raw.strip()
    if s.lower().endswith(".json"):
        p = Path(s)
        if not p.is_file():
            raise FileNotFoundError(f"Skinning plan JSON not found: {p}")
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"Skinning plan JSON must be an object, got {type(data).__name__}")
        return data
    if s.startswith("{"):
        data = json.loads(s)
        if not isinstance(data, dict):
            raise ValueError(f"Inline skinning JSON must be an object, got {type(data).__name__}")
        return data
    return s


def save_blender_selection_state():
    import bpy

    active = bpy.context.view_layer.objects.active
    mode = active.mode if active is not None else "OBJECT"
    selected = [o for o in bpy.context.view_layer.objects if o.select_get()]
    return active, mode, selected


def restore_blender_selection_state(active, mode: str, selected: list) -> None:
    import bpy

    if bpy.context.mode != "OBJECT":
        with contextlib.suppress(RuntimeError):
            bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.select_all(action="DESELECT")
    for o in selected:
        if o and o.name in bpy.data.objects:
            with contextlib.suppress(RuntimeError):
                o.select_set(True)
    if active and active.name in bpy.data.objects:
        bpy.context.view_layer.objects.active = active
        if mode != "OBJECT":
            with contextlib.suppress(RuntimeError):
                bpy.ops.object.mode_set(mode=mode)


_save_blender_selection_state = save_blender_selection_state
_restore_blender_selection_state = restore_blender_selection_state


def enforce_pure_lbs_modifiers(
    meshes: list,
    arm_obj=None,
    max_weights: int = DEFAULT_PURE_LBS_MAX_WEIGHTS,
    clean_threshold: float = DEFAULT_WEIGHT_CLEAN_THRESHOLD,
) -> None:
    """Enforce Pure-LBS (`use_deform_preserve_volume = False`) and <=4 weights/vert for game-engine parity (RAII)."""
    import bpy

    prev_active, prev_mode, prev_selected = _save_blender_selection_state()
    prev_hidden: dict[str, bool] = {}
    try:
        if bpy.context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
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
                prev_hidden[obj.name] = obj.hide_viewport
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
    finally:
        for nm, was_hidden in prev_hidden.items():
            if nm in bpy.data.objects:
                bpy.data.objects[nm].hide_viewport = was_hidden
        _restore_blender_selection_state(prev_active, prev_mode, prev_selected)


def _ensure_armature_modifier(mesh_obj, arm_obj) -> None:
    for mod in list(mesh_obj.modifiers):
        if mod.type == "ARMATURE":
            mesh_obj.modifiers.remove(mod)
    mod = mesh_obj.modifiers.new(name="Armature", type="ARMATURE")
    mod.object = arm_obj
    mod.use_deform_preserve_volume = False


def skin_auto_heat(arm_obj, meshes: list[Any], spec: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    """Built-in `auto_heat` SkinningStrategy: heat bind -> envelope fallback -> nearest primary bone -> helper apex blend."""
    import bpy
    from mathutils import Vector

    max_weights = int(ctx.get("max_weights", DEFAULT_PURE_LBS_MAX_WEIGHTS))
    ws = WeaponSpec.validate_raw_dict(spec.get("weapon_spec") if isinstance(spec, dict) else None, source="RigSpec")
    excluded_socket_bones = {"DEF-weapon_root"}
    if ws.get("weapon_socket"):
        excluded_socket_bones.add(str(ws["weapon_socket"]).strip())
    helper_names = [b.name for b in arm_obj.data.bones if b.use_deform and "helper" in b.name]
    socket_names = [b.name for b in arm_obj.data.bones if b.use_deform and b.name in excluded_socket_bones]
    temp_disabled_bones = list(dict.fromkeys([*helper_names, *socket_names]))
    excluded_from_primary = {"DEF-root", *temp_disabled_bones}
    primary_bones = [
        b.name for b in arm_obj.data.bones if b.use_deform and b.name not in excluded_from_primary
    ]
    arm_mw = arm_obj.matrix_world
    primary_mids = {
        bn: arm_mw @ (0.5 * (arm_obj.data.bones[bn].head_local + arm_obj.data.bones[bn].tail_local))
        for bn in primary_bones
    }
    helper_info = []
    for hn in helper_names:
        hb = arm_obj.data.bones[hn]
        h_head = arm_mw @ hb.head_local
        h_tail = arm_mw @ hb.tail_local
        h_len = max((h_tail - h_head).length, MIN_HELPER_BONE_LEN_M)
        h_dir = (
            (h_tail - h_head).normalized()
            if (h_tail - h_head).length > MIN_HELPER_DIR_LEN_M
            else Vector((0.0, 0.0, 1.0))
        )
        helper_info.append((hn, h_head, h_dir, h_len))

    prev_active, prev_mode, prev_selected = save_blender_selection_state()
    bound_names: list[str] = []
    try:
        if bpy.context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        for bn in temp_disabled_bones:
            arm_obj.data.bones[bn].use_deform = False

        for obj in meshes:
            if obj.type != "MESH":
                continue
            for mod in list(obj.modifiers):
                if mod.type == "ARMATURE":
                    obj.modifiers.remove(mod)
            obj.vertex_groups.clear()

            bpy.ops.object.select_all(action="DESELECT")
            obj.select_set(True)
            arm_obj.select_set(True)
            bpy.context.view_layer.objects.active = arm_obj
            try:
                bpy.ops.object.parent_set(type="ARMATURE_AUTO")
            except RuntimeError:
                bpy.ops.object.parent_set(type="ARMATURE_ENVELOPE")

            # Fallback for unweighted vertices (e.g. tight pockets or non-manifold raw shells)
            mw_m = obj.matrix_world
            for v in obj.data.vertices:
                tot = sum(g.weight for g in v.groups)
                if tot < DEFAULT_WEIGHT_EPS and primary_mids:
                    wp = mw_m @ v.co
                    best_bn = min(primary_mids, key=lambda bn: (wp - primary_mids[bn]).length)
                    vg = obj.vertex_groups.get(best_bn) or obj.vertex_groups.new(name=best_bn)
                    vg.add([v.index], 1.0, "REPLACE")

            # Radial hemisphere apex weights for Pure-LBS anti-collapse push helpers
            for hn, h_head, h_dir, h_len in helper_info:
                vg = obj.vertex_groups.get(hn) or obj.vertex_groups.new(name=hn)
                rad = h_len * HELPER_APEX_RADIUS_MULT
                for v in obj.data.vertices:
                    wp = mw_m @ v.co
                    d = wp - h_head
                    dist = d.length
                    if dist >= rad:
                        continue
                    proj = d.dot(h_dir)
                    if proj < -h_len * HELPER_APEX_BACK_PROJ_MULT:
                        continue
                    w = HELPER_APEX_PEAK_WEIGHT * ((1.0 - dist / rad) ** HELPER_APEX_FALLOFF_EXP)
                    if w > HELPER_APEX_MIN_WEIGHT:
                        vg.add([v.index], w, "REPLACE")

            for mod in obj.modifiers:
                if mod.type == "ARMATURE":
                    mod.use_deform_preserve_volume = False
            bound_names.append(obj.name)
    finally:
        for bn in temp_disabled_bones:
            if bn in arm_obj.data.bones:
                arm_obj.data.bones[bn].use_deform = True
        restore_blender_selection_state(prev_active, prev_mode, prev_selected)

    enforce_pure_lbs_modifiers(meshes, arm_obj=arm_obj, max_weights=max_weights)
    return {"strategy": "auto_heat", "meshes": bound_names}


def skin_surface_transfer(arm_obj, meshes: list[Any], spec: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    """Built-in `surface_transfer` SkinningStrategy: transfer Pure-LBS weights from a skinned source mesh via KDTree."""
    import bpy
    from mathutils.kdtree import KDTree

    max_weights = int(ctx.get("max_weights", DEFAULT_PURE_LBS_MAX_WEIGHTS))
    source_obj = ctx.get("source_mesh")
    if source_obj is None and ctx.get("source_mesh_name"):
        source_obj = bpy.data.objects.get(str(ctx["source_mesh_name"]))
    if source_obj is None or source_obj.type != "MESH" or not source_obj.vertex_groups:
        raise ValueError(
            "surface_transfer requires an already-skinned `source_mesh` (or `source_mesh_name`) with vertex groups."
        )

    def_names = {b.name for b in arm_obj.data.bones if b.use_deform}
    src_vgs = {vg.index: vg.name for vg in source_obj.vertex_groups if vg.name in def_names}
    src_mw = source_obj.matrix_world
    n_src = len(source_obj.data.vertices)
    kd = KDTree(n_src)
    for i, v in enumerate(source_obj.data.vertices):
        kd.insert(src_mw @ v.co, i)
    kd.balance()

    arm_mw_inv = arm_obj.matrix_world.inverted()
    bound_names: list[str] = []
    for obj in meshes:
        if obj.type != "MESH" or obj is source_obj:
            continue
        obj.vertex_groups.clear()
        _ensure_armature_modifier(obj, arm_obj)
        mw_orig = obj.matrix_world.copy()
        obj.parent = arm_obj
        obj.matrix_parent_inverse = arm_mw_inv
        obj.matrix_world = mw_orig
        dst_mw = obj.matrix_world
        vg_cache: dict[str, Any] = {}
        for v in obj.data.vertices:
            _co, idx, _dist = kd.find(dst_mw @ v.co)
            src_v = source_obj.data.vertices[idx]
            weights = [
                (src_vgs[g.group], g.weight)
                for g in src_v.groups
                if g.group in src_vgs and g.weight > DEFAULT_WEIGHT_EPS
            ]
            weights.sort(key=lambda kv: kv[1], reverse=True)
            weights = weights[:max_weights]
            tot = sum(w for _, w in weights)
            if tot > TRANSFER_WEIGHT_SUM_EPS:
                for bname, w in weights:
                    vg = vg_cache.get(bname)
                    if vg is None:
                        vg = obj.vertex_groups.new(name=bname)
                        vg_cache[bname] = vg
                    vg.add([v.index], w / tot, "REPLACE")
        bound_names.append(obj.name)

    enforce_pure_lbs_modifiers(meshes, arm_obj=arm_obj, max_weights=max_weights)
    return {"strategy": "surface_transfer", "source_mesh": source_obj.name, "meshes": bound_names}


def skin_rigid_bone(arm_obj, meshes: list[Any], spec: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    """Built-in `rigid_bone` SkinningStrategy: lock rigid armor/footwear/helmets 100% to one target `DEF-*` bone."""
    target_bone = str(ctx.get("bone") or "").strip()
    deform_bones = {b.name for b in arm_obj.data.bones if b.use_deform}
    arm_mw = arm_obj.matrix_world
    arm_mw_inv = arm_mw.inverted()
    bound_map: dict[str, str] = {}

    for obj in meshes:
        if obj.type != "MESH":
            continue
        bn = target_bone
        if not bn:
            if not deform_bones:
                raise ValueError(f"Armature {arm_obj.name!r} has no deform bones for rigid_bone skinning.")
            candidates = [b for b in deform_bones if b != "DEF-root" and "helper" not in b] or sorted(deform_bones)
            # Infer nearest deform bone to mesh centroid when bone is not explicitly specified
            mw_m = obj.matrix_world
            if obj.data.vertices:
                verts = obj.data.vertices
                cx = sum((mw_m @ v.co).x for v in verts) / len(verts)
                cy = sum((mw_m @ v.co).y for v in verts) / len(verts)
                cz = sum((mw_m @ v.co).z for v in verts) / len(verts)
                from mathutils import Vector

                ctr = Vector((cx, cy, cz))
                bn = min(
                    candidates,
                    key=lambda n: (
                        ctr - arm_mw @ (0.5 * (arm_obj.data.bones[n].head_local + arm_obj.data.bones[n].tail_local))
                    ).length,
                )
            else:
                bn = candidates[0]
        if bn not in deform_bones:
            raise ValueError(f"rigid_bone target {bn!r} is not a deform bone in armature {arm_obj.name!r}.")
        obj.vertex_groups.clear()
        _ensure_armature_modifier(obj, arm_obj)
        mw_orig = obj.matrix_world.copy()
        obj.parent = arm_obj
        obj.matrix_parent_inverse = arm_mw_inv
        obj.matrix_world = mw_orig
        vg = obj.vertex_groups.new(name=bn)
        vg.add([v.index for v in obj.data.vertices], 1.0, "REPLACE")
        bound_map[obj.name] = bn

    enforce_pure_lbs_modifiers(meshes, arm_obj=arm_obj, max_weights=int(ctx.get("max_weights", DEFAULT_PURE_LBS_MAX_WEIGHTS)))
    return {"strategy": "rigid_bone", "bindings": bound_map}


def apply_skinning_plan(
    arm_obj,
    meshes: list[Any],
    skinning_spec: str | dict[str, Any],
    spec: dict[str, Any],
    *,
    registry: RigRegistry | None = None,
    max_weights: int = DEFAULT_PURE_LBS_MAX_WEIGHTS,
) -> list[dict[str, Any]]:
    """Apply either a single named `SkinningStrategy` or a per-mesh rule plan across `meshes`."""
    reg = registry if registry is not None else create_default_rig_registry()
    if isinstance(skinning_spec, str):
        fn = reg.get_skinning_strategy(skinning_spec)
        res = [fn(arm_obj, meshes, spec, {"max_weights": max_weights})]
        enforce_pure_lbs_modifiers(meshes, arm_obj=arm_obj, max_weights=max_weights)
        return res

    if not isinstance(skinning_spec, dict):
        raise ValueError(f"skinning_spec must be a strategy name or dict, got {type(skinning_spec).__name__}")

    default_strat = str(skinning_spec.get("default", "auto_heat")).strip()
    rules = list(skinning_spec.get("rules") or [])
    base_ctx = {k: v for k, v in skinning_spec.items() if k not in ("default", "rules", "match", "strategy")}
    results: list[dict[str, Any]] = []

    # First pass: bind non-transfer meshes so transfer targets exist; defer all `surface_transfer` meshes to pass 2
    deferred: list[tuple[Any, dict[str, Any]]] = []
    for obj in meshes:
        if obj.type != "MESH":
            continue
        matched_rule = None
        for r in rules:
            pat = str(r.get("match", "")).strip()
            if pat and pat in obj.name:
                matched_rule = r
                break
        sname = str(matched_rule.get("strategy", default_strat)).strip() if matched_rule is not None else default_strat
        ctx = dict(base_ctx)
        if matched_rule is not None:
            ctx.update(matched_rule)
        ctx["max_weights"] = max_weights
        if sname == "surface_transfer":
            deferred.append((obj, ctx))
        else:
            fn = reg.get_skinning_strategy(sname)
            results.append(fn(arm_obj, [obj], spec, ctx))

    for obj, ctx in deferred:
        fn = reg.get_skinning_strategy("surface_transfer")
        results.append(fn(arm_obj, [obj], spec, ctx))

    enforce_pure_lbs_modifiers(meshes, arm_obj=arm_obj, max_weights=max_weights)
    return results


def export_rigged_model_glb(
    arm_obj,
    meshes: list,
    out_path: str | Path,
    *,
    export_animations: bool = False,
) -> Path:
    """Export rigged model `.glb` (meshes + pure `DEF-*` skeleton, tangents enabled, RAII selection restore)."""
    import bpy

    out_p = Path(out_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    prev_active, prev_mode, prev_selected = _save_blender_selection_state()
    prev_vis: dict[str, tuple[bool, bool]] = {}
    try:
        if bpy.context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        prev_vis[arm_obj.name] = (arm_obj.hide_viewport, arm_obj.hide_render)
        arm_obj.hide_viewport = False
        arm_obj.hide_render = False
        bpy.ops.object.select_all(action="DESELECT")
        arm_obj.select_set(True)
        for m in meshes:
            prev_vis[m.name] = (m.hide_viewport, m.hide_render)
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
    finally:
        for nm, (hv, hr) in prev_vis.items():
            if nm in bpy.data.objects:
                bpy.data.objects[nm].hide_viewport = hv
                bpy.data.objects[nm].hide_render = hr
        _restore_blender_selection_state(prev_active, prev_mode, prev_selected)
    print(f"[EXPORT-RIGGED] {out_p} ({os.path.getsize(out_p) / BYTES_PER_MB:.2f} MB)", flush=True)
    return out_p


def export_static_prop_glb(objs: list, out_path: str | Path, apply_modifiers: bool = True) -> Path:
    """Export a standalone non-humanoid / static prop or weapon `.glb` (Y-up, PBR materials + tangents, RAII)."""
    import bpy

    if not objs:
        raise ValueError("export_static_prop_glb requires at least one object")
    out_p = Path(out_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    prev_active, prev_mode, prev_selected = _save_blender_selection_state()
    prev_vis: dict[str, tuple[bool, bool]] = {}
    try:
        if bpy.context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        bpy.ops.object.select_all(action="DESELECT")
        for o in objs:
            prev_vis[o.name] = (o.hide_viewport, o.hide_render)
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
    finally:
        for nm, (hv, hr) in prev_vis.items():
            if nm in bpy.data.objects:
                bpy.data.objects[nm].hide_viewport = hv
                bpy.data.objects[nm].hide_render = hr
        _restore_blender_selection_state(prev_active, prev_mode, prev_selected)
    print(f"[EXPORT-PROP] {out_p} ({os.path.getsize(out_p) / BYTES_PER_MB:.2f} MB)", flush=True)
    return out_p
