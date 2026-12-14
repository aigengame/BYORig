"""BYORig — Pure-Python Stdlib Contract Schemas (`contract_schemas.py`).

Single Source of Truth (SSOT) for all BYORig declarative data contracts across Stages 3-5,
implemented purely with Python 3.10+ stdlib frozen `@dataclass(frozen=True, slots=True)` types
(zero `bpy`, zero `numpy`, zero third-party packages — runs identically in CI, local CLI, Colab,
and Blender 5.2 LTS embedded Python):

  - Stage 3: `AssetManifestJob`
  - Stage 4: `BakeProfile`
  - Stage 5 RigSpec: `WeaponSpec`, `BipedRigMechanics`, `QuadrupedRigMechanics`
  - Stage 5 Gate-3A: `BipedGate3AContract`, `QuadrupedGate3AContract`
  - Stage 5 Handoff & Gate-3B: `EngineContract`, `RigProfile`, `AuditRomContext`, `Gate3BContract`
"""
from __future__ import annotations

from collections.abc import Mapping
import copy
from dataclasses import dataclass, fields
from decimal import Decimal, InvalidOperation, ROUND_DOWN
import json
import math
from pathlib import Path
from types import MappingProxyType
from typing import Any, Sequence

# ---------------------------------------------------------------------------
# Shared Contract Enums & Policy Constants (SSOT)
# ---------------------------------------------------------------------------

DEFAULT_PURE_LBS_MAX_WEIGHTS = 4  # Standard glTF 2.0 4-bone Pure-LBS influence cap
DEFAULT_WEAPON_RAIL_SLIDE_RATIO = 0.45  # Default symmetric rail half-span ratio when rail_bounds_y is omitted
MAX_WEAPON_RAIL_SLIDE_RATIO = 0.50  # Maximum symmetric ratio (cannot exceed weapon half-length)
MIN_WEAPON_REST_AXIS_LEN_M = 1e-3  # Minimum distance (m) between rest_head and rest_tail
WEAPON_RAIL_DERIVED_QUANT = Decimal("0.0001")  # Floor-quantization step (0.1 mm) for ratio-derived rail_bounds_y
WEAPON_RAIL_LOCAL_DECIMALS = 6  # Rounding precision for rest-offset-compensated LOCAL LIMIT_LOCATION Y bounds
WEAPON_RAIL_SPAN_EPS_M = 1e-6  # Float tolerance when checking rail_bounds_y span <= length_m

RIG_MECH_MAX_CLAVICLE_DEG = 90.0  # Physical upper bound (deg) on biped clavicle angular limits
MIN_BAKE_RES_PX = 16  # Minimum square texture bake resolution (px)
MIN_BAKE_SAMPLES = 1  # Minimum Cycles bake sample count
DEFAULT_PROP_EXTENT_TOL_RATIO = 0.10  # Default ±10% bounding-box tolerance around weapon_spec.length_m
PROP_EXTENT_DECIMALS = 4  # Rounding precision for derived prop extent bounds (m)

# Stage 3 AssetManifest policy defaults (SSOT)
DEFAULT_MANIFEST_TARGET_FACES = 100000  # Default TRELLIS.2 remesh target face budget
DEFAULT_MANIFEST_TEX_SIZE = 2048  # Default TRELLIS.2 PBR texture resolution (px)
DEFAULT_MANIFEST_FOV_DEG = 20.0  # Default multi-view camera vertical FOV (deg)
DEFAULT_MANIFEST_SEED = 42  # Default deterministic generation seed

# Stage 5 WeaponSpec canonical bone-name defaults (SSOT)
DEFAULT_WEAPON_SOCKET = "DEF-weapon_root"
DEFAULT_WEAPON_PARENT_BONE = "DEF-spine.001"
DEFAULT_CTRL_WEAPON_BONE = "CTRL-weapon"
DEFAULT_MCH_GRIP_R_BONE = "MCH-grip.R"
DEFAULT_MCH_GRIP_L_BONE = "MCH-grip.L"

VALID_ASSET_ROLES: tuple[str, ...] = ("body", "garment", "prop", "creature")
VALID_ARCHETYPES: tuple[str, ...] = ("biped_weapon", "biped_unarmed", "quadruped")
BUILTIN_SKINNING_STRATEGIES: tuple[str, ...] = ("auto_heat", "surface_transfer", "rigid_bone")
VALID_UV_METHODS: tuple[str, ...] = ("smart", "seam")

