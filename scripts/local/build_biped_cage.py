#!/usr/bin/env python3
"""BYORig — Stage 4 Parametric Pure-Quad Biped Base Cage CLI & Joint Primitives (`build_biped_cage.py`).

Deterministic, landmark-driven pure-Python quad-mesh generator + Blender 5.2 LTS+ CLI (zero binary `.blend`
templates in Git, zero external Python dependencies) producing a 100% pure-quad, bilaterally symmetric
humanoid base cage (strictly watertight by default, or with exact 16-vert `--open-wrist` loops for
modular hand welding) aligned with `docs/TOPOLOGY_CONTRACT.md` & `rig_biped_core.py`:

  1. Shoulder, Clavicle & Armpit: 4-quad shoulder-strap roof + 16-vert rectangular armhole (4-valent
                                  axillary floor center; 5-poles on armhole corners) + 3 concentric
                                  shoulder-cap/armpit buffer rings
  2. Elbow Hinge (L/R):          TRUE 3-outside / 1-inside pure-quad diamond reduction (olecranon vs antecubital)
  3. Upper Arm & Forearm:        4 uniform upper-arm rings + 6 uniform equidistant forearm twist rings
  4. Wrist (L/R):                3 tight concentric wrist rings + 4x4 pure-quad distal hand cap (or exact 16-vert `--open-wrist` loops)
  5. Hip, Pelvis & Glutes:       quad-width perineal bridge + 3 oblique pelvic/brief-line hip rings
  6. Knee Hinge (L/R):           TRUE 3-outside / 1-inside pure-quad diamond reduction (patella vs popliteal)
  7. Shin & Ankle (L/R):         4 uniform axial shin rings + 3 concentric ankle rings + pure-quad foot block
  8. Spine, Waist & Neck:        evenly spaced torso bending loops + 4 uniform neck rings + 4x4 crown cap

Pure-Python geometry builders (`build_biped_cage_mesh_data`, `build_hinge_limb_mesh_data`,
`verify_pure_quad_watertight`) run without `bpy` for headless CI unit testing.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter, deque
from pathlib import Path

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

import audit_topology as topo_mod  # noqa: E402
from audit_topology import (  # noqa: E402
    Vec3,
    _mirror_x,
    _vcross,
    _vdot,
    _vlen,
    _vnorm,
    _vsub,
    check_blender_version,
)

Quad = tuple[int, int, int, int]

CAGE_REQUIRED_LANDMARKS = (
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


def _vadd(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _vscale(a: Vec3, s: float) -> Vec3:
    return (a[0] * s, a[1] * s, a[2] * s)


def _vlerp(a: Vec3, b: Vec3, t: float) -> Vec3:
    return (
        a[0] + (b[0] - a[0]) * t,
        a[1] + (b[1] - a[1]) * t,
        a[2] + (b[2] - a[2]) * t,
    )


def _rotate_rodrigues(vec: Vec3, axis_u: Vec3, cos_a: float, sin_a: float) -> Vec3:
    """Rotate `vec` around unit vector `axis_u` by angle `(cos_a, sin_a)` via Rodrigues' formula."""
    kxv = _vcross(axis_u, vec)
    kdv = _vdot(axis_u, vec)
    return _vadd(
        _vadd(_vscale(vec, cos_a), _vscale(kxv, sin_a)),
        _vscale(axis_u, kdv * (1.0 - cos_a)),
    )


def load_biped_landmarks(path: str | Path) -> dict[str, Vec3]:
    """Load and validate all landmarks required to build the biped cage (delegates to SSOT validator)."""
    return topo_mod.load_biped_landmarks(path, required_keys=CAGE_REQUIRED_LANDMARKS)


class _QuadMeshBuilder:
    """Pure-Python incremental pure-quad mesh builder with consistent outward winding."""

    def __init__(self) -> None:
        self.verts: list[Vec3] = []
        self.quads: list[Quad] = []

    def add_v(self, pt: Vec3) -> int:
        idx = len(self.verts)
        self.verts.append((float(pt[0]), float(pt[1]), float(pt[2])))
        return idx

    def add_q(self, a: int, b: int, c: int, d: int) -> None:
        if len({a, b, c, d}) != 4:
            raise ValueError(f"Degenerate quad with repeated vertex indices: {(a, b, c, d)}")
        self.quads.append((a, b, c, d))

    def bridge_rings(self, r0: list[int], r1: list[int]) -> None:
        n = len(r0)
        if len(r1) != n:
            raise ValueError(f"Ring length mismatch: {len(r0)} vs {len(r1)}")
        for j in range(n):
            jn = (j + 1) % n
            self.add_q(r0[j], r0[jn], r1[jn], r1[j])

    def cap_loop_16(self, loop: list[int], outward_dir: Vec3, dome_depth: float = 0.015) -> None:
        """Close any 16-vertex loop with an exact 4x4 pure-quad grid (16 quads, 0 triangles, max valence 4)."""
        if len(loop) != 16:
            raise ValueError(f"cap_loop_16 requires exactly 16 loop vertices, got {len(loop)}")
        out_n = _vnorm(outward_dir)
        grid: list[list[int]] = [[-1] * 5 for _ in range(5)]
        for c in range(5):
            grid[0][c] = loop[c]
        for r in range(1, 5):
            grid[r][4] = loop[4 + r]
        for c in range(3, -1, -1):
            grid[4][c] = loop[8 + (4 - c)]
        for r in range(3, 0, -1):
            grid[r][0] = loop[12 + (4 - r)]

        for r in range(1, 4):
            v = r / 4.0
            for c in range(1, 4):
                u = c / 4.0
                p_bot = self.verts[grid[0][c]]
                p_top = self.verts[grid[4][c]]
                p_left = self.verts[grid[r][0]]
                p_right = self.verts[grid[r][4]]
                p00 = self.verts[grid[0][0]]
                p04 = self.verts[grid[0][4]]
                p40 = self.verts[grid[4][0]]
                p44 = self.verts[grid[4][4]]
                lr = _vlerp(p_left, p_right, u)
                bt = _vlerp(p_bot, p_top, v)
                bilin = _vlerp(_vlerp(p00, p04, u), _vlerp(p40, p44, u), v)
                pt = _vsub(_vadd(lr, bt), bilin)
                dome_w = math.sin(math.pi * u) * math.sin(math.pi * v)
                grid[r][c] = self.add_v(_vadd(pt, _vscale(out_n, dome_depth * dome_w)))

        for r in range(4):
            for c in range(4):
                self.add_q(grid[r][c], grid[r][c + 1], grid[r + 1][c + 1], grid[r + 1][c])

    def bridge_diamond_hinge_16(
        self,
        prox_ring: list[int],
        dist_ring: list[int],
        j_in: int,
        hinge_center: Vec3,
        outer_dir: Vec3,
        outer_bulge: float = 0.010,
        inner_pinch: float = 0.008,
    ) -> dict:
        """Bridge two 16-vertex rings across a bending hinge using a TRUE 3-outside / 1-inside
        pure-quad diamond reduction (54 pure quads, 0 triangles):
          - Inner crease arc (k in {14, 15, 0, 1, 2}): 1 intermediate ring (2 axial edges)
          - Outer extension arc (k in {3..13}):        3 intermediate rings (4 axial edges)
          - Lateral transitions (k=2->3 & k=13->14):   symmetric convex diamond kite quads
        """
        if len(prox_ring) != 16 or len(dist_ring) != 16:
            raise ValueError("bridge_diamond_hinge_16 requires 16-vertex proximal and distal rings.")
        out_n = _vnorm(outer_dir)
        P = [prox_ring[(j_in + k) % 16] for k in range(16)]
        D = [dist_ring[(j_in + k) % 16] for k in range(16)]

        M: dict[int, int] = {}
        for k in (14, 15, 0, 1, 2):
            mid = _vlerp(self.verts[P[k]], self.verts[D[k]], 0.5)
            crease_w = math.cos(math.pi * (min(k, 16 - k)) / 4.0)
            to_ctr = _vnorm(_vsub(hinge_center, mid), fallback=out_n)
            M[k] = self.add_v(_vadd(mid, _vscale(to_ctr, inner_pinch * max(0.0, crease_w))))

        R1: dict[int, int] = {}
        R2: dict[int, int] = {}
        R3: dict[int, int] = {}
        outer_ks = list(range(3, 14))
        r2_base: dict[int, Vec3] = {}
        for k in outer_ks:
            p0 = self.verts[P[k]]
            p1 = self.verts[D[k]]
            ang_from_apex = abs(k - 8) * (2.0 * math.pi / 16.0)
            apex_w = max(0.0, math.cos(ang_from_apex))
            R1[k] = self.add_v(_vadd(_vlerp(p0, p1, 0.25), _vscale(out_n, outer_bulge * 0.55 * apex_w)))
            r2_base[k] = _vadd(_vlerp(p0, p1, 0.50), _vscale(out_n, outer_bulge * 1.00 * apex_w))
            R3[k] = self.add_v(_vadd(_vlerp(p0, p1, 0.75), _vscale(out_n, outer_bulge * 0.55 * apex_w)))

        for k in outer_ks:
            pt = r2_base[k]
            if k == 3:
                pt = _vlerp(r2_base[3], r2_base[4], 0.24)
            elif k == 13:
                pt = _vlerp(r2_base[13], r2_base[12], 0.24)
            R2[k] = self.add_v(pt)

        for k in (14, 15, 0, 1):
            kn = (k + 1) % 16
            self.add_q(P[k], P[kn], M[kn], M[k])
            self.add_q(M[k], M[kn], D[kn], D[k])

        for k in range(3, 13):
            kn = k + 1
            self.add_q(P[k], P[kn], R1[kn], R1[k])
            self.add_q(R1[k], R1[kn], R2[kn], R2[k])
            self.add_q(R2[k], R2[kn], R3[kn], R3[k])
            self.add_q(R3[k], R3[kn], D[kn], D[k])

        self.add_q(P[2], P[3], R1[3], M[2])
        self.add_q(M[2], R1[3], R2[3], R3[3])
        self.add_q(M[2], R3[3], D[3], D[2])

        self.add_q(P[13], P[14], M[14], R1[13])
        self.add_q(R1[13], M[14], R3[13], R2[13])
        self.add_q(R3[13], M[14], D[14], D[13])

        return {
            "outer_rings": 3,
            "inner_rings": 1,
            "outer_apex_chain": [P[8], R1[8], R2[8], R3[8], D[8]],
            "inner_crease_chain": [P[0], M[0], D[0]],
            "diamond_poles": [M[2], M[14]],
        }


