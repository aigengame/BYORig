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

import contextlib
from decimal import Decimal, InvalidOperation, ROUND_DOWN
import importlib.util
import json
import math
import os
import sys
from pathlib import Path
from typing import Any, Callable, Sequence

DEFAULT_PURE_LBS_MAX_WEIGHTS = 4

# Policy & contract constants for weapon rail geometry (`weapon_spec`)
DEFAULT_WEAPON_RAIL_SLIDE_RATIO = 0.45  # Default symmetric rail half-span ratio when rail_bounds_y is omitted
MAX_WEAPON_RAIL_SLIDE_RATIO = 0.50  # Maximum symmetric ratio (cannot exceed weapon half-length)
MIN_WEAPON_REST_AXIS_LEN_M = 1e-3  # Minimum distance (m) between rest_head and rest_tail (matches audit_topology.py)
WEAPON_RAIL_DERIVED_QUANT = Decimal("0.0001")  # Floor-quantization step (0.1 mm) for ratio-derived rail_bounds_y (guarantees 2 * half <= length_m)
WEAPON_RAIL_LOCAL_DECIMALS = 6  # Rounding precision for rest-offset-compensated LOCAL LIMIT_LOCATION Y bounds
WEAPON_RAIL_SPAN_EPS_M = 1e-6  # Float comparison tolerance when checking rail_bounds_y span <= length_m

VALID_ASSET_ROLES: tuple[str, ...] = ("body", "garment", "prop", "creature")
VALID_ARCHETYPES: tuple[str, ...] = ("biped_weapon", "biped_unarmed", "quadruped")
BUILTIN_SKINNING_STRATEGIES: tuple[str, ...] = ("auto_heat", "surface_transfer", "rigid_bone")