DEFAULT_BIPED_CTRL_BONES: dict[str, str] = {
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

DEFAULT_BIPED_DEF_BONES: dict[str, str] = {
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

DEFAULT_BIPED_CLAVICLE_AUTO_BONES: dict[str, str] = {
    "L": "MCH-clavicle_auto.L",
    "R": "MCH-clavicle_auto.R",
}

DEFAULT_QUADRUPED_DEF_BONES: dict[str, str] = {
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

DEFAULT_QUADRUPED_CTRL_BONES: dict[str, str] = {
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


# ---------------------------------------------------------------------------
# Shared Primitive Validators
# ---------------------------------------------------------------------------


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


def validate_non_negative_float(val: Any, field_name: str) -> float:
    """Validate that `val` is a finite non-boolean float >= 0.0."""
    out = validate_finite_float(val, field_name)
    if out < 0.0:
        raise ValueError(f"{field_name} must be finite and >= 0.0, got {out}.")
    return out


def validate_unit_interval(val: Any, field_name: str) -> float:
    """Validate that `val` is a finite non-boolean float in `[0.0, 1.0]`."""
    out = validate_finite_float(val, field_name)
    if not (0.0 <= out <= 1.0):
        raise ValueError(f"{field_name} must lie in [0.0, 1.0], got {out}.")
    return out


def validate_int(val: Any, field_name: str, *, min_value: int | None = None) -> int:
    """Validate that `val` is a non-boolean integer (optionally >= `min_value`)."""
    if isinstance(val, bool) or not isinstance(val, int):
        raise ValueError(f"{field_name} must be an integer, got {val!r}")
    if min_value is not None and val < min_value:
        raise ValueError(f"{field_name} must be an integer >= {min_value}, got {val!r}")
    return int(val)


def validate_vec2_finite(val: Any, field_name: str) -> tuple[float, float]:
    """Validate that `val` is a 2-element sequence of finite non-boolean floats."""
    if not isinstance(val, (list, tuple)) or len(val) != 2:
        raise ValueError(f"{field_name} must be a 2-element sequence of finite numbers, got {val!r}")
    return (
        validate_finite_float(val[0], f"{field_name}[0]"),
        validate_finite_float(val[1], f"{field_name}[1]"),
    )


def validate_vec3_finite(val: Any, field_name: str) -> tuple[float, float, float]:
    """Validate that `val` is a 3-element sequence of finite non-boolean floats."""
    if not isinstance(val, (list, tuple)) or len(val) != 3:
        raise ValueError(f"{field_name} must be a 3-element [x, y, z] sequence of finite numbers, got {val!r}")
    return (
        validate_finite_float(val[0], f"{field_name}[0]"),
        validate_finite_float(val[1], f"{field_name}[1]"),
        validate_finite_float(val[2], f"{field_name}[2]"),
    )


def validate_single_segment_filename(val: str, field_name: str) -> str:
    """Validate a clean single-segment filename without directory traversal."""
    s = str(val).strip()
    if not s:
        raise ValueError(f"{field_name} must be a non-empty filename.")
    if "/" in s or "\\" in s or ".." in s or Path(s).name != s:
        raise ValueError(f"{field_name} must be a single-segment filename (no path separators), got {val!r}")
    return s


def compute_grip_local_y_bounds(
    rail_bounds_y: Sequence[float],
    rest_offset_y: float = 0.0,
) -> tuple[float, float]:
    """Compute `(min_y, max_y)` for a grip anchor's `LOCAL` `LIMIT_LOCATION` constraint."""
    rail_min_m, rail_max_m = validate_vec2_finite(rail_bounds_y, "rail_bounds_y")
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


def _field_names(cls: type) -> frozenset[str]:
    return frozenset(f.name for f in fields(cls))


def _check_unknown_keys(raw: dict[str, Any], valid: frozenset[str], label: str, source: str = "") -> None:
    unknown = sorted(set(raw.keys()) - valid)
    if unknown:
        ctx = f" in {source}" if source else ""
        raise ValueError(f"Unknown {label} key(s){ctx}: {unknown}")


def _freeze_str_map(val: Any, field_name: str) -> Mapping[str, str] | None:
    if val is None:
        return None
    if not isinstance(val, Mapping):
        raise ValueError(f"{field_name} must be a string mapping, got {type(val).__name__}.")
    clean: dict[str, str] = {}
    for k, v in val.items():
        if not isinstance(k, str) or not isinstance(v, str):
            raise ValueError(f"{field_name} entries must map str -> str, got ({k!r}: {v!r}).")
        clean[k] = v
    return MappingProxyType(clean)


def _freeze_any_map(val: Any, field_name: str) -> Mapping[str, Any] | None:
    if val is None:
        return None
    if not isinstance(val, Mapping):
        raise ValueError(f"{field_name} must be a mapping, got {type(val).__name__}.")
    return MappingProxyType(copy.deepcopy(dict(val)))


def _resolve_weapon_bone_name(raw: Mapping[str, Any], key: str, default: str) -> str:
    if key not in raw or raw[key] is None:
        return default
    val = raw[key]
    if not isinstance(val, str) or not val.strip():
        raise ValueError(f"weapon_spec.{key} must be a non-empty string, got {val!r}")
    return val.strip()


# ---------------------------------------------------------------------------
# Stage 3 Contract: AssetManifestJob
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AssetManifestJob:
    """Declarative Stage 3 `AssetManifest` job entry (`target_height_m` required; zero fallback)."""

    name: str
    target_height_m: float
    asset_role: str = "prop"
    views: tuple[str, ...] = ()
    mirror_from: tuple[tuple[str, str], ...] = ()
    target_faces: int = DEFAULT_MANIFEST_TARGET_FACES
    tex_size: int = DEFAULT_MANIFEST_TEX_SIZE
    fov: float = DEFAULT_MANIFEST_FOV_DEG
    seed: int = DEFAULT_MANIFEST_SEED

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError(f"AssetManifestJob.name must be a non-empty string, got {self.name!r}")
        validate_finite_float(self.target_height_m, f"AssetManifest job {self.name!r} target_height_m", positive=True)
        if not isinstance(self.asset_role, str) or self.asset_role not in VALID_ASSET_ROLES:
            raise ValueError(
                f"Invalid asset_role={self.asset_role!r} in job {self.name!r}; expected one of {VALID_ASSET_ROLES}."
            )
        if not isinstance(self.views, tuple) or any(not isinstance(v, str) or not v.strip() for v in self.views):
            raise ValueError(
                f"AssetManifest job {self.name!r} views must be a tuple of non-empty strings, got {self.views!r}"
            )
        if not isinstance(self.mirror_from, tuple) or any(
            not isinstance(pair, tuple)
            or len(pair) != 2
            or not isinstance(pair[0], str)
            or not pair[0].strip()
            or not isinstance(pair[1], str)
            or not pair[1].strip()
            for pair in self.mirror_from
        ):
            raise ValueError(
                f"AssetManifest job {self.name!r} mirror_from must be a tuple of (dst, src) string pairs, "
                f"got {self.mirror_from!r}"
            )
        validate_int(self.target_faces, f"AssetManifest job {self.name!r} target_faces", min_value=1)
        validate_int(self.tex_size, f"AssetManifest job {self.name!r} tex_size", min_value=MIN_BAKE_RES_PX)
        validate_finite_float(self.fov, f"AssetManifest job {self.name!r} fov", positive=True)
        validate_int(self.seed, f"AssetManifest job {self.name!r} seed")

    @property
    def mirror_map(self) -> dict[str, str]:
        return dict(self.mirror_from)

    @classmethod
    def from_dict(cls, raw: Any, *, require_views: bool = False, source: str = "AssetManifest") -> AssetManifestJob:
        if not isinstance(raw, dict):
            raise ValueError(f"AssetManifest job in {source} must be a JSON object, got {type(raw).__name__}.")
        job_name = raw.get("name", "<unnamed>")
        if "asset_type" in raw:
            raise ValueError(
                f"Legacy manifest key 'asset_type' in job {job_name!r} is unsupported; "
                f"use 'asset_role' ({', '.join(VALID_ASSET_ROLES)})."
            )
        _check_unknown_keys(raw, _field_names(cls), "AssetManifestJob", source)
        if "name" not in raw or not isinstance(raw["name"], str) or not raw["name"].strip():
            raise ValueError(f"AssetManifest job in {source} missing non-empty 'name'.")
        if "target_height_m" not in raw or raw["target_height_m"] is None:
            raise ValueError(
                f"Missing required field 'target_height_m' in AssetManifest job {raw['name']!r} "
                "(asset-instance dimensions must be explicitly configured; zero code fallback)."
            )
        target_h = validate_finite_float(
            raw["target_height_m"], f"AssetManifest job {raw['name']!r} target_height_m", positive=True
        )
        role = raw.get("asset_role", "prop")
        if not isinstance(role, str) or role not in VALID_ASSET_ROLES:
            raise ValueError(
                f"Invalid asset_role={role!r} in job {raw['name']!r}; expected one of {VALID_ASSET_ROLES}."
            )
        if "views" in raw:
            raw_views = raw["views"]
            if not isinstance(raw_views, (list, tuple)) or any(
                not isinstance(v, str) or not v.strip() for v in raw_views
            ):
                raise ValueError(
                    f"AssetManifest job {raw['name']!r} views must be a list of non-empty filenames, got {raw_views!r}"
                )
            views_t = tuple(v.strip() for v in raw_views)
        else:
            views_t = ()
        if require_views and not views_t:
            raise ValueError(f"AssetManifest job {raw['name']!r} requires non-empty 'views'.")
        if "mirror_from" in raw:
            raw_mirror = raw["mirror_from"]
            if not isinstance(raw_mirror, dict) or any(
                not isinstance(k, str) or not k.strip() or not isinstance(v, str) or not v.strip()
                for k, v in raw_mirror.items()
            ):
                raise ValueError(
                    f"AssetManifest job {raw['name']!r} mirror_from must be a non-empty string map, got {raw_mirror!r}"
                )
            mirror_t = tuple((k.strip(), v.strip()) for k, v in raw_mirror.items())
        else:
            mirror_t = ()
        return cls(
            name=raw["name"].strip(),
            target_height_m=target_h,
            asset_role=role,
            views=views_t,
            mirror_from=mirror_t,
            target_faces=validate_int(
                raw.get("target_faces", DEFAULT_MANIFEST_TARGET_FACES),
                f"AssetManifest job {raw['name']!r} target_faces",
                min_value=1,
            ),
            tex_size=validate_int(
                raw.get("tex_size", DEFAULT_MANIFEST_TEX_SIZE),
                f"AssetManifest job {raw['name']!r} tex_size",
                min_value=MIN_BAKE_RES_PX,
            ),
            fov=validate_finite_float(
                raw.get("fov", DEFAULT_MANIFEST_FOV_DEG), f"AssetManifest job {raw['name']!r} fov", positive=True
            ),
            seed=validate_int(raw.get("seed", DEFAULT_MANIFEST_SEED), f"AssetManifest job {raw['name']!r} seed"),
        )

    def to_json_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "name": self.name,
            "asset_role": self.asset_role,
            "views": list(self.views),
            "target_faces": self.target_faces,
            "tex_size": self.tex_size,
            "target_height_m": self.target_height_m,
            "fov": self.fov,
            "seed": self.seed,
        }
        if self.mirror_from:
            out["mirror_from"] = dict(self.mirror_from)
        return out


# ---------------------------------------------------------------------------
# Stage 4 Contract: BakeProfile
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BakeProfile:
    """Authoritative Stage 4 `BakeProfile` contract (schema, defaults, and fail-closed validation)."""

    res: int = 2048
    cage_extrusion: float = 0.05
    samples: int = 8
    bake_margin: int = 16
    color_gain: tuple[float, float, float] = (1.0, 1.0, 1.0)
    color_gamma: float = 1.0
    dark_fill_rgb: tuple[float, float, float] | None = None
    bright_clamp_luma: float | None = None
    uv_v_max: float = 1.0
    roughness_range: tuple[float, float] | None = None
    specular_ior: float | None = None
    fix_missed_normals: bool = False
    bake_metallic: bool = False
    bake_ao: bool = True
    pack_orm: bool = True
    reunwrap: bool = True
    uv_method: str = "smart"
    uv_margin: float = 0.008
    keep_materials: bool = False
    name: str = ""
    description: str = ""

    def __post_init__(self) -> None:
        validate_int(self.res, "BakeProfile res", min_value=MIN_BAKE_RES_PX)
        validate_non_negative_float(self.cage_extrusion, "BakeProfile cage_extrusion")
        validate_int(self.samples, "BakeProfile samples", min_value=MIN_BAKE_SAMPLES)
        validate_int(self.bake_margin, "BakeProfile bake_margin", min_value=0)
        validate_vec3_finite(self.color_gain, "BakeProfile color_gain")
        validate_finite_float(self.color_gamma, "BakeProfile color_gamma", positive=True)
        if self.dark_fill_rgb is not None:
            validate_vec3_finite(self.dark_fill_rgb, "BakeProfile dark_fill_rgb")
        if self.bright_clamp_luma is not None:
            validate_finite_float(self.bright_clamp_luma, "BakeProfile bright_clamp_luma", positive=True)
        uv_v = validate_finite_float(self.uv_v_max, "BakeProfile uv_v_max", positive=True)
        if uv_v > 1.0:
            raise ValueError(f"BakeProfile uv_v_max must lie in (0.0, 1.0], got {self.uv_v_max!r}")
        if self.roughness_range is not None:
            r0, r1 = validate_vec2_finite(self.roughness_range, "BakeProfile roughness_range")
            if r0 < 0.0 or r1 > 1.0 or r0 > r1:
                raise ValueError(
                    f"BakeProfile roughness_range must satisfy 0.0 <= min <= max <= 1.0, got {self.roughness_range!r}"
                )
        if self.specular_ior is not None:
            validate_unit_interval(self.specular_ior, "BakeProfile specular_ior")
        if not isinstance(self.uv_method, str) or self.uv_method not in VALID_UV_METHODS:
            raise ValueError(f"BakeProfile uv_method must be one of {VALID_UV_METHODS}, got {self.uv_method!r}")
        uv_m = validate_non_negative_float(self.uv_margin, "BakeProfile uv_margin")
        if uv_m >= 0.5:
            raise ValueError(f"BakeProfile uv_margin must lie in [0.0, 0.5), got {self.uv_margin!r}")
        for bk in ("fix_missed_normals", "bake_metallic", "bake_ao", "pack_orm", "reunwrap", "keep_materials"):
            bv = getattr(self, bk)
            if not isinstance(bv, bool):
                raise ValueError(f"BakeProfile {bk} must be a boolean, got {bv!r}")
        for sk in ("name", "description"):
            sv = getattr(self, sk)
            if not isinstance(sv, str):
                raise ValueError(f"BakeProfile {sk} must be a string, got {sv!r}")

    @classmethod
    def from_dict(cls, raw: Any, *, source: str = "BakeProfile") -> BakeProfile:
        if not isinstance(raw, dict):
            raise ValueError(f"BakeProfile in {source} must be a JSON object, got {type(raw).__name__}")
        _check_unknown_keys(raw, _field_names(cls), "BakeProfile", source)
        nullable_keys = frozenset({"dark_fill_rgb", "bright_clamp_luma", "roughness_range", "specular_ior"})
        for k, v in raw.items():
            if k not in nullable_keys and v is None:
                raise ValueError(f"BakeProfile key {k!r} cannot be null")

        kwargs: dict[str, Any] = {}
        for k, v in raw.items():
            if k in ("res", "samples", "bake_margin"):
                kwargs[k] = validate_int(v, f"BakeProfile {k}")
            elif k in ("cage_extrusion", "color_gamma", "uv_v_max", "uv_margin"):
                kwargs[k] = validate_finite_float(v, f"BakeProfile {k}")
            elif k in ("bright_clamp_luma", "specular_ior"):
                kwargs[k] = None if v is None else validate_finite_float(v, f"BakeProfile {k}")
            elif k == "color_gain":
                kwargs[k] = validate_vec3_finite(v, "BakeProfile color_gain")
            elif k == "dark_fill_rgb":
                kwargs[k] = None if v is None else validate_vec3_finite(v, "BakeProfile dark_fill_rgb")
            elif k == "roughness_range":
                kwargs[k] = None if v is None else validate_vec2_finite(v, "BakeProfile roughness_range")
            elif k in ("fix_missed_normals", "bake_metallic", "bake_ao", "pack_orm", "reunwrap", "keep_materials"):
                if not isinstance(v, bool):
                    raise ValueError(f"BakeProfile {k} must be a boolean, got {v!r}")
                kwargs[k] = v
            elif k in ("uv_method", "name", "description"):
                if not isinstance(v, str):
                    raise ValueError(f"BakeProfile {k} must be a string, got {v!r}")
                kwargs[k] = v
        return cls(**kwargs)

    @classmethod
    def from_json_file(cls, path: str | Path) -> BakeProfile:
        p = Path(path)
        if not p.is_file():
            raise FileNotFoundError(f"BakeProfile JSON not found: {p}")
        return cls.from_dict(json.loads(p.read_text(encoding="utf-8")), source=str(p))

    def to_json_dict(self, *, include_metadata: bool = False, include_optional_nulls: bool = False) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if include_metadata:
            if self.name:
                out["name"] = self.name
            if self.description:
                out["description"] = self.description
        out.update(
            {
                "res": self.res,
                "cage_extrusion": self.cage_extrusion,
                "samples": self.samples,
                "bake_margin": self.bake_margin,
                "color_gain": list(self.color_gain),
                "color_gamma": self.color_gamma,
                "uv_v_max": self.uv_v_max,
                "fix_missed_normals": self.fix_missed_normals,
                "bake_metallic": self.bake_metallic,
                "bake_ao": self.bake_ao,
                "pack_orm": self.pack_orm,
                "reunwrap": self.reunwrap,
                "uv_method": self.uv_method,
                "uv_margin": self.uv_margin,
                "keep_materials": self.keep_materials,
            }
        )
        for opt_k, opt_v in (
            ("dark_fill_rgb", list(self.dark_fill_rgb) if self.dark_fill_rgb is not None else None),
            ("bright_clamp_luma", self.bright_clamp_luma),
            ("roughness_range", list(self.roughness_range) if self.roughness_range is not None else None),
            ("specular_ior", self.specular_ior),
        ):
            if opt_v is not None or include_optional_nulls:
                out[opt_k] = opt_v
        return out


# ---------------------------------------------------------------------------
# Stage 5 Contracts: WeaponSpec, BipedRigMechanics, QuadrupedRigMechanics
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WeaponSpec:
    """Authoritative `weapon_spec` contract shared by `RigSpec` and `RigProfile` (zero asset defaults)."""

    enabled: bool = False
    weapon_socket: str = DEFAULT_WEAPON_SOCKET
    parent_bone: str = DEFAULT_WEAPON_PARENT_BONE
    length_m: float | None = None
    grip_radius_m: float | None = None
    grip_l_rest_offset_y: float | None = None
    rail_bounds_y: tuple[float, float] | None = None
    rest_head: tuple[float, float, float] | None = None
    rest_tail: tuple[float, float, float] | None = None
    ctrl_weapon_bone: str = DEFAULT_CTRL_WEAPON_BONE
    mch_grip_r_bone: str = DEFAULT_MCH_GRIP_R_BONE
    mch_grip_l_bone: str = DEFAULT_MCH_GRIP_L_BONE

    def __post_init__(self) -> None:
        if not isinstance(self.enabled, bool):
            raise ValueError(f"weapon_spec.enabled must be a boolean, got {self.enabled!r}")
        if not self.enabled:
            return
        for bk in ("weapon_socket", "parent_bone", "ctrl_weapon_bone", "mch_grip_r_bone", "mch_grip_l_bone"):
            bv = getattr(self, bk)
            if not isinstance(bv, str) or not bv.strip():
                raise ValueError(f"weapon_spec.{bk} must be a non-empty string, got {bv!r}")
        length_m = validate_finite_float(self.length_m, "weapon_spec.length_m", positive=True)
        validate_finite_float(self.grip_radius_m, "weapon_spec.grip_radius_m", positive=True)
        grip_l_off = validate_finite_float(self.grip_l_rest_offset_y, "weapon_spec.grip_l_rest_offset_y")
        if self.rail_bounds_y is None:
            raise ValueError("Armed WeaponSpec requires resolved rail_bounds_y.")
        min_m, max_m = validate_vec2_finite(self.rail_bounds_y, "weapon_spec.rail_bounds_y")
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
        if (self.rest_head is None) != (self.rest_tail is None):
            raise ValueError("weapon_spec must specify both rest_head and rest_tail, or omit both.")
        if self.rest_head is not None and self.rest_tail is not None:
            h = validate_vec3_finite(self.rest_head, "weapon_spec.rest_head")
            t = validate_vec3_finite(self.rest_tail, "weapon_spec.rest_tail")
            axis_len = math.dist(h, t)
            if not math.isfinite(axis_len) or axis_len < MIN_WEAPON_REST_AXIS_LEN_M:
                raise ValueError(
                    f"Degenerate or non-finite weapon rest axis: ||rest_tail - rest_head|| = {axis_len} m "
                    f"(minimum {MIN_WEAPON_REST_AXIS_LEN_M} m; rest_head={h}, rest_tail={t})."
                )

    @classmethod
    def validate_raw_dict(cls, raw: Any, *, source: str = "") -> dict[str, Any]:
        """Validate `weapon_spec` is a mapping (or None) and reject legacy `weapon_bone` fail-closed."""
        if raw is None:
            return {}
        if not isinstance(raw, Mapping):
            ctx = f" in {source}" if source else ""
            raise ValueError(f"weapon_spec{ctx} must be a JSON object, got {type(raw).__name__}.")
        if "weapon_bone" in raw:
            ctx = f" in {source}" if source else ""
            raise ValueError(
                f"Legacy key 'weapon_spec.weapon_bone'{ctx} is no longer supported; use 'weapon_spec.weapon_socket'."
            )
        return dict(raw)

    @classmethod
    def resolve_rail_bounds(cls, raw: Any, *, source: str = "") -> tuple[float, float]:
        """Resolve `(rail_min_m, rail_max_m)` in `CTRL-weapon` space from an armed `weapon_spec` dict."""
        ws = cls.validate_raw_dict(raw, source=source)
        ctx = f" in {source}" if source else ""
        if "length_m" not in ws or ws["length_m"] is None:
            raise ValueError(f"Missing required field 'weapon_spec.length_m'{ctx} when weapon_spec.enabled is true.")
        if "grip_l_rest_offset_y" not in ws or ws["grip_l_rest_offset_y"] is None:
            raise ValueError(
                f"Missing required field 'weapon_spec.grip_l_rest_offset_y'{ctx} when weapon_spec.enabled is true."
            )
        length_m = validate_finite_float(ws["length_m"], "weapon_spec.length_m", positive=True)
        grip_l_off = validate_finite_float(ws["grip_l_rest_offset_y"], "weapon_spec.grip_l_rest_offset_y")
        has_bounds = "rail_bounds_y" in ws
        has_ratio = "rail_slide_ratio" in ws
        if has_bounds and has_ratio:
            raise ValueError(
                "weapon_spec cannot specify both 'rail_bounds_y' and 'rail_slide_ratio'; provide at most one."
            )
        if has_bounds:
            min_m, max_m = validate_vec2_finite(ws["rail_bounds_y"], "weapon_spec.rail_bounds_y")
        else:
            if has_ratio:
                ratio = validate_finite_float(ws["rail_slide_ratio"], "weapon_spec.rail_slide_ratio", positive=True)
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

    @classmethod
    def validate_rest_axis(
        cls,
        raw: Any,
        *,
        source: str = "RigSpec",
    ) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
        """Validate `weapon_spec.rest_head` and `rest_tail` (`RigSpec`-only) and reject degenerate axes fail-closed."""
        ws = cls.validate_raw_dict(raw, source=source)
        ctx = f" in {source}" if source else ""
        if "rest_head" not in ws or ws["rest_head"] is None:
            raise ValueError(f"Missing required field 'weapon_spec.rest_head'{ctx} when weapon_spec.enabled is true.")
        if "rest_tail" not in ws or ws["rest_tail"] is None:
            raise ValueError(f"Missing required field 'weapon_spec.rest_tail'{ctx} when weapon_spec.enabled is true.")
        head = validate_vec3_finite(ws["rest_head"], "weapon_spec.rest_head")
        tail = validate_vec3_finite(ws["rest_tail"], "weapon_spec.rest_tail")
        axis_len = math.dist(head, tail)
        if not math.isfinite(axis_len) or axis_len < MIN_WEAPON_REST_AXIS_LEN_M:
            raise ValueError(
                f"Degenerate or non-finite weapon rest axis in {source}: ||rest_tail - rest_head|| = {axis_len} m "
                f"(minimum {MIN_WEAPON_REST_AXIS_LEN_M} m; rest_head={head}, rest_tail={tail})."
            )
        return head, tail

    @classmethod
    def from_dict(
        cls,
        raw: Any,
        *,
        default_enabled: bool = False,
        require_rest_axis: bool = False,
        source: str = "",
    ) -> WeaponSpec:
        ws = cls.validate_raw_dict(raw, source=source)
        allowed = _field_names(cls) | {"rail_slide_ratio"}
        _check_unknown_keys(ws, allowed, "weapon_spec", source)
        if "enabled" in ws:
            enabled_raw = ws["enabled"]
            if not isinstance(enabled_raw, bool):
                raise ValueError(f"weapon_spec.enabled must be a boolean, got {enabled_raw!r}")
            enabled = enabled_raw
        else:
            enabled = bool(default_enabled)
        if not enabled:
            return cls(enabled=False)

        ctx = f" in {source}" if source else ""
        for req_k in ("length_m", "grip_radius_m", "grip_l_rest_offset_y"):
            if req_k not in ws or ws[req_k] is None:
                raise ValueError(f"Missing required field 'weapon_spec.{req_k}'{ctx} when weapon_spec.enabled is true.")
        length_m = validate_finite_float(ws["length_m"], "weapon_spec.length_m", positive=True)
        grip_radius_m = validate_finite_float(ws["grip_radius_m"], "weapon_spec.grip_radius_m", positive=True)
        grip_l_off = validate_finite_float(ws["grip_l_rest_offset_y"], "weapon_spec.grip_l_rest_offset_y")
        rail_bounds = cls.resolve_rail_bounds(ws, source=source)

        rest_head: tuple[float, float, float] | None = None
        rest_tail: tuple[float, float, float] | None = None
        if require_rest_axis or "rest_head" in ws or "rest_tail" in ws:
            rest_head, rest_tail = cls.validate_rest_axis(ws, source=source or "RigSpec")

        return cls(
            enabled=True,
            weapon_socket=_resolve_weapon_bone_name(ws, "weapon_socket", DEFAULT_WEAPON_SOCKET),
            parent_bone=_resolve_weapon_bone_name(ws, "parent_bone", DEFAULT_WEAPON_PARENT_BONE),
            length_m=length_m,
            grip_radius_m=grip_radius_m,
            grip_l_rest_offset_y=grip_l_off,
            rail_bounds_y=rail_bounds,
            rest_head=rest_head,
            rest_tail=rest_tail,
            ctrl_weapon_bone=_resolve_weapon_bone_name(ws, "ctrl_weapon_bone", DEFAULT_CTRL_WEAPON_BONE),
            mch_grip_r_bone=_resolve_weapon_bone_name(ws, "mch_grip_r_bone", DEFAULT_MCH_GRIP_R_BONE),
            mch_grip_l_bone=_resolve_weapon_bone_name(ws, "mch_grip_l_bone", DEFAULT_MCH_GRIP_L_BONE),
        )

    def grip_local_y_bounds(self, rest_offset_y: float = 0.0) -> tuple[float, float]:
        if self.rail_bounds_y is None:
            raise ValueError("WeaponSpec is disabled or missing rail_bounds_y.")
        return compute_grip_local_y_bounds(self.rail_bounds_y, rest_offset_y)

    def to_profile_dict(self) -> dict[str, Any]:
        """Serialize to `RigProfile['weapon_spec']` (omits `RigSpec`-only `rest_head`/`rest_tail`/`rail_slide_ratio`)."""
        if not self.enabled:
            return {"enabled": False}
        assert self.rail_bounds_y is not None
        return {
            "enabled": True,
            "weapon_socket": self.weapon_socket,
            "parent_bone": self.parent_bone,
            "length_m": self.length_m,
            "grip_radius_m": self.grip_radius_m,
            "grip_l_rest_offset_y": self.grip_l_rest_offset_y,
            "rail_bounds_y": [self.rail_bounds_y[0], self.rail_bounds_y[1]],
            "ctrl_weapon_bone": self.ctrl_weapon_bone,
            "mch_grip_r_bone": self.mch_grip_r_bone,
            "mch_grip_l_bone": self.mch_grip_l_bone,
        }


@dataclass(frozen=True, slots=True)
class BipedRigMechanics:
    """Authoritative optional `RigSpec['rig_mechanics']` deformation policy contract for biped rigs."""

    clavicle_auto_influence: float = 0.36
    clavicle_limit_min_x_deg: float = -6.0
    clavicle_limit_max_x_deg: float = 42.0
    clavicle_limit_protract_deg: float = 26.0
    clavicle_limit_retract_deg: float = 14.0
    forearm_twist_factors: tuple[float, float] = (0.45, 0.85)
    shoulder_bisect_influence: float = 0.50
    shoulder_push_ratio: float = 0.0215
    shoulder_push_ramp_start_rad: float = 0.28
    shoulder_push_ramp_span_rad: float = 0.42
    elbow_push_ratio: float = 0.0268
    elbow_push_ramp_start_rad: float = 0.85
    elbow_push_ramp_span_rad: float = 1.45
    hand_tip_len_ratio: float = 0.21
    elbow_helper_off_ratio: float = 0.057
    elbow_helper_len_ratio: float = 0.080
    elbow_pole_offset_ratio: tuple[float, float, float] = (0.16, 0.82, -0.10)

    def __post_init__(self) -> None:
        validate_unit_interval(self.clavicle_auto_influence, "rig_mechanics.clavicle_auto_influence")
        validate_unit_interval(self.shoulder_bisect_influence, "rig_mechanics.shoulder_bisect_influence")
        min_x = validate_finite_float(self.clavicle_limit_min_x_deg, "rig_mechanics.clavicle_limit_min_x_deg")
        if not (-RIG_MECH_MAX_CLAVICLE_DEG <= min_x <= 0.0):
            raise ValueError(
                f"rig_mechanics.clavicle_limit_min_x_deg must lie in [{-RIG_MECH_MAX_CLAVICLE_DEG}, 0.0], got {min_x}."
            )
        for k, v in (
            ("clavicle_limit_max_x_deg", self.clavicle_limit_max_x_deg),
            ("clavicle_limit_protract_deg", self.clavicle_limit_protract_deg),
            ("clavicle_limit_retract_deg", self.clavicle_limit_retract_deg),
        ):
            deg = validate_finite_float(v, f"rig_mechanics.{k}")
            if not (0.0 <= deg <= RIG_MECH_MAX_CLAVICLE_DEG):
                raise ValueError(f"rig_mechanics.{k} must lie in [0.0, {RIG_MECH_MAX_CLAVICLE_DEG}], got {deg}.")
        f0, f1 = validate_vec2_finite(self.forearm_twist_factors, "rig_mechanics.forearm_twist_factors")
        validate_unit_interval(f0, "rig_mechanics.forearm_twist_factors[0]")
        validate_unit_interval(f1, "rig_mechanics.forearm_twist_factors[1]")
        for k, v in (
            ("shoulder_push_ratio", self.shoulder_push_ratio),
            ("shoulder_push_ramp_start_rad", self.shoulder_push_ramp_start_rad),
            ("elbow_push_ratio", self.elbow_push_ratio),
            ("elbow_push_ramp_start_rad", self.elbow_push_ramp_start_rad),
            ("elbow_helper_off_ratio", self.elbow_helper_off_ratio),
        ):
            validate_non_negative_float(v, f"rig_mechanics.{k}")
        for k, v in (
            ("shoulder_push_ramp_span_rad", self.shoulder_push_ramp_span_rad),
            ("elbow_push_ramp_span_rad", self.elbow_push_ramp_span_rad),
            ("hand_tip_len_ratio", self.hand_tip_len_ratio),
            ("elbow_helper_len_ratio", self.elbow_helper_len_ratio),
        ):
            validate_finite_float(v, f"rig_mechanics.{k}", positive=True)
        validate_vec3_finite(self.elbow_pole_offset_ratio, "rig_mechanics.elbow_pole_offset_ratio")

    @classmethod
    def from_dict(cls, raw: Any, *, source: str = "RigSpec") -> BipedRigMechanics:
        if not isinstance(raw, dict):
            raise ValueError(f"rig_mechanics in {source} must be a JSON object, got {type(raw).__name__}.")
        _check_unknown_keys(raw, _field_names(cls), "biped rig_mechanics", source)
        kwargs: dict[str, Any] = {}
        for k, v in raw.items():
            if v is None:
                raise ValueError(f"rig_mechanics.{k} in {source} cannot be null.")
            if k == "forearm_twist_factors":
                kwargs[k] = validate_vec2_finite(v, f"rig_mechanics.{k}")
            elif k == "elbow_pole_offset_ratio":
                kwargs[k] = validate_vec3_finite(v, f"rig_mechanics.{k}")
            else:
                kwargs[k] = validate_finite_float(v, f"rig_mechanics.{k}")
        return cls(**kwargs)

    @classmethod
    def from_rig_spec(cls, spec: Mapping[str, Any], *, source: str = "RigSpec") -> BipedRigMechanics:
        if "rig_mechanics" not in spec:
            return cls()
        return cls.from_dict(spec["rig_mechanics"], source=source)

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "clavicle_auto_influence": self.clavicle_auto_influence,
            "clavicle_limit_min_x_deg": self.clavicle_limit_min_x_deg,
            "clavicle_limit_max_x_deg": self.clavicle_limit_max_x_deg,
            "clavicle_limit_protract_deg": self.clavicle_limit_protract_deg,
            "clavicle_limit_retract_deg": self.clavicle_limit_retract_deg,
            "forearm_twist_factors": list(self.forearm_twist_factors),
            "shoulder_bisect_influence": self.shoulder_bisect_influence,
            "shoulder_push_ratio": self.shoulder_push_ratio,
            "shoulder_push_ramp_start_rad": self.shoulder_push_ramp_start_rad,
            "shoulder_push_ramp_span_rad": self.shoulder_push_ramp_span_rad,
            "elbow_push_ratio": self.elbow_push_ratio,
            "elbow_push_ramp_start_rad": self.elbow_push_ramp_start_rad,
            "elbow_push_ramp_span_rad": self.elbow_push_ramp_span_rad,
            "hand_tip_len_ratio": self.hand_tip_len_ratio,
            "elbow_helper_off_ratio": self.elbow_helper_off_ratio,
            "elbow_helper_len_ratio": self.elbow_helper_len_ratio,
            "elbow_pole_offset_ratio": list(self.elbow_pole_offset_ratio),
        }


@dataclass(frozen=True, slots=True)
class QuadrupedRigMechanics:
    """Authoritative optional `RigSpec['rig_mechanics']` deformation policy contract for quadruped rigs."""

    pelvis_head_x_ratio: float = 0.45
    joint_helper_off_ratio: float = 0.14
    joint_helper_len_ratio: float = 0.18
    joint_helper_push_gain_ratio: float = 0.085

    def __post_init__(self) -> None:
        pv = validate_finite_float(self.pelvis_head_x_ratio, "rig_mechanics.pelvis_head_x_ratio")
        if not (0.0 <= pv < 1.0):
            raise ValueError(f"rig_mechanics.pelvis_head_x_ratio must lie in [0.0, 1.0), got {pv}.")
        validate_non_negative_float(self.joint_helper_off_ratio, "rig_mechanics.joint_helper_off_ratio")
        validate_finite_float(self.joint_helper_len_ratio, "rig_mechanics.joint_helper_len_ratio", positive=True)
        validate_non_negative_float(self.joint_helper_push_gain_ratio, "rig_mechanics.joint_helper_push_gain_ratio")

    @classmethod
    def from_dict(cls, raw: Any, *, source: str = "RigSpec") -> QuadrupedRigMechanics:
        if not isinstance(raw, dict):
            raise ValueError(f"rig_mechanics in {source} must be a JSON object, got {type(raw).__name__}.")
        _check_unknown_keys(raw, _field_names(cls), "quadruped rig_mechanics", source)
        kwargs: dict[str, Any] = {}
        for k, v in raw.items():
            if v is None:
                raise ValueError(f"rig_mechanics.{k} in {source} cannot be null.")
            kwargs[k] = validate_finite_float(v, f"rig_mechanics.{k}")
        return cls(**kwargs)

    @classmethod
    def from_rig_spec(cls, spec: Mapping[str, Any], *, source: str = "RigSpec") -> QuadrupedRigMechanics:
        if "rig_mechanics" not in spec:
            return cls()
        return cls.from_dict(spec["rig_mechanics"], source=source)

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "pelvis_head_x_ratio": self.pelvis_head_x_ratio,
            "joint_helper_off_ratio": self.joint_helper_off_ratio,
            "joint_helper_len_ratio": self.joint_helper_len_ratio,
            "joint_helper_push_gain_ratio": self.joint_helper_push_gain_ratio,
        }


# ---------------------------------------------------------------------------
# Stage 5 Gate-3A Contracts: BipedGate3AContract & QuadrupedGate3AContract
# ---------------------------------------------------------------------------


class _Gate3AContractBase:
    """Shared validation and serialization for frozen Gate-3A tolerance contracts."""

    __slots__ = ()
    name: str
    max_weights_per_vert: int
    require_preserve_volume_false: bool

    def __post_init__(self) -> None:
        cls_name = type(self).__name__
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError(f"{cls_name}.name must be a non-empty string, got {self.name!r}")
        for f in fields(self):  # type: ignore[arg-type]
            if f.name in ("name", "max_weights_per_vert", "require_preserve_volume_false"):
                continue
            validate_non_negative_float(getattr(self, f.name), f"{cls_name}.{f.name}")
        validate_int(self.max_weights_per_vert, f"{cls_name}.max_weights_per_vert", min_value=1)
        if not isinstance(self.require_preserve_volume_false, bool):
            raise ValueError(f"{cls_name}.require_preserve_volume_false must be a boolean.")

    @classmethod
    def from_dict(
        cls,
        raw: dict[str, Any],
        *,
        base: Any = None,
        source: str = "",
    ) -> Any:
        label = source or cls.__name__
        if not isinstance(raw, dict):
            raise ValueError(f"{label} must be a dict, got {type(raw).__name__}")
        clean = {k: v for k, v in raw.items() if k != "preset"}
        _check_unknown_keys(clean, _field_names(cls), cls.__name__, label)
        merged: dict[str, Any] = base.to_json_dict() if base is not None else cls().to_json_dict()
        for k, v in clean.items():
            if v is None:
                raise ValueError(f"{label}.{k} cannot be null.")
            if k == "name":
                if not isinstance(v, str) or not v.strip():
                    raise ValueError(f"{label}.name must be a non-empty string, got {v!r}")
                merged[k] = v.strip()
            elif k == "max_weights_per_vert":
                merged[k] = validate_int(v, f"{label}.{k}", min_value=1)
            elif k == "require_preserve_volume_false":
                if not isinstance(v, bool):
                    raise ValueError(f"{label}.{k} must be a boolean, got {v!r}")
                merged[k] = v
            else:
                merged[k] = validate_non_negative_float(v, f"{label}.{k}")
        return cls(**merged)

    def to_json_dict(self) -> dict[str, Any]:
        return {f.name: getattr(self, f.name) for f in fields(self)}  # type: ignore[arg-type]


@dataclass(frozen=True, slots=True)
class BipedGate3AContract(_Gate3AContractBase):
    """Authoritative Gate-3A quantitative tolerance contract for biped rigs."""

    name: str = "biped"
    max_clavicle_asym_deg: float = 0.25
    max_hand_dz_asym_ratio: float = 0.005
    max_elbow_twist_deg: float = 0.5
    min_overhead_clav_deg: float = 15.0
    min_shoulder_push_ratio: float = 0.002
    min_elbow_push_ratio: float = 0.008
    twist_target_01_deg: float = 40.5
    twist_target_02_deg: float = 76.5
    twist_tol_deg: float = 1.0
    max_upper_arm_twist_drift_deg: float = 15.0
    max_weights_per_vert: int = DEFAULT_PURE_LBS_MAX_WEIGHTS
    require_preserve_volume_false: bool = True


@dataclass(frozen=True, slots=True)
class QuadrupedGate3AContract(_Gate3AContractBase):
    """Authoritative Gate-3A quantitative tolerance contract for quadruped rigs."""

    name: str = "quadruped"
    max_rest_disp_ratio: float = 0.015
    max_rest_rot_deg: float = 1.5
    max_rest_helper_disp_cm: float = 0.02
    min_pounce_spine_deg: float = 8.0
    max_paw_dz_ratio: float = 0.016
    max_lr_asym_deg: float = 1.5
    min_elbow_flex_deg: float = 12.0
    min_stifle_flex_deg: float = 12.0
    min_hock_flex_deg: float = 8.0
    min_elbow_helper_seg_ratio: float = 0.005
    min_stifle_helper_seg_ratio: float = 0.005
    min_hock_helper_seg_ratio: float = 0.0035
    min_tail_disp_ratio: float = 0.08
    min_jaw_deg: float = 15.0
    min_ear_deg: float = 10.0
    max_weights_per_vert: int = DEFAULT_PURE_LBS_MAX_WEIGHTS
    require_preserve_volume_false: bool = True


Gate3AContract = BipedGate3AContract | QuadrupedGate3AContract

DEFAULT_GATE3A_CONTRACTS: dict[str, Gate3AContract] = {
    "biped": BipedGate3AContract(),
    "quadruped": QuadrupedGate3AContract(),
}
BUILTIN_GATE3A_CONTRACTS: tuple[str, ...] = tuple(DEFAULT_GATE3A_CONTRACTS.keys())


# ---------------------------------------------------------------------------
# Cross-Pipeline Handoff & Gate-3B Contracts
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class EngineContract:
    """Advisory downstream game-engine handoff metadata embedded in `RigProfile`."""

    def_prefix: str = "DEF-"
    pure_lbs_preserve_volume: bool = False
    pure_lbs_max_weights: int = DEFAULT_PURE_LBS_MAX_WEIGHTS
    weapon_socket: str = ""
    animations_importer: str = "scene"
    godot_humanoid_retarget: bool | None = None

    def __post_init__(self) -> None:
        for sk in ("def_prefix", "weapon_socket", "animations_importer"):
            sv = getattr(self, sk)
            if not isinstance(sv, str):
                raise ValueError(f"EngineContract.{sk} must be a string, got {sv!r}")
        if not isinstance(self.pure_lbs_preserve_volume, bool):
            raise ValueError(
                f"EngineContract.pure_lbs_preserve_volume must be a boolean, got {self.pure_lbs_preserve_volume!r}"
            )
        validate_int(self.pure_lbs_max_weights, "EngineContract.pure_lbs_max_weights", min_value=1)
        if self.godot_humanoid_retarget is not None and not isinstance(self.godot_humanoid_retarget, bool):
            raise ValueError(
                f"EngineContract.godot_humanoid_retarget must be a boolean or None, got {self.godot_humanoid_retarget!r}"
            )

    def to_json_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "def_prefix": self.def_prefix,
            "pure_lbs_preserve_volume": self.pure_lbs_preserve_volume,
            "pure_lbs_max_weights": self.pure_lbs_max_weights,
            "weapon_socket": self.weapon_socket,
            "animations_importer": self.animations_importer,
        }
        if self.godot_humanoid_retarget is not None:
            out["godot_humanoid_retarget"] = self.godot_humanoid_retarget
        return out


