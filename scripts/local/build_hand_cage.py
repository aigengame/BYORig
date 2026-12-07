#!/usr/bin/env python3
"""BYORig — Stage 4 Parametric Pure-Quad Articulated Hand Cage CLI (`build_hand_cage.py`).

Deterministic, landmark-driven pure-Python quad-mesh generator + Blender 5.2 LTS+ CLI (zero binary `.blend`
templates in Git, zero external Python dependencies) producing a 100% pure-quad, bilaterally symmetric
5-finger articulated hand cage matching `docs/TOPOLOGY_CONTRACT.md` Section 7 & Stage 5's 30 procedural
finger deform bones (`scripts/local/rig_biped_core.py`):

  - Shared SSOT finger bone layout (`audit_topology.compute_biped_finger_layout()`) — exact alignment
    with all 15 `DEF-{thumb,index,middle,ring,pinky}.01..03.L/R` deform bones per hand
  - Exact `16`-vertex open wrist boundary ring (`--wrist-mode open`) matching `build_biped_cage.py --open-wrist`
    vertex-for-vertex for watertight `splice_parts.py --mode weld`, OR watertight tapered forearm stub
    (`--wrist-mode closed-stub`) for `splice_parts.py --mode tuck-stub` inside bracers/cuffs
  - Pure-quad palm expansion (`16 -> 20 -> 24 -> 28`) with 1-quad-wide (`1x2`) inter-finger web bridges
    (0 shared finger corners), `2x2` palmar-radial thumb CMC pocket + 3 monotonic CMC collar rings,
    8-vertex finger tubes, TRUE 3-outside/1-inside pure-quad diamond hinges (`_bridge_diamond_hinge_8`)
    at every MCP, PIP & DIP joint of fingers 2-5 and thumb MCP & IP (aligned `0.0` deg to Stage 5 bone
    flexion roll), and `2x2` pure-quad fingertip domes (`_cap_loop_8`).

Pure-Python builder (`build_hand_cage_mesh_data`) runs without `bpy` for headless CI unit testing.
"""
from __future__ import annotations

import argparse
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
    _vcross,
    _vdot,
    _vlen,
    _vnorm,
    _vsub,
    check_blender_version,
    compute_biped_finger_layout,
)
from build_biped_cage import (  # noqa: E402
    Quad,
    _load_high_poly_target,
    _QuadMeshBuilder,
    _vadd,
    _vlerp,
    _vscale,
    get_biped_wrist_ring_points,
    load_biped_landmarks,
)

_OCTAGON_OFFSETS: tuple[tuple[float, float], ...] = (
    (+0.72, -0.72),
    (+1.00,  0.00),
    (+0.72, +0.72),
    ( 0.00, +1.00),
    (-0.72, +0.72),
    (-1.00,  0.00),
    (-0.72, -0.72),
    ( 0.00, -1.00),
)


def _cap_loop_8(b: _QuadMeshBuilder, loop: list[int], outward_dir: Vec3, dome_depth: float) -> None:
    """Close an 8-vertex finger loop with an exact 2x2 pure-quad dome (4 quads, 0 triangles, valence-4 tip)."""
    if len(loop) != 8:
        raise ValueError(f"_cap_loop_8 requires 8 vertices, got {len(loop)}")
    out_n = _vnorm(outward_dir)
    pts = [b.verts[vi] for vi in loop]
    ctr = (
        sum(p[0] for p in pts) / 8.0,
        sum(p[1] for p in pts) / 8.0,
        sum(p[2] for p in pts) / 8.0,
    )
    vc = b.add_v(_vadd(ctr, _vscale(out_n, dome_depth)))
    v0, v1, v2, v3, v4, v5, v6, v7 = loop
    b.add_q(v0, v1, vc, v7)
    b.add_q(v1, v2, v3, vc)
    b.add_q(vc, v3, v4, v5)
    b.add_q(v7, vc, v5, v6)