def _ring_frame_from_loop(verts: list[Vec3], loop: list[int], axis_dir: Vec3) -> tuple[Vec3, Vec3, Vec3]:
    """Compute a consistent orthonormal `(u_ax, v_ax, tang)` frame anchored to `loop[0]`'s radial direction."""
    tang = _vnorm(axis_dir)
    n = len(loop)
    ctr = (
        sum(verts[i][0] for i in loop) / n,
        sum(verts[i][1] for i in loop) / n,
        sum(verts[i][2] for i in loop) / n,
    )
    r0 = _vsub(verts[loop[0]], ctr)
    r0_proj = _vsub(r0, _vscale(tang, _vdot(r0, tang)))
    u_ax = _vnorm(r0_proj, fallback=(0.0, -1.0, 0.0))
    r1 = _vsub(verts[loop[1]], ctr)
    r1_proj = _vsub(r1, _vscale(tang, _vdot(r1, tang)))
    v_cand = _vcross(tang, u_ax)
    if _vdot(v_cand, r1_proj) < 0.0:
        v_cand = _vscale(v_cand, -1.0)
    v_ax = _vnorm(v_cand)
    return u_ax, v_ax, tang


def _transport_frame(prev_u: Vec3, prev_v: Vec3, prev_tang: Vec3, new_tang: Vec3) -> tuple[Vec3, Vec3, Vec3]:
    """True Rodrigues minimal-rotation parallel transport from `prev_tang` to `new_tang`.

    Preserves exact frame handedness across arbitrary bend angles (including >90 deg) without twist.
    """
    t0 = _vnorm(prev_tang)
    t1 = _vnorm(new_tang)
    handedness = 1.0 if _vdot(_vcross(prev_u, prev_v), t0) >= 0.0 else -1.0
    cos_a = max(-1.0, min(1.0, _vdot(t0, t1)))
    rot_axis = _vcross(t0, t1)
    sin_a = _vlen(rot_axis)

    if sin_a > 1e-8:
        k_u = _vscale(rot_axis, 1.0 / sin_a)
        u_rot = _rotate_rodrigues(prev_u, k_u, cos_a, sin_a)
    elif cos_a < 0.0:
        # 180-deg tangent reversal: flip prev_u around prev_v to keep right/left handedness intact
        u_rot = _vscale(prev_u, -1.0)
    else:
        u_rot = prev_u

    # Re-orthogonalize against t1 preserving original handedness unconditionally
    u_ax = _vnorm(_vsub(u_rot, _vscale(t1, _vdot(u_rot, t1))), fallback=prev_u)
    v_ax = _vnorm(_vscale(_vcross(t1, u_ax), handedness))
    return u_ax, v_ax, t1


def _make_ellipse_ring(
    b: _QuadMeshBuilder,
    center: Vec3,
    u_ax: Vec3,
    v_ax: Vec3,
    rx: float,
    ry: float,
    n_seg: int = 16,
) -> list[int]:
    ring = []
    for j in range(n_seg):
        ang = 2.0 * math.pi * j / n_seg
        pt = _vadd(center, _vadd(_vscale(u_ax, math.cos(ang) * rx), _vscale(v_ax, math.sin(ang) * ry)))
        ring.append(b.add_v(pt))
    return ring


def _find_closest_ring_index(verts: list[Vec3], ring: list[int], target_dir: Vec3) -> int:
    """Return index `j` in `ring` whose radial vector aligns best with `target_dir`."""
    t_dir = _vnorm(target_dir)
    n = len(ring)
    ctr = (
        sum(verts[i][0] for i in ring) / n,
        sum(verts[i][1] for i in ring) / n,
        sum(verts[i][2] for i in ring) / n,
    )
    best_j = 0
    best_dot = -math.inf
    for j, vi in enumerate(ring):
        d = _vdot(_vnorm(_vsub(verts[vi], ctr)), t_dir)
        if d > best_dot:
            best_dot = d
            best_j = j
    return best_j


def _compute_signed_volume(verts: list[Vec3], quads: list[Quad]) -> float:
    """Compute signed enclosed volume (m^3); positive means outward-pointing counter-clockwise normals."""
    vol6 = 0.0
    for a, b, c, d in quads:
        va, vb, vc, vd = verts[a], verts[b], verts[c], verts[d]
        vol6 += _vdot(va, _vcross(vb, vc)) + _vdot(va, _vcross(vc, vd))
    return vol6 / 6.0


