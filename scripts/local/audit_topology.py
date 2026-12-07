#!/usr/bin/env python3
"""BYORig — Stage 4 Mesh Watertight, Manifold & Landmark-Aware Joint Topology Auditor (`audit_topology.py`).

Reusable Blender 5.2 LTS+ library & CLI (zero external dependencies) auditing `.blend` or `.glb`/`.gltf` meshes:
  - Universal integrity: watertightness (`boundary_edges == 0`, `non_manifold_edges == 0`,
    `non_manifold_verts == 0`, `loose_verts == 0`, `degenerate_faces == 0`), exact open boundary loop count
    (`--max-boundary-loops` for open garments), disconnected islands, and quad ratio %.
  - Optional `--landmarks <json>` joint deformation readiness audit (aligned with
    `docs/TOPOLOGY_CONTRACT.md`, `rig_biped_core.py`, and `rig_quadruped_core.py`): auto-dispatches
    between **biped** and **quadruped** (`archetype == "quadruped"`) landmark specs, auditing axial
    ring coverage & circumferential spread on limbs/spine/tail, joint-core spherical vertex density,
    and cross-joint spanning-edge checks (including edges straddling the joint zone boundary).
  - Optional `--audit-hands` articulated hand deformation & wrist-splicing contract audit (aligned with
    `docs/TOPOLOGY_CONTRACT.md` Section 7 & Stage 5's 30 procedural finger deform bones): audits all
    5 fingers x 3 phalanges (`15` segments + `15` finger joint spheres + `1` `palm.L/R` sphere per hand)
    and verifies the exact `16`-vertex wrist boundary contract (`--wrist-mode open` per-loop check for
    weld, `closed-stub` for `0` boundary loops/edges, or `any` default).
    Pass `--strict-joints` to promote joint/hand diagnostics into a fail-closed CLI gate (`exit 1`).

Pure-Python helpers (`load_biped_landmarks`, `load_quadruped_spec`, `compute_biped_finger_layout`,
`audit_biped_joint_topology`, `audit_quadruped_joint_topology`, `audit_hand_joint_topology`) run without `bpy`.
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
import sys
from collections import deque
from pathlib import Path

Vec3 = tuple[float, float, float]

AUDIT_REQUIRED_LANDMARKS = (
    "shoulder_l",
    "elbow_l",
    "wrist_l",
    "hip_l",
    "knee_l",
    "ankle_l",
    "neck",
    "head_base",
)

QUADRUPED_VALID_STANCES = ("digitigrade", "plantigrade")

QUADRUPED_REQUIRED_LANDMARKS = (
    "hips",
    "spine_001",
    "spine_002",
    "spine_003",
    "chest_front",
    "neck_001",
    "neck_002",
    "head_base",
    "head_tip",
    "scapula_l",
    "shoulder_l",
    "elbow_l",
    "wrist_l",
    "fore_paw_l",
    "fore_toe_l",
    "hip_l",
    "stifle_l",
    "hock_l",
    "hind_paw_l",
    "hind_toe_l",
)


def check_blender_version() -> None:
    import bpy

    if bpy.app.version < (5, 2, 0):
        raise RuntimeError(
            f"BYORig requires Blender 5.2 LTS+ (verified on 5.2.1 LTS), got {bpy.app.version_string}."
        )


def _vsub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _vdot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _vcross(a: Vec3, b: Vec3) -> Vec3:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _vlen(a: Vec3) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def _vnorm(a: Vec3, fallback: Vec3 = (0.0, 0.0, 1.0)) -> Vec3:
    mag = _vlen(a)
    if mag < 1e-8:
        return fallback
    return (a[0] / mag, a[1] / mag, a[2] / mag)


def _mirror_x(a: Vec3, sign: float) -> Vec3:
    return (a[0] * sign, a[1], a[2])


def _point_to_segment_dist2(pt: Vec3, a: Vec3, b: Vec3) -> float:
    """Squared Euclidean distance from `pt` to finite 3D segment `[a, b]`."""
    ab = _vsub(b, a)
    ap = _vsub(pt, a)
    ab2 = _vdot(ab, ab)
    if ab2 < 1e-16:
        return _vdot(ap, ap)
    t = max(0.0, min(1.0, _vdot(ap, ab) / ab2))
    closest = (a[0] + ab[0] * t, a[1] + ab[1] * t, a[2] + ab[2] * t)
    d = _vsub(pt, closest)
    return _vdot(d, d)


def load_biped_landmarks(
    path: str | Path,
    *,
    required_keys: tuple[str, ...] = AUDIT_REQUIRED_LANDMARKS,
) -> dict[str, Vec3]:
    """Single-Source-of-Truth loader & geometric validator for Stage 5 biped `landmarks.json` (pure Python)."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    lm_raw = raw["landmarks"] if isinstance(raw, dict) and "landmarks" in raw else raw
    if not isinstance(lm_raw, dict):
        raise ValueError("Landmarks JSON must contain a dict or a 'landmarks' dict.")
    missing = [k for k in required_keys if k not in lm_raw]
    if missing:
        raise ValueError(f"Missing required biped landmarks: {missing}")

    out: dict[str, Vec3] = {}
    for k, val in lm_raw.items():
        if not isinstance(val, (list, tuple)) or len(val) != 3:
            raise ValueError(f"Landmark {k!r} must be a 3-float [x, y, z], got {val!r}")
        if any(isinstance(c, bool) or not isinstance(c, (int, float)) for c in val):
            raise ValueError(f"Landmark {k!r} must contain numeric coordinates, got {val!r}")
        coords = (float(val[0]), float(val[1]), float(val[2]))
        if not all(math.isfinite(c) for c in coords):
            raise ValueError(f"Landmark {k!r} contains non-finite coordinates: {coords}")
        out[k] = coords

    # Coordinate-frame & anatomical invariants (+X = Left, +Z = Up, non-zero limb segments)
    for left_key in ("shoulder_l", "hip_l"):
        if left_key in out and out[left_key][0] <= 0.0:
            raise ValueError(f"Left-side landmark {left_key!r} must have positive X (+X = Left), got {out[left_key]}")

    # Strictly ascending vertical spine/head chain for any present keys
    vertical_chain = [
        k for k in ("hips", "spine_001", "spine_002", "spine_003", "neck", "head_base", "head_top") if k in out
    ]
    for prev_k, next_k in itertools.pairwise(vertical_chain):
        if out[next_k][2] <= out[prev_k][2]:
            raise ValueError(
                f"Landmarks must ascend along +Z: expected {next_k}.z ({out[next_k][2]}) > {prev_k}.z ({out[prev_k][2]})"
            )

    # Non-zero limb segment lengths
    for a_k, b_k in (
        ("shoulder_l", "elbow_l"),
        ("elbow_l", "wrist_l"),
        ("hip_l", "knee_l"),
        ("knee_l", "ankle_l"),
        ("ankle_l", "toe_l"),
        ("toe_l", "toe_tip_l"),
    ):
        if a_k in out and b_k in out and _vlen(_vsub(out[b_k], out[a_k])) < 1e-3:
            raise ValueError(f"Degenerate zero-length limb segment between {a_k!r} and {b_k!r}")

    return out


