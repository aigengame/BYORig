#!/usr/bin/env python3
"""BYORig — Stage 4 Parametric Pure-Quad Quadruped Base Cage CLI (`build_quadruped_cage.py`).

Deterministic, landmark-driven pure-Python quad-mesh generator + Blender 5.2 LTS+ CLI (zero binary `.blend`
templates in Git, zero external Python dependencies) producing a 100% pure-quad, strictly watertight,
bilaterally symmetric quadruped base cage matching `docs/TOPOLOGY_CONTRACT.md` Section 6 &
`scripts/local/rig_quadruped_core.py`:

  - Supports data-driven `stance`: `"digitigrade"` (feline/canine: 3-outside/1-inside diamond hinges at
    fore-elbow, hind-stifle, AND hind-hock) and `"plantigrade"` (bear/badger: grounded ankle/foot)
  - Configurable multi-segment tail (`tail_segments` = `0` or `2..10`, 2 uniform rings per segment)
  - Strictly proportional landmark dimensions, Rodrigues minimal-rotation parallel transport,
    0 flipped shared edges, positive outward signed volume, and optional `--high-poly` Shrinkwrap.

Pure-Python builder (`build_quadruped_cage_mesh_data`) runs without `bpy` for headless CI unit testing.
"""
from __future__ import annotations

import argparse
import itertools
import json
import math
import sys
from pathlib import Path

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

import audit_topology as topo_mod  # noqa: E402
from audit_topology import (  # noqa: E402
    Vec3,
    _mirror_x,
    _vlen,
    _vnorm,
    _vsub,
    check_blender_version,
    load_quadruped_spec,
)
from build_biped_cage import (  # noqa: E402
    Quad,
    _compute_signed_volume,
    _find_closest_ring_index,
    _load_high_poly_target,
    _make_ellipse_ring,
    _QuadMeshBuilder,
    _ring_frame_from_loop,
    _transport_frame,
    _vadd,
    _vlerp,
    _vscale,
)


def _sample_polyline(points: list[Vec3], n_samples: int) -> list[tuple[Vec3, Vec3]]:
    """Sample `n_samples` evenly spaced `(pos, tangent)` pairs along a 3D polyline (`t in (0, 1]`)."""
    cum = [0.0]
    for a, b in itertools.pairwise(points):
        cum.append(cum[-1] + _vlen(_vsub(b, a)))
    total = max(1e-6, cum[-1])
    out: list[tuple[Vec3, Vec3]] = []
    for i in range(1, n_samples + 1):
        target_s = total * (i / n_samples)
        seg_i = 0
        while seg_i + 1 < len(cum) - 1 and cum[seg_i + 1] < target_s:
            seg_i += 1
        seg_len = max(1e-8, cum[seg_i + 1] - cum[seg_i])
        u = max(0.0, min(1.0, (target_s - cum[seg_i]) / seg_len))
        p0, p1 = points[seg_i], points[seg_i + 1]
        pos = _vlerp(p0, p1, u)
        tang = _vnorm(_vsub(p1, p0), fallback=(0.0, 1.0, 0.0))
        out.append((pos, tang))
    return out


def _reduce_24_to_16_cap(
    b: _QuadMeshBuilder,
    ring24: list[int],
    p_l_mid: Vec3,
    p_l_in: Vec3,
    p_r_mid: Vec3,
    p_r_in: Vec3,
    *,
    flip_winding: bool = False,
) -> list[int]:
    """Reduce a 24-vertex barrel end ring (`j=0` dorsal, `j=6` left, `j=12` ventral, `j=18` right)
    into a symmetric 16-vertex neck or tail opening via two 4-quad lateral patches."""
    sm_l = b.add_v(p_l_mid)
    in_l = b.add_v(p_l_in)
    sm_r = b.add_v(p_r_mid)
    in_r = b.add_v(p_r_in)

    def _emit(q: Quad) -> None:
        if flip_winding:
            b.add_q(q[0], q[3], q[2], q[1])
        else:
            b.add_q(q[0], q[1], q[2], q[3])

    # Left flank reduction (j=3..9 -> 2 edges via in_l)
    _emit((ring24[3], ring24[4], sm_l, in_l))
    _emit((ring24[4], ring24[5], ring24[6], sm_l))
    _emit((sm_l, ring24[6], ring24[7], ring24[8]))
    _emit((in_l, sm_l, ring24[8], ring24[9]))
    # Right flank reduction (j=15..21 -> 2 edges via in_r)
    _emit((ring24[15], ring24[16], sm_r, in_r))
    _emit((ring24[16], ring24[17], ring24[18], sm_r))
    _emit((sm_r, ring24[18], ring24[19], ring24[20]))
    _emit((in_r, sm_r, ring24[20], ring24[21]))

    return [
        ring24[0], ring24[1], ring24[2], ring24[3], in_l,
        ring24[9], ring24[10], ring24[11], ring24[12], ring24[13], ring24[14], ring24[15],
        in_r, ring24[21], ring24[22], ring24[23],
    ]