def build_hinge_limb_mesh_data(
    prox_start: Vec3,
    hinge_pos: Vec3,
    dist_end: Vec3,
    *,
    outer_dir: Vec3,
    prox_rings: int = 4,
    dist_rings: int = 6,
    end_rings: int = 3,
    prox_radius: float = 0.062,
    hinge_radius: float = 0.052,
    dist_radius: float = 0.036,
    cap_ends: bool = True,
) -> tuple[list[Vec3], list[Quad], dict]:
    """Build a standalone 16-segment pure-quad limb with a TRUE 3-outside / 1-inside diamond hinge,
    uniform distal axial rings, and tight end-joint rings (pure Python, zero `bpy` required)."""
    if prox_rings < 2 or dist_rings < 4 or end_rings < 2:
        raise ValueError("Require prox_rings >= 2, dist_rings >= 4, end_rings >= 2.")
    b = _QuadMeshBuilder()
    u_dir = _vnorm(_vsub(hinge_pos, prox_start))
    f_dir = _vnorm(_vsub(dist_end, hinge_pos))
    out_n = _vnorm(outer_dir)
    u_ax = _vnorm(_vsub(out_n, _vscale(u_dir, _vdot(out_n, u_dir))), fallback=(0.0, 1.0, 0.0))
    v_ax = _vnorm(_vcross(u_dir, u_ax))

    rings_prox: list[list[int]] = []
    for i in range(prox_rings):
        t = 0.84 * (i / (prox_rings - 1))
        rad = prox_radius * (1.0 - t) + hinge_radius * t
        rings_prox.append(_make_ellipse_ring(b, _vlerp(prox_start, hinge_pos, t), u_ax, v_ax, rad, rad * 0.94, 16))
    for i in range(len(rings_prox) - 1):
        b.bridge_rings(rings_prox[i], rings_prox[i + 1])

    u_f, v_f, _ = _transport_frame(u_ax, v_ax, u_dir, f_dir)
    dist_first = _make_ellipse_ring(
        b, _vlerp(hinge_pos, dist_end, 0.14), u_f, v_f, hinge_radius * 0.98, hinge_radius * 0.92, 16
    )
    j_in = _find_closest_ring_index(b.verts, rings_prox[-1], _vscale(out_n, -1.0))
    hinge_meta = b.bridge_diamond_hinge_16(
        rings_prox[-1],
        dist_first,
        j_in=j_in,
        hinge_center=hinge_pos,
        outer_dir=out_n,
        outer_bulge=hinge_radius * 0.16,
        inner_pinch=hinge_radius * 0.12,
    )

    prev = dist_first
    for i in range(1, dist_rings + 1):
        t = 0.14 + (0.86 - 0.14) * (i / dist_rings)
        rad = hinge_radius * (1.0 - t) + dist_radius * t
        nxt = _make_ellipse_ring(b, _vlerp(hinge_pos, dist_end, t), u_f, v_f, rad, rad * 0.93, 16)
        b.bridge_rings(prev, nxt)
        prev = nxt

    for i in range(1, end_rings + 1):
        t = 0.86 + (1.0 - 0.86) * (i / end_rings)
        rad = dist_radius * (1.0 - 0.04 * (i / end_rings))
        nxt = _make_ellipse_ring(b, _vlerp(hinge_pos, dist_end, t), u_f, v_f, rad, rad * 0.88, 16)
        b.bridge_rings(prev, nxt)
        prev = nxt

    if cap_ends:
        b.cap_loop_16(list(reversed(rings_prox[0])), _vscale(u_dir, -1.0), dome_depth=prox_radius * 0.25)
        b.cap_loop_16(prev, f_dir, dome_depth=dist_radius * 0.30)
        if _compute_signed_volume(b.verts, b.quads) < 0.0:
            b.quads = [(a, d, c, bb) for a, bb, c, d in b.quads]

    return b.verts, b.quads, {"hinge": hinge_meta, "dist_axial_rings": dist_rings, "end_rings": end_rings}


def _compute_proportional_dims(landmarks: dict[str, Vec3]) -> dict[str, float]:
    """Derive all anatomical radii, widths, and Z bounds strictly proportionally from landmarks."""
    hips = landmarks["hips"]
    sp1 = landmarks["spine_001"]
    sp2 = landmarks["spine_002"]
    sp3 = landmarks["spine_003"]
    neck = landmarks["neck"]
    head_base = landmarks["head_base"]
    head_top = landmarks["head_top"]
    sh_l = landmarks["shoulder_l"]
    wr_l = landmarks["wrist_l"]
    hip_l = landmarks["hip_l"]
    an_l = landmarks["ankle_l"]

    arm_len = _vlen(_vsub(wr_l, sh_l))
    leg_len = _vlen(_vsub(an_l, hip_l))
    torso_h = max(1e-3, neck[2] - hips[2])
    head_h = max(1e-3, head_top[2] - head_base[2])

    # Keep lateral torso ribcage strictly medial to shoulder_l.x so shoulder rings step outward
    sh_half_w = sh_l[0] * 0.82
    hip_half_w = hip_l[0] * 1.44
    waist_half_w = hip_half_w * 0.88
    chest_d = sh_half_w * 0.72
    waist_d = waist_half_w * 0.74
    hip_d = hip_half_w * 0.66

    upper_arm_r = arm_len * 0.110
    elbow_r = arm_len * 0.092
    wrist_r = arm_len * 0.066
    thigh_r = min(leg_len * 0.102, hip_l[0] * 0.76)
    knee_r = thigh_r * 0.72
    ankle_r = thigh_r * 0.50

    # Strictly monotonic torso Z bands clamped cleanly between hips and neck (immune to extreme proportions)
    z_pelvis_bot = hip_l[2] - thigh_r * 0.78
    z_hip_mid = max(z_pelvis_bot + torso_h * 0.08, hip_l[2])
    z_iliac = max(z_hip_mid + torso_h * 0.04, hips[2] + (sp1[2] - hips[2]) * 0.45)
    z_sp1 = max(z_iliac + torso_h * 0.04, sp1[2])
    z_sp2 = max(z_sp1 + torso_h * 0.06, sp2[2])

    z_neck_base = neck[2]
    # Guarantee enough headroom for 4 armhole rows + 1 shoulder-strap roof below z_neck_base
    armhole_min_h = max(torso_h * 0.18, upper_arm_r * 1.80)
    z_shoulder_top = min(z_neck_base - torso_h * 0.06, max(sp3[2] + torso_h * 0.04, sh_l[2] + upper_arm_r * 0.90))
    z_armpit_bot = min(z_shoulder_top - armhole_min_h, sh_l[2] - upper_arm_r * 1.35)
    # Clamp z_armpit_bot strictly above z_sp2; if sp2 is unusually high, compress lower torso evenly
    if z_armpit_bot <= z_sp2 + torso_h * 0.05:
        z_armpit_bot = z_pelvis_bot + (z_shoulder_top - z_pelvis_bot) * 0.54
        z_sp2 = z_pelvis_bot + (z_armpit_bot - z_pelvis_bot) * 0.72
        z_sp1 = z_pelvis_bot + (z_sp2 - z_pelvis_bot) * 0.55
        z_iliac = z_pelvis_bot + (z_sp1 - z_pelvis_bot) * 0.55
        z_hip_mid = z_pelvis_bot + (z_iliac - z_pelvis_bot) * 0.50

    return {
        "arm_len": arm_len,
        "leg_len": leg_len,
        "torso_h": torso_h,
        "head_h": head_h,
        "sh_half_w": sh_half_w,
        "hip_half_w": hip_half_w,
        "waist_half_w": waist_half_w,
        "chest_d": chest_d,
        "waist_d": waist_d,
        "hip_d": hip_d,
        "upper_arm_r": upper_arm_r,
        "elbow_r": elbow_r,
        "wrist_r": wrist_r,
        "thigh_r": thigh_r,
        "knee_r": knee_r,
        "ankle_r": ankle_r,
        "z_pelvis_bot": z_pelvis_bot,
        "z_hip_mid": z_hip_mid,
        "z_iliac": z_iliac,
        "z_sp1": z_sp1,
        "z_sp2": z_sp2,
        "z_armpit_bot": z_armpit_bot,
        "z_shoulder_top": z_shoulder_top,
        "z_neck_base": z_neck_base,
    }