@dataclass(frozen=True, slots=True)
class RigProfile:
    """Cross-pipeline SSOT contract emitted by BYORig Stage 5 for BYOMocap & Gate-3B."""

    name: str
    archetype: str
    description: str
    armature_name: str
    weapon_mesh_name: str
    character_mesh_prefix: str
    root_ctrl: str
    weapon_spec: WeaponSpec
    engine_contract: EngineContract
    def_bones: Mapping[str, str] | None = None
    ctrl_bones: Mapping[str, str] | None = None
    footwear_meshes: Mapping[str, str] | None = None
    ctrl_prefixes: Mapping[str, str] | None = None
    clavicle_auto_bones: Mapping[str, str] | None = None
    export_names: Mapping[str, str] | None = None
    stance: str | None = None
    tail_segments: int | None = None
    deform_bone_count: int | None = None

    def __post_init__(self) -> None:
        for req_s in ("name", "archetype", "armature_name"):
            sv = getattr(self, req_s)
            if not isinstance(sv, str) or not sv.strip():
                raise ValueError(f"RigProfile.{req_s} must be a non-empty string, got {sv!r}")
        for opt_s in ("description", "weapon_mesh_name", "character_mesh_prefix", "root_ctrl"):
            sv = getattr(self, opt_s)
            if not isinstance(sv, str):
                raise ValueError(f"RigProfile.{opt_s} must be a string, got {sv!r}")
        if not isinstance(self.weapon_spec, WeaponSpec):
            raise ValueError(f"RigProfile.weapon_spec must be a WeaponSpec, got {type(self.weapon_spec).__name__}")
        if not isinstance(self.engine_contract, EngineContract):
            raise ValueError(
                f"RigProfile.engine_contract must be an EngineContract, got {type(self.engine_contract).__name__}"
            )
        if self.stance is not None and not isinstance(self.stance, str):
            raise ValueError(f"RigProfile.stance must be a string or None, got {self.stance!r}")
        if self.tail_segments is not None:
            validate_int(self.tail_segments, "RigProfile.tail_segments", min_value=0)
        if self.deform_bone_count is not None:
            validate_int(self.deform_bone_count, "RigProfile.deform_bone_count", min_value=1)
        for map_k in ("def_bones", "ctrl_bones", "footwear_meshes", "ctrl_prefixes", "clavicle_auto_bones", "export_names"):
            object.__setattr__(self, map_k, _freeze_str_map(getattr(self, map_k), f"RigProfile.{map_k}"))

    def to_json_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "name": self.name,
            "archetype": self.archetype,
            "description": self.description,
            "armature_name": self.armature_name,
            "weapon_mesh_name": self.weapon_mesh_name,
            "character_mesh_prefix": self.character_mesh_prefix,
            "root_ctrl": self.root_ctrl,
        }
        if self.footwear_meshes is not None:
            out["footwear_meshes"] = dict(self.footwear_meshes)
        if self.ctrl_prefixes is not None:
            out["ctrl_prefixes"] = dict(self.ctrl_prefixes)
        out["weapon_spec"] = self.weapon_spec.to_profile_dict()
        if self.export_names:
            out["export_names"] = dict(self.export_names)
        if self.archetype.startswith("biped"):
            if self.ctrl_bones is not None:
                out["ctrl_bones"] = dict(self.ctrl_bones)
            if self.def_bones is not None:
                out["def_bones"] = dict(self.def_bones)
            if self.clavicle_auto_bones:
                out["clavicle_auto_bones"] = dict(self.clavicle_auto_bones)
        else:
            if self.def_bones is not None:
                out["def_bones"] = dict(self.def_bones)
            if self.ctrl_bones is not None:
                out["ctrl_bones"] = dict(self.ctrl_bones)
            if self.stance:
                out["stance"] = self.stance
            if self.tail_segments is not None:
                out["tail_segments"] = self.tail_segments
        out["engine_contract"] = self.engine_contract.to_json_dict()
        if self.deform_bone_count is not None:
            out["deform_bone_count"] = self.deform_bone_count
        return out