def _compute_quadruped_dims(spec: dict) -> dict[str, float]:
    lm = spec["landmarks"]
    hips, ch = lm["hips"], lm["chest_front"]
    sh_l, el_l, wr_l = lm["shoulder_l"], lm["elbow_l"], lm["wrist_l"]
    hip_l, st_l, hk_l, hp_l = lm["hip_l"], lm["stifle_l"], lm["hock_l"], lm["hind_paw_l"]

    torso_len = max(1e-3, hips[1] - ch[1])
    fore_len = _vlen(_vsub(el_l, sh_l)) + _vlen(_vsub(wr_l, el_l))
    hind_len = _vlen(_vsub(st_l, hip_l)) + _vlen(_vsub(hk_l, st_l)) + _vlen(_vsub(hp_l, hk_l))

    chest_rx = max(sh_l[0] * 1.04, torso_len * 0.15)
    pelvis_rx = max(hip_l[0] * 1.04, torso_len * 0.14)
    waist_rx = min(chest_rx, pelvis_rx) * 0.88
    max_chest_rz = max(fore_len * 0.18, (ch[2] - el_l[2]) * 0.62)
    max_pelvis_rz = max(hind_len * 0.16, (hips[2] - st_l[2]) * 0.62)
    chest_rz = min(chest_rx * 0.92, max_chest_rz)
    pelvis_rz = min(pelvis_rx * 0.78, max_pelvis_rz)
    waist_rz = min(waist_rx * 0.82, 0.5 * (chest_rz + pelvis_rz))

    fore_upper_r = fore_len * 0.125
    fore_elbow_r = fore_len * 0.100
    fore_wrist_r = fore_len * 0.072
    hind_thigh_r = hind_len * 0.115
    hind_stifle_r = hind_len * 0.092
    hind_hock_r = hind_len * 0.068
    hind_paw_r = hind_len * 0.056

    return {
        "torso_len": torso_len,
        "fore_len": fore_len,
        "hind_len": hind_len,
        "chest_rx": chest_rx,
        "pelvis_rx": pelvis_rx,
        "waist_rx": waist_rx,
        "chest_rz": chest_rz,
        "pelvis_rz": pelvis_rz,
        "waist_rz": waist_rz,
        "fore_upper_r": fore_upper_r,
        "fore_elbow_r": fore_elbow_r,
        "fore_wrist_r": fore_wrist_r,
        "hind_thigh_r": hind_thigh_r,
        "hind_stifle_r": hind_stifle_r,
        "hind_hock_r": hind_hock_r,
        "hind_paw_r": hind_paw_r,
    }


def _build_barrel(b: _QuadMeshBuilder, lm: dict[str, Vec3], d: dict[str, float]) -> list[list[int]]:
    """Build 24x17 horizontal barrel quad grid (`r=0` sacrum +Y -> `r=16` chest_front -Y)
    with 4 symmetric 4x4 ventral-lateral limb socket cutouts (hind r=2..5, fore r=11..14)."""
    spine_pts = [lm["hips"], lm["spine_001"], lm["spine_002"], lm["spine_003"], lm["chest_front"]]
    # Sample 17 strictly monotonic stations from rump (+Y behind hips) to chest_front (-Y)
    y_back = lm["hips"][1] + d["torso_len"] * 0.09
    y_front = lm["chest_front"][1]
    spine_z = [p[2] for p in spine_pts]
    spine_y = [p[1] for p in spine_pts]

    def _interp_z(yv: float) -> float:
        if yv >= spine_y[0]:
            return spine_z[0] - d["pelvis_rz"] * 0.08
        if yv <= spine_y[-1]:
            return spine_z[-1]
        for i in range(len(spine_y) - 1):
            if spine_y[i] >= yv >= spine_y[i + 1]:
                u = (spine_y[i] - yv) / max(1e-8, spine_y[i] - spine_y[i + 1])
                return spine_z[i] * (1.0 - u) + spine_z[i + 1] * u
        return spine_z[-1]

    # Normalized Y stations for r=0..16: align hind socket (r=2..6) and fore socket (r=11..15)
    # directly over the actual hip->stifle and shoulder->elbow landmarks for any quadruped proportions
    y_span = max(1e-4, y_back - y_front)
    hind_y_mid = 0.55 * lm["hip_l"][1] + 0.45 * lm["stifle_l"][1]
    fore_y_mid = 0.55 * lm["shoulder_l"][1] + 0.45 * lm["elbow_l"][1]
    t_hind_c = max(0.16, min(0.32, (y_back - hind_y_mid) / y_span))
    t_fore_c = max(0.72, min(0.88, (y_back - fore_y_mid) / y_span))
    half_w = min(0.085, max(0.055, (t_fore_c - t_hind_c) * 0.14))
    t_h_start, t_h_end = t_hind_c - half_w, t_hind_c + half_w
    t_f_start, t_f_end = t_fore_c - half_w, t_fore_c + half_w
    t_stations = [
        0.00,
        0.5 * t_h_start,
        t_h_start,
        t_h_start + 0.25 * (t_h_end - t_h_start),
        t_hind_c,
        t_h_start + 0.75 * (t_h_end - t_h_start),
        t_h_end,
        t_h_end + 0.20 * (t_f_start - t_h_end),
        t_h_end + 0.40 * (t_f_start - t_h_end),
        t_h_end + 0.60 * (t_f_start - t_h_end),
        t_h_end + 0.80 * (t_f_start - t_h_end),
        t_f_start,
        t_f_start + 0.25 * (t_f_end - t_f_start),
        t_fore_c,
        t_f_start + 0.75 * (t_f_end - t_f_start),
        t_f_end,
        1.00,
    ]
    barrel: list[list[int]] = []
    for r_idx, tf in enumerate(t_stations):
        yv = y_back + (y_front - y_back) * tf
        zc = _interp_z(yv) - d["chest_rz"] * 0.18
        if tf < 0.08:
            scale_end = 0.74 + 0.26 * (tf / 0.08)
            rx = d["pelvis_rx"] * scale_end
            rz = d["pelvis_rz"] * scale_end
        elif tf < 0.35:
            u = (tf - 0.08) / 0.27
            rx = d["pelvis_rx"] * (1.0 - 0.10 * u) + d["waist_rx"] * (0.10 * u)
            rz = d["pelvis_rz"] * (1.0 - 0.06 * u) + d["waist_rz"] * (0.06 * u)
        elif tf < 0.68:
            u = (tf - 0.35) / 0.33
            w = math.sin(math.pi * u)
            rx = (d["pelvis_rx"] * (1.0 - u) + d["chest_rx"] * u) * (1.0 - 0.10 * w)
            rz = (d["pelvis_rz"] * (1.0 - u) + d["chest_rz"] * u) * (1.0 - 0.08 * w)
        elif tf < 0.94:
            rx = d["chest_rx"]
            rz = d["chest_rz"]
        else:
            u = (tf - 0.94) / 0.06
            rx = d["chest_rx"] * (1.0 - 0.22 * u)
            rz = d["chest_rz"] * (1.0 - 0.22 * u)

        ring: list[int] = []
        for j in range(24):
            # Omit interior vertices strictly inside the 4 4x4 ventral-lateral limb socket cutouts (j=7..11, 13..17)
            in_hind = 3 <= r_idx <= 5 and (8 <= j <= 10 or 14 <= j <= 16)
            in_fore = 12 <= r_idx <= 14 and (8 <= j <= 10 or 14 <= j <= 16)
            if in_hind or in_fore:
                ring.append(-1)
                continue
            th = 2.0 * math.pi * j / 24.0
            ring.append(b.add_v((math.sin(th) * rx, yv, zc + math.cos(th) * rz)))
        barrel.append(ring)

    # Emit barrel quads (outward normal pointing radially outward from -Y spine axis)
    for r in range(16):
        for j in range(24):
            if (2 <= r <= 5 or 11 <= r <= 14) and (7 <= j <= 10 or 13 <= j <= 16):
                continue
            jn = (j + 1) % 24
            b.add_q(barrel[r][j], barrel[r + 1][j], barrel[r + 1][jn], barrel[r][jn])
    return barrel