def _build_torso_shell(b: _QuadMeshBuilder, lm: dict[str, Vec3], d: dict[str, float]) -> list[list[int]]:
    """Build 24x13 torso quad grid with symmetric 4x4 L/R armhole cutouts and oblique pelvic base."""
    hips, sp1, sp2, sp3, neck, clav_l = (
        lm["hips"], lm["spine_001"], lm["spine_002"], lm["spine_003"], lm["neck"], lm["clavicle_l_head"]
    )
    lat_pelvis_lift = d["thigh_r"] * 0.20
    lat_shoulder_drop = (d["z_neck_base"] - d["z_shoulder_top"]) * 0.22

    z_pb, z_hm, z_il, z_s1, z_s2, z_ab, z_st, z_nb = (
        d["z_pelvis_bot"], d["z_hip_mid"], d["z_iliac"], d["z_sp1"],
        d["z_sp2"], d["z_armpit_bot"], d["z_shoulder_top"], d["z_neck_base"],
    )
    torso_specs: list[tuple[float, float, float, float, float]] = [
        (z_pb, d["hip_half_w"] * 0.96, d["hip_d"] * 0.92, hips[1], +lat_pelvis_lift),
        (z_hm, d["hip_half_w"] * 1.02, d["hip_d"] * 1.02, hips[1], +lat_pelvis_lift * 0.5),
        (z_il, d["hip_half_w"] * 0.98, d["hip_d"] * 0.98, hips[1], 0.0),
        (z_s1, d["waist_half_w"] * 0.96, d["waist_d"] * 0.94, sp1[1], 0.0),
        (0.5 * (z_s1 + z_s2), d["waist_half_w"] * 0.99, d["waist_d"] * 0.97, sp1[1], 0.0),
        (z_s2, d["sh_half_w"] * 0.94, d["chest_d"] * 0.94, sp2[1], 0.0),
        (0.5 * (z_s2 + z_ab), d["sh_half_w"] * 0.97, d["chest_d"] * 0.98, sp2[1], 0.0),
        (z_ab, d["sh_half_w"] * 1.00, d["chest_d"] * 1.00, sp3[1], 0.0),
        (z_ab + (z_st - z_ab) * 0.25, d["sh_half_w"] * 1.02, d["chest_d"] * 1.00, sp3[1], 0.0),
        (z_ab + (z_st - z_ab) * 0.52, d["sh_half_w"] * 1.02, d["chest_d"] * 0.98, sp3[1], 0.0),
        (z_ab + (z_st - z_ab) * 0.78, d["sh_half_w"] * 0.98, d["chest_d"] * 0.92, sp3[1], 0.0),
        (z_st, d["sh_half_w"] * 0.92, d["chest_d"] * 0.82, clav_l[1], 0.0),
        (z_nb, d["sh_half_w"] * 0.80, d["chest_d"] * 0.66, neck[1], -lat_shoulder_drop),
    ]

    torso: list[list[int]] = []
    for r_idx, (z, rx, ry, yc, lat_lift) in enumerate(torso_specs):
        ring: list[int] = []
        for j in range(24):
            if 8 <= r_idx <= 10 and (5 <= j <= 7 or 17 <= j <= 19):
                ring.append(-1)
                continue
            th = 2.0 * math.pi * j / 24.0
            sx = math.sin(th)
            cy = -math.cos(th)
            z_j = z + lat_lift * (abs(sx) ** 1.3)
            ring.append(b.add_v((sx * rx, yc + cy * ry, z_j)))
        torso.append(ring)

    for r in range(12):
        for j in range(24):
            if 7 <= r <= 10 and (4 <= j <= 7 or 16 <= j <= 19):
                continue
            jn = (j + 1) % 24
            b.add_q(torso[r][j], torso[r][jn], torso[r + 1][jn], torso[r + 1][j])
    return torso


def _build_neck_and_head(b: _QuadMeshBuilder, torso: list[list[int]], lm: dict[str, Vec3], d: dict[str, float]) -> None:
    """Close shoulder-strap roof into a 16-vert neck ring, extrude 4 neck rings, head ovoid, and 4x4 crown cap."""
    neck, head_base, head_top = lm["neck"], lm["head_base"], lm["head_top"]
    neck_r = d["sh_half_w"] * 0.34
    z_roof = d["z_shoulder_top"] + (d["z_neck_base"] - d["z_shoulder_top"]) * 0.62
    z_nl = d["z_neck_base"] + (head_base[2] - d["z_neck_base"]) * 0.08

    s_mid_l = b.add_v((d["sh_half_w"] * 0.64, neck[1], z_roof))
    nl = b.add_v((neck_r, neck[1], z_nl))
    s_mid_r = b.add_v((-d["sh_half_w"] * 0.64, neck[1], z_roof))
    nr = b.add_v((-neck_r, neck[1], z_nl))

    r12 = torso[12]
    b.add_q(r12[3], r12[4], s_mid_l, nl)
    b.add_q(r12[4], r12[5], r12[6], s_mid_l)
    b.add_q(s_mid_l, r12[6], r12[7], r12[8])
    b.add_q(nl, s_mid_l, r12[8], r12[9])

    b.add_q(r12[15], r12[16], s_mid_r, nr)
    b.add_q(r12[16], r12[17], r12[18], s_mid_r)
    b.add_q(s_mid_r, r12[18], r12[19], r12[20])
    b.add_q(nr, s_mid_r, r12[20], r12[21])

    prev_neck = [
        r12[0], r12[1], r12[2], r12[3], nl,
        r12[9], r12[10], r12[11], r12[12], r12[13], r12[14], r12[15],
        nr, r12[21], r12[22], r12[23],
    ]
    for i in range(1, 5):
        t = i / 4.0
        ctr = _vlerp(neck, head_base, t)
        rx_n = neck_r * (1.0 - 0.08 * math.sin(math.pi * t))
        ry_n = rx_n * 1.04
        ring_n = [
            b.add_v((math.sin(2.0 * math.pi * j / 16.0) * rx_n, ctr[1] - math.cos(2.0 * math.pi * j / 16.0) * ry_n, ctr[2]))
            for j in range(16)
        ]
        b.bridge_rings(prev_neck, ring_n)
        prev_neck = ring_n

    head_r = d["head_h"] * 0.34
    for tf, rx_h, ry_h in (
        (0.18, head_r * 0.86, head_r * 1.00),
        (0.45, head_r * 1.00, head_r * 1.12),
        (0.72, head_r * 0.94, head_r * 1.06),
        (0.90, head_r * 0.68, head_r * 0.76),
    ):
        ctr = _vlerp(head_base, head_top, tf)
        ring_h = [
            b.add_v((math.sin(2.0 * math.pi * j / 16.0) * rx_h, ctr[1] - math.cos(2.0 * math.pi * j / 16.0) * ry_h, ctr[2]))
            for j in range(16)
        ]
        b.bridge_rings(prev_neck, ring_h)
        prev_neck = ring_h
    b.cap_loop_16(prev_neck, (0.0, 0.0, 1.0), dome_depth=d["head_h"] * 0.10)