@dataclass(frozen=True, slots=True)
class AuditRomContext:
    """Resolved `--audit-rom-only` lookup & `--profile-out` metadata context."""

    armature_name: str
    mesh_prefix: str
    archetype: str
    weapon_mesh_name: str
    footwear_meshes: Mapping[str, str] | None
    weapon_spec: Mapping[str, Any] | None
    export_names: Mapping[str, str] | None
    stance: str | None
    tail_segments: int | None

    def __post_init__(self) -> None:
        for sk in ("armature_name", "mesh_prefix", "archetype", "weapon_mesh_name"):
            sv = getattr(self, sk)
            if not isinstance(sv, str):
                raise ValueError(f"AuditRomContext.{sk} must be a string, got {sv!r}")
        if not self.archetype.strip():
            raise ValueError("AuditRomContext.archetype must be a non-empty string.")
        if self.stance is not None and not isinstance(self.stance, str):
            raise ValueError(f"AuditRomContext.stance must be a string or None, got {self.stance!r}")
        if self.tail_segments is not None:
            validate_int(self.tail_segments, "AuditRomContext.tail_segments", min_value=0)
        object.__setattr__(self, "footwear_meshes", _freeze_str_map(self.footwear_meshes, "AuditRomContext.footwear_meshes"))
        object.__setattr__(self, "export_names", _freeze_str_map(self.export_names, "AuditRomContext.export_names"))
        object.__setattr__(self, "weapon_spec", _freeze_any_map(self.weapon_spec, "AuditRomContext.weapon_spec"))