def _build_neck_head_and_tail(
    b: _QuadMeshBuilder,
    barrel: list[list[int]],
    spec: dict,
    d: dict[str, float],
) -> dict:
    """Build 4-ring neck + cranium/muzzle (4x4 cap) on front (`r=16`) and configurable multi-segment tail on rear (`r=0`)."""
    lm = spec["landmarks"]
    nk1, nk2, hb, ht = lm["neck_001"], lm["neck_002"], lm["head_base"], lm["head_tip"]
    neck_r = d["chest_rx"] * 0.56

    # Front 24 -> 16 neck base reduction (reverse ring keeping k=0 at dorsal midline for outward winding)
    r_front = barrel[16]
    y_f = b.verts[r_front[0]][1]
    z_f = 0.5 * (b.verts[r_front[0]][2] + b.verts[r_front[12]][2])
    neck_ring_raw = _reduce_24_to_16_cap(
        b,
        r_front,
        (d["chest_rx"] * 0.62, y_f - d["torso_len"] * 0.02, z_f),
        (neck_r, y_f - d["torso_len"] * 0.03, z_f + neck_r * 0.15),
        (-d["chest_rx"] * 0.62, y_f - d["torso_len"] * 0.02, z_f),
        (-neck_r, y_f - d["torso_len"] * 0.03, z_f + neck_r * 0.15),
        flip_winding=True,
    )
    neck_ring = [neck_ring_raw[(16 - k) % 16] for k in range(16)]

    # 4 uniform neck rings along chest_front -> neck_001 -> neck_002 -> head_base
    # Use strict sagittal-symmetric frames (u in YZ plane, v along -X) so k=0/8 stay on X=0
    neck_pts = [(0.0, y_f, z_f), nk1, nk2, hb]
    neck_samples = _sample_polyline(neck_pts, 4)
    prev = neck_ring
    prev_tang = _vnorm(_vsub(nk1, (0.0, y_f, z_f)), fallback=(0.0, -1.0, 0.2))
    v_n: Vec3 = (-1.0, 0.0, 0.0)
    u_n: Vec3 = _vnorm((0.0, prev_tang[2], -prev_tang[1]), fallback=(0.0, 0.0, 1.0))
    if u_n[2] < 0.0:
        u_n = _vscale(u_n, -1.0)
    for idx, (pos, tang) in enumerate(neck_samples):
        u_n, v_n, prev_tang = _transport_frame(u_n, v_n, prev_tang, tang)
        t = (idx + 1) / 4.0
        rad = neck_r * (1.0 - 0.08 * t)
        nxt = _make_ellipse_ring(b, pos, u_n, v_n, rad * 1.04, rad * 0.96, 16)
        b.bridge_rings(prev, nxt)
        prev = nxt

    # Pure-quad cranium + tapered muzzle along head_base -> head_tip + 4x4 snout cap
    head_dir = _vnorm(_vsub(ht, hb), fallback=(0.0, -1.0, -0.2))
    u_h, v_h, _ = _transport_frame(u_n, v_n, prev_tang, head_dir)
    head_r = neck_r * 1.06
    for tf, rx_m, rz_m in (
        (0.22, head_r * 1.08, head_r * 1.02),
        (0.50, head_r * 0.94, head_r * 0.92),
        (0.78, head_r * 0.66, head_r * 0.62),
        (0.95, head_r * 0.46, head_r * 0.44),
    ):
        nxt = _make_ellipse_ring(b, _vlerp(hb, ht, tf), u_h, v_h, rx_m, rz_m, 16)
        b.bridge_rings(prev, nxt)
        prev = nxt
    b.cap_loop_16(prev, head_dir, dome_depth=head_r * 0.18)

    # Rear 24 -> 16 sacrum / tail root reduction (k=0 dorsal, k=4 left +X -> outward along +Y directly)
    r_back = barrel[0]
    y_b = b.verts[r_back[0]][1]
    z_b = 0.5 * (b.verts[r_back[0]][2] + b.verts[r_back[12]][2])
    tail_r0 = d["pelvis_rx"] * 0.28
    tail_ring = _reduce_24_to_16_cap(
        b,
        r_back,
        (d["pelvis_rx"] * 0.56, y_b + d["torso_len"] * 0.02, z_b),
        (tail_r0, y_b + d["torso_len"] * 0.03, z_b + d["pelvis_rz"] * 0.25),
        (-d["pelvis_rx"] * 0.56, y_b + d["torso_len"] * 0.02, z_b),
        (-tail_r0, y_b + d["torso_len"] * 0.03, z_b + d["pelvis_rz"] * 0.25),
        flip_winding=False,
    )
    tail_segs = spec["tail_segments"]
    tail_rings_built = 0
    if tail_segs == 0:
        b.cap_loop_16(tail_ring, (0.0, 1.0, 0.0), dome_depth=d["pelvis_rx"] * 0.16)
    else:
        n_tail_rings = tail_segs * 2
        tail_pts = spec["tail_points"]
        # Start smoothly at tail_points[0] (clamped behind sacrum cap) so short/curved tails match polyline geometry
        t0 = tail_pts[0]
        anchor = (0.0, max(t0[1], y_b + d["torso_len"] * 0.02), t0[2])
        t_poly = [anchor, *tail_pts[1:]]
        samples = _sample_polyline(t_poly, n_tail_rings)
        prev_t = tail_ring
        prev_t_tang = samples[0][1]
        v_t: Vec3 = (1.0, 0.0, 0.0)
        u_t: Vec3 = _vnorm((0.0, -prev_t_tang[2], prev_t_tang[1]), fallback=(0.0, 0.0, 1.0))
        if u_t[2] < 0.0:
            u_t = _vscale(u_t, -1.0)
        for idx, (pos, tang) in enumerate(samples):
            u_t, v_t, prev_t_tang = _transport_frame(u_t, v_t, prev_t_tang, tang)
            tf = (idx + 1) / n_tail_rings
            rad = tail_r0 * (0.95 - 0.52 * tf)
            nxt = _make_ellipse_ring(b, pos, u_t, v_t, rad, rad, 16)
            b.bridge_rings(prev_t, nxt)
            prev_t = nxt
            tail_rings_built += 1
        b.cap_loop_16(prev_t, prev_t_tang, dome_depth=tail_r0 * 0.35)

    return {"neck_rings": 4, "tail_segments": tail_segs, "tail_rings": tail_rings_built}