def _bridge_diamond_hinge_8(
    b: _QuadMeshBuilder,
    prox_ring: list[int],
    dist_ring: list[int],
    j_in: int,
    hinge_center: Vec3,
    outer_dir: Vec3,
    outer_bulge: float,
    inner_pinch: float,
) -> dict:
    """Bridge two 8-vertex finger rings across a knuckle/PIP/DIP hinge using a TRUE 3-outside / 1-inside
    pure-quad diamond reduction (26 pure quads, 0 triangles):
      - Inner palmar crease arc (`k in {7, 0, 1}`): 1 intermediate ring `M` (2 axial edges)
      - Outer dorsal extension arc (`k in {2..6}`): 3 intermediate rings `R1, R2, R3` (4 axial edges)
      - Lateral neutral transitions (`k=1->2` & `k=6->7`): symmetric convex diamond kite quads
    """
    if len(prox_ring) != 8 or len(dist_ring) != 8:
        raise ValueError("_bridge_diamond_hinge_8 requires 8-vertex proximal and distal rings.")
    out_n = _vnorm(outer_dir)
    P = [prox_ring[(j_in + k) % 8] for k in range(8)]
    D = [dist_ring[(j_in + k) % 8] for k in range(8)]

    M: dict[int, int] = {}
    for k in (7, 0, 1):
        mid = _vlerp(b.verts[P[k]], b.verts[D[k]], 0.5)
        crease_w = 1.0 if k == 0 else 0.35
        to_ctr = _vnorm(_vsub(hinge_center, mid), fallback=out_n)
        M[k] = b.add_v(_vadd(mid, _vscale(to_ctr, inner_pinch * crease_w)))

    R1: dict[int, int] = {}
    R2: dict[int, int] = {}
    R3: dict[int, int] = {}
    r2_base: dict[int, Vec3] = {}
    for k in range(2, 7):
        p0 = b.verts[P[k]]
        p1 = b.verts[D[k]]
        ang = abs(k - 4) * (2.0 * math.pi / 8.0)
        apex_w = max(0.0, math.cos(ang))
        R1[k] = b.add_v(_vadd(_vlerp(p0, p1, 0.25), _vscale(out_n, outer_bulge * 0.55 * apex_w)))
        r2_base[k] = _vadd(_vlerp(p0, p1, 0.50), _vscale(out_n, outer_bulge * 1.00 * apex_w))
        R3[k] = b.add_v(_vadd(_vlerp(p0, p1, 0.75), _vscale(out_n, outer_bulge * 0.55 * apex_w)))

    # Slight lateral relaxation on kite tips so kite quads remain strictly convex (< 150 deg)
    for k in range(2, 7):
        pt = r2_base[k]
        if k == 2:
            pt = _vlerp(r2_base[2], r2_base[3], 0.22)
        elif k == 6:
            pt = _vlerp(r2_base[6], r2_base[5], 0.22)
        R2[k] = b.add_v(pt)

    # Inner palmar crease quads (4 quads)
    for k in (7, 0):
        kn = (k + 1) % 8
        b.add_q(P[k], P[kn], M[kn], M[k])
        b.add_q(M[k], M[kn], D[kn], D[k])

    # Outer dorsal extension quads (4 cols x 4 rows = 16 quads)
    for k in range(2, 6):
        kn = k + 1
        b.add_q(P[k], P[kn], R1[kn], R1[k])
        b.add_q(R1[k], R1[kn], R2[kn], R2[k])
        b.add_q(R2[k], R2[kn], R3[kn], R3[k])
        b.add_q(R3[k], R3[kn], D[kn], D[k])

    # Symmetric lateral pure-quad diamond kites (6 quads)
    b.add_q(P[1], P[2], R1[2], M[1])
    b.add_q(M[1], R1[2], R2[2], R3[2])
    b.add_q(M[1], R3[2], D[2], D[1])

    b.add_q(P[6], P[7], M[7], R1[6])
    b.add_q(R1[6], M[7], R3[6], R2[6])
    b.add_q(R3[6], M[7], D[7], D[6])

    return {"outer_rings": 3, "inner_rings": 1, "quads": 26}


def _make_palm_ring(
    b: _QuadMeshBuilder,
    center: Vec3,
    lat: Vec3,
    palm_up: Vec3,
    half_w: float,
    half_t: float,
    d_segs: int,
    *,
    arch: float = 0.0,
    omit_palmar_radial: bool = False,
) -> list[int | None]:
    """Create a `(2*d_segs + 4)`-vertex rounded rectangular palm cross-section ring oriented so
    `bridge_rings(prev, nxt)` along `+fwd` produces strictly outward normals:
      - `0..d_segs`: dorsal arc (`+lat`, ulnar `-palm_up` -> radial `+palm_up`)
      - `d_segs+1`: radial mid (`+palm_up`, `lat = 0`)
      - `d_segs+2 .. 2*d_segs+2`: palmar arc (`-lat`, radial `+palm_up` -> ulnar `-palm_up`)
      - `2*d_segs+3`: ulnar mid (`-palm_up`, `lat = 0`)
    """
    ring: list[int | None] = []
    # Dorsal arc: u in [-1, +1] along palm_up (ulnar -> radial)
    for i in range(d_segs + 1):
        u = -1.0 + 2.0 * (i / d_segs)
        # Gentle superellipse rounding at radial/ulnar corners + anatomical dorsal arch
        t_lat = half_t * math.sqrt(max(0.42, 1.0 - 0.50 * (u * u))) + arch * (1.0 - u * u)
        pt = _vadd(center, _vadd(_vscale(palm_up, u * half_w), _vscale(lat, t_lat)))
        ring.append(b.add_v(pt))

    # Radial mid vertex (index d_segs + 1)
    ring.append(b.add_v(_vadd(center, _vscale(palm_up, half_w * 1.04))))

    # Palmar arc: u in [+1, -1] along palm_up (radial -> ulnar)
    for i in range(d_segs + 1):
        if omit_palmar_radial and i == 0:
            ring.append(None)
            continue
        u = 1.0 - 2.0 * (i / d_segs)
        t_lat = -half_t * math.sqrt(max(0.42, 1.0 - 0.50 * (u * u))) + arch * 0.45 * (1.0 - u * u)
        pt = _vadd(center, _vadd(_vscale(palm_up, u * half_w), _vscale(lat, t_lat)))
        ring.append(b.add_v(pt))

    # Ulnar mid vertex (index 2*d_segs + 3)
    ring.append(b.add_v(_vadd(center, _vscale(palm_up, -half_w * 1.04))))
    return ring