def _build_arms(
    b: _QuadMeshBuilder,
    torso: list[list[int]],
    lm: dict[str, Vec3],
    d: dict[str, float],
    forearm_rings: int,
    open_wrist: bool = False,
) -> dict[str, dict]:
    """Build mirrored L/R arms: 3 outward shoulder-cap rings, 4 upper-arm, 3-out/1-in diamond elbow,
    `forearm_rings` uniform twist rings, 3 wrist rings, and 4x4 pure-quad hand cap (or open 16-vert wrist loop when `open_wrist=True`)."""
    sh_l, el_l, wr_l = lm["shoulder_l"], lm["elbow_l"], lm["wrist_l"]
    armhole_l = [
        torso[7][4], torso[7][5], torso[7][6], torso[7][7], torso[7][8],
        torso[8][8], torso[9][8], torso[10][8], torso[11][8],
        torso[11][7], torso[11][6], torso[11][5], torso[11][4],
        torso[10][4], torso[9][4], torso[8][4],
    ]
    armhole_r_mir = [
        torso[7][20], torso[7][19], torso[7][18], torso[7][17], torso[7][16],
        torso[8][16], torso[9][16], torso[10][16], torso[11][16],
        torso[11][17], torso[11][18], torso[11][19], torso[11][20],
        torso[10][20], torso[9][20], torso[8][20],
    ]
    armhole_r = [armhole_r_mir[(16 - k) % 16] for k in range(16)]

    u_dir_l = _vnorm(_vsub(el_l, sh_l))
    f_dir_l = _vnorm(_vsub(wr_l, el_l))
    u_ax_arm_l, v_ax_arm_l, _ = _ring_frame_from_loop(b.verts, armhole_l, u_dir_l)
    u_f_arm_l, v_f_arm_l, _ = _transport_frame(u_ax_arm_l, v_ax_arm_l, u_dir_l, f_dir_l)

    # Guarantee shoulder-cap extrusion starts strictly lateral to the torso armhole wall (zero armpit fold)
    armhole_max_x = max(b.verts[vi][0] for vi in armhole_l)
    sh_anchor_x = max(sh_l[0], armhole_max_x + d["upper_arm_r"] * 0.45)
    sh_anchor_l = (sh_anchor_x, sh_l[1], sh_l[2])

    arm_meta: dict[str, dict] = {}
    for side, sgn, armhole in (("L", +1.0, armhole_l), ("R", -1.0, armhole_r)):
        S = _mirror_x(sh_l, sgn)
        S_out = _mirror_x(sh_anchor_l, sgn)
        E = _mirror_x(el_l, sgn)
        W = _mirror_x(wr_l, sgn)
        f_dir = _mirror_x(f_dir_l, sgn)
        bend_vec = _vsub(E, _vlerp(S, W, 0.5))
        elbow_out = _vnorm(bend_vec, fallback=(0.0, 1.0, 0.0)) if _vlen(bend_vec) > 0.005 else (0.0, 1.0, 0.0)
        if elbow_out[1] < 0.0:
            elbow_out = _vscale(elbow_out, -1.0)

        u_ax = _mirror_x(u_ax_arm_l, sgn)
        v_ax = _mirror_x(v_ax_arm_l, sgn) if sgn > 0 else _vscale(_mirror_x(v_ax_arm_l, sgn), -1.0)
        u_f = _mirror_x(u_f_arm_l, sgn)
        v_f = _mirror_x(v_f_arm_l, sgn) if sgn > 0 else _vscale(_mirror_x(v_f_arm_l, sgn), -1.0)

        # 3 concentric shoulder-cap / armpit buffer rings stepping monotonically outward from armhole
        prev = armhole
        sh_ring_targets = [
            (0.35, _vlerp(S_out, E, 0.04), d["upper_arm_r"] * 1.15, d["upper_arm_r"] * 1.10),
            (0.68, _vlerp(S_out, E, 0.11), d["upper_arm_r"] * 1.08, d["upper_arm_r"] * 1.03),
            (1.00, _vlerp(S_out, E, 0.19), d["upper_arm_r"] * 1.02, d["upper_arm_r"] * 0.97),
        ]
        for blend, ctr_t, rx_a, ry_a in sh_ring_targets:
            ring_s = []
            for j in range(16):
                th = 2.0 * math.pi * j / 16.0
                target_pt = _vadd(ctr_t, _vadd(_vscale(u_ax, math.cos(th) * rx_a), _vscale(v_ax, math.sin(th) * ry_a)))
                src_pt = b.verts[armhole[j]]
                pt = _vlerp(src_pt, target_pt, blend)
                # Ensure every ring vertex stays monotonically outward past the armhole vertex in X
                if sgn > 0 and pt[0] < src_pt[0] + d["upper_arm_r"] * 0.12 * blend:
                    pt = (src_pt[0] + d["upper_arm_r"] * 0.12 * blend, pt[1], pt[2])
                elif sgn < 0 and pt[0] > src_pt[0] - d["upper_arm_r"] * 0.12 * blend:
                    pt = (src_pt[0] - d["upper_arm_r"] * 0.12 * blend, pt[1], pt[2])
                ring_s.append(b.add_v(pt))
            b.bridge_rings(prev, ring_s)
            prev = ring_s

        # 4 uniform axial upper-arm rings
        for i in range(1, 5):
            t = 0.19 + (0.84 - 0.19) * (i / 4.0)
            rad = d["upper_arm_r"] * (1.0 - t) + d["elbow_r"] * t
            nxt = _make_ellipse_ring(b, _vlerp(S_out, E, t), u_ax, v_ax, rad, rad * 0.94, 16)
            b.bridge_rings(prev, nxt)
            prev = nxt

        # TRUE 3-outside / 1-inside pure-quad diamond elbow hinge
        forearm_start = _make_ellipse_ring(
            b, _vlerp(E, W, 0.14), u_f, v_f, d["elbow_r"] * 0.98, d["elbow_r"] * 0.92, 16
        )
        j_in_elbow = _find_closest_ring_index(b.verts, prev, _vscale(elbow_out, -1.0))
        elbow_meta = b.bridge_diamond_hinge_16(
            prev,
            forearm_start,
            j_in=j_in_elbow,
            hinge_center=E,
            outer_dir=elbow_out,
            outer_bulge=d["elbow_r"] * 0.18,
            inner_pinch=d["elbow_r"] * 0.14,
        )
        prev = forearm_start

        # `forearm_rings` (default 6) uniform equidistant forearm twist rings
        for i in range(1, forearm_rings + 1):
            t = 0.14 + (0.86 - 0.14) * (i / forearm_rings)
            rad = d["elbow_r"] * (1.0 - t) + d["wrist_r"] * t
            nxt = _make_ellipse_ring(b, _vlerp(E, W, t), u_f, v_f, rad, rad * 0.92, 16)
            b.bridge_rings(prev, nxt)
            prev = nxt

        # 3 tight concentric wrist rings (+ 4x4 distal mitten cap unless open_wrist=True for hand welding)
        for i in range(1, 4):
            t = 0.86 + (1.00 - 0.86) * (i / 3.0)
            rad = d["wrist_r"] * (1.0 - 0.04 * (i / 3.0))
            nxt = _make_ellipse_ring(b, _vlerp(E, W, t), u_f, v_f, rad, rad * 0.86, 16)
            b.bridge_rings(prev, nxt)
            prev = nxt

        wrist_ring_coords = [b.verts[vi] for vi in prev]
        if not open_wrist:
            hand_ext = _make_ellipse_ring(
                b, _vadd(W, _vscale(f_dir, d["wrist_r"] * 1.4)), u_f, v_f, d["wrist_r"] * 1.05, d["wrist_r"] * 0.65, 16
            )
            b.bridge_rings(prev, hand_ext)
            b.cap_loop_16(hand_ext, f_dir, dome_depth=d["wrist_r"] * 0.90)
        arm_meta[side] = {
            "armpit_buffer_rings": 3,
            "elbow_hinge": elbow_meta,
            "forearm_twist_rings": forearm_rings,
            "wrist_rings": 3,
            "open_wrist": open_wrist,
            "wrist_ring_verts": wrist_ring_coords,
        }
    return arm_meta