def _extract_socket_loops(barrel: list[list[int]], r_start: int) -> tuple[list[int], list[int]]:
    """Extract mirrored L/R 16-vertex ventral-lateral socket loops from a 4x4 barrel cutout (`r_start..r_start+4`,
    `j=7..11` left / `j=13..17` right), oriented so `bridge_rings(sock, next_ring)` matches barrel normals."""
    r0, r1, r2, r3, r4 = r_start, r_start + 1, r_start + 2, r_start + 3, r_start + 4
    loop_l_raw = [
        barrel[r0][7], barrel[r0][8], barrel[r0][9], barrel[r0][10], barrel[r0][11],
        barrel[r1][11], barrel[r2][11], barrel[r3][11], barrel[r4][11],
        barrel[r4][10], barrel[r4][9], barrel[r4][8], barrel[r4][7],
        barrel[r3][7], barrel[r2][7], barrel[r1][7],
    ]
    loop_r = [
        barrel[r0][17], barrel[r0][16], barrel[r0][15], barrel[r0][14], barrel[r0][13],
        barrel[r1][13], barrel[r2][13], barrel[r3][13], barrel[r4][13],
        barrel[r4][14], barrel[r4][15], barrel[r4][16], barrel[r4][17],
        barrel[r3][17], barrel[r2][17], barrel[r1][17],
    ]
    loop_l = [loop_l_raw[(16 - k) % 16] for k in range(16)]
    return loop_l, loop_r


def _build_socket_transition(
    b: _QuadMeshBuilder,
    sock: list[int],
    sock_normal: Vec3,
    limb_start: Vec3,
    limb_end: Vec3,
    limb_dir: Vec3,
    u_sock: Vec3,
    v_sock: Vec3,
    u_limb: Vec3,
    v_limb: Vec3,
    r_prox: float,
    r_dist: float,
    t_end: float,
) -> list[int]:
    """Loft 3 smooth, non-intersecting buffer rings from a 4x4 barrel socket (`sock`) into a circular
    limb cross-section at `t_end` along `limb_start -> limb_end` by stepping out along `sock_normal`
    and smoothly parallel-transporting the ring frame into `limb_dir`."""
    sock_pts = [b.verts[vi] for vi in sock]
    sock_ctr = (
        sum(p[0] for p in sock_pts) / 16.0,
        sum(p[1] for p in sock_pts) / 16.0,
        sum(p[2] for p in sock_pts) / 16.0,
    )
    end_ctr = _vlerp(limb_start, limb_end, t_end)
    r_end = r_prox * (1.0 - t_end) + r_dist * t_end

    # Compute exact angular placement of each socket vertex in its own tangent plane (u_sock, v_sock)
    sock_angs = []
    for p in sock_pts:
        rel = _vsub(p, sock_ctr)
        du = rel[0] * u_sock[0] + rel[1] * u_sock[1] + rel[2] * u_sock[2]
        dv = rel[0] * v_sock[0] + rel[1] * v_sock[1] + rel[2] * v_sock[2]
        sock_angs.append(math.atan2(dv, du))
    # Unwrap socket angles monotonically starting from sock_angs[0]
    unwrapped = [sock_angs[0]]
    for a in sock_angs[1:]:
        while a < unwrapped[-1]:
            a += 2.0 * math.pi
        while a - unwrapped[-1] > math.pi:
            a -= 2.0 * math.pi
        unwrapped.append(a)
    base_ang = unwrapped[0]

    # Strictly monotonic quadratic Bezier spine from sock_ctr -> ctrl -> end_ctr (no downward-then-upward reversal)
    ctrl_ctr = _vadd(_vlerp(sock_ctr, end_ctr, 0.48), _vscale(sock_normal, r_prox * 0.72))
    prev = sock
    u_cur, v_cur, t_cur = u_sock, v_sock, sock_normal
    for step_idx, (blend, rmul) in enumerate(((0.36, 1.12), (0.70, 1.02), (1.00, 1.00))):
        step_tang = _vnorm(_vlerp(sock_normal, limb_dir, blend))
        if step_idx == 2:
            u_cur, v_cur, t_cur = u_limb, v_limb, limb_dir
        else:
            u_cur, v_cur, t_cur = _transport_frame(u_cur, v_cur, t_cur, step_tang)

        om = 1.0 - blend
        ctr = _vadd(
            _vadd(_vscale(sock_ctr, om * om), _vscale(ctrl_ctr, 2.0 * om * blend)),
            _vscale(end_ctr, blend * blend),
        )
        rad = r_prox * rmul if step_idx < 2 else r_end
        ring_out = []
        for j in range(16):
            uniform_ang = base_ang + 2.0 * math.pi * j / 16.0
            ang = unwrapped[j] * (1.0 - blend) + uniform_ang * blend
            pt = _vadd(
                ctr,
                _vadd(_vscale(u_cur, math.cos(ang) * rad), _vscale(v_cur, math.sin(ang) * rad * 1.02)),
            )
            ring_out.append(b.add_v(pt))
        b.bridge_rings(prev, ring_out)
        prev = ring_out
    return prev