def _bridge_palm_expand_4(
    b: _QuadMeshBuilder,
    r_prev: list[int | None],
    r_next: list[int | None],
    d_prev: int,
    *,
    omit_thenar_window: bool = False,
) -> None:
    """Bridge a `(2*d_prev + 4)` palm ring to a `(2*(d_prev+2) + 4)` palm ring in 100% pure quads
    via one symmetric `1 -> 3` split on the dorsal centerline and one on the palmar centerline."""
    d_next = d_prev + 2
    n_prev = 2 * d_prev + 4
    n_next = 2 * d_next + 4
    if len(r_prev) != n_prev or len(r_next) != n_next:
        raise ValueError(f"Palm ring size mismatch: {len(r_prev)} vs {len(r_next)}")

    def _emit_split_1_to_3(a: int, v2: int, c0: int, c1: int, c2: int, c3: int) -> None:
        m1 = b.add_v(_vlerp(_vlerp(b.verts[a], b.verts[v2], 0.34), b.verts[c1], 0.46))
        m2 = b.add_v(_vlerp(_vlerp(b.verts[a], b.verts[v2], 0.66), b.verts[c2], 0.46))
        b.add_q(a, v2, m2, m1)
        b.add_q(a, m1, c1, c0)
        b.add_q(m1, m2, c2, c1)
        b.add_q(m2, v2, c3, c2)

    split_d = d_prev // 2
    split_p = (d_prev + 2) + (d_prev // 2)
    # Palmar-radial thenar window edges: mid-radial -> palmar-radial -> palmar-1
    thenar_edges = {d_prev + 1, d_prev + 2}

    j_next = 0
    for j_prev in range(n_prev):
        a = r_prev[j_prev]
        v2 = r_prev[(j_prev + 1) % n_prev]
        if j_prev in (split_d, split_p):
            c0 = r_next[j_next % n_next]
            c1 = r_next[(j_next + 1) % n_next]
            c2 = r_next[(j_next + 2) % n_next]
            c3 = r_next[(j_next + 3) % n_next]
            if a is None or v2 is None or c0 is None or c1 is None or c2 is None or c3 is None:
                raise RuntimeError("Unexpected omitted vertex in palm 1->3 split edge")
            _emit_split_1_to_3(a, v2, c0, c1, c2, c3)
            j_next += 3
        else:
            c0 = r_next[j_next % n_next]
            c1 = r_next[(j_next + 1) % n_next]
            if not (omit_thenar_window and j_prev in thenar_edges):
                if a is None or v2 is None or c0 is None or c1 is None:
                    raise RuntimeError("Unexpected omitted vertex in bridged palm quad")
                b.add_q(a, v2, c1, c0)
            j_next += 1


def _make_finger_ring_8(
    b: _QuadMeshBuilder,
    center: Vec3,
    lat: Vec3,
    palm_up: Vec3,
    r_lat: float,
    r_up: float,
) -> list[int]:
    """Create an 8-vertex finger cross-section ring aligned to match the distal 2x2 finger bay winding:
      - `0`: dorsal-ulnar  (`+lat, -palm_up`)
      - `1`: dorsal-mid    (`+lat,  0`)
      - `2`: dorsal-radial (`+lat, +palm_up`)
      - `3`: radial-mid    (` 0,   +palm_up`)
      - `4`: palmar-radial (`-lat, +palm_up`)
      - `5`: palmar-mid    (`-lat,  0`)
      - `6`: palmar-ulnar  (`-lat, -palm_up`)
      - `7`: ulnar-mid     (` 0,   -palm_up`)
    """
    return [
        b.add_v(_vadd(center, _vadd(_vscale(lat, ol * r_lat), _vscale(palm_up, ou * r_up))))
        for ol, ou in _OCTAGON_OFFSETS
    ]


def _build_single_finger(
    b: _QuadMeshBuilder,
    sock_8: list[int],
    b1: dict,
    b2: dict,
    b3: dict,
    lat_ax: Vec3,
    up_ax: Vec3,
    base_radius: float,
    *,
    is_thumb: bool = False,
) -> dict:
    """Grow a 3-phalanx 8-vertex pure-quad finger with TRUE 3-out/1-in diamond hinges at MCP, PIP & DIP
    (or radial CMC collar + diamond MCP & IP for thumb) + 2x2 fingertip dome."""
    h1, t1 = b1["head"], b1["tail"]
    h2, t2 = b2["head"], b2["tail"]
    h3, t3 = b3["head"], b3["tail"]
    f_dir = b1["dir"]
    dorsal_out = _vnorm(lat_ax)

    # Finger inner palmar crease index is k=5 (palmar-mid) in _make_finger_ring_8
    j_in = 5
    r1 = base_radius
    r2 = base_radius * 0.90
    r3 = base_radius * 0.80
    r_tip = base_radius * 0.64

    prev = sock_8
    mcp_meta = None
    if is_thumb:
        sock_pts = [b.verts[vi] for vi in sock_8]
        # First full thumb ring sits cleanly distal to palm_2 (t=0.72 along thumb.01)
        p_exit = _vlerp(h1, t1, 0.72)
        tgt_r0 = [
            _vadd(
                p_exit,
                _vadd(_vscale(lat_ax, ol * r1 * 1.02), _vscale(up_ax, ou * r1 * 1.02)),
            )
            for ol, ou in _OCTAGON_OFFSETS
        ]
        # Match cyclic phase of sock_8 to tgt_r0 (preserving outward winding of sock_8!)
        best_sh = min(
            range(8),
            key=lambda sh: sum(_vlen(_vsub(sock_pts[(j + sh) % 8], tgt_r0[j])) for j in range(8)),
        )
        prev = [sock_8[(j + best_sh) % 8] for j in range(8)]
        prev_pts = [b.verts[vi] for vi in prev]
        # 3 strictly monotonic linear-loft CMC collar rings from sock_8 -> tgt_r0 (< 0.35 axial span, 0 BVH overlaps)
        for blend in (0.34, 0.68, 1.00):
            ring_buf = [b.add_v(_vlerp(prev_pts[j], tgt_r0[j], blend)) for j in range(8)]
            b.bridge_rings(prev, ring_buf)
            prev = ring_buf
        # Proximal phalanx (.01) ring just before MCP diamond hinge
        nxt = _make_finger_ring_8(b, _vlerp(h1, t1, 0.88), lat_ax, up_ax, r1 * 0.94, r1 * 0.98)
        b.bridge_rings(prev, nxt)
        prev = nxt
    else:
        # TRUE 3-outside / 1-inside diamond MCP knuckle hinge at h1 + 2 uniform proximal phalanx (.01) rings
        mcp_dist = _make_finger_ring_8(b, _vlerp(h1, t1, 0.24), lat_ax, up_ax, r1 * 1.02, r1 * 0.98)
        mcp_meta = _bridge_diamond_hinge_8(
            b, prev, mcp_dist, j_in=j_in, hinge_center=h1, outer_dir=dorsal_out,
            outer_bulge=r1 * 0.14, inner_pinch=r1 * 0.08,
        )
        prev = mcp_dist
        for frac, r_mul in ((0.54, 0.98), (0.82, 0.95)):
            rad = r1 * r_mul
            nxt = _make_finger_ring_8(b, _vlerp(h1, t1, frac), lat_ax, up_ax, rad, rad * 0.96)
            b.bridge_rings(prev, nxt)
            prev = nxt

    # TRUE 3-outside / 1-inside diamond PIP (or thumb MCP) hinge at t1 == h2
    pip_dist = _make_finger_ring_8(b, _vlerp(h2, t2, 0.18), lat_ax, up_ax, r2, r2 * 0.96)
    pip_meta = _bridge_diamond_hinge_8(
        b, prev, pip_dist, j_in=j_in, hinge_center=h2, outer_dir=dorsal_out,
        outer_bulge=r2 * 0.16, inner_pinch=r2 * 0.12,
    )
    prev = pip_dist

    # 2 uniform middle phalanx (.02) rings
    for frac in (0.52, 0.82):
        rad = r2 * (1.0 - 0.08 * frac)
        nxt = _make_finger_ring_8(b, _vlerp(h2, t2, frac), lat_ax, up_ax, rad, rad * 0.96)
        b.bridge_rings(prev, nxt)
        prev = nxt

    # TRUE 3-outside / 1-inside diamond DIP (or thumb IP) hinge at t2 == h3
    dip_dist = _make_finger_ring_8(b, _vlerp(h3, t3, 0.18), lat_ax, up_ax, r3, r3 * 0.96)
    dip_meta = _bridge_diamond_hinge_8(
        b, prev, dip_dist, j_in=j_in, hinge_center=h3, outer_dir=dorsal_out,
        outer_bulge=r3 * 0.15, inner_pinch=r3 * 0.10,
    )
    prev = dip_dist

    # 2 uniform distal phalanx (.03) rings + 2x2 fingertip dome cap
    for frac, rad in ((0.56, r3 * 0.92), (0.90, r_tip)):
        nxt = _make_finger_ring_8(b, _vlerp(h3, t3, frac), lat_ax, up_ax, rad, rad * 0.96)
        b.bridge_rings(prev, nxt)
        prev = nxt
    _cap_loop_8(b, prev, f_dir, dome_depth=r_tip * 0.55)
    return {"mcp_hinge": mcp_meta, "pip_hinge": pip_meta, "dip_hinge": dip_meta, "rings_per_phalanx": 2}


def _build_left_hand_mesh(
    landmarks: dict[str, Vec3],
    *,
    hand_scale: float = 1.0,
    wrist_mode: str = "open",
) -> tuple[list[Vec3], list[Quad], dict]:
    """Build the canonical Left (+X) 100% pure-quad 5-finger articulated hand aligned to `rig_biped_core.py`."""
    layout = compute_biped_finger_layout(
        landmarks["wrist_l"], landmarks["elbow_l"], hand_scale=hand_scale, sides=("L",)
    )
    fr = layout["frames"]["L"]
    W, fwd, lat, palm_up = fr["wrist"], fr["fwd"], fr["lat"], fr["palm_up"]
    bones = layout["bones"]

    # Retrieve exact 16-vert wrist seam coordinates from build_biped_cage.py for 0.00 mm weld parity
    biped_wrist_pts, biped_wrist_r = get_biped_wrist_ring_points(landmarks, side="L")

    b = _QuadMeshBuilder()

    # Palm longitudinal stations along +fwd (from W=0.00 to knuckle wall just proximal to MCP heads)
    # Keep proximal palm width compact so radial-palmar thumb.01 emerges strictly exterior to the palm
    p_wrist_w = min(max(biped_wrist_r * 0.86, 0.023 * hand_scale), 0.027 * hand_scale)
    p_wrist_t = min(max(biped_wrist_r * 0.72, 0.017 * hand_scale), 0.021 * hand_scale)
    palm_w_knuckle = 0.035 * hand_scale
    palm_t_knuckle = 0.0125 * hand_scale
    knuckle_fwd = 0.076 * hand_scale

    # Reference palm-root ring (16 verts) slightly distal to W for smooth collar transition
    palm_root_ctr = _vadd(W, _vscale(fwd, 0.015 * hand_scale))
    palm_root = _make_palm_ring(
        b, palm_root_ctr, lat, palm_up, p_wrist_w, p_wrist_t * 0.84, d_segs=6, arch=0.002 * hand_scale
    )

    # Align biped's exact 16 wrist vertices (both direction and cyclic phase) to palm_root with minimum twist
    pr_pts = [b.verts[vi] for vi in palm_root]
    best_cost = float("inf")
    best_ordered = biped_wrist_pts
    for cand_pts in (biped_wrist_pts, list(reversed(biped_wrist_pts))):
        for sh in range(16):
            shifted = [cand_pts[(j + sh) % 16] for j in range(16)]
            cost = sum(_vlen(_vsub(shifted[j], pr_pts[j])) for j in range(16))
            if cost < best_cost:
                best_cost = cost
                best_ordered = shifted

    wrist_seam = [b.add_v(pt) for pt in best_ordered]
    b.bridge_rings(wrist_seam, palm_root)

    # Optional closed forearm stub (Strategy A: conceal inside hollow bracer/cuff)
    if wrist_mode == "closed-stub":
        stub_r1 = [
            b.add_v(_vadd(_vlerp(W, best_ordered[j], 0.92), _vscale(fwd, -0.022 * hand_scale)))
            for j in range(16)
        ]
        stub_r2 = [
            b.add_v(_vadd(_vlerp(W, best_ordered[j], 0.82), _vscale(fwd, -0.044 * hand_scale)))
            for j in range(16)
        ]
        # Reverse order so outward normal points proximally (-fwd) matching wrist_seam
        ws_rev = [wrist_seam[(16 - k) % 16] for k in range(16)]
        s1_rev = [stub_r1[(16 - k) % 16] for k in range(16)]
        s2_rev = [stub_r2[(16 - k) % 16] for k in range(16)]
        b.bridge_rings(ws_rev, s1_rev)
        b.bridge_rings(s1_rev, s2_rev)
        b.cap_loop_16(s2_rev, _vscale(fwd, -1.0), dome_depth=0.008 * hand_scale)

    # Palm expansion: 16 (palm_root, 0.015) -> 20 (palm_1, 0.028) -> 24 (palm_2, 0.044) -> 28 (knuckle, 0.076)
    palm_1_ctr = _vadd(W, _vadd(_vscale(fwd, 0.028 * hand_scale), _vscale(lat, -0.002 * hand_scale)))
    palm_1 = _make_palm_ring(
        b, palm_1_ctr, lat, palm_up, p_wrist_w * 1.02, p_wrist_t * 0.72, d_segs=8,
        arch=0.003 * hand_scale, omit_palmar_radial=True,
    )
    palm_2_ctr = _vadd(W, _vadd(_vscale(fwd, 0.044 * hand_scale), _vscale(lat, +0.001 * hand_scale)))
    palm_2 = _make_palm_ring(
        b, palm_2_ctr, lat, palm_up, palm_w_knuckle * 0.86, palm_t_knuckle * 1.04, d_segs=10,
        arch=0.003 * hand_scale,
    )
    palm_3_ctr = _vadd(W, _vadd(_vscale(fwd, 0.060 * hand_scale), _vscale(lat, +0.001 * hand_scale)))
    palm_3 = _make_palm_ring(
        b, palm_3_ctr, lat, palm_up, palm_w_knuckle * 0.92, palm_t_knuckle * 0.98, d_segs=12,
        arch=0.0028 * hand_scale,
    )
    knuckle_ctr = _vadd(W, _vadd(_vscale(fwd, knuckle_fwd), _vscale(lat, -0.0015 * hand_scale)))
    knuckle = _make_palm_ring(
        b, knuckle_ctr, lat, palm_up, palm_w_knuckle, palm_t_knuckle, d_segs=12,
        arch=0.0025 * hand_scale,
    )

    # Omit palmar-radial thenar window quads on palm_root -> palm_1 -> palm_2 (exact 2x2 / 8-vert thumb CMC socket!)
    _bridge_palm_expand_4(b, palm_root, palm_1, d_prev=6, omit_thenar_window=True)
    _bridge_palm_expand_4(b, palm_1, palm_2, d_prev=8, omit_thenar_window=True)
    _bridge_palm_expand_4(b, palm_2, palm_3, d_prev=10, omit_thenar_window=False)
    b.bridge_rings(palm_3, knuckle)

    # Extract exact 8-vertex palmar-radial thumb CMC cutout loop with outward winding
    # On palm_root (d=6): indices 7 (mid-rad), 8 (pal-rad), 9 (pal-1)
    # On palm_1    (d=8): corners 9 (mid-rad), 11 (pal-1) (index 10 pal-rad omitted!)
    # On palm_2    (d=10): indices 11 (mid-rad), 12 (pal-rad), 13 (pal-1)
    thumb_sock_raw = [
        palm_root[7], palm_root[8], palm_root[9],
        palm_1[11], palm_2[13], palm_2[12], palm_2[11], palm_1[9],
    ]
    thumb_sock = [vi for vi in thumb_sock_raw if vi is not None]
    if len(thumb_sock) != 8:
        raise RuntimeError(f"Expected 8 vertices in thumb CMC socket, got {len(thumb_sock)}")

    # Distal Knuckle Wall (`12 x 2` grid bounded by 28-vert knuckle ring):
    # top[0..12] = knuckle[0..12] (ulnar -> radial), bot[0..12] = knuckle[26..14] (ulnar -> radial)
    # Bays: pinky (0..2), web (2..3), ring (3..5), web (5..6), middle (6..8), web (8..9), index (9..11), radial_margin (11..12)
    knuckle_solid = [vi for vi in knuckle if vi is not None]
    palm_3_solid = [vi for vi in palm_3 if vi is not None]
    if len(knuckle_solid) != 28 or len(palm_3_solid) != 28:
        raise RuntimeError("Expected 28 solid vertices on palm_3 and knuckle rings")
    top = [knuckle_solid[i] for i in range(13)]
    bot = [knuckle_solid[26 - i] for i in range(13)]
    mid: list[int | None] = [None] * 13
    mid[0] = knuckle_solid[27]   # ulnar mid
    mid[12] = knuckle_solid[13]  # radial mid
    # Interior web/bay-boundary mid vertices (omit bay centers 1, 4, 7, 10 -> 0 loose verts!)
    for col in (2, 3, 5, 6, 8, 9, 11):
        p_t = b.verts[top[col]]
        p_b = b.verts[bot[col]]
        p_m = _vadd(_vlerp(p_t, p_b, 0.5), _vscale(fwd, 0.0035 * hand_scale))
        mid[col] = b.add_v(p_m)

    # Close the 4 solid columns (3 inter-finger webs + radial index margin) with 8 pure quads
    for web_c in (2, 5, 8, 11):
        m_c, m_n = mid[web_c], mid[web_c + 1]
        if m_c is None or m_n is None:
            raise RuntimeError(f"Missing web mid vertex at column {web_c}")
        b.add_q(top[web_c], top[web_c + 1], m_n, m_c)
        b.add_q(m_c, m_n, bot[web_c + 1], bot[web_c])

    # Grow all 4 planar fingers (pinky, ring, middle, index) from their exact 8-vertex sockets
    finger_meta: dict[str, dict] = {}
    finger_bays = (
        ("pinky",  0, 0.0062 * hand_scale),
        ("ring",   3, 0.0070 * hand_scale),
        ("middle", 6, 0.0074 * hand_scale),
        ("index",  9, 0.0070 * hand_scale),
    )
    for fn, c0, f_rad in finger_bays:
        m_r, m_l = mid[c0 + 2], mid[c0]
        if m_r is None or m_l is None:
            raise RuntimeError(f"Missing finger socket mid vertex for {fn}")
        sock_8 = [
            top[c0], top[c0 + 1], top[c0 + 2],
            m_r,
            bot[c0 + 2], bot[c0 + 1], bot[c0],
            m_l,
        ]
        finger_meta[fn] = _build_single_finger(
            b,
            sock_8,
            bones[f"DEF-{fn}.01.L"],
            bones[f"DEF-{fn}.02.L"],
            bones[f"DEF-{fn}.03.L"],
            lat,
            palm_up,
            f_rad,
            is_thumb=False,
        )

    # Grow thumb from its radial-palmar 8-vertex CMC socket aligned 0.0 deg to Stage 5 DEF-thumb roll axis
    tb1 = bones["DEF-thumb.01.L"]
    t_dir = tb1["dir"]
    z_raw = tb1["z_axis"]
    z_perp = _vnorm(_vsub(z_raw, _vscale(t_dir, _vdot(z_raw, t_dir))), fallback=palm_up)
    # 1-inside crease (j_in=5, -t_lat) aligns with bone local +Z (z_perp); 3-outside dorsal bulge aligns with -z_perp
    t_lat = _vscale(z_perp, -1.0)
    t_up = _vnorm(_vcross(t_dir, t_lat), fallback=palm_up)
    finger_meta["thumb"] = _build_single_finger(
        b,
        thumb_sock,
        tb1,
        bones["DEF-thumb.02.L"],
        bones["DEF-thumb.03.L"],
        t_lat,
        t_up,
        0.0082 * hand_scale,
        is_thumb=True,
    )

    meta = {
        "wrist_mode": wrist_mode,
        "wrist_ring_verts": 16,
        "fingers": finger_meta,
    }
    return b.verts, b.quads, meta


def build_hand_cage_mesh_data(
    landmarks: dict[str, Vec3],
    *,
    hand_scale: float = 1.0,
    side: str = "both",
    wrist_mode: str = "open",
) -> tuple[list[Vec3], list[Quad], dict]:
    """Generate a deterministic, 100% pure-quad, bilaterally symmetric 5-finger articulated hand cage
    aligned with Stage 5's 30 procedural finger deform bones and `build_biped_cage.py`'s 16-vert wrist."""
    if side not in ("both", "L", "R"):
        raise ValueError(f"side must be 'both', 'L', or 'R', got {side!r}")
    if wrist_mode not in ("open", "closed-stub"):
        raise ValueError(f"wrist_mode must be 'open' or 'closed-stub', got {wrist_mode!r}")

    lv, lq, lmeta = _build_left_hand_mesh(landmarks, hand_scale=hand_scale, wrist_mode=wrist_mode)
    verts: list[Vec3] = []
    quads: list[Quad] = []
    sides_meta: dict[str, dict] = {}

    if side in ("both", "L"):
        off = len(verts)
        verts.extend(lv)
        quads.extend((a + off, v2 + off, c + off, d + off) for a, v2, c, d in lq)
        sides_meta["L"] = lmeta

    if side in ("both", "R"):
        off = len(verts)
        verts.extend((-x, y, z) for x, y, z in lv)
        # Reverse winding on mirrored X hand to preserve outward normals & 0 flipped edges
        quads.extend((a + off, d + off, c + off, v2 + off) for a, v2, c, d in lq)
        sides_meta["R"] = lmeta

    meta = {
        "archetype": "biped_articulated_hand_pure_quad",
        "side": side,
        "wrist_mode": wrist_mode,
        "hand_scale": float(hand_scale),
        "verts": len(verts),
        "quads": len(quads),
        "hands": sides_meta,
    }
    return verts, quads, meta


def create_hand_cage_object(
    landmarks: dict[str, Vec3],
    *,
    name: str = "Character_Hands",
    hand_scale: float = 1.0,
    side: str = "both",
    wrist_mode: str = "open",
):
    """Create a Blender mesh object from `build_hand_cage_mesh_data` with consistent outward normals."""
    import bmesh
    import bpy

    verts, quads, meta = build_hand_cage_mesh_data(
        landmarks, hand_scale=hand_scale, side=side, wrist_mode=wrist_mode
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


def main() -> None:
    check_blender_version()
    import bpy

    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(
        description="BYORig — Stage 4 Parametric Pure-Quad Articulated Hand Cage Builder (15 finger bones/hand)"
    )
    ap.add_argument("--landmarks", required=True, help="Biped landmarks JSON (configs/landmarks/biped_*.json)")
    ap.add_argument("--out", required=True, help="Output .blend or .glb path")
    ap.add_argument("--name", default="Character_Hands", help="Output mesh object name (default: Character_Hands)")
    ap.add_argument("--side", choices=("both", "L", "R"), default="both", help="Which hand(s) to generate (default: both)")
    ap.add_argument(
        "--wrist-mode",
        choices=("open", "closed-stub"),
        default="open",
        help="'open' (exact 16-vert weld loop matching build_biped_cage --open-wrist) or 'closed-stub' (watertight tuck stub)",
    )
    ap.add_argument("--hand-scale", type=float, default=None, help="Optional hand scale override (defaults to landmarks JSON hand_scale or 1.0; recommended 0.7-1.5)")
    ap.add_argument("--high-poly", default="", help="Optional high-poly .glb/.gltf/.blend target mesh for Shrinkwrap")
    ap.add_argument("--high-mesh", default="", help="Optional mesh name inside --high-poly .blend")
    ap.add_argument("--smooth-iters", type=int, default=2, help="Intermediate Laplacian smooth iters during Shrinkwrap, >= 0 (default: 2)")
    ap.add_argument("--json-out", default="", help="Optional JSON summary report path")
    args = ap.parse_args(argv)

    out_p = Path(args.out)
    if out_p.suffix.lower() not in (".blend", ".glb"):
        raise ValueError(f"--out must end with .blend or .glb, got {out_p.suffix!r}")
    if args.smooth_iters < 0:
        raise ValueError(f"--smooth-iters must be >= 0, got {args.smooth_iters}")

    raw_lm = json.loads(Path(args.landmarks).read_text(encoding="utf-8"))
    if isinstance(raw_lm, dict) and raw_lm.get("archetype") == "quadruped":
        raise ValueError("build_hand_cage.py requires a biped landmarks JSON, got archetype='quadruped'")
    landmarks = load_biped_landmarks(args.landmarks)
    if args.hand_scale is not None:
        hand_scale = float(args.hand_scale)
    else:
        raw_hs = raw_lm.get("hand_scale") if isinstance(raw_lm, dict) else None
        if isinstance(raw_hs, bool):
            raise ValueError(f"hand_scale must be a number, got bool {raw_hs!r}")
        hand_scale = 1.0 if raw_hs is None else float(raw_hs)

    bpy.ops.wm.read_factory_settings(use_empty=True)

    def _bbox_stats(pts: list[Vec3]) -> tuple[Vec3, Vec3, float]:
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        zs = [p[2] for p in pts]
        spans = (max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs))
        ctr = (0.5 * (min(xs) + max(xs)), 0.5 * (min(ys) + max(ys)), 0.5 * (min(zs) + max(zs)))
        return ctr, spans, max(spans)

    def _align_mesh_to_ref(obj, ref_pts: list[Vec3]) -> None:
        from mathutils import Vector

        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        pts = [tuple(obj.matrix_world @ v.co) for v in obj.data.vertices]
        cur_ctr, _, cur_max = _bbox_stats(pts)
        ref_ctr, _, ref_max = _bbox_stats(ref_pts)
        scale_f = ref_max / max(cur_max, 1e-6)
        obj.location = Vector((-cur_ctr[0], -cur_ctr[1], -cur_ctr[2]))
        bpy.ops.object.transform_apply(location=True, rotation=False, scale=False)
        obj.scale = (scale_f, scale_f, scale_f)
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        obj.location = Vector(ref_ctr)
        bpy.ops.object.transform_apply(location=True, rotation=False, scale=False)

    # Load high-poly target BEFORE creating hand_obj so source object names never get disambiguated to '.001'
    high_obj = None
    if args.high_poly:
        hp = Path(args.high_poly)
        if not hp.exists():
            raise FileNotFoundError(f"High-poly target not found: {hp}")
        if hp.suffix.lower() in (".glb", ".gltf"):
            import bmesh

            before = set(bpy.data.objects)
            bpy.ops.import_scene.gltf(filepath=str(hp))
            imported_meshes = [o for o in bpy.data.objects if o not in before and o.type == "MESH"]
            if not imported_meshes:
                raise RuntimeError(f"No mesh objects found in {hp}")
            bpy.ops.object.select_all(action="DESELECT")
            for o in imported_meshes:
                o.select_set(True)
            bpy.context.view_layer.objects.active = imported_meshes[0]
            if len(imported_meshes) > 1:
                bpy.ops.object.join()
            high_obj = bpy.context.active_object
            high_obj.name = f"{args.name}_HighPoly"
            for o in list(bpy.data.objects):
                if o not in before and o != high_obj:
                    bpy.data.objects.remove(o, do_unlink=True)
            bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

            raw_pts = [tuple(high_obj.matrix_world @ v.co) for v in high_obj.data.vertices]
            _, (rx, ry, rz), _ = _bbox_stats(raw_pts)
            # Use open-wrist palm+fingers reference bbox so forearm stub length never distorts scan scaling
            if args.side in ("L", "R"):
                ref_pts, _, _ = build_hand_cage_mesh_data(
                    landmarks, hand_scale=hand_scale, side=args.side, wrist_mode="open"
                )
                _align_mesh_to_ref(high_obj, ref_pts)
            elif rx > 2.5 * max(ry, rz, 1e-6):
                ref_both, _, _ = build_hand_cage_mesh_data(
                    landmarks, hand_scale=hand_scale, side="both", wrist_mode="open"
                )
                _align_mesh_to_ref(high_obj, ref_both)
            else:
                # Single-hand .glb scan passed with --side both: align to Left hand and mirror across X=0 for Right
                ref_l, _, _ = build_hand_cage_mesh_data(
                    landmarks, hand_scale=hand_scale, side="L", wrist_mode="open"
                )
                _align_mesh_to_ref(high_obj, ref_l)
                mir_obj = high_obj.copy()
                mir_obj.data = high_obj.data.copy()
                bpy.context.scene.collection.objects.link(mir_obj)
                mir_obj.scale = (-1.0, 1.0, 1.0)
                bpy.ops.object.select_all(action="DESELECT")
                mir_obj.select_set(True)
                bpy.context.view_layer.objects.active = mir_obj
                bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
                bm_m = bmesh.new()
                bm_m.from_mesh(mir_obj.data)
                bmesh.ops.recalc_face_normals(bm_m, faces=bm_m.faces)
                bm_m.to_mesh(mir_obj.data)
                bm_m.free()
                bpy.ops.object.select_all(action="DESELECT")
                high_obj.select_set(True)
                mir_obj.select_set(True)
                bpy.context.view_layer.objects.active = high_obj
                bpy.ops.object.join()
        else:
            high_obj = _load_high_poly_target(hp, args.high_mesh, landmarks, args.name)

    hand_obj, meta = create_hand_cage_object(
        landmarks,
        name=args.name,
        hand_scale=hand_scale,
        side=args.side,
        wrist_mode=args.wrist_mode,
    )

    if high_obj is not None:
        import bmesh
        import retopo_bake_core as rbc

        pin_vg_name = None
        if args.wrist_mode == "open":
            # Pin exact 16-vert open wrist boundary seam (weight 0.0) with 0.5 1-ring transition so weld parity stays 0.000 mm
            bm_pin = bmesh.new()
            bm_pin.from_mesh(hand_obj.data)
            bm_pin.verts.ensure_lookup_table()
            b_idx = {v.index for v in bm_pin.verts if v.is_boundary}
            ring1_idx = {
                e.other_vert(v).index
                for v in bm_pin.verts
                if v.index in b_idx
                for e in v.link_edges
                if e.other_vert(v).index not in b_idx
            }
            bm_pin.free()
            pin_vg_name = "_byorig_sw_pin"
            vg = hand_obj.vertex_groups.new(name=pin_vg_name)
            for vi in range(len(hand_obj.data.vertices)):
                if vi in b_idx:
                    continue
                vg.add([vi], 0.5 if vi in ring1_idx else 1.0, "REPLACE")

        rbc.shrinkwrap_clean(hand_obj, high_obj, offset=0.0, smooth_iters=args.smooth_iters, vgroup=pin_vg_name)
        if pin_vg_name and pin_vg_name in hand_obj.vertex_groups:
            hand_obj.vertex_groups.remove(hand_obj.vertex_groups[pin_vg_name])
        if out_p.suffix.lower() == ".glb":
            bpy.data.objects.remove(high_obj, do_unlink=True)
        else:
            high_obj.hide_viewport = True
            high_obj.hide_render = True
            high_obj.hide_set(True)

    topo_rep = topo_mod.audit_mesh_topology(hand_obj)
    verts_world = [tuple(hand_obj.matrix_world @ v.co) for v in hand_obj.data.vertices]
    edges_idx = [(e.vertices[0], e.vertices[1]) for e in hand_obj.data.edges]
    hand_rep = topo_mod.audit_hand_joint_topology(
        verts_world,
        edges_idx,
        landmarks,
        side=args.side,
        hand_scale=hand_scale,
        wrist_mode=args.wrist_mode,
        boundary_loops=topo_rep["boundary_loops"],
        boundary_edges=topo_rep["boundary_edges"],
        boundary_loop_edge_counts=topo_rep["boundary_loop_edge_counts"],
        boundary_loop_centroids=[tuple(c) for c in topo_rep["boundary_loop_centroids"]],
    )
    summary = {"mesh": hand_obj.name, "meta": meta, "topology": topo_rep, "hand_audit": hand_rep}
    if args.json_out:
        jp = Path(args.json_out)
        jp.parent.mkdir(parents=True, exist_ok=True)
        jp.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(f"HAND_CAGE_REPORT_JSON={jp}", flush=True)

    topo_ok = (
        topo_rep["quad_ratio_pct"] == 100.0
        and topo_rep["non_manifold_edges"] == 0
        and topo_rep["non_manifold_verts"] == 0
        and topo_rep["loose_verts"] == 0
        and topo_rep["degenerate_faces"] == 0
    )
    if not topo_ok or hand_rep["failures"]:
        print(
            f"Hand cage validation FAILED: quad_ratio={topo_rep['quad_ratio_pct']}% "
            f"non_manifold={topo_rep['non_manifold_edges']} boundary_loops={topo_rep['boundary_loops']} "
            f"failures={hand_rep['failures']}",
            file=sys.stderr,
            flush=True,
        )
        raise SystemExit(1)

    out_p.parent.mkdir(parents=True, exist_ok=True)
    if out_p.suffix.lower() == ".blend":
        bpy.ops.wm.save_as_mainfile(filepath=str(out_p))
    else:
        bpy.ops.object.select_all(action="DESELECT")
        hand_obj.select_set(True)
        bpy.context.view_layer.objects.active = hand_obj
        bpy.ops.export_scene.gltf(
            filepath=str(out_p),
            export_format="GLB",
            use_selection=True,
            export_yup=True,
            export_normals=True,
        )
    print(
        f"[HAND-CAGE] {hand_obj.name} (side={args.side}, wrist={args.wrist_mode}) | "
        f"verts={topo_rep['verts']} | quads={topo_rep['faces']} | loops={topo_rep['boundary_loops']} | "
        f"quad=100.0% | hands=PASS -> {out_p}",
        flush=True,
    )
    print("BYORIG_HAND_CAGE=OK", flush=True)


if __name__ == "__main__":
    main()