def _build_pelvis_and_legs(
    b: _QuadMeshBuilder,
    torso: list[list[int]],
    lm: dict[str, Vec3],
    d: dict[str, float],
    shin_rings: int,
) -> dict[str, dict]:
    """Build quad-width perineal crotch bridge + mirrored L/R legs with monotonic oblique hip rings,
    4 thigh rings, 3-out/1-in diamond knee, `shin_rings` axial shin rings, 3 ankle rings, and smooth foot."""
    hip_l, kn_l, an_l, toe_l, toe_tip_l = lm["hip_l"], lm["knee_l"], lm["ankle_l"], lm["toe_l"], lm["toe_tip_l"]
    r0 = torso[0]
    crotch_half_w = hip_l[0] * 0.20
    z_crotch_low = d["z_pelvis_bot"] - d["thigh_r"] * 0.28
    y_front_pubis = b.verts[r0[0]][1]
    y_back_glute = b.verts[r0[12]][1]

    bridge_rows: list[tuple[int, int, int]] = [(r0[23], r0[0], r0[1])]
    for i in range(1, 6):
        t = i / 6.0
        y_i = y_front_pubis + (y_back_glute - y_front_pubis) * t
        sag = math.sin(math.pi * t)
        z_i = d["z_pelvis_bot"] + (z_crotch_low - d["z_pelvis_bot"]) * sag
        dz_side = d["thigh_r"] * 0.04
        v_r = b.add_v((-crotch_half_w, y_i, z_i + dz_side))
        v_c = b.add_v((0.0, y_i, z_i))
        v_l = b.add_v((+crotch_half_w, y_i, z_i + dz_side))
        bridge_rows.append((v_r, v_c, v_l))
    bridge_rows.append((r0[13], r0[12], r0[11]))

    for i in range(6):
        r_a, c_a, l_a = bridge_rows[i]
        r_b, c_b, l_b = bridge_rows[i + 1]
        b.add_q(r_a, r_b, c_b, c_a)
        b.add_q(c_a, c_b, l_b, l_a)

    leghole_l = [r0[j] for j in range(11, 0, -1)] + [bridge_rows[i][2] for i in range(1, 6)]
    leghole_r_mir = [r0[j] for j in range(13, 24)] + [bridge_rows[i][0] for i in range(1, 6)]
    leghole_r = [leghole_r_mir[(16 - k) % 16] for k in range(16)]

    th_dir_l = _vnorm(_vsub(kn_l, hip_l))
    sh_dir_l = _vnorm(_vsub(an_l, kn_l))
    foot_dir_l = _vnorm(_vsub(toe_tip_l, an_l), fallback=(0.0, -1.0, -0.3))
    mid_foot_dir_l = _vnorm(_vadd(sh_dir_l, foot_dir_l))

    u_ax_leg_l, v_ax_leg_l, _ = _ring_frame_from_loop(b.verts, leghole_l, th_dir_l)
    u_s_leg_l, v_s_leg_l, _ = _transport_frame(u_ax_leg_l, v_ax_leg_l, th_dir_l, sh_dir_l)
    u_mf_leg_l, v_mf_leg_l, _ = _transport_frame(u_s_leg_l, v_s_leg_l, sh_dir_l, mid_foot_dir_l)
    u_ft_leg_l, v_ft_leg_l, _ = _transport_frame(u_mf_leg_l, v_mf_leg_l, mid_foot_dir_l, foot_dir_l)

    # Start oblique hip buffer rings strictly BELOW the lowest leghole vertex (zero upward pelvis punch-through!)
    z_leghole_min = min(b.verts[vi][2] for vi in leghole_l)
    thigh_dz = max(1e-4, hip_l[2] - kn_l[2])
    t_hip_start = min(0.45, max(0.06, (hip_l[2] - (z_leghole_min - d["thigh_r"] * 0.25)) / thigh_dz))
    t_hip_1 = min(0.54, t_hip_start + 0.08)
    t_hip_2 = min(0.62, t_hip_1 + 0.08)

    leg_meta: dict[str, dict] = {}
    for side, sgn, leghole in (("L", +1.0, leghole_l), ("R", -1.0, leghole_r)):
        H = _mirror_x(hip_l, sgn)
        K = _mirror_x(kn_l, sgn)
        A = _mirror_x(an_l, sgn)
        T = _mirror_x(toe_l, sgn)
        TT = _mirror_x(toe_tip_l, sgn)
        foot_dir = _mirror_x(foot_dir_l, sgn)
        knee_out = (0.0, -1.0, 0.0)

        u_ax = _mirror_x(u_ax_leg_l, sgn)
        v_ax = _mirror_x(v_ax_leg_l, sgn) if sgn > 0 else _vscale(_mirror_x(v_ax_leg_l, sgn), -1.0)
        u_s = _mirror_x(u_s_leg_l, sgn)
        v_s = _mirror_x(v_s_leg_l, sgn) if sgn > 0 else _vscale(_mirror_x(v_s_leg_l, sgn), -1.0)
        u_mf = _mirror_x(u_mf_leg_l, sgn)
        v_mf = _mirror_x(v_mf_leg_l, sgn) if sgn > 0 else _vscale(_mirror_x(v_mf_leg_l, sgn), -1.0)
        u_ft = _mirror_x(u_ft_leg_l, sgn)
        v_ft = _mirror_x(v_ft_leg_l, sgn) if sgn > 0 else _vscale(_mirror_x(v_ft_leg_l, sgn), -1.0)

        # 3 monotonic descending oblique hip/pelvis rings strictly below leghole
        prev = leghole
        for blend, t_hip, rad_mul in ((0.45, t_hip_start, 1.10), (0.76, t_hip_1, 1.04), (1.00, t_hip_2, 0.99)):
            ctr_t = _vlerp(H, K, t_hip)
            rx_l = d["thigh_r"] * rad_mul
            ry_l = d["thigh_r"] * rad_mul * 1.03
            ring_hip = []
            for j in range(16):
                th = 2.0 * math.pi * j / 16.0
                target_pt = _vadd(ctr_t, _vadd(_vscale(u_ax, math.cos(th) * rx_l), _vscale(v_ax, math.sin(th) * ry_l)))
                src_pt = b.verts[leghole[j]]
                pt = _vlerp(src_pt, target_pt, blend)
                max_z = src_pt[2] - d["thigh_r"] * 0.14 * blend
                if pt[2] > max_z:
                    pt = (pt[0], pt[1], max_z)
                ring_hip.append(b.add_v(pt))
            b.bridge_rings(prev, ring_hip)
            prev = ring_hip

        # 4 uniform axial thigh rings down to knee proximal boundary
        for i in range(1, 5):
            t = t_hip_2 + (0.84 - t_hip_2) * (i / 4.0)
            rad = d["thigh_r"] * (1.0 - t) + d["knee_r"] * t
            nxt = _make_ellipse_ring(b, _vlerp(H, K, t), u_ax, v_ax, rad, rad * 1.02, 16)
            b.bridge_rings(prev, nxt)
            prev = nxt

        # TRUE 3-outside / 1-inside pure-quad diamond knee hinge (anterior patella=3, posterior popliteal=1)
        shin_start = _make_ellipse_ring(
            b, _vlerp(K, A, 0.14), u_s, v_s, d["knee_r"] * 0.96, d["knee_r"] * 0.98, 16
        )
        j_in_knee = _find_closest_ring_index(b.verts, prev, _vscale(knee_out, -1.0))
        knee_meta = b.bridge_diamond_hinge_16(
            prev,
            shin_start,
            j_in=j_in_knee,
            hinge_center=K,
            outer_dir=knee_out,
            outer_bulge=d["knee_r"] * 0.18,
            inner_pinch=d["knee_r"] * 0.14,
        )
        prev = shin_start

        # `shin_rings` (default 4) uniform axial shin rings
        for i in range(1, shin_rings + 1):
            t = 0.14 + (0.86 - 0.14) * (i / shin_rings)
            rad = d["knee_r"] * (1.0 - t) + d["ankle_r"] * t
            nxt = _make_ellipse_ring(b, _vlerp(K, A, t), u_s, v_s, rad * 0.96, rad * 1.02, 16)
            b.bridge_rings(prev, nxt)
            prev = nxt

        # 3 tight concentric ankle rings
        for i in range(1, 4):
            t = 0.86 + (1.00 - 0.86) * (i / 3.0)
            rad = d["ankle_r"] * (1.0 - 0.03 * (i / 3.0))
            nxt = _make_ellipse_ring(b, _vlerp(K, A, t), u_s, v_s, rad * 0.92, rad * 1.04, 16)
            b.bridge_rings(prev, nxt)
            prev = nxt

        # Smooth 2-stage heel/instep bend (using Rodrigues mid-frame) -> toe block -> 4x4 pure-quad toe cap
        for ctr_ft, uf_i, vf_i, rx_f, ry_f in (
            (_vlerp(A, T, 0.35), u_mf, v_mf, d["ankle_r"] * 1.02, d["ankle_r"] * 0.92),
            (_vlerp(A, T, 0.72), u_ft, v_ft, d["ankle_r"] * 1.04, d["ankle_r"] * 0.74),
            (T, u_ft, v_ft, d["ankle_r"] * 1.04, d["ankle_r"] * 0.60),
            (_vlerp(T, TT, 0.80), u_ft, v_ft, d["ankle_r"] * 0.92, d["ankle_r"] * 0.46),
        ):
            nxt = _make_ellipse_ring(b, ctr_ft, uf_i, vf_i, rx_f, ry_f, 16)
            b.bridge_rings(prev, nxt)
            prev = nxt
        b.cap_loop_16(prev, foot_dir, dome_depth=d["ankle_r"] * 0.35)
        leg_meta[side] = {
            "oblique_hip_rings": 3,
            "knee_hinge": knee_meta,
            "shin_rings": shin_rings,
            "ankle_rings": 3,
        }
    return leg_meta