def _build_forelimbs(b: _QuadMeshBuilder, barrel: list[list[int]], lm: dict[str, Vec3], d: dict[str, float]) -> dict[str, dict]:
    """Build mirrored L/R forelimbs: 3 outward shoulder buffer rings, 3 upper-arm, 3-out/1-in diamond elbow,
    4 axial forearm rings, 3 wrist rings, and smooth 2-stage paw + 4x4 toe cap."""
    sh_l, el_l, wr_l, fp_l, ft_l = lm["shoulder_l"], lm["elbow_l"], lm["wrist_l"], lm["fore_paw_l"], lm["fore_toe_l"]
    sock_l, sock_r = _extract_socket_loops(barrel, r_start=11)

    u_dir_l = _vnorm(_vsub(el_l, sh_l))
    fa_dir_l = _vnorm(_vsub(wr_l, el_l))
    pw_dir_l = _vnorm(_vsub(fp_l, wr_l))
    toe_dir_l = _vnorm(_vsub(ft_l, fp_l))
    mid_pw_l = _vnorm(_vadd(pw_dir_l, toe_dir_l))

    sock_n_l = _vnorm((0.7071, 0.0, -0.7071))
    u_sk_l, v_sk_l, _ = _ring_frame_from_loop(b.verts, sock_l, sock_n_l)
    u_ua_l, v_ua_l, _ = _transport_frame(u_sk_l, v_sk_l, sock_n_l, u_dir_l)
    u_fa_l, v_fa_l, _ = _transport_frame(u_ua_l, v_ua_l, u_dir_l, fa_dir_l)
    u_pw_l, v_pw_l, _ = _transport_frame(u_fa_l, v_fa_l, fa_dir_l, pw_dir_l)
    u_mp_l, v_mp_l, _ = _transport_frame(u_pw_l, v_pw_l, pw_dir_l, mid_pw_l)
    u_to_l, v_to_l, _ = _transport_frame(u_mp_l, v_mp_l, mid_pw_l, toe_dir_l)

    z_sock_min = min(b.verts[vi][2] for vi in sock_l)
    ua_dz = max(1e-4, sh_l[2] - el_l[2])
    t_lim_start = min(0.64, max(0.46, (sh_l[2] - (z_sock_min - d["fore_upper_r"] * 0.65)) / ua_dz))

    meta: dict[str, dict] = {}
    for side, sgn, sock in (("L", +1.0, sock_l), ("R", -1.0, sock_r)):
        S, E, W, FP, FT = (_mirror_x(p, sgn) for p in (sh_l, el_l, wr_l, fp_l, ft_l))
        u_dir = _mirror_x(u_dir_l, sgn)
        sock_n = _mirror_x(sock_n_l, sgn)
        toe_dir = _mirror_x(toe_dir_l, sgn)
        elbow_out = (0.0, 1.0, 0.0)  # posterior olecranon apex (+Y)

        def _mir_frame(u_src: Vec3, v_src: Vec3, s: float = sgn) -> tuple[Vec3, Vec3]:
            return (
                _mirror_x(u_src, s),
                _mirror_x(v_src, s) if s > 0 else _vscale(_mirror_x(v_src, s), -1.0),
            )

        u_sk, v_sk = _mir_frame(u_sk_l, v_sk_l)
        u_ua, v_ua = _mir_frame(u_ua_l, v_ua_l)
        u_fa, v_fa = _mir_frame(u_fa_l, v_fa_l)
        u_pw, v_pw = _mir_frame(u_pw_l, v_pw_l)
        u_mp, v_mp = _mir_frame(u_mp_l, v_mp_l)
        u_to, v_to = _mir_frame(u_to_l, v_to_l)

        prev = _build_socket_transition(
            b, sock, sock_n, S, E, u_dir, u_sk, v_sk, u_ua, v_ua,
            d["fore_upper_r"], d["fore_elbow_r"], t_lim_start,
        )

        # 3 uniform upper-arm rings down to elbow proximal boundary
        for i in range(1, 4):
            t = t_lim_start + (0.82 - t_lim_start) * (i / 3.0)
            rad = d["fore_upper_r"] * (1.0 - t) + d["fore_elbow_r"] * t
            nxt = _make_ellipse_ring(b, _vlerp(S, E, t), u_ua, v_ua, rad, rad * 1.02, 16)
            b.bridge_rings(prev, nxt)
            prev = nxt

        # TRUE 3-outside / 1-inside diamond elbow hinge (posterior +Y olecranon = 3, anterior -Y = 1)
        fa_start = _make_ellipse_ring(b, _vlerp(E, W, 0.14), u_fa, v_fa, d["fore_elbow_r"] * 0.96, d["fore_elbow_r"] * 0.98, 16)
        j_in_el = _find_closest_ring_index(b.verts, prev, _vscale(elbow_out, -1.0))
        el_meta = b.bridge_diamond_hinge_16(
            prev, fa_start, j_in=j_in_el, hinge_center=E, outer_dir=elbow_out,
            outer_bulge=d["fore_elbow_r"] * 0.18, inner_pinch=d["fore_elbow_r"] * 0.14,
        )
        prev = fa_start

        # 4 uniform axial forearm rings
        for i in range(1, 5):
            t = 0.14 + (0.86 - 0.14) * (i / 4.0)
            rad = d["fore_elbow_r"] * (1.0 - t) + d["fore_wrist_r"] * t
            nxt = _make_ellipse_ring(b, _vlerp(E, W, t), u_fa, v_fa, rad, rad * 0.98, 16)
            b.bridge_rings(prev, nxt)
            prev = nxt

        # 3 tight wrist rings + smooth paw/toe extension + 4x4 toe cap
        for i in range(1, 4):
            t = 0.86 + (1.00 - 0.86) * (i / 3.0)
            rad = d["fore_wrist_r"] * (1.0 - 0.04 * (i / 3.0))
            nxt = _make_ellipse_ring(b, _vlerp(E, W, t), u_fa, v_fa, rad, rad * 0.94, 16)
            b.bridge_rings(prev, nxt)
            prev = nxt

        for ctr_p, u_i, v_i, rx_p, ry_p in (
            (_vlerp(W, FP, 0.55), u_pw, v_pw, d["fore_wrist_r"] * 1.02, d["fore_wrist_r"] * 0.92),
            (FP, u_mp, v_mp, d["fore_wrist_r"] * 1.12, d["fore_wrist_r"] * 0.72),
            (_vlerp(FP, FT, 0.78), u_to, v_to, d["fore_wrist_r"] * 1.02, d["fore_wrist_r"] * 0.56),
        ):
            nxt = _make_ellipse_ring(b, ctr_p, u_i, v_i, rx_p, ry_p, 16)
            b.bridge_rings(prev, nxt)
            prev = nxt
        b.cap_loop_16(prev, toe_dir, dome_depth=d["fore_wrist_r"] * 0.35)
        meta[side] = {"shoulder_buffer_rings": 3, "elbow_hinge": el_meta, "forearm_rings": 4, "wrist_rings": 3}
    return meta