DEFAULT_BIPED_CTRL_BONES = {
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

DEFAULT_BIPED_DEF_BONES = {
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

DEFAULT_BIPED_CLAVICLE_AUTO_BONES = {
    "L": "MCH-clavicle_auto.L",
    "R": "MCH-clavicle_auto.R",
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

DEFAULT_QUADRUPED_CTRL_BONES = {
    "root": "root",
    "torso": "torso",
    "hips": "hips",
    "chest": "chest",
    "spine.001": "spine_fk.001",
    "spine.002": "spine_fk.002",
    "head": "head",
    "hand_ik.L": "hand_ik.L",
    "hand_ik.R": "hand_ik.R",
    "foot_ik.L": "foot_ik.L",
    "foot_ik.R": "foot_ik.R",
    "jaw": "jaw",
    "ear.L": "ear.L",
    "ear.R": "ear.R",
}

DEFAULT_GATE3A_CONTRACTS: dict[str, dict[str, Any]] = {
    "biped": {
        "name": "biped",
        "max_clavicle_asym_deg": 0.25,
        "max_hand_dz_asym_ratio": 0.005,
        "max_elbow_twist_deg": 0.5,
        "min_overhead_clav_deg": 15.0,
        "min_shoulder_push_ratio": 0.002,
        "min_elbow_push_ratio": 0.008,
        "twist_target_01_deg": 40.5,
        "twist_target_02_deg": 76.5,
        "twist_tol_deg": 1.0,
        "max_upper_arm_twist_drift_deg": 15.0,
        "max_weights_per_vert": DEFAULT_PURE_LBS_MAX_WEIGHTS,
        "require_preserve_volume_false": True,
    },
    "quadruped": {
        "name": "quadruped",
        "max_rest_disp_ratio": 0.015,
        "max_rest_rot_deg": 1.5,
        "max_rest_helper_disp_cm": 0.02,
        "min_pounce_spine_deg": 8.0,
        "max_paw_dz_ratio": 0.016,
        "max_lr_asym_deg": 1.5,
        "min_elbow_flex_deg": 12.0,
        "min_stifle_flex_deg": 12.0,
        "min_hock_flex_deg": 8.0,
        "min_elbow_helper_seg_ratio": 0.005,
        "min_stifle_helper_seg_ratio": 0.005,
        "min_hock_helper_seg_ratio": 0.0035,
        "min_tail_disp_ratio": 0.08,
        "min_jaw_deg": 15.0,
        "min_ear_deg": 10.0,
        "max_weights_per_vert": DEFAULT_PURE_LBS_MAX_WEIGHTS,
        "require_preserve_volume_false": True,
    },
}

BUILTIN_GATE3A_CONTRACTS: tuple[str, ...] = tuple(DEFAULT_GATE3A_CONTRACTS.keys())

# Single source of truth for optional `RigSpec["rig_mechanics"]` deformation policy defaults
DEFAULT_BIPED_RIG_MECHANICS: dict[str, Any] = {
    "clavicle_auto_influence": 0.36,  # Scapulohumeral Copy Rotation influence in [0.0, 1.0]
    "clavicle_limit_min_x_deg": -6.0,  # Max clavicle depression limit (deg) in [-90.0, 0.0]
    "clavicle_limit_max_x_deg": 42.0,  # Max clavicle elevation limit (deg) in [0.0, 90.0]
    "clavicle_limit_protract_deg": 26.0,  # Max clavicle forward protraction limit (deg) in [0.0, 90.0]
    "clavicle_limit_retract_deg": 14.0,  # Max clavicle backward retraction limit (deg) in [0.0, 90.0]
    "forearm_twist_factors": (0.45, 0.85),  # 2-segment forearm Swing & Y Twist shares (seg .01, seg .02)
    "shoulder_bisect_influence": 0.50,  # Midpoint rotation bisect share between clavicle and upper_arm_twist.01
    "shoulder_push_ratio": 0.0215,  # Max shoulder bisect helper push amplitude relative to arm_len
    "shoulder_push_ramp_start_rad": 0.28,  # Clavicle |ROT_X| (rad) where shoulder helper push activates
    "shoulder_push_ramp_span_rad": 0.42,  # Clavicle |ROT_X| ramp span (rad) to reach full shoulder push
    "elbow_push_ratio": 0.0268,  # Max elbow olecranon helper push amplitude relative to arm_len
    "elbow_push_ramp_start_rad": 0.85,  # Forearm |ROT_X| (rad) where elbow olecranon push activates
    "elbow_push_ramp_span_rad": 1.45,  # Forearm |ROT_X| ramp span (rad) to reach full elbow push
    "hand_tip_len_ratio": 0.21,  # DEF-hand length relative to arm_len
    "elbow_helper_off_ratio": 0.057,  # Posterior elbow olecranon helper offset relative to arm_len
    "elbow_helper_len_ratio": 0.080,  # Elbow olecranon helper display length relative to arm_len
    "elbow_pole_offset_ratio": (0.16, 0.82, -0.10),  # (lateral, posterior, vertical) IK pole offset / arm_len
}
DEFAULT_QUADRUPED_RIG_MECHANICS: dict[str, Any] = {
    "pelvis_head_x_ratio": 0.45,  # Medial pelvis bone head X fraction of hip_l.x in [0.0, 1.0)
    "joint_helper_off_ratio": 0.14,  # Anti-collapse joint helper apex offset relative to limb segment length
    "joint_helper_len_ratio": 0.18,  # Anti-collapse joint helper display length relative to limb segment length
    "joint_helper_push_gain_ratio": 0.085,  # Helper push gain (m/rad) relative to segment length
}
RIG_MECH_MAX_CLAVICLE_DEG = 90.0  # Physical upper bound (deg) on clavicle angular limits

SkinningStrategyFn = Callable[[Any, list[Any], dict[str, Any], dict[str, Any]], dict[str, Any]]


def mirror_x(pt: Sequence[float]) -> tuple[float, float, float]:
    """Mirror a 3D coordinate across the bilateral symmetry plane `X = 0`."""
    return (-float(pt[0]), float(pt[1]), float(pt[2]))


def validate_finite_float(val: Any, field_name: str, *, positive: bool = False) -> float:
    """Validate that `val` is a finite non-boolean numeric value (optionally strictly positive)."""
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        qualifier = "positive " if positive else ""
        raise ValueError(f"{field_name} must be a finite {qualifier}number, got {val!r}")
    out = float(val)
    if not math.isfinite(out) or (positive and out <= 0.0):
        qualifier = "positive " if positive else ""
        raise ValueError(f"{field_name} must be a finite {qualifier}number, got {val!r}")
    return out


def _require_weapon_field(ws: dict[str, Any], key: str, *, source: str = "") -> Any:
    """Require an explicit non-null field on an armed `weapon_spec` (zero hardcoded asset fallbacks)."""
    if key not in ws or ws[key] is None:
        ctx = f" in {source}" if source else ""
        raise ValueError(f"Missing required field 'weapon_spec.{key}'{ctx} when weapon_spec.enabled is true.")
    return ws[key]


def _validate_vec3_finite(val: Any, field_name: str) -> tuple[float, float, float]:
    """Validate that `val` is a 3-element sequence of finite non-boolean floats."""
    if not isinstance(val, (list, tuple)) or len(val) != 3:
        raise ValueError(f"{field_name} must be a 3-element [x, y, z] sequence of finite numbers, got {val!r}")
    return (
        validate_finite_float(val[0], f"{field_name}[0]"),
        validate_finite_float(val[1], f"{field_name}[1]"),
        validate_finite_float(val[2], f"{field_name}[2]"),
    )


def validate_weapon_rest_axis(
    ws: Any,
    *,
    source: str = "RigSpec",
) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """Validate `weapon_spec.rest_head` and `rest_tail` (`RigSpec`-only) and reject degenerate axes fail-closed."""
    ws_clean = validate_weapon_spec_keys(ws, source=source)
    head = _validate_vec3_finite(_require_weapon_field(ws_clean, "rest_head", source=source), "weapon_spec.rest_head")
    tail = _validate_vec3_finite(_require_weapon_field(ws_clean, "rest_tail", source=source), "weapon_spec.rest_tail")
    axis_len = math.dist(head, tail)
    if not math.isfinite(axis_len) or axis_len < MIN_WEAPON_REST_AXIS_LEN_M:
        raise ValueError(
            f"Degenerate or non-finite weapon rest axis in {source}: ||rest_tail - rest_head|| = {axis_len} m "
            f"(minimum {MIN_WEAPON_REST_AXIS_LEN_M} m; rest_head={head}, rest_tail={tail})."
        )
    return head, tail


def resolve_weapon_rail_bounds(ws: Any, *, source: str = "") -> tuple[float, float]:
    """Resolve and validate `(rail_min_m, rail_max_m)` in `CTRL-weapon` space from an armed `weapon_spec`.

    Requires explicit `length_m` and `grip_l_rest_offset_y` (zero hardcoded asset fallbacks).
    Supports either explicit `rail_bounds_y: [min_m, max_m]` (including asymmetric polearms where
    `max_m - min_m <= length_m`) OR optional `rail_slide_ratio` in `(0.0, 0.5]` (defaulting to
    `DEFAULT_WEAPON_RAIL_SLIDE_RATIO`, floor-quantized to 0.1 mm so `2 * half <= length_m`).
    Supplying both keys or explicit `null` fails closed.
    """
    ws_clean = validate_weapon_spec_keys(ws, source=source)
    length_m = validate_finite_float(
        _require_weapon_field(ws_clean, "length_m", source=source), "weapon_spec.length_m", positive=True
    )
    grip_l_off = validate_finite_float(
        _require_weapon_field(ws_clean, "grip_l_rest_offset_y", source=source),
        "weapon_spec.grip_l_rest_offset_y",
        positive=False,
    )
    has_bounds = "rail_bounds_y" in ws_clean
    has_ratio = "rail_slide_ratio" in ws_clean
    if has_bounds and has_ratio:
        raise ValueError(
            "weapon_spec cannot specify both 'rail_bounds_y' and 'rail_slide_ratio'; provide at most one."
        )

    if has_bounds:
        raw_bounds = ws_clean["rail_bounds_y"]
        if not isinstance(raw_bounds, (list, tuple)) or len(raw_bounds) != 2:
            raise ValueError(
                f"weapon_spec.rail_bounds_y must be a 2-element [min_m, max_m] sequence, got {raw_bounds!r}"
            )
        min_m = validate_finite_float(raw_bounds[0], "weapon_spec.rail_bounds_y[0]")
        max_m = validate_finite_float(raw_bounds[1], "weapon_spec.rail_bounds_y[1]")
    else:
        if has_ratio:
            ratio = validate_finite_float(ws_clean["rail_slide_ratio"], "weapon_spec.rail_slide_ratio", positive=True)
            if ratio > MAX_WEAPON_RAIL_SLIDE_RATIO:
                raise ValueError(
                    f"weapon_spec.rail_slide_ratio must lie in (0.0, {MAX_WEAPON_RAIL_SLIDE_RATIO}], got {ratio}."
                )
        else:
            ratio = DEFAULT_WEAPON_RAIL_SLIDE_RATIO
        try:
            half = float(
                (Decimal(str(length_m)) * Decimal(str(ratio))).quantize(
                    WEAPON_RAIL_DERIVED_QUANT, rounding=ROUND_DOWN
                )
            )
        except InvalidOperation:
            half = length_m * ratio
        min_m, max_m = -half, +half

    if not (min_m < max_m):
        raise ValueError(f"weapon_spec.rail_bounds_y must satisfy min_m < max_m, got [{min_m}, {max_m}].")
    span = max_m - min_m
    if not math.isfinite(span) or span > length_m + WEAPON_RAIL_SPAN_EPS_M:
        raise ValueError(
            f"weapon_spec.rail_bounds_y span ({span} m) exceeds weapon_spec.length_m ({length_m} m)."
        )
    if not (min_m <= 0.0 <= max_m):
        raise ValueError(
            f"weapon_spec.rail_bounds_y [{min_m}, {max_m}] must contain right-grip rest origin 0.0."
        )
    if not (min_m <= grip_l_off <= max_m):
        raise ValueError(
            f"weapon_spec.grip_l_rest_offset_y ({grip_l_off}) must lie within rail_bounds_y [{min_m}, {max_m}]."
        )
    return min_m, max_m


def resolve_armed_weapon_spec(ws: Any, *, source: str = "") -> dict[str, Any]:
    """Validate and resolve the shared armed `weapon_spec` scalars and `rail_bounds_y` once."""
    ws_clean = validate_weapon_spec_keys(ws, source=source)
    length_m = validate_finite_float(
        _require_weapon_field(ws_clean, "length_m", source=source), "weapon_spec.length_m", positive=True
    )
    grip_radius_m = validate_finite_float(
        _require_weapon_field(ws_clean, "grip_radius_m", source=source),
        "weapon_spec.grip_radius_m",
        positive=True,
    )
    grip_l_rest_offset_y = validate_finite_float(
        _require_weapon_field(ws_clean, "grip_l_rest_offset_y", source=source),
        "weapon_spec.grip_l_rest_offset_y",
        positive=False,
    )
    rail_min_m, rail_max_m = resolve_weapon_rail_bounds(ws_clean, source=source)
    return {
        "length_m": length_m,
        "grip_radius_m": grip_radius_m,
        "grip_l_rest_offset_y": grip_l_rest_offset_y,
        "rail_bounds_y": (rail_min_m, rail_max_m),
    }


def compute_grip_local_y_bounds(
    rail_bounds_y: Sequence[float],
    rest_offset_y: float = 0.0,
) -> tuple[float, float]:
    """Compute `(min_y, max_y)` for a grip anchor's `LOCAL` `LIMIT_LOCATION` constraint.

    Compensating by `rest_offset_y` ensures the evaluated grip anchor stays within the exact
    `[rail_min_m, rail_max_m]` interval in `CTRL-weapon` space.
    """
    if not isinstance(rail_bounds_y, (list, tuple)) or len(rail_bounds_y) != 2:
        raise ValueError(
            f"rail_bounds_y must be a 2-element [min_m, max_m] sequence, got {rail_bounds_y!r}"
        )
    rail_min_m = validate_finite_float(rail_bounds_y[0], "rail_bounds_y[0]")
    rail_max_m = validate_finite_float(rail_bounds_y[1], "rail_bounds_y[1]")
    if not (rail_min_m < rail_max_m):
        raise ValueError(f"rail_bounds_y must satisfy min_m < max_m, got [{rail_min_m}, {rail_max_m}].")
    clean_off = validate_finite_float(rest_offset_y, "rest_offset_y")
    lo = round(rail_min_m - clean_off, WEAPON_RAIL_LOCAL_DECIMALS)
    hi = round(rail_max_m - clean_off, WEAPON_RAIL_LOCAL_DECIMALS)
    if not (math.isfinite(lo) and math.isfinite(hi)):
        raise ValueError(
            f"Computed LOCAL Y bounds overflowed float range: [{lo}, {hi}] for rail_bounds_y={rail_bounds_y!r}, "
            f"rest_offset_y={clean_off!r}."
        )
    return lo, hi


def check_blender_version(min_version: tuple[int, int, int] = (5, 2, 0)) -> None:
    """Fail fast when executed under an unsupported Blender version."""
    import bpy

    if bpy.app.version < min_version:
        min_s = ".".join(str(v) for v in min_version)
        raise RuntimeError(
            f"BYORig requires Blender {min_s}+ (verified on 5.2.1 LTS), got {bpy.app.version_string}."
        )


def _validate_single_segment_filename(val: str, field_name: str) -> str:
    s = str(val).strip()
    if not s:
        raise ValueError(f"{field_name} must be a non-empty filename.")
    if "/" in s or "\\" in s or ".." in s or Path(s).name != s:
        raise ValueError(f"{field_name} must be a single-segment filename (no path separators), got {val!r}")
    return s


def validate_weapon_spec_keys(ws: Any, *, source: str = "") -> dict[str, Any]:
    """Validate `weapon_spec` is a mapping (or None) and reject legacy `weapon_bone` fail-closed."""
    if ws is None:
        return {}
    if not isinstance(ws, dict):
        ctx = f" in {source}" if source else ""
        raise ValueError(f"weapon_spec{ctx} must be a JSON object, got {type(ws).__name__}.")
    if "weapon_bone" in ws:
        ctx = f" in {source}" if source else ""
        raise ValueError(
            f"Legacy key 'weapon_spec.weapon_bone'{ctx} is no longer supported; use 'weapon_spec.weapon_socket'."
        )
    return ws


def _validate_unit_interval(val: Any, field_name: str) -> float:
    out = validate_finite_float(val, field_name)
    if not (0.0 <= out <= 1.0):
        raise ValueError(f"{field_name} must lie in [0.0, 1.0], got {out}.")
    return out


def _validate_non_negative_float(val: Any, field_name: str) -> float:
    out = validate_finite_float(val, field_name)
    if out < 0.0:
        raise ValueError(f"{field_name} must be finite and >= 0.0, got {out}.")
    return out


def resolve_biped_rig_mechanics(raw: Any, *, source: str = "RigSpec") -> dict[str, Any]:
    """Resolve optional `RigSpec['rig_mechanics']` overrides onto `DEFAULT_BIPED_RIG_MECHANICS` (fail-closed)."""
    out = dict(DEFAULT_BIPED_RIG_MECHANICS)
    if raw is None:
        return out
    if not isinstance(raw, dict):
        raise ValueError(f"rig_mechanics in {source} must be a JSON object, got {type(raw).__name__}.")
    unknown = sorted(set(raw.keys()) - set(DEFAULT_BIPED_RIG_MECHANICS.keys()))
    if unknown:
        raise ValueError(f"Unknown biped rig_mechanics key(s) in {source}: {unknown}")

    for k, v in raw.items():
        field = f"rig_mechanics.{k}"
        if v is None:
            raise ValueError(f"{field} in {source} cannot be null.")
        if k in ("clavicle_auto_influence", "shoulder_bisect_influence"):
            out[k] = _validate_unit_interval(v, field)
        elif k == "clavicle_limit_min_x_deg":
            deg = validate_finite_float(v, field)
            if not (-RIG_MECH_MAX_CLAVICLE_DEG <= deg <= 0.0):
                raise ValueError(f"{field} must lie in [{-RIG_MECH_MAX_CLAVICLE_DEG}, 0.0], got {deg}.")
            out[k] = deg
        elif k in ("clavicle_limit_max_x_deg", "clavicle_limit_protract_deg", "clavicle_limit_retract_deg"):
            deg = validate_finite_float(v, field)
            if not (0.0 <= deg <= RIG_MECH_MAX_CLAVICLE_DEG):
                raise ValueError(f"{field} must lie in [0.0, {RIG_MECH_MAX_CLAVICLE_DEG}], got {deg}.")
            out[k] = deg
        elif k == "forearm_twist_factors":
            if not isinstance(v, (list, tuple)) or len(v) != 2:
                raise ValueError(f"{field} must be a 2-element [seg01, seg02] list in [0.0, 1.0], got {v!r}")
            out[k] = (
                _validate_unit_interval(v[0], f"{field}[0]"),
                _validate_unit_interval(v[1], f"{field}[1]"),
            )
        elif k == "elbow_pole_offset_ratio":
            out[k] = _validate_vec3_finite(v, field)
        elif k in (
            "shoulder_push_ratio",
            "shoulder_push_ramp_start_rad",
            "elbow_push_ratio",
            "elbow_push_ramp_start_rad",
            "elbow_helper_off_ratio",
        ):
            out[k] = _validate_non_negative_float(v, field)
        else:
            out[k] = validate_finite_float(v, field, positive=True)
    return out


def resolve_quadruped_rig_mechanics(raw: Any, *, source: str = "RigSpec") -> dict[str, Any]:
    """Resolve optional `RigSpec['rig_mechanics']` overrides onto `DEFAULT_QUADRUPED_RIG_MECHANICS` (fail-closed)."""
    out = dict(DEFAULT_QUADRUPED_RIG_MECHANICS)
    if raw is None:
        return out
    if not isinstance(raw, dict):
        raise ValueError(f"rig_mechanics in {source} must be a JSON object, got {type(raw).__name__}.")
    unknown = sorted(set(raw.keys()) - set(DEFAULT_QUADRUPED_RIG_MECHANICS.keys()))
    if unknown:
        raise ValueError(f"Unknown quadruped rig_mechanics key(s) in {source}: {unknown}")

    for k, v in raw.items():
        field = f"rig_mechanics.{k}"
        if v is None:
            raise ValueError(f"{field} in {source} cannot be null.")
        if k == "pelvis_head_x_ratio":
            val = validate_finite_float(v, field)
            if not (0.0 <= val < 1.0):
                raise ValueError(f"{field} must lie in [0.0, 1.0), got {val}.")
            out[k] = val
        elif k in ("joint_helper_off_ratio", "joint_helper_push_gain_ratio"):
            out[k] = _validate_non_negative_float(v, field)
        else:
            out[k] = validate_finite_float(v, field, positive=True)
    return out


def build_byomocap_rig_profile(
    name: str,
    armature_name: str,
    character_mesh_prefix: str = "",
    weapon_mesh_name: str = "",
    footwear_meshes: dict[str, str] | None = None,
    weapon_spec: dict | None = None,
    archetype: str = "biped_weapon",
    description: str = "",
    *,
    export_names: dict[str, str] | None = None,
    def_bones: dict[str, str] | None = None,
    ctrl_bones: dict[str, str] | None = None,
    clavicle_auto_bones: dict[str, str] | None = None,
    root_ctrl: str | None = None,
    stance: str | None = None,
    tail_segments: int | None = None,
) -> dict:
    """Build a BYOMocap- & Gate-3B-compatible `RigProfile` dictionary from a BYORig `RigSpec`.

    Emits the full cross-pipeline SSOT contract:
      - Biped (`biped_*`): `root_ctrl`, `footwear_meshes`, `ctrl_prefixes` (incl. `body_ctrl`),
        22-key canonical `ctrl_bones` (incl. `clavicle.L/R`), 17-key `def_bones` (incl. `root`
        and `clavicle.L/R`), optional `clavicle_auto_bones`, `weapon_spec`, optional `export_names`,
        and `engine_contract`.
      - Quadruped (`quadruped`): `root_ctrl`, dynamic or default `def_bones` & `ctrl_bones`,
        optional `stance` / `tail_segments`, optional `export_names`, and `engine_contract`
        without leaking humanoid `footwear_meshes`, `ctrl_prefixes`, or `clavicle_auto_bones`.
    """
    ws = validate_weapon_spec_keys(weapon_spec, source=name)
    weapon_enabled = ws.get("enabled")
    if weapon_enabled is None:
        weapon_enabled = archetype == "biped_weapon" or bool(weapon_mesh_name)
    weapon_socket = (ws.get("weapon_socket") or "DEF-weapon_root") if weapon_enabled else ""
    is_biped = archetype.startswith("biped")

    profile: dict[str, Any] = {
        "name": name,
        "archetype": archetype,
        "description": description or f"Auto-emitted BYORig RigProfile ({archetype}) for BYOMocap & Gate-3B handoff.",
        "armature_name": armature_name,
        "weapon_mesh_name": weapon_mesh_name if weapon_enabled else "",
        "character_mesh_prefix": character_mesh_prefix,
        "root_ctrl": root_ctrl or ("CTRL-root" if is_biped else "root"),
    }

    if is_biped:
        profile["footwear_meshes"] = footwear_meshes or {"L": "", "R": ""}
        profile["ctrl_prefixes"] = {
            "body_ctrl": "CTRL-",
            "finger_ctrl": "CTRL-",
            "finger_def": "DEF-",
        }

    if weapon_enabled:
        armed = resolve_armed_weapon_spec(ws, source="RigProfile")
        rail_min_m, rail_max_m = armed["rail_bounds_y"]
        profile["weapon_spec"] = {
            "enabled": True,
            "weapon_socket": weapon_socket,
            "parent_bone": ws.get("parent_bone") or "DEF-spine.001",
            "length_m": armed["length_m"],
            "grip_radius_m": armed["grip_radius_m"],
            "grip_l_rest_offset_y": armed["grip_l_rest_offset_y"],
            "rail_bounds_y": [rail_min_m, rail_max_m],
            "ctrl_weapon_bone": ws.get("ctrl_weapon_bone") or "CTRL-weapon",
            "mch_grip_r_bone": ws.get("mch_grip_r_bone") or "MCH-grip.R",
            "mch_grip_l_bone": ws.get("mch_grip_l_bone") or "MCH-grip.L",
        }
    else:
        profile["weapon_spec"] = {"enabled": False}

    if export_names:
        clean_export: dict[str, str] = {}
        for k in ("model", "anims", "prop"):
            if export_names.get(k):
                clean_export[k] = _validate_single_segment_filename(export_names[k], f"export_names.{k}")
        if clean_export:
            profile["export_names"] = clean_export

    engine_contract: dict[str, Any] = {
        "def_prefix": "DEF-",
        "pure_lbs_preserve_volume": False,
        "pure_lbs_max_weights": DEFAULT_PURE_LBS_MAX_WEIGHTS,
        "weapon_socket": weapon_socket,
    }

    if clavicle_auto_bones is not None:
        if not isinstance(clavicle_auto_bones, dict):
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
        profile["ctrl_bones"] = dict(ctrl_bones) if ctrl_bones else dict(DEFAULT_BIPED_CTRL_BONES)
        profile["def_bones"] = dict(def_bones) if def_bones else dict(DEFAULT_BIPED_DEF_BONES)
        if clean_clav_auto:
            profile["clavicle_auto_bones"] = clean_clav_auto
        engine_contract["animations_importer"] = "animation_library"
        engine_contract["godot_humanoid_retarget"] = False
    elif archetype == "quadruped":
        profile["def_bones"] = dict(def_bones) if def_bones else dict(DEFAULT_QUADRUPED_DEF_BONES)
        profile["ctrl_bones"] = dict(ctrl_bones) if ctrl_bones else dict(DEFAULT_QUADRUPED_CTRL_BONES)
        if stance:
            profile["stance"] = str(stance)
        if tail_segments is not None:
            profile["tail_segments"] = int(tail_segments)
        engine_contract["animations_importer"] = "scene"
    else:
        if def_bones:
            profile["def_bones"] = dict(def_bones)
        if ctrl_bones:
            profile["ctrl_bones"] = dict(ctrl_bones)
        engine_contract["animations_importer"] = "scene"

    profile["engine_contract"] = engine_contract
    return profile


def extract_armature_rig_profile(
    arm_obj,
    *,
    name: str,
    archetype: str,
    character_mesh_prefix: str = "",
    weapon_mesh_name: str = "",
    footwear_meshes: dict[str, str] | None = None,
    weapon_spec: dict | None = None,
    export_names: dict[str, str] | None = None,
    stance: str | None = None,
    tail_segments: int | None = None,
    description: str = "",
) -> dict:
    """Extract a dynamic `RigProfile` directly from a live Blender armature's actual `DEF-*` & control bones."""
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
        # Include all actual dynamic DEF-* bones (split .001 limbs, spine.005/006, tail.001..N, jaw, ear, helpers)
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

    prof = build_byomocap_rig_profile(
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
    )
    prof["deform_bone_count"] = len(deform_names)
    return prof


def write_rig_profile(profile: dict, out_path: str | Path) -> Path:
    p = Path(out_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(profile, indent=2) + "\n", encoding="utf-8")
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
    validate_weapon_spec_keys(data.get("weapon_spec"), source=str(p))
    return data


def resolve_audit_rom_context(
    *,
    default_archetype: str,
    rig_profile_path: str | Path | None = None,
    rig_spec: dict[str, Any] | None = None,
    armature_name: str = "",
    mesh_prefix: str = "",
) -> dict[str, Any]:
    """Resolve `--audit-rom-only` armature/mesh selection and `--profile-out` metadata.

    Precedence for lookup targets: explicit CLI flags > `RigProfile` > `RigSpec` > empty.
    Precedence for emitted metadata: `RigSpec` > `RigProfile` > defaults.
    """
    prof = load_rig_profile(rig_profile_path) if rig_profile_path else {}
    spec = rig_spec if isinstance(rig_spec, dict) else {}
    validate_weapon_spec_keys(spec.get("weapon_spec"), source="RigSpec")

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
    resolved_archetype = str(
        spec.get("archetype") or prof.get("archetype") or default_archetype
    ).strip()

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

    return {
        "armature_name": resolved_armature,
        "mesh_prefix": resolved_mesh_prefix,
        "archetype": resolved_archetype,
        "weapon_mesh_name": weapon_mesh_name,
        "footwear_meshes": footwear_meshes,
        "weapon_spec": weapon_spec,
        "export_names": export_names,
        "stance": stance,
        "tail_segments": tail_segments,
    }


# ---------------------------------------------------------------------------
# Pure-Python Stage 5 Registry & `--plugin` Loader (Symmetric with BYOMocap)
# ---------------------------------------------------------------------------


class RigRegistry:
    """Stateless-per-run registry for Stage 5 `SkinningStrategy` and `Gate3AContract` entries."""

    def __init__(self) -> None:
        self._skinning_strategies: dict[str, SkinningStrategyFn] = {}
        self._gate3a_contracts: dict[str, dict[str, Any]] = {}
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

    def register_gate3a_contract(self, name: str, contract: dict[str, Any], *, overwrite: bool = False) -> None:
        key = str(name).strip()
        if not key:
            raise ValueError("gate3a_contract name must be a non-empty string.")
        if not isinstance(contract, dict):
            raise ValueError(f"gate3a_contract {key!r} must be a dict.")
        if key in self._gate3a_contracts and not overwrite:
            raise ValueError(f"gate3a_contract {key!r} is already registered (pass overwrite=True to replace).")
        if "preset" in contract and contract["preset"] is not None:
            base_key = str(contract["preset"]).strip()
            if base_key not in self._gate3a_contracts:
                avail = ", ".join(sorted(self._gate3a_contracts))
                raise ValueError(f"Unknown base gate3a_contract preset={base_key!r}; available: [{avail}]")
            base_dict = self._gate3a_contracts[base_key]
        else:
            base_key = "quadruped" if "quadruped" in key else "biped"
            base_dict = self._gate3a_contracts.get(base_key, DEFAULT_GATE3A_CONTRACTS[base_key])
        merged = dict(base_dict)
        for k, v in contract.items():
            if k != "preset":
                merged[k] = v
        merged["name"] = key
        self._gate3a_contracts[key] = merged

    def list_gate3a_contracts(self) -> tuple[str, ...]:
        return tuple(self._gate3a_contracts.keys())

    def resolve_gate3a_contract(
        self,
        spec: str | dict[str, Any] | None,
        *,
        default_name: str = "biped",
    ) -> dict[str, Any]:
        if spec is None or (isinstance(spec, str) and not spec.strip()):
            if default_name not in self._gate3a_contracts:
                avail = ", ".join(sorted(self._gate3a_contracts))
                raise ValueError(f"Unknown default gate3a_contract={default_name!r}; available: [{avail}]")
            return dict(self._gate3a_contracts[default_name])
        if isinstance(spec, str):
            key = spec.strip()
            if key not in self._gate3a_contracts:
                avail = ", ".join(sorted(self._gate3a_contracts))
                raise ValueError(f"Unknown gate3a_contract={key!r}; available: [{avail}]")
            return dict(self._gate3a_contracts[key])
        if isinstance(spec, dict):
            if spec.get("preset"):
                base_name = str(spec["preset"]).strip()
            elif spec.get("name") and str(spec["name"]).strip() in self._gate3a_contracts:
                base_name = str(spec["name"]).strip()
            else:
                base_name = default_name
            if base_name not in self._gate3a_contracts:
                avail = ", ".join(sorted(self._gate3a_contracts))
                raise ValueError(f"Unknown base gate3a_contract={base_name!r}; available: [{avail}]")
            merged = dict(self._gate3a_contracts[base_name])
            for k, v in spec.items():
                if k != "preset":
                    merged[k] = v
            return merged
        raise ValueError(f"gate3a_contract must be a preset name or dict, got {type(spec).__name__}")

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
    for cname, cdict in DEFAULT_GATE3A_CONTRACTS.items():
        reg.register_gate3a_contract(cname, cdict)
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
    weight_eps: float = 1e-4,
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


def validate_manifest_asset_role(job: dict[str, Any], *, default: str = "prop") -> str:
    """Validate an AssetManifest job's `asset_role` (failing closed on legacy `asset_type` or unknown values)."""
    if "asset_type" in job:
        raise ValueError(
            f"Legacy manifest key 'asset_type' in job {job.get('name', '<unnamed>')!r} is unsupported; "
            f"use 'asset_role' ({', '.join(VALID_ASSET_ROLES)})."
        )
    role = job.get("asset_role", default)
    if not isinstance(role, str) or role not in VALID_ASSET_ROLES:
        raise ValueError(
            f"Invalid asset_role={role!r} in job {job.get('name', '<unnamed>')!r}; "
            f"expected one of {VALID_ASSET_ROLES}."
        )
    return role


def validate_manifest_target_height_m(job: dict[str, Any]) -> float:
    """Require an explicit finite positive non-bool `target_height_m` on every AssetManifest job."""
    job_name = job.get("name", "<unnamed>")
    if "target_height_m" not in job or job["target_height_m"] is None:
        raise ValueError(
            f"Missing required field 'target_height_m' in AssetManifest job {job_name!r} "
            "(asset-instance dimensions must be explicitly configured; zero code fallback)."
        )
    return validate_finite_float(
        job["target_height_m"], f"AssetManifest job {job_name!r} target_height_m", positive=True
    )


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
    clean_threshold: float = 0.01,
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
    ws = validate_weapon_spec_keys(spec.get("weapon_spec") if isinstance(spec, dict) else None, source="RigSpec")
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
        h_len = max((h_tail - h_head).length, 0.03)
        h_dir = (h_tail - h_head).normalized() if (h_tail - h_head).length > 1e-6 else Vector((0.0, 0.0, 1.0))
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
                if tot < 1e-4 and primary_mids:
                    wp = mw_m @ v.co
                    best_bn = min(primary_mids, key=lambda bn: (wp - primary_mids[bn]).length)
                    vg = obj.vertex_groups.get(best_bn) or obj.vertex_groups.new(name=best_bn)
                    vg.add([v.index], 1.0, "REPLACE")

            # Radial hemisphere apex weights for Pure-LBS anti-collapse push helpers
            for hn, h_head, h_dir, h_len in helper_info:
                vg = obj.vertex_groups.get(hn) or obj.vertex_groups.new(name=hn)
                rad = h_len * 2.2
                for v in obj.data.vertices:
                    wp = mw_m @ v.co
                    d = wp - h_head
                    dist = d.length
                    if dist >= rad:
                        continue
                    proj = d.dot(h_dir)
                    if proj < -h_len * 0.35:
                        continue
                    w = 0.30 * ((1.0 - dist / rad) ** 1.5)
                    if w > 0.02:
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
            weights = [(src_vgs[g.group], g.weight) for g in src_v.groups if g.group in src_vgs and g.weight > 1e-4]
            weights.sort(key=lambda kv: kv[1], reverse=True)
            weights = weights[:max_weights]
            tot = sum(w for _, w in weights)
            if tot > 1e-6:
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
    print(f"[EXPORT-RIGGED] {out_p} ({os.path.getsize(out_p) / 1e6:.2f} MB)", flush=True)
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
    print(f"[EXPORT-PROP] {out_p} ({os.path.getsize(out_p) / 1e6:.2f} MB)", flush=True)
    return out_p