def build_biped_cage_mesh_data(
    landmarks: dict[str, Vec3],
    *,
    forearm_rings: int = 6,
    shin_rings: int = 4,
    open_wrist: bool = False,
) -> tuple[list[Vec3], list[Quad], dict]:
    """Generate a complete, 100% pure-quad, bilaterally symmetric biped base cage from Stage 5 `landmarks`
    aligned with `docs/TOPOLOGY_CONTRACT.md`. Watertight by default; pass `open_wrist=True` to terminate
    at exact 16-vertex open wrist loops for `build_hand_cage.py` + `splice_parts.py --mode weld`."""
    if forearm_rings < 4 or shin_rings < 4:
        raise ValueError("Require forearm_rings >= 4 and shin_rings >= 4 per TOPOLOGY_CONTRACT.md.")

    b = _QuadMeshBuilder()
    d = _compute_proportional_dims(landmarks)
    torso = _build_torso_shell(b, landmarks, d)
    _build_neck_and_head(b, torso, landmarks, d)
    arm_meta = _build_arms(b, torso, landmarks, d, forearm_rings, open_wrist=open_wrist)
    leg_meta = _build_pelvis_and_legs(b, torso, landmarks, d, shin_rings)

    # Guarantee outward-pointing counter-clockwise winding via signed enclosed volume
    if _compute_signed_volume(b.verts, b.quads) < 0.0:
        b.quads = [(a, dd, c, bb) for a, bb, c, dd in b.quads]

    meta = {
        "archetype": "biped_8zone_pure_quad",
        "verts": len(b.verts),
        "quads": len(b.quads),
        "open_wrist": open_wrist,
        "arms": arm_meta,
        "legs": leg_meta,
        "neck_rings": 4,
    }
    return b.verts, b.quads, meta


def get_biped_wrist_ring_points(landmarks: dict[str, Vec3], side: str = "L") -> tuple[list[Vec3], float]:
    """Return the exact 16 distal wrist ring world coordinates and `wrist_r` produced by `build_biped_cage_mesh_data`
    for `side` (`"L"` or `"R"`), enabling vertex-for-vertex 16-vert wrist welding in `build_hand_cage.py`."""
    if side not in ("L", "R"):
        raise ValueError(f"side must be 'L' or 'R', got {side!r}")
    d = _compute_proportional_dims(landmarks)
    _, _, meta = build_biped_cage_mesh_data(landmarks, open_wrist=True)
    return list(meta["arms"][side]["wrist_ring_verts"]), float(d["wrist_r"])


def _count_non_manifold_verts_pure(quads: list[Quad]) -> int:
    """Count pinch/non-manifold vertices whose incident quads do not form a single edge-connected fan."""
    vert_faces: dict[int, list[int]] = {}
    edge_faces: dict[tuple[int, int], list[int]] = {}
    for fi, q in enumerate(quads):
        for i in range(4):
            u, v = q[i], q[(i + 1) % 4]
            vert_faces.setdefault(u, []).append(fi)
            ek = (u, v) if u < v else (v, u)
            edge_faces.setdefault(ek, []).append(fi)

    non_manifold_verts = 0
    for vi, fis in vert_faces.items():
        fi_set = set(fis)
        visited: set[int] = {fis[0]}
        dq = deque([fis[0]])
        while dq:
            cur = dq.popleft()
            q = quads[cur]
            for i in range(4):
                u, v = q[i], q[(i + 1) % 4]
                if u != vi and v != vi:
                    continue
                ek = (u, v) if u < v else (v, u)
                for nb in edge_faces[ek]:
                    if nb in fi_set and nb not in visited:
                        visited.add(nb)
                        dq.append(nb)
        if len(visited) != len(fi_set):
            non_manifold_verts += 1
    return non_manifold_verts


def verify_pure_quad_watertight(verts: list[Vec3], quads: list[Quad]) -> dict:
    """Pure-Python topological integrity, winding, signed volume & symmetry verifier (zero `bpy`)."""
    edge_counts: Counter[tuple[int, int]] = Counter()
    directed_counts: Counter[tuple[int, int]] = Counter()
    used_verts: set[int] = set()
    degen_faces = 0
    adj: dict[int, set[int]] = {}

    for q in quads:
        if len(q) != 4 or len(set(q)) != 4:
            raise AssertionError(f"Non-quad or degenerate vertex tuple: {q}")
        p0, p1, p2, p3 = (verts[i] for i in q)
        area = 0.5 * _vlen(_vcross(_vsub(p1, p0), _vsub(p2, p0))) + 0.5 * _vlen(_vcross(_vsub(p2, p0), _vsub(p3, p0)))
        if area < 1e-10:
            degen_faces += 1
        for i in range(4):
            u, v = q[i], q[(i + 1) % 4]
            used_verts.add(u)
            edge_counts[(u, v) if u < v else (v, u)] += 1
            directed_counts[(u, v)] += 1
            adj.setdefault(u, set()).add(v)
            adj.setdefault(v, set()).add(u)

    boundary_edges = sum(1 for c in edge_counts.values() if c == 1)
    non_manifold_edges = sum(1 for c in edge_counts.values() if c > 2)
    non_manifold_verts = _count_non_manifold_verts_pure(quads) if quads else 0
    flipped_shared_edges = sum(1 for c in directed_counts.values() if c > 1)
    loose_verts = len(verts) - len(used_verts)
    signed_vol = _compute_signed_volume(verts, quads) if quads else 0.0

    visited: set[int] = set()
    components = 0
    for vi in used_verts:
        if vi in visited:
            continue
        components += 1
        dq = deque([vi])
        visited.add(vi)
        while dq:
            cur = dq.popleft()
            for nb in adj.get(cur, ()):
                if nb not in visited:
                    visited.add(nb)
                    dq.append(nb)

    quant = {(round(v[0] * 2000), round(v[1] * 2000), round(v[2] * 2000)) for v in verts}
    asymmetric_verts = sum(
        1 for v in verts if (round(-v[0] * 2000), round(v[1] * 2000), round(v[2] * 2000)) not in quant
    )

    is_watertight = (
        boundary_edges == 0
        and non_manifold_edges == 0
        and non_manifold_verts == 0
        and loose_verts == 0
        and degen_faces == 0
        and len(quads) > 0
    )
    return {
        "verts": len(verts),
        "faces": len(quads),
        "quad_ratio_pct": 100.0 if quads else 0.0,
        "boundary_edges": boundary_edges,
        "non_manifold_edges": non_manifold_edges,
        "non_manifold_verts": non_manifold_verts,
        "flipped_shared_edges": flipped_shared_edges,
        "loose_verts": loose_verts,
        "degenerate_faces": degen_faces,
        "connected_components": components,
        "asymmetric_verts": asymmetric_verts,
        "signed_volume_m3": round(signed_vol, 6),
        "is_watertight": is_watertight,
    }


def create_biped_cage_object(
    landmarks: dict[str, Vec3],
    *,
    name: str = "Character_Body_Cage",
    forearm_rings: int = 6,
    shin_rings: int = 4,
    open_wrist: bool = False,
):
    """Create a Blender mesh object from `build_biped_cage_mesh_data` with consistent outward normals."""
    import bmesh
    import bpy

    verts, quads, meta = build_biped_cage_mesh_data(
        landmarks, forearm_rings=forearm_rings, shin_rings=shin_rings, open_wrist=open_wrist
    )
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], quads)
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    me.update()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    return obj, meta