def _build_hindlimbs(b: _QuadMeshBuilder, barrel: list[list[int]], spec: dict, d: dict[str, float]) -> dict[str, dict]:
    """Build mirrored L/R hindlimbs supporting both `digitigrade` (stifle + hock diamond hinges)
    and `plantigrade` (stifle diamond hinge + grounded ankle/foot)."""
    lm = spec["landmarks"]
    stance = spec["stance"]
    hip_l, st_l, hk_l, hp_l, ht_l = lm["hip_l"], lm["stifle_l"], lm["hock_l"], lm["hind_paw_l"], lm["hind_toe_l"]
    sock_l, sock_r = _extract_socket_loops(barrel, r_start=2)

    th_dir_l = _vnorm(_vsub(st_l, hip_l))
    sh_dir_l = _vnorm(_vsub(hk_l, st_l))
    mt_dir_l = _vnorm(_vsub(hp_l, hk_l))
    toe_dir_l = _vnorm(_vsub(ht_l, hp_l))
    mid_hk_l = _vnorm(_vadd(sh_dir_l, mt_dir_l))
    mid_pw_l = _vnorm(_vadd(mt_dir_l, toe_dir_l))

    sock_n_l = _vnorm((0.7071, 0.0, -0.7071))
    u_sk_l, v_sk_l, _ = _ring_frame_from_loop(b.verts, sock_l, sock_n_l)
    u_th_l, v_th_l, _ = _transport_frame(u_sk_l, v_sk_l, sock_n_l, th_dir_l)
    u_sh_l, v_sh_l, _ = _transport_frame(u_th_l, v_th_l, th_dir_l, sh_dir_l)
    u_mh_l, v_mh_l, _ = _transport_frame(u_sh_l, v_sh_l, sh_dir_l, mid_hk_l)
    u_mt_l, v_mt_l, _ = _transport_frame(u_mh_l, v_mh_l, mid_hk_l, mt_dir_l)
    u_mp_l, v_mp_l, _ = _transport_frame(u_mt_l, v_mt_l, mt_dir_l, mid_pw_l)
    u_to_l, v_to_l, _ = _transport_frame(u_mp_l, v_mp_l, mid_pw_l, toe_dir_l)

    z_sock_min = min(b.verts[vi][2] for vi in sock_l)
    th_dz = max(1e-4, hip_l[2] - st_l[2])
    t_hip_end = min(0.64, max(0.52, (hip_l[2] - (z_sock_min - d["hind_thigh_r"] * 0.65)) / th_dz))

    meta: dict[str, dict] = {}
    for side, sgn, sock in (("L", +1.0, sock_l), ("R", -1.0, sock_r)):
        H, ST, HK, HP, HT = (_mirror_x(p, sgn) for p in (hip_l, st_l, hk_l, hp_l, ht_l))
        th_dir = _mirror_x(th_dir_l, sgn)
        sock_n = _mirror_x(sock_n_l, sgn)
        toe_dir = _mirror_x(toe_dir_l, sgn)
        stifle_out = (0.0, -1.0, 0.0)  # anterior patella (-Y)
        hock_out = (0.0, 1.0, 0.0)     # posterior calcaneus/hock (+Y)

        def _mir_frame(u_src: Vec3, v_src: Vec3, s: float = sgn) -> tuple[Vec3, Vec3]:
            return (
                _mirror_x(u_src, s),
                _mirror_x(v_src, s) if s > 0 else _vscale(_mirror_x(v_src, s), -1.0),
            )

        u_sk, v_sk = _mir_frame(u_sk_l, v_sk_l)
        u_th, v_th = _mir_frame(u_th_l, v_th_l)
        u_sh, v_sh = _mir_frame(u_sh_l, v_sh_l)
        u_mh, v_mh = _mir_frame(u_mh_l, v_mh_l)
        u_mt, v_mt = _mir_frame(u_mt_l, v_mt_l)
        u_mp, v_mp = _mir_frame(u_mp_l, v_mp_l)
        u_to, v_to = _mir_frame(u_to_l, v_to_l)

        prev = _build_socket_transition(
            b, sock, sock_n, H, ST, th_dir, u_sk, v_sk, u_th, v_th,
            d["hind_thigh_r"], d["hind_stifle_r"], t_hip_end,
        )

        # 3 uniform thigh rings stopping cleanly proximal to the acute stifle bend
        for i in range(1, 4):
            t = t_hip_end + (0.72 - t_hip_end) * (i / 3.0)
            rad = d["hind_thigh_r"] * (1.0 - t) + d["hind_stifle_r"] * t
            nxt = _make_ellipse_ring(b, _vlerp(H, ST, t), u_th, v_th, rad, rad * 1.02, 16)
            b.bridge_rings(prev, nxt)
            prev = nxt

        # TRUE 3-outside / 1-inside diamond STIFLE (knee) hinge (anterior -Y patella = 3, posterior +Y = 1)
        sh_start = _make_ellipse_ring(b, _vlerp(ST, HK, 0.26), u_sh, v_sh, d["hind_stifle_r"] * 0.94, d["hind_stifle_r"] * 0.96, 16)
        j_in_st = _find_closest_ring_index(b.verts, prev, _vscale(stifle_out, -1.0))
        st_meta = b.bridge_diamond_hinge_16(
            prev, sh_start, j_in=j_in_st, hinge_center=ST, outer_dir=stifle_out,
            outer_bulge=d["hind_stifle_r"] * 0.18, inner_pinch=d["hind_stifle_r"] * 0.12,
        )
        prev = sh_start

        # 4 uniform axial shin rings
        for i in range(1, 5):
            t = 0.26 + (0.82 - 0.26) * (i / 4.0)
            rad = d["hind_stifle_r"] * (1.0 - t) + d["hind_hock_r"] * t
            nxt = _make_ellipse_ring(b, _vlerp(ST, HK, t), u_sh, v_sh, rad, rad * 1.02, 16)
            b.bridge_rings(prev, nxt)
            prev = nxt

        hock_meta: dict | None = None
        if stance == "digitigrade":
            # TRUE 3-outside / 1-inside diamond HOCK (ankle/tarsus) hinge (posterior +Y calcaneus = 3, anterior -Y = 1)
            mt_start = _make_ellipse_ring(
                b, _vlerp(HK, HP, 0.16), u_mt, v_mt, d["hind_hock_r"] * 0.94, d["hind_hock_r"] * 0.96, 16
            )
            j_in_hk = _find_closest_ring_index(b.verts, prev, _vscale(hock_out, -1.0))
            hock_meta = b.bridge_diamond_hinge_16(
                prev, mt_start, j_in=j_in_hk, hinge_center=HK, outer_dir=hock_out,
                outer_bulge=d["hind_hock_r"] * 0.20, inner_pinch=d["hind_hock_r"] * 0.14,
            )
            prev = mt_start

            # 3 uniform metatarsal rings down to hind paw
            for i in range(1, 4):
                t = 0.16 + (0.88 - 0.16) * (i / 3.0)
                rad = d["hind_hock_r"] * (1.0 - t) + d["hind_paw_r"] * t
                nxt = _make_ellipse_ring(b, _vlerp(HK, HP, t), u_mt, v_mt, rad, rad * 0.96, 16)
                b.bridge_rings(prev, nxt)
                prev = nxt

            for ctr_p, u_i, v_i, rx_p, ry_p in (
                (HP, u_mp, v_mp, d["hind_paw_r"] * 1.12, d["hind_paw_r"] * 0.72),
                (_vlerp(HP, HT, 0.78), u_to, v_to, d["hind_paw_r"] * 1.02, d["hind_paw_r"] * 0.56),
            ):
                nxt = _make_ellipse_ring(b, ctr_p, u_i, v_i, rx_p, ry_p, 16)
                b.bridge_rings(prev, nxt)
                prev = nxt
        else:
            # Plantigrade: compact 3-ring ankle transition bending smoothly into flat planted foot
            for i in range(1, 3):
                t = 0.84 + (1.00 - 0.84) * (i / 2.0)
                nxt = _make_ellipse_ring(b, _vlerp(ST, HK, t), u_sh, v_sh, d["hind_hock_r"] * 0.96, d["hind_hock_r"] * 0.96, 16)
                b.bridge_rings(prev, nxt)
                prev = nxt
            for ctr_p, u_i, v_i, rx_p, ry_p in (
                (_vlerp(HK, HP, 0.45), u_mh, v_mh, d["hind_hock_r"] * 1.04, d["hind_hock_r"] * 0.84),
                (HP, u_mp, v_mp, d["hind_paw_r"] * 1.14, d["hind_paw_r"] * 0.68),
                (_vlerp(HP, HT, 0.78), u_to, v_to, d["hind_paw_r"] * 1.04, d["hind_paw_r"] * 0.52),
            ):
                nxt = _make_ellipse_ring(b, ctr_p, u_i, v_i, rx_p, ry_p, 16)
                b.bridge_rings(prev, nxt)
                prev = nxt

        b.cap_loop_16(prev, toe_dir, dome_depth=d["hind_paw_r"] * 0.35)
        meta[side] = {
            "hip_buffer_rings": 3,
            "stifle_hinge": st_meta,
            "hock_hinge": hock_meta,
            "shin_rings": 4,
            "stance": stance,
        }
    return meta