@dataclass(frozen=True, slots=True)
class Gate3BContract:
    """Typed Gate-3B validation expectations derived from a `RigProfile` JSON."""

    def_prefix: str = "DEF-"
    weapon_socket: str = ""
    weapon_parent: str = ""
    require_weapon_socket_track: bool = False
    min_max_extent_m: float | None = None
    max_max_extent_m: float | None = None
    require_pure_lbs_4weights: bool = True
    allow_animations: bool = False
    expected_joints: int | None = None

    def __post_init__(self) -> None:
        for sk in ("def_prefix", "weapon_socket", "weapon_parent"):
            sv = getattr(self, sk)
            if not isinstance(sv, str):
                raise ValueError(f"Gate3BContract.{sk} must be a string, got {sv!r}")
        for bk in ("require_weapon_socket_track", "require_pure_lbs_4weights", "allow_animations"):
            bv = getattr(self, bk)
            if not isinstance(bv, bool):
                raise ValueError(f"Gate3BContract.{bk} must be a boolean, got {bv!r}")
        lo = (
            validate_non_negative_float(self.min_max_extent_m, "Gate3BContract.min_max_extent_m")
            if self.min_max_extent_m is not None
            else None
        )
        hi = (
            validate_non_negative_float(self.max_max_extent_m, "Gate3BContract.max_max_extent_m")
            if self.max_max_extent_m is not None
            else None
        )
        if lo is not None and hi is not None and lo > hi:
            raise ValueError(f"Gate3BContract.min_max_extent_m ({lo}) cannot exceed max_max_extent_m ({hi}).")
        if self.expected_joints is not None:
            validate_int(self.expected_joints, "Gate3BContract.expected_joints", min_value=1)

    @classmethod
    def from_rig_profile_dict(cls, prof: Any, *, source: str = "RigProfile") -> Gate3BContract:
        if not isinstance(prof, dict):
            raise ValueError(f"RigProfile must be a JSON object: {source}")
        if "smpl_to_ctrl" in prof:
            raise ValueError(
                f"Legacy key 'smpl_to_ctrl' in {source} is no longer supported; use 22-key canonical 'ctrl_bones'."
            )
        ws = WeaponSpec.validate_raw_dict(prof.get("weapon_spec"), source=source)
        ec_raw = prof.get("engine_contract")
        if ec_raw is not None and not isinstance(ec_raw, dict):
            raise ValueError(f"engine_contract in {source} must be a JSON object, got {type(ec_raw).__name__}.")
        ec = ec_raw or {}
        ctrl_pre_raw = prof.get("ctrl_prefixes")
        if ctrl_pre_raw is not None and not isinstance(ctrl_pre_raw, dict):
            raise ValueError(f"ctrl_prefixes in {source} must be a JSON object, got {type(ctrl_pre_raw).__name__}.")
        ctrl_pre = ctrl_pre_raw or {}

        if "enabled" in ws:
            enabled_raw = ws["enabled"]
            if not isinstance(enabled_raw, bool):
                raise ValueError(f"weapon_spec.enabled in {source} must be a boolean, got {enabled_raw!r}")
            weapon_enabled = enabled_raw
        else:
            weapon_enabled = False

        def _opt_str(container: Mapping[str, Any], key: str, label: str) -> str:
            if key not in container or container[key] is None:
                return ""
            val = container[key]
            if not isinstance(val, str):
                raise ValueError(f"{label} in {source} must be a string, got {val!r}")
            return val.strip()

        weapon_socket = (
            (_opt_str(ws, "weapon_socket", "weapon_spec.weapon_socket") or _opt_str(ec, "weapon_socket", "engine_contract.weapon_socket"))
            if weapon_enabled
            else ""
        )
        weapon_parent = _opt_str(ws, "parent_bone", "weapon_spec.parent_bone") if weapon_enabled else ""
        def_prefix = (
            _opt_str(ec, "def_prefix", "engine_contract.def_prefix")
            or _opt_str(ctrl_pre, "finger_def", "ctrl_prefixes.finger_def")
            or "DEF-"
        )
        max_weights = (
            validate_int(
                ec["pure_lbs_max_weights"],
                f"engine_contract.pure_lbs_max_weights in {source}",
                min_value=1,
            )
            if "pure_lbs_max_weights" in ec
            else DEFAULT_PURE_LBS_MAX_WEIGHTS
        )
        allow_anims = _opt_str(ec, "animations_importer", "engine_contract.animations_importer") == "scene"
        expected_joints = (
            validate_int(prof["deform_bone_count"], f"deform_bone_count in {source}", min_value=1)
            if "deform_bone_count" in prof
            else None
        )

        min_max_extent_m: float | None = None
        max_max_extent_m: float | None = None
        if weapon_enabled and "length_m" in ws:
            length_m = validate_finite_float(ws["length_m"], f"weapon_spec.length_m in {source}", positive=True)
            min_max_extent_m = round(length_m * (1.0 - DEFAULT_PROP_EXTENT_TOL_RATIO), PROP_EXTENT_DECIMALS)
            max_max_extent_m = round(length_m * (1.0 + DEFAULT_PROP_EXTENT_TOL_RATIO), PROP_EXTENT_DECIMALS)

        return cls(
            def_prefix=def_prefix,
            weapon_socket=weapon_socket,
            weapon_parent=weapon_parent,
            require_weapon_socket_track=bool(weapon_enabled and weapon_socket),
            min_max_extent_m=min_max_extent_m,
            max_max_extent_m=max_max_extent_m,
            require_pure_lbs_4weights=max_weights <= DEFAULT_PURE_LBS_MAX_WEIGHTS,
            allow_animations=allow_anims,
            expected_joints=expected_joints,
        )

    @classmethod
    def from_rig_profile_file(cls, profile_path: str | Path) -> Gate3BContract:
        p = Path(profile_path)
        if not p.is_file():
            raise FileNotFoundError(f"RigProfile not found: {p}")
        return cls.from_rig_profile_dict(json.loads(p.read_text(encoding="utf-8")), source=str(p))