def _load_high_poly_target(hp: Path, high_mesh_name: str, landmarks: dict[str, Vec3], cage_name: str):
    """Load a single high-poly target mesh cleanly without polluting the scene or colliding with `cage_name`."""
    import bpy
    import retopo_bake_core as rbc

    if not hp.exists():
        raise FileNotFoundError(f"--high-poly not found: {hp}")
    suffix = hp.suffix.lower()
    if suffix in (".glb", ".gltf"):
        root_z = landmarks.get("root_head", (0.0, 0.0, 0.0))[2]
        target_h = landmarks["head_top"][2] - root_z
        return rbc.load_raw_glb_normalized(
            hp,
            name=f"{cage_name}_HighPoly",
            target_h=target_h,
            z_min_target=root_z,
        )
    if suffix == ".blend":
        # Load BEFORE creating cage_obj so source object names never get disambiguated to `.001`!
        with bpy.data.libraries.load(str(hp), link=False) as (data_from, data_to):
            if high_mesh_name:
                if high_mesh_name not in data_from.objects:
                    raise RuntimeError(f"--high-mesh {high_mesh_name!r} not found in {hp.name}")
                data_to.objects = [high_mesh_name]
            else:
                data_to.objects = list(data_from.objects)

        loaded = [o for o in data_to.objects if o is not None]
        meshes = [o for o in loaded if o.type == "MESH"]
        if not meshes:
            for o in loaded:
                bpy.data.objects.remove(o, do_unlink=True)
            raise RuntimeError(f"No MESH objects found in {hp.name}")
        if high_mesh_name or len(meshes) == 1:
            high_obj = meshes[0]
        else:
            names = sorted(o.name for o in meshes)
            for o in loaded:
                bpy.data.objects.remove(o, do_unlink=True)
            raise RuntimeError(f"Multiple meshes in {hp.name} ({names}); pass --high-mesh.")

        # Discard all non-target objects so multi-mesh `.blend` files never pollute `--out .blend`
        for o in loaded:
            if o != high_obj:
                bpy.data.objects.remove(o, do_unlink=True)
        bpy.context.scene.collection.objects.link(high_obj)
        high_obj.name = f"{cage_name}_HighPoly"
        return high_obj
    raise ValueError(f"Unsupported --high-poly format: {hp.suffix!r} (expected .glb, .gltf, or .blend)")


def main() -> None:
    check_blender_version()
    import bpy

    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(
        description="BYORig — Stage 4 Parametric Pure-Quad Biped Base Cage Builder (8-zone Pure-LBS topology)"
    )
    ap.add_argument("--landmarks", required=True, help="Biped landmarks JSON (same file used by rig_biped_core.py)")
    ap.add_argument("--out", required=True, help="Output .blend or .glb path")
    ap.add_argument("--name", default="Character_Body", help="Output mesh object name (default: Character_Body)")
    ap.add_argument(
        "--high-poly",
        default="",
        help="Optional high-poly .glb/.gltf/.blend target mesh for Shrinkwrap projection",
    )
    ap.add_argument("--high-mesh", default="", help="Optional mesh name inside --high-poly .blend")
    ap.add_argument("--forearm-rings", type=int, default=6, help="Uniform axial forearm twist rings (default: 6)")
    ap.add_argument("--shin-rings", type=int, default=4, help="Uniform axial shin rings (default: 4)")
    ap.add_argument(
        "--open-wrist",
        action="store_true",
        help="Omit distal mitten caps and terminate at exact 16-vert open wrist rings for build_hand_cage.py welding",
    )
    ap.add_argument(
        "--smooth-iters",
        type=int,
        default=3,
        help="Intermediate Laplacian smooth iters during Shrinkwrap, >= 0 (default: 3)",
    )
    ap.add_argument("--json-out", default="", help="Optional JSON summary report path")
    args = ap.parse_args(argv)

    out_p = Path(args.out)
    if out_p.suffix.lower() not in (".blend", ".glb"):
        raise ValueError(f"--out must end with .blend or .glb, got {out_p.suffix!r}")
    if args.smooth_iters < 0:
        raise ValueError(f"--smooth-iters must be >= 0, got {args.smooth_iters}")
    if args.forearm_rings < 4 or args.shin_rings < 4:
        raise ValueError("Require --forearm-rings >= 4 and --shin-rings >= 4 per TOPOLOGY_CONTRACT.md.")

    landmarks = load_biped_landmarks(args.landmarks)
    bpy.ops.wm.read_factory_settings(use_empty=True)

    high_obj = None
    if args.high_poly:
        high_obj = _load_high_poly_target(Path(args.high_poly), args.high_mesh, landmarks, args.name)

    cage_obj, meta = create_biped_cage_object(
        landmarks,
        name=args.name,
        forearm_rings=args.forearm_rings,
        shin_rings=args.shin_rings,
        open_wrist=args.open_wrist,
    )

    if high_obj is not None:
        import retopo_bake_core as rbc

        rbc.shrinkwrap_clean(cage_obj, high_obj, offset=0.0, smooth_iters=args.smooth_iters)
        if out_p.suffix.lower() == ".glb":
            bpy.data.objects.remove(high_obj, do_unlink=True)
        else:
            high_obj.hide_viewport = True
            high_obj.hide_render = True
            high_obj.hide_set(True)

    topo_rep = topo_mod.audit_mesh_topology(cage_obj)
    verts_world = [tuple(cage_obj.matrix_world @ v.co) for v in cage_obj.data.vertices]
    edges_idx = [(e.vertices[0], e.vertices[1]) for e in cage_obj.data.edges]
    joint_rep = topo_mod.audit_biped_joint_topology(verts_world, edges_idx, landmarks)
    summary = {
        "mesh": cage_obj.name,
        "meta": meta,
        "topology": topo_rep,
        "joint_audit": joint_rep,
    }
    if args.json_out:
        jp = Path(args.json_out)
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(f"CAGE_REPORT_JSON={jp}", flush=True)

    if args.open_wrist:
        boundary_ok = (
            topo_rep["boundary_loops"] == 2
            and topo_rep["boundary_edges"] == 32
            and topo_rep["non_manifold_edges"] == 0
            and topo_rep["non_manifold_verts"] == 0
            and topo_rep["loose_verts"] == 0
            and topo_rep["degenerate_faces"] == 0
        )
    else:
        boundary_ok = topo_rep["is_watertight"]

    if not boundary_ok or topo_rep["quad_ratio_pct"] < 100.0 or joint_rep["failures"]:
        print(
            f"Biped cage validation FAILED: watertight={topo_rep['is_watertight']} "
            f"open_wrist={args.open_wrist} boundary_loops={topo_rep['boundary_loops']} "
            f"quad_ratio={topo_rep['quad_ratio_pct']}% joint_failures={joint_rep['failures']}",
            file=sys.stderr,
            flush=True,
        )
        raise SystemExit(1)

    out_p.parent.mkdir(parents=True, exist_ok=True)
    if out_p.suffix.lower() == ".blend":
        bpy.ops.wm.save_as_mainfile(filepath=str(out_p))
    else:
        bpy.ops.object.select_all(action="DESELECT")
        cage_obj.select_set(True)
        bpy.context.view_layer.objects.active = cage_obj
        bpy.ops.export_scene.gltf(
            filepath=str(out_p),
            export_format="GLB",
            use_selection=True,
            export_yup=True,
            export_normals=True,
        )
    wt_label = "OPEN_WRIST(2x16)" if args.open_wrist else "YES"
    print(
        f"[CAGE] {cage_obj.name} | verts={topo_rep['verts']} | quads={topo_rep['faces']} "
        f"| watertight={wt_label} | quad=100.0% | joints=PASS -> {out_p}",
        flush=True,
    )
    print("BYORIG_BIPED_CAGE=OK", flush=True)


if __name__ == "__main__":
    main()