def build_quadruped_cage_mesh_data(spec: dict) -> tuple[list[Vec3], list[Quad], dict]:
    """Generate a complete, 100% pure-quad, strictly watertight, bilaterally symmetric quadruped base cage
    from validated `quadruped_*.json` spec."""
    b = _QuadMeshBuilder()
    lm = spec["landmarks"]
    d = _compute_quadruped_dims(spec)
    barrel = _build_barrel(b, lm, d)
    axial_meta = _build_neck_head_and_tail(b, barrel, spec, d)
    fore_meta = _build_forelimbs(b, barrel, lm, d)
    hind_meta = _build_hindlimbs(b, barrel, spec, d)

    if _compute_signed_volume(b.verts, b.quads) < 0.0:
        b.quads = [(a, dd, c, bb) for a, bb, c, dd in b.quads]

    meta = {
        "archetype": "quadruped_9zone_pure_quad",
        "stance": spec["stance"],
        "verts": len(b.verts),
        "quads": len(b.quads),
        **axial_meta,
        "forelimbs": fore_meta,
        "hindlimbs": hind_meta,
    }
    return b.verts, b.quads, meta


def create_quadruped_cage_object(spec: dict, *, name: str = "Quadruped_Body"):
    """Create a Blender mesh object from `build_quadruped_cage_mesh_data` with outward normals."""
    import bmesh
    import bpy

    verts, quads, meta = build_quadruped_cage_mesh_data(spec)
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