def load_quadruped_spec(path: str | Path) -> dict:
    """Single-Source-of-Truth loader & geometric validator for `quadruped_*.json` (pure Python)."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Quadruped landmarks JSON must be a JSON object.")
    archetype = str(raw.get("archetype", "quadruped"))
    if archetype != "quadruped":
        raise ValueError(f"Expected archetype='quadruped', got {archetype!r}")
    lm_raw = raw.get("landmarks")
    if not isinstance(lm_raw, dict):
        raise ValueError("Quadruped landmarks JSON must contain a 'landmarks' dict.")
    missing = [k for k in QUADRUPED_REQUIRED_LANDMARKS if k not in lm_raw]
    if missing:
        raise ValueError(f"Missing required quadruped landmarks: {missing}")

    stance = str(raw.get("stance", "digitigrade"))
    if stance not in QUADRUPED_VALID_STANCES:
        raise ValueError(f"Unsupported quadruped stance {stance!r}; expected one of {QUADRUPED_VALID_STANCES}")

    tail_segments = raw.get("tail_segments", 6)
    if isinstance(tail_segments, bool) or not isinstance(tail_segments, int) or not (
        tail_segments == 0 or 2 <= tail_segments <= 10
    ):
        raise ValueError(f"tail_segments must be 0 or an integer in [2, 10], got {tail_segments!r}")

    lm: dict[str, Vec3] = {}
    for k, val in lm_raw.items():
        if not isinstance(val, (list, tuple)) or len(val) != 3:
            raise ValueError(f"Landmark {k!r} must be [x, y, z], got {val!r}")
        if any(isinstance(c, bool) or not isinstance(c, (int, float)) for c in val):
            raise ValueError(f"Landmark {k!r} must contain numeric coordinates, got {val!r}")
        coords = (float(val[0]), float(val[1]), float(val[2]))
        if not all(math.isfinite(c) for c in coords):
            raise ValueError(f"Landmark {k!r} contains non-finite coordinates: {coords}")
        lm[k] = coords

    # Coordinate frame invariants: +X = Left, -Y = Front (decreasing Y from hips to head_tip), +Z = Up
    for left_key in (
        "scapula_l", "shoulder_l", "elbow_l", "wrist_l", "fore_paw_l", "fore_toe_l",
        "hip_l", "stifle_l", "hock_l", "hind_paw_l", "hind_toe_l",
    ):
        if lm[left_key][0] <= 0.0:
            raise ValueError(f"Left-side landmark {left_key!r} must have positive X (+X = Left), got {lm[left_key]}")

    spine_chain = ("hips", "spine_001", "spine_002", "spine_003", "chest_front", "neck_001", "neck_002", "head_base", "head_tip")
    for prev_k, next_k in itertools.pairwise(spine_chain):
        if lm[next_k][1] >= lm[prev_k][1]:
            raise ValueError(
                f"Quadruped spine/head must progress forward along -Y: expected {next_k}.y ({lm[next_k][1]}) < {prev_k}.y ({lm[prev_k][1]})"
            )

    for a_k, b_k in (
        ("scapula_l", "shoulder_l"),
        ("shoulder_l", "elbow_l"),
        ("elbow_l", "wrist_l"),
        ("wrist_l", "fore_paw_l"),
        ("fore_paw_l", "fore_toe_l"),
        ("hip_l", "stifle_l"),
        ("stifle_l", "hock_l"),
        ("hock_l", "hind_paw_l"),
        ("hind_paw_l", "hind_toe_l"),
    ):
        if _vlen(_vsub(lm[b_k], lm[a_k])) < 1e-3:
            raise ValueError(f"Degenerate zero-length quadruped limb segment between {a_k!r} and {b_k!r}")

    # Optional jaw / ear pair consistency
    if ("jaw_base" in lm) != ("jaw_tip" in lm):
        raise ValueError("Provide both 'jaw_base' and 'jaw_tip' (or omit both).")
    if "jaw_base" in lm and _vlen(_vsub(lm["jaw_tip"], lm["jaw_base"])) < 1e-3:
        raise ValueError("Degenerate zero-length jaw segment.")
    if ("ear_l_base" in lm) != ("ear_l_tip" in lm):
        raise ValueError("Provide both 'ear_l_base' and 'ear_l_tip' (or omit both).")
    if "ear_l_base" in lm:
        if lm["ear_l_base"][0] <= 0.0:
            raise ValueError("ear_l_base must have positive X (+X = Left).")
        if _vlen(_vsub(lm["ear_l_tip"], lm["ear_l_base"])) < 1e-3:
            raise ValueError("Degenerate zero-length ear segment.")

    tail_points: list[Vec3] = []
    if tail_segments > 0:
        tp_raw = raw.get("tail_points")
        if not isinstance(tp_raw, list) or len(tp_raw) < 2:
            raise ValueError("tail_points must be a list of >= 2 [x, y, z] points when tail_segments > 0.")
        for idx, pt in enumerate(tp_raw):
            if not isinstance(pt, (list, tuple)) or len(pt) != 3:
                raise ValueError(f"tail_points[{idx}] must be [x, y, z], got {pt!r}")
            if any(isinstance(c, bool) or not isinstance(c, (int, float)) for c in pt):
                raise ValueError(f"tail_points[{idx}] must contain numeric coordinates, got {pt!r}")
            c3 = (float(pt[0]), float(pt[1]), float(pt[2]))
            if not all(math.isfinite(c) for c in c3):
                raise ValueError(f"tail_points[{idx}] has non-finite coordinates: {c3}")
            tail_points.append(c3)
        arc = sum(_vlen(_vsub(b, a)) for a, b in itertools.pairwise(tail_points))
        if arc < 1e-2:
            raise ValueError(f"tail_points total arc length too short ({arc:.4f}m).")

    return {
        "archetype": "quadruped",
        "stance": stance,
        "armature_name": str(raw.get("armature_name", "Quadruped_Rig")),
        "armature_data_name": str(raw.get("armature_data_name", "Quadruped_Armature")),
        "character_mesh_prefix": str(raw.get("character_mesh_prefix", "Quadruped_")),
        "tail_segments": tail_segments,
        "landmarks": lm,
        "tail_points": tail_points,
    }


def _audit_segments_and_joints(
    verts: list[Vec3],
    edges: list[tuple[int, int]],
    segment_specs: list[tuple[str, Vec3, Vec3, float, int, int, float]],
    joint_specs: list[tuple[str, Vec3, float, int]],
) -> dict:
    """Shared pure-Python segment axial-bin + joint-sphere readiness auditor."""
    failures: list[str] = []
    if not verts or not edges:
        return {
            "segments": {},
            "joints": {},
            "failures": ["mesh has no vertices or edges for joint audit"],
            "status": "FAIL",
        }
    non_finite_count = sum(1 for pt in verts if not (math.isfinite(pt[0]) and math.isfinite(pt[1]) and math.isfinite(pt[2])))
    if non_finite_count > 0:
        return {
            "segments": {},
            "joints": {},
            "failures": [f"mesh contains {non_finite_count} vertex/vertices with non-finite (NaN/Inf) coordinates"],
            "status": "FAIL",
        }

    seg_reports: dict[str, dict] = {}
    for key, p0, p1, rad_ratio, n_bins, min_bins, max_t_span in segment_specs:
        axis = _vsub(p1, p0)
        seg_len = _vlen(axis)
        if seg_len < 1e-4:
            failures.append(f"{key}: degenerate bone segment length {seg_len:.4f}m")
            continue
        inv_len = 1.0 / seg_len
        ax_u = (axis[0] * inv_len, axis[1] * inv_len, axis[2] * inv_len)
        ref = (0.0, 1.0, 0.0) if abs(ax_u[1]) < 0.9 else (0.0, 0.0, 1.0)
        r_u = _vnorm(_vcross(ax_u, ref))
        r_v = _vnorm(_vcross(ax_u, r_u))
        cyl_r = seg_len * rad_ratio
        cyl_r2 = cyl_r * cyl_r

        in_cyl_t: dict[int, float] = {}
        bins = [0] * n_bins
        quadrants_hit: set[int] = set()
        for vi, pt in enumerate(verts):
            rel = _vsub(pt, p0)
            t = _vdot(rel, ax_u) * inv_len
            if 0.10 <= t <= 0.90:
                proj = (ax_u[0] * (t * seg_len), ax_u[1] * (t * seg_len), ax_u[2] * (t * seg_len))
                perp = _vsub(rel, proj)
                if _vdot(perp, perp) <= cyl_r2:
                    in_cyl_t[vi] = t
                    b_idx = min(n_bins - 1, int(((t - 0.10) / 0.80) * n_bins))
                    bins[b_idx] += 1
                    pu = _vdot(perp, r_u)
                    pv = _vdot(perp, r_v)
                    quadrants_hit.add((1 if pu >= 0.0 else 0) + (2 if pv >= 0.0 else 0))

        populated = sum(1 for c in bins if c >= 4)
        seg_mid = (0.5 * (p0[0] + p1[0]), 0.5 * (p0[1] + p1[1]), 0.5 * (p0[2] + p1[2]))
        max_span = 0.0
        for u, v in edges:
            in_u = u in in_cyl_t
            in_v = v in in_cyl_t
            if not (in_u or in_v) and _point_to_segment_dist2(seg_mid, verts[u], verts[v]) > cyl_r2:
                continue
            tu = in_cyl_t[u] if in_u else _vdot(_vsub(verts[u], p0), ax_u) * inv_len
            tv = in_cyl_t[v] if in_v else _vdot(_vsub(verts[v], p0), ax_u) * inv_len
            span = abs(tu - tv)
            if span > max_span:
                max_span = span

        spread_ok = len(quadrants_hit) >= 3
        seg_ok = populated >= min_bins and max_span <= max_t_span and spread_ok
        seg_reports[key] = {
            "axial_bins": bins,
            "populated_bins": populated,
            "min_bins": min_bins,
            "circumferential_quadrants": len(quadrants_hit),
            "max_axial_edge_span": round(max_span, 3),
            "max_allowed_span": max_t_span,
            "pass": seg_ok,
        }
        if populated < min_bins:
            failures.append(f"{key}: populated axial bins={populated}/{n_bins} < min {min_bins} (bins={bins})")
        if not spread_ok:
            failures.append(
                f"{key}: circumferential quadrants covered={len(quadrants_hit)}/4 < min 3 (one-sided vertex cluster)"
            )
        if max_span > max_t_span:
            failures.append(
                f"{key}: max axial edge span={max_span:.3f} > {max_t_span:.2f} (segment too coarse for axial deformation)"
            )

    joint_reports: dict[str, dict] = {}
    for jname, center, radius, min_verts in joint_specs:
        r2 = radius * radius
        in_sphere: set[int] = set()
        for vi, pt in enumerate(verts):
            dx = pt[0] - center[0]
            dy = pt[1] - center[1]
            dz = pt[2] - center[2]
            if dx * dx + dy * dy + dz * dz <= r2:
                in_sphere.add(vi)

        max_edge_len = 0.0
        for u, v in edges:
            if u in in_sphere or v in in_sphere or _point_to_segment_dist2(center, verts[u], verts[v]) <= r2:
                elen = _vlen(_vsub(verts[u], verts[v]))
                if elen > max_edge_len:
                    max_edge_len = elen

        max_allowed_edge = radius * 1.70
        j_ok = len(in_sphere) >= min_verts and max_edge_len <= max_allowed_edge
        joint_reports[jname] = {
            "verts_in_zone": len(in_sphere),
            "min_verts": min_verts,
            "zone_radius_m": round(radius, 4),
            "max_edge_len_m": round(max_edge_len, 4),
            "max_allowed_edge_m": round(max_allowed_edge, 4),
            "pass": j_ok,
        }
        if len(in_sphere) < min_verts:
            failures.append(f"joint {jname}: verts_in_zone={len(in_sphere)} < min {min_verts}")
        if max_edge_len > max_allowed_edge:
            failures.append(
                f"joint {jname}: max_edge_len={max_edge_len:.4f}m > {max_allowed_edge:.4f}m (coarse edge crosses joint)"
            )

    return {
        "segments": seg_reports,
        "joints": joint_reports,
        "failures": failures,
        "status": "PASS" if not failures else "FAIL",
    }


def _audit_polyline_segment(
    verts: list[Vec3],
    edges: list[tuple[int, int]],
    name: str,
    points: list[Vec3],
    cyl_radius: float,
    n_bins: int,
    min_bins: int,
    max_t_span: float,
) -> tuple[dict, list[str]]:
    """Audit axial bin coverage, circumferential spread, and edge span along a 3D polyline (e.g. curved tail)."""
    failures: list[str] = []
    segs: list[tuple[Vec3, Vec3, Vec3, float, float]] = []
    cum = 0.0
    for a, b in itertools.pairwise(points):
        ab = _vsub(b, a)
        slen = _vlen(ab)
        if slen < 1e-6:
            continue
        segs.append((a, b, (ab[0] / slen, ab[1] / slen, ab[2] / slen), slen, cum))
        cum += slen
    if cum < 1e-4 or not segs:
        return (
            {
                "axial_bins": [0] * n_bins,
                "populated_bins": 0,
                "min_bins": min_bins,
                "circumferential_quadrants": 0,
                "max_axial_edge_span": 0.0,
                "max_allowed_span": max_t_span,
                "pass": False,
            },
            [f"{name}: degenerate polyline arc length {cum:.4f}m"],
        )

    cyl_r2 = cyl_radius * cyl_radius
    # Precompute orthonormal cross-section frame per polyline sub-segment
    seg_frames: list[tuple[Vec3, Vec3]] = []
    for _, _, ax_u, _, _ in segs:
        ref = (0.0, 1.0, 0.0) if abs(ax_u[1]) < 0.9 else (0.0, 0.0, 1.0)
        r_u = _vnorm(_vcross(ax_u, ref))
        r_v = _vnorm(_vcross(ax_u, r_u))
        seg_frames.append((r_u, r_v))

    in_poly_s: dict[int, float] = {}
    bins = [0] * n_bins
    quadrants_hit: set[int] = set()
    for vi, pt in enumerate(verts):
        best_d2 = cyl_r2 + 1.0
        best_s = -1.0
        best_perp: Vec3 = (0.0, 0.0, 0.0)
        best_idx = 0
        for idx, (a, _, ax_u, slen, s0) in enumerate(segs):
            rel = _vsub(pt, a)
            proj_l = max(0.0, min(slen, _vdot(rel, ax_u)))
            closest = (a[0] + ax_u[0] * proj_l, a[1] + ax_u[1] * proj_l, a[2] + ax_u[2] * proj_l)
            perp = _vsub(pt, closest)
            d2 = _vdot(perp, perp)
            if d2 < best_d2:
                best_d2 = d2
                best_s = (s0 + proj_l) / cum
                best_perp = perp
                best_idx = idx
        if best_d2 <= cyl_r2 and 0.08 <= best_s <= 0.92:
            in_poly_s[vi] = best_s
            b_idx = min(n_bins - 1, int(((best_s - 0.08) / 0.84) * n_bins))
            bins[b_idx] += 1
            r_u, r_v = seg_frames[best_idx]
            pu = _vdot(best_perp, r_u)
            pv = _vdot(best_perp, r_v)
            quadrants_hit.add((1 if pu >= 0.0 else 0) + (2 if pv >= 0.0 else 0))

    populated = sum(1 for c in bins if c >= 4)
    max_span = 0.0
    for u, v in edges:
        if u in in_poly_s and v in in_poly_s:
            span = abs(in_poly_s[u] - in_poly_s[v])
            if span > max_span:
                max_span = span

    spread_ok = len(quadrants_hit) >= 3
    seg_ok = populated >= min_bins and max_span <= max_t_span and spread_ok
    if populated < min_bins:
        failures.append(f"{name}: populated axial bins={populated}/{n_bins} < min {min_bins} (bins={bins})")
    if not spread_ok:
        failures.append(f"{name}: circumferential quadrants covered={len(quadrants_hit)}/4 < min 3 (one-sided vertex cluster)")
    if max_span > max_t_span:
        failures.append(f"{name}: max axial edge span={max_span:.3f} > {max_t_span:.2f} (segment too coarse for axial deformation)")
    return (
        {
            "axial_bins": bins,
            "populated_bins": populated,
            "min_bins": min_bins,
            "circumferential_quadrants": len(quadrants_hit),
            "max_axial_edge_span": round(max_span, 3),
            "max_allowed_span": max_t_span,
            "pass": seg_ok,
        },
        failures,
    )


def audit_quadruped_joint_topology(
    verts: list[Vec3],
    edges: list[tuple[int, int]],
    spec: dict,
) -> dict:
    """Pure-Python landmark-aware quadruped joint deformation readiness audit (zero `bpy`)."""
    lm = spec["landmarks"]
    stance = spec.get("stance", "digitigrade")
    hips, chest = lm["hips"], lm["chest_front"]
    sh_l, el_l, wr_l = lm["shoulder_l"], lm["elbow_l"], lm["wrist_l"]
    hip_l, st_l, hk_l, hp_l = lm["hip_l"], lm["stifle_l"], lm["hock_l"], lm["hind_paw_l"]
    nk1, hb = lm["neck_001"], lm["head_base"]

    torso_len = max(0.05, _vlen(_vsub(chest, hips)))
    fa_len = max(0.05, _vlen(_vsub(wr_l, el_l)))
    ua_len = max(0.05, _vlen(_vsub(el_l, sh_l)))
    th_len = max(0.05, _vlen(_vsub(st_l, hip_l)))
    shn_len = max(0.05, _vlen(_vsub(hk_l, st_l)))
    meta_len = max(0.04, _vlen(_vsub(hp_l, hk_l)))
    nk_len = max(0.05, _vlen(_vsub(hb, nk1)))

    # Spine/barrel segment + all 4 limb upper/lower segments (+ digitigrade metatarsal)
    seg_specs: list[tuple[str, Vec3, Vec3, float, int, int, float]] = [
        ("spine", hips, chest, 0.36, 4, 3, 0.45),
    ]
    joint_specs: list[tuple[str, Vec3, float, int]] = []
    for side, sgn in (("L", +1.0), ("R", -1.0)):
        seg_specs.extend(
            [
                (f"upper_arm.{side}", _mirror_x(sh_l, sgn), _mirror_x(el_l, sgn), 0.48, 4, 3, 0.55),
                (f"forearm.{side}", _mirror_x(el_l, sgn), _mirror_x(wr_l, sgn), 0.45, 4, 3, 0.50),
                (f"thigh.{side}", _mirror_x(hip_l, sgn), _mirror_x(st_l, sgn), 0.48, 4, 3, 0.55),
                (f"shin.{side}", _mirror_x(st_l, sgn), _mirror_x(hk_l, sgn), 0.45, 4, 3, 0.50),
            ]
        )
        if stance == "digitigrade":
            seg_specs.append((f"metatarsal.{side}", _mirror_x(hk_l, sgn), _mirror_x(hp_l, sgn), 0.45, 3, 2, 0.55))
        joint_specs.extend(
            [
                (f"shoulder.{side}", _mirror_x(sh_l, sgn), ua_len * 0.46, 16),
                (f"elbow.{side}", _mirror_x(el_l, sgn), fa_len * 0.36, 16),
                (f"wrist.{side}", _mirror_x(wr_l, sgn), fa_len * 0.30, 12),
                (f"hip.{side}", _mirror_x(hip_l, sgn), th_len * 0.46, 16),
                (f"stifle.{side}", _mirror_x(st_l, sgn), shn_len * 0.36, 16),
                (f"hock.{side}", _mirror_x(hk_l, sgn), max(shn_len * 0.32, meta_len * 0.34), 12),
            ]
        )
    joint_specs.append(("neck", (nk1[0], 0.5 * (nk1[1] + hb[1]), 0.5 * (nk1[2] + hb[2])), nk_len * 0.65, 16))

    rep = _audit_segments_and_joints(verts, edges, seg_specs, joint_specs)
    # Audit multi-segment tail along the exact tail_points polyline (supports straight, curved, and short 2-seg tails)
    tail_segs = int(spec.get("tail_segments", 0))
    if tail_segs > 0 and len(spec.get("tail_points", [])) >= 2 and rep["segments"]:
        tp = spec["tail_points"]
        tail_r = max(torso_len * 0.08, _vlen(_vsub(hip_l, (0.0, hip_l[1], hip_l[2]))) * 0.65)
        n_bins = min(6, tail_segs)
        min_bins = max(2, min(4, tail_segs - 1)) if tail_segs >= 3 else 2
        max_span = min(0.65, max(0.45, 1.35 / max(1, tail_segs)))
        t_rep, t_fail = _audit_polyline_segment(verts, edges, "tail", tp, tail_r, n_bins, min_bins, max_span)
        rep["segments"]["tail"] = t_rep
        if t_fail:
            rep["failures"].extend(t_fail)
            rep["status"] = "FAIL"
    return rep


def audit_biped_joint_topology(
    verts: list[Vec3],
    edges: list[tuple[int, int]],
    landmarks: dict[str, Vec3],
) -> dict:
    """Pure-Python landmark-aware biped joint deformation readiness audit (zero `bpy`).

    Evaluates physical deformation-readiness metrics across Stage 5 biped limbs & joints:
      1. Axial ring coverage, circumferential quadrant spread & spanning-edge limits on
         `upper_arm.L/R`, `forearm.L/R`, and `shin.L/R`.
      2. Joint-core spherical vertex density & cross-joint spanning-edge limits (including edges
         touching or straddling the sphere boundary) on `shoulder/elbow/wrist/hip/knee/ankle.L/R` and `neck`.
    """
    sh_l = landmarks["shoulder_l"]
    el_l = landmarks["elbow_l"]
    wr_l = landmarks["wrist_l"]
    hip_l = landmarks["hip_l"]
    kn_l = landmarks["knee_l"]
    an_l = landmarks["ankle_l"]
    neck = landmarks["neck"]
    head_base = landmarks["head_base"]

    arm_seg_len = max(0.05, _vlen(_vsub(el_l, sh_l)))
    forearm_len = max(0.05, _vlen(_vsub(wr_l, el_l)))
    thigh_len = max(0.05, _vlen(_vsub(kn_l, hip_l)))
    shin_len = max(0.05, _vlen(_vsub(an_l, kn_l)))
    neck_len = max(0.03, _vlen(_vsub(head_base, neck)))

    seg_specs: list[tuple[str, Vec3, Vec3, float, int, int, float]] = []
    joint_specs: list[tuple[str, Vec3, float, int]] = []
    for side, sgn in (("L", +1.0), ("R", -1.0)):
        seg_specs.extend(
            [
                (f"upper_arm.{side}", _mirror_x(sh_l, sgn), _mirror_x(el_l, sgn), 0.42, 4, 3, 0.50),
                (f"forearm.{side}", _mirror_x(el_l, sgn), _mirror_x(wr_l, sgn), 0.40, 5, 4, 0.45),
                (f"shin.{side}", _mirror_x(kn_l, sgn), _mirror_x(an_l, sgn), 0.36, 4, 3, 0.50),
            ]
        )
        joint_specs.extend(
            [
                (f"shoulder.{side}", _mirror_x(sh_l, sgn), arm_seg_len * 0.42, 16),
                (f"elbow.{side}", _mirror_x(el_l, sgn), forearm_len * 0.32, 16),
                (f"wrist.{side}", _mirror_x(wr_l, sgn), forearm_len * 0.24, 12),
                (f"hip.{side}", _mirror_x(hip_l, sgn), thigh_len * 0.34, 16),
                (f"knee.{side}", _mirror_x(kn_l, sgn), shin_len * 0.28, 16),
                (f"ankle.{side}", _mirror_x(an_l, sgn), shin_len * 0.24, 12),
            ]
        )
    joint_specs.append(("neck", (neck[0], neck[1], 0.5 * (neck[2] + head_base[2])), max(0.08, neck_len * 1.10), 12))
    return _audit_segments_and_joints(verts, edges, seg_specs, joint_specs)


FINGER_LAYOUT_SPEC: tuple[tuple[str, float, float, float, tuple[float, float, float]], ...] = (
    # (name, palm_fwd, palm_lat, palm_up, seg_lengths) — exact SSOT shared with rig_biped_core.py & build_hand_cage.py
    ("thumb", 0.032, -0.022, 0.024, (0.034, 0.028, 0.024)),
    ("index", 0.088, -0.008, 0.026, (0.036, 0.024, 0.020)),
    ("middle", 0.092, -0.004, 0.008, (0.040, 0.026, 0.021)),
    ("ring", 0.088, 0.000, -0.010, (0.036, 0.024, 0.020)),
    ("pinky", 0.080, 0.005, -0.026, (0.030, 0.020, 0.017)),
)


def compute_biped_finger_layout(
    wrist_l: Vec3,
    elbow_l: Vec3,
    *,
    hand_scale: float = 1.0,
    sides: tuple[str, ...] = ("L", "R"),
) -> dict:
    """Pure-Python SSOT computing exact anatomical hand frames and 15-bone-per-hand finger transforms
    matching `rig_biped_core.build_procedural_finger_bones()` (zero `bpy`)."""
    if not math.isfinite(hand_scale) or hand_scale <= 0.0:
        raise ValueError(f"hand_scale must be finite and > 0, got {hand_scale!r}")

    def _vadd3(a: Vec3, b: Vec3) -> Vec3:
        return (a[0] + b[0], a[1] + b[1], a[2] + b[2])

    def _vscale3(v: Vec3, s: float) -> Vec3:
        return (v[0] * s, v[1] * s, v[2] * s)

    frames: dict[str, dict] = {}
    bones: dict[str, dict] = {}
    for side in sides:
        if side not in ("L", "R"):
            raise ValueError(f"Invalid hand side {side!r}; expected 'L' or 'R'")
        sgn = 1.0 if side == "L" else -1.0
        E = _mirror_x(elbow_l, sgn)
        W = _mirror_x(wrist_l, sgn)
        fwd = _vnorm(_vsub(W, E), fallback=(sgn, 0.0, 0.0))
        lat_raw = _vcross(fwd, (0.0, 0.0, 1.0))
        lat = _vnorm(lat_raw, fallback=(0.0, 1.0, 0.0))
        # Orient dorsal axis consistently toward +Y (posterior in BYORig: +X=Left, -Y=Front, +Z=Up)
        if lat[1] < -1e-6 or (abs(lat[1]) <= 1e-6 and _vdot(lat, (sgn, 0.0, 0.0)) < 0.0):
            lat = _vscale3(lat, -1.0)
        palm_up = _vnorm(_vcross(fwd, lat) if sgn > 0.0 else _vcross(lat, fwd), fallback=(0.0, 0.0, 1.0))
        if palm_up[2] < 0.0:
            palm_up = _vscale3(palm_up, -1.0)

        frames[side] = {
            "wrist": W,
            "elbow": E,
            "fwd": fwd,
            "lat": lat,
            "palm_up": palm_up,
        }

        for fn, pf, pl, pu, lens in FINGER_LAYOUT_SPEC:
            if fn == "thumb":
                f_dir = _vnorm(_vadd3(fwd, _vadd3(_vscale3(palm_up, 0.35), _vscale3(lat, -0.25))))
                z_ax = _vnorm(_vsub(palm_up, lat))
            else:
                f_dir = fwd
                z_ax = _vscale3(lat, -1.0)
            cur = _vadd3(
                W,
                _vadd3(
                    _vscale3(fwd, pf * hand_scale),
                    _vadd3(_vscale3(lat, pl * hand_scale), _vscale3(palm_up, pu * hand_scale)),
                ),
            )
            for seg_i, slen in enumerate(lens, start=1):
                nxt = _vadd3(cur, _vscale3(f_dir, slen * hand_scale))
                def_nm = f"DEF-{fn}.0{seg_i}.{side}"
                par_nm = f"DEF-hand.{side}" if seg_i == 1 else f"DEF-{fn}.0{seg_i - 1}.{side}"
                bones[def_nm] = {
                    "finger": fn,
                    "segment": seg_i,
                    "head": cur,
                    "tail": nxt,
                    "dir": f_dir,
                    "z_axis": z_ax,
                    "parent": par_nm,
                    "side": side,
                    "length": slen * hand_scale,
                }
                cur = nxt
    return {"frames": frames, "bones": bones, "hand_scale": float(hand_scale)}


def audit_hand_joint_topology(
    verts: list[Vec3],
    edges: list[tuple[int, int]],
    landmarks: dict[str, Vec3],
    *,
    side: str = "both",
    hand_scale: float = 1.0,
    wrist_mode: str = "any",
    boundary_loops: int | None = None,
    boundary_edges: int | None = None,
    boundary_loop_edge_counts: list[int] | None = None,
    boundary_loop_centroids: list[Vec3] | None = None,
) -> dict:
    """Pure-Python articulated hand joint density & 16-vert wrist splicing boundary audit (zero `bpy`)."""
    if side not in ("both", "L", "R"):
        raise ValueError(f"side must be 'both', 'L', or 'R', got {side!r}")
    if wrist_mode not in ("any", "open", "closed-stub"):
        raise ValueError(f"wrist_mode must be 'any', 'open', or 'closed-stub', got {wrist_mode!r}")
    sides = ("L", "R") if side == "both" else (side,)
    layout = compute_biped_finger_layout(
        landmarks["wrist_l"], landmarks["elbow_l"], hand_scale=hand_scale, sides=sides
    )

    seg_specs: list[tuple[str, Vec3, Vec3, float, int, int, float]] = []
    joint_specs: list[tuple[str, Vec3, float, int]] = []
    for bn, info in layout["bones"].items():
        seg_len = max(0.005, info["length"])
        # Finger tubes have 8 verts/ring; check 2 axial bins + 4-quadrant wrap per phalanx
        seg_specs.append((bn, info["head"], info["tail"], 0.62, 2, 2, 0.72))
        joint_specs.append((bn, info["head"], seg_len * 0.62, 8))

    for s in sides:
        fr = layout["frames"][s]
        w_pt = fr["wrist"]
        fwd = fr["fwd"]
        palm_ctr = (
            w_pt[0] + fwd[0] * (0.045 * hand_scale),
            w_pt[1] + fwd[1] * (0.045 * hand_scale),
            w_pt[2] + fwd[2] * (0.045 * hand_scale),
        )
        joint_specs.append((f"palm.{s}", palm_ctr, 0.048 * hand_scale, 16))

    rep = _audit_segments_and_joints(verts, edges, seg_specs, joint_specs)
    eff_loops = len(boundary_loop_edge_counts) if boundary_loop_edge_counts is not None else boundary_loops
    eff_edges = sum(boundary_loop_edge_counts) if boundary_loop_edge_counts is not None else boundary_edges
    rep["wrist_contract"] = {
        "wrist_mode": wrist_mode,
        "sides": list(sides),
        "boundary_loops": eff_loops,
        "boundary_edges": eff_edges,
        "boundary_loop_edge_counts": list(boundary_loop_edge_counts) if boundary_loop_edge_counts is not None else None,
        "pass": True,
    }
    if wrist_mode in ("open", "closed-stub") and (eff_loops is None or eff_edges is None):
        rep["wrist_contract"]["pass"] = False
        rep["failures"].append(
            f"wrist contract ({wrist_mode}): boundary_loops/boundary_edges (or boundary_loop_edge_counts) "
            "must be provided to verify wrist boundary contract"
        )
        rep["status"] = "FAIL"
    elif wrist_mode == "open":
        exp_loops = len(sides)
        exp_edges = 16 * len(sides)
        if eff_loops != exp_loops or eff_edges != exp_edges:
            rep["wrist_contract"]["pass"] = False
            rep["failures"].append(
                f"wrist contract (open): expected {exp_loops} loop(s) / {exp_edges} boundary edges "
                f"(16/wrist), got {eff_loops} loop(s) / {eff_edges} edges"
            )
            rep["status"] = "FAIL"
        elif boundary_loop_edge_counts is not None and sorted(boundary_loop_edge_counts) != [16] * exp_loops:
            rep["wrist_contract"]["pass"] = False
            rep["failures"].append(
                f"wrist contract (open): each wrist boundary loop must have exactly 16 edges, "
                f"got per-loop counts {sorted(boundary_loop_edge_counts)}"
            )
            rep["status"] = "FAIL"
        elif boundary_loop_centroids is not None and len(boundary_loop_centroids) == exp_loops:
            max_wrist_dist = max(0.08, 0.14 * hand_scale)
            unmatched_idx = set(range(len(boundary_loop_centroids)))
            for s in sides:
                w_pt = layout["frames"][s]["wrist"]
                best_i = min(unmatched_idx, key=lambda idx: _vlen(_vsub(boundary_loop_centroids[idx], w_pt)))
                dist = _vlen(_vsub(boundary_loop_centroids[best_i], w_pt))
                if dist > max_wrist_dist:
                    rep["wrist_contract"]["pass"] = False
                    rep["failures"].append(
                        f"wrist contract (open): nearest boundary loop to wrist.{s} is {dist:.4f}m away "
                        f"(max {max_wrist_dist:.4f}m)"
                    )
                    rep["status"] = "FAIL"
                else:
                    unmatched_idx.remove(best_i)
    elif wrist_mode == "closed-stub" and (eff_loops != 0 or eff_edges != 0):
        rep["wrist_contract"]["pass"] = False
        rep["failures"].append(
            f"wrist contract (closed-stub): expected 0 boundary loops/edges "
            f"(pair with --expect-watertight for full watertightness), got {eff_loops} loop(s) / {eff_edges} edges"
        )
        rep["status"] = "FAIL"
    return rep


def _extract_boundary_loops(bm, matrix_world=None) -> tuple[int, list[int], list[Vec3]]:
    """Extract boundary loop count, per-loop edge counts, and world-space loop centroids."""
    b_edges = [e for e in bm.edges if e.is_boundary]
    visited: set[int] = set()
    edge_counts: list[int] = []
    centroids: list[Vec3] = []
    for e in b_edges:
        if e.index in visited:
            continue
        q = deque([e])
        visited.add(e.index)
        loop_edges = 0
        loop_verts: dict[int, object] = {}
        while q:
            cur = q.popleft()
            loop_edges += 1
            for v in cur.verts:
                loop_verts[v.index] = v
                for ne in v.link_edges:
                    if ne.is_boundary and ne.index not in visited:
                        visited.add(ne.index)
                        q.append(ne)
        edge_counts.append(loop_edges)
        if loop_verts:
            pts = [
                tuple(matrix_world @ v.co) if matrix_world is not None else tuple(v.co)
                for v in loop_verts.values()
            ]
            n = float(len(pts))
            centroids.append((sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n, sum(p[2] for p in pts) / n))
    return len(edge_counts), edge_counts, centroids


def _count_connected_components(bm) -> int:
    visited: set[int] = set()
    comps = 0
    for v in bm.verts:
        if v.index in visited:
            continue
        comps += 1
        q = deque([v])
        visited.add(v.index)
        while q:
            cur = q.popleft()
            for e in cur.link_edges:
                ov = e.other_vert(cur)
                if ov.index not in visited:
                    visited.add(ov.index)
                    q.append(ov)
    return comps


def audit_mesh_topology(obj) -> dict:
    """Compute quantitative watertightness & manifold topology metrics for a Blender mesh object."""
    import bmesh

    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    for i, v in enumerate(bm.verts):
        v.index = i
    for i, e in enumerate(bm.edges):
        e.index = i

    n_verts = len(bm.verts)
    n_faces = len(bm.faces)
    n_quads = sum(1 for f in bm.faces if len(f.verts) == 4)
    n_tris = sum(len(f.verts) - 2 for f in bm.faces)
    boundary_edges = sum(1 for e in bm.edges if e.is_boundary)
    non_manifold_edges = sum(1 for e in bm.edges if (not e.is_manifold) and (not e.is_boundary))
    non_manifold_verts = sum(1 for v in bm.verts if (not v.is_manifold) and (not v.is_boundary))
    loose_verts = sum(1 for v in bm.verts if len(v.link_edges) == 0)
    degen_faces = sum(1 for f in bm.faces if f.calc_area() < 1e-10)
    if boundary_edges > 0:
        boundary_loops, boundary_loop_edge_counts, boundary_loop_centroids = _extract_boundary_loops(bm, obj.matrix_world)
    else:
        boundary_loops, boundary_loop_edge_counts, boundary_loop_centroids = 0, [], []
    components = _count_connected_components(bm) if n_verts > 0 else 0
    bm.free()

    is_watertight = (
        (boundary_edges == 0)
        and (non_manifold_edges == 0)
        and (non_manifold_verts == 0)
        and (loose_verts == 0)
        and (degen_faces == 0)
        and (n_faces > 0)
    )
    return {
        "mesh": obj.name,
        "verts": n_verts,
        "faces": n_faces,
        "tris": n_tris,
        "quad_ratio_pct": round(100.0 * n_quads / max(n_faces, 1), 1),
        "is_watertight": is_watertight,
        "boundary_edges": boundary_edges,
        "boundary_loops": boundary_loops,
        "boundary_loop_edge_counts": boundary_loop_edge_counts,
        "boundary_loop_centroids": [[round(c, 5) for c in pt] for pt in boundary_loop_centroids],
        "non_manifold_edges": non_manifold_edges,
        "non_manifold_verts": non_manifold_verts,
        "loose_verts": loose_verts,
        "degenerate_faces": degen_faces,
        "connected_components": components,
    }


def main() -> None:
    check_blender_version()
    import bpy

    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description="BYORig — Stage 4 Watertight & Joint Topology Integrity Auditor")
    ap.add_argument("--in", dest="in_path", required=True, help="Input .blend or .glb/.gltf file")
    ap.add_argument("--mesh", default="", help="Optional comma-separated mesh object names (defaults to all visible meshes)")
    ap.add_argument("--expect-watertight", action="store_true", help="Fail if any audited mesh is not strictly watertight")
    ap.add_argument("--max-boundary-loops", type=int, default=None, help="Optional upper bound on open boundary loops (for open garments)")
    ap.add_argument("--max-non-manifold", type=int, default=0, help="Max allowed non-manifold edges (default: 0)")
    ap.add_argument(
        "--landmarks",
        default="",
        help="Optional biped or quadruped landmarks JSON (auto-dispatches on archetype) for joint deformation-readiness diagnostics",
    )
    ap.add_argument(
        "--strict-joints",
        action="store_true",
        help="Promote --landmarks / --audit-hands joint audit diagnostics into fail-closed CLI failures",
    )
    ap.add_argument(
        "--audit-hands",
        action="store_true",
        help="Run articulated hand finger-joint density & 16-vert wrist splicing boundary audit (requires biped --landmarks)",
    )
    ap.add_argument("--hand-side", choices=("both", "L", "R"), default="both", help="Hand side(s) for --audit-hands (default: both)")
    ap.add_argument(
        "--wrist-mode",
        choices=("any", "open", "closed-stub"),
        default="any",
        help="Wrist boundary contract for --audit-hands: 'any' (default, no boundary check), 'open' (exact 16-vert weld loop/wrist), or 'closed-stub' (0 boundary loops/edges; pair with --expect-watertight for full watertightness)",
    )
    ap.add_argument("--hand-scale", type=float, default=None, help="Optional hand scale override (defaults to landmarks JSON hand_scale or 1.0; recommended 0.7-1.5)")
    ap.add_argument("--json-out", default="", help="Optional output path for JSON topology report")
    args = ap.parse_args(argv)

    if (args.strict_joints or args.audit_hands) and not args.landmarks:
        ap.error("--strict-joints and --audit-hands require --landmarks <json>")

    landmarks_data = None
    landmarks_archetype = "biped"
    hand_scale_val = 1.0
    if args.landmarks:
        raw_lm = json.loads(Path(args.landmarks).read_text(encoding="utf-8"))
        if isinstance(raw_lm, dict) and raw_lm.get("archetype") == "quadruped":
            if args.audit_hands:
                ap.error("--audit-hands requires a biped landmarks JSON, got archetype='quadruped'")
            landmarks_archetype = "quadruped"
            landmarks_data = load_quadruped_spec(args.landmarks)
        else:
            landmarks_data = load_biped_landmarks(args.landmarks)
            if isinstance(raw_lm, dict) and "hand_scale" in raw_lm:
                raw_hs = raw_lm["hand_scale"]
                if isinstance(raw_hs, bool):
                    raise ValueError(f"hand_scale must be a number, got bool {raw_hs!r}")
                if raw_hs is not None:
                    hand_scale_val = float(raw_hs)
    if args.hand_scale is not None:
        hand_scale_val = float(args.hand_scale)

    in_p = Path(args.in_path)
    if in_p.suffix.lower() == ".blend":
        bpy.ops.wm.open_mainfile(filepath=str(in_p))
    elif in_p.suffix.lower() in (".glb", ".gltf"):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=str(in_p))
    else:
        raise ValueError(f"Unsupported input format: {in_p.suffix}")

    allow = {s.strip() for s in args.mesh.split(",") if s.strip()}
    scene_meshes = sorted(
        (
            o
            for o in bpy.context.scene.objects
            if o.type == "MESH" and not o.hide_render and not o.hide_viewport and not o.hide_get()
        ),
        key=lambda o: o.name,
    )
    targets = [o for o in scene_meshes if not allow or o.name in allow]
    if allow:
        found = {o.name for o in targets}
        missing = sorted(allow - found)
        if missing:
            raise RuntimeError(f"Requested --mesh object(s) not found or hidden in {in_p}: {missing}")
    if not targets:
        raise RuntimeError(f"No matching visible meshes found in {in_p}")

    results = []
    failures: list[str] = []
    for obj in targets:
        rep = audit_mesh_topology(obj)
        joint_tag = ""
        if landmarks_data is not None:
            verts_world = [tuple(obj.matrix_world @ v.co) for v in obj.data.vertices]
            edges_idx = [(e.vertices[0], e.vertices[1]) for e in obj.data.edges]
            if args.audit_hands:
                jrep = audit_hand_joint_topology(
                    verts_world,
                    edges_idx,
                    landmarks_data,
                    side=args.hand_side,
                    hand_scale=hand_scale_val,
                    wrist_mode=args.wrist_mode,
                    boundary_loops=rep["boundary_loops"],
                    boundary_edges=rep["boundary_edges"],
                    boundary_loop_edge_counts=rep["boundary_loop_edge_counts"],
                    boundary_loop_centroids=rep["boundary_loop_centroids"],
                )
            elif landmarks_archetype == "quadruped":
                jrep = audit_quadruped_joint_topology(verts_world, edges_idx, landmarks_data)
            else:
                jrep = audit_biped_joint_topology(verts_world, edges_idx, landmarks_data)
            rep["joint_audit"] = jrep
            joint_tag = f" | joints={jrep['status']}({len(jrep['failures'])} warn)"
            if args.strict_joints and jrep["failures"]:
                for jf in jrep["failures"]:
                    failures.append(f"{rep['mesh']}: {jf}")

        results.append(rep)
        print(
            f"[TOPO] {rep['mesh']:24s} | watertight={'YES' if rep['is_watertight'] else 'NO ':3s} | "
            f"loops={rep['boundary_loops']:2d} | b_edges={rep['boundary_edges']:4d} | "
            f"non_man={rep['non_manifold_edges']:3d} | quad={rep['quad_ratio_pct']:5.1f}% | "
            f"comps={rep['connected_components']}{joint_tag}",
            flush=True,
        )
        if rep["non_manifold_edges"] > args.max_non_manifold:
            failures.append(f"{rep['mesh']}: non_manifold_edges={rep['non_manifold_edges']} > {args.max_non_manifold}")
        if args.expect_watertight and not rep["is_watertight"]:
            failures.append(
                f"{rep['mesh']}: not watertight (boundary_edges={rep['boundary_edges']}, "
                f"non_manifold={rep['non_manifold_edges']}, loose={rep['loose_verts']}, "
                f"degenerate_faces={rep['degenerate_faces']})"
            )
        if args.max_boundary_loops is not None and rep["boundary_loops"] > args.max_boundary_loops:
            failures.append(f"{rep['mesh']}: boundary_loops={rep['boundary_loops']} > {args.max_boundary_loops}")

    summary = {"input": str(in_p), "meshes": results, "failures": failures, "status": "PASS" if not failures else "FAIL"}
    if args.json_out:
        out_p = Path(args.json_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(f"TOPO_AUDIT_REPORT={out_p}", flush=True)

    if failures:
        print("Topology audit FAILED:\n  - " + "\n  - ".join(failures), file=sys.stderr, flush=True)
        raise SystemExit(1)
    print("BYORIG_TOPO_AUDIT=PASS", flush=True)


if __name__ == "__main__":
    main()