def main() -> None:
    check_blender_version()
    import bpy

    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(
        description="BYORig — Stage 4 Parametric Pure-Quad Quadruped Base Cage Builder (digitigrade & plantigrade)"
    )
    ap.add_argument("--landmarks", required=True, help="Quadruped landmarks JSON (e.g. configs/landmarks/quadruped_feline.example.json)")
    ap.add_argument("--out", required=True, help="Output .blend or .glb path")
    ap.add_argument("--name", default="Quadruped_Body", help="Output mesh object name (default: Quadruped_Body)")
    ap.add_argument("--high-poly", default="", help="Optional high-poly .glb/.gltf/.blend target mesh for Shrinkwrap")
    ap.add_argument("--high-mesh", default="", help="Optional mesh name inside --high-poly .blend")
    ap.add_argument("--smooth-iters", type=int, default=3, help="Intermediate Laplacian smooth iters during Shrinkwrap, >= 0 (default: 3)")
    ap.add_argument("--json-out", default="", help="Optional JSON summary report path")
    args = ap.parse_args(argv)

    out_p = Path(args.out)
    if out_p.suffix.lower() not in (".blend", ".glb"):
        raise ValueError(f"--out must end with .blend or .glb, got {out_p.suffix!r}")
    if args.smooth_iters < 0:
        raise ValueError(f"--smooth-iters must be >= 0, got {args.smooth_iters}")

    spec = load_quadruped_spec(args.landmarks)
    bpy.ops.wm.read_factory_settings(use_empty=True)

    high_obj = None
    if args.high_poly:
        hp = Path(args.high_poly)
        if not hp.exists():
            raise FileNotFoundError(f"High-poly target not found: {hp}")
        if hp.suffix.lower() in (".glb", ".gltf"):
            import retopo_bake_core as rbc

            # Align imported .glb target to the exact quadruped cage bounding box (including non-zero Y center!)
            cage_verts, _, _ = build_quadruped_cage_mesh_data(spec)
            xs = [v[0] for v in cage_verts]
            ys = [v[1] for v in cage_verts]
            zs = [v[2] for v in cage_verts]
            cage_max_span = max(max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs))
            cage_cx = 0.5 * (min(xs) + max(xs))
            cage_cy = 0.5 * (min(ys) + max(ys))
            cage_z_min = min(zs)

            high_obj = rbc.load_raw_glb_normalized(
                hp,
                name=f"{args.name}_HighPoly",
                target_h=cage_max_span,
                z_min_target=cage_z_min,
                normalize_by="max",
            )
            high_obj.location.x += cage_cx
            high_obj.location.y += cage_cy
            bpy.ops.object.select_all(action="DESELECT")
            high_obj.select_set(True)
            bpy.context.view_layer.objects.active = high_obj
            bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        else:
            high_obj = _load_high_poly_target(hp, args.high_mesh, spec["landmarks"], args.name)

    cage_obj, meta = create_quadruped_cage_object(spec, name=args.name)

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
    joint_rep = topo_mod.audit_quadruped_joint_topology(verts_world, edges_idx, spec)
    summary = {"mesh": cage_obj.name, "meta": meta, "topology": topo_rep, "joint_audit": joint_rep}
    if args.json_out:
        jp = Path(args.json_out)
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(f"QUADRUPED_CAGE_REPORT_JSON={jp}", flush=True)

    if not topo_rep["is_watertight"] or topo_rep["quad_ratio_pct"] < 100.0 or joint_rep["failures"]:
        print(
            f"Quadruped cage validation FAILED: watertight={topo_rep['is_watertight']} "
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
    print(
        f"[QUAD-CAGE] {cage_obj.name} ({spec['stance']}) | verts={topo_rep['verts']} | quads={topo_rep['faces']} "
        f"| watertight=YES | quad=100.0% | joints=PASS -> {out_p}",
        flush=True,
    )
    print("BYORIG_QUADRUPED_CAGE=OK", flush=True)


if __name__ == "__main__":
    main()
