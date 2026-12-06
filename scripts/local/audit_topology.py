#!/usr/bin/env python3
"""BYORig — Stage 4 Mesh Watertight, Manifold & Landmark-Aware Joint Topology Auditor (`audit_topology.py`).

Reusable Blender 5.2 LTS+ library & CLI (zero external dependencies) auditing `.blend` or `.glb`/`.gltf` meshes:
  - Universal integrity: watertightness (`boundary_edges == 0 and non_manifold_edges == 0`), exact open
    boundary loop count (`--max-boundary-loops` for open garments), non-manifold edges/verts, loose vertices,
    disconnected islands, degenerate faces, and quad ratio %.
  - Optional `--landmarks <json>` biped joint deformation readiness audit (1:1 aligned with
    `docs/TOPOLOGY_CONTRACT.md` & `rig_biped_core.py`): axial twist-segment ring coverage (forearm/shin/upper-arm),
    joint-core vertex density (shoulder/elbow/wrist/hip/knee/ankle/neck), and cross-joint spanning-edge checks.
    Pass `--strict-joints` to promote joint diagnostics into a fail-closed CLI gate (`exit 1`).

Pure-Python joint audit helpers (`audit_biped_joint_topology`) run without `bpy`.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import deque
from pathlib import Path

Vec3 = tuple[float, float, float]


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


def _vlen(a: Vec3) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def _mirror_x(a: Vec3, sign: float) -> Vec3:
    return (a[0] * sign, a[1], a[2])


def load_biped_landmarks_json(path: str | Path) -> dict[str, Vec3]:
    """Load Stage 5 `landmarks.json` (pure Python, zero `bpy` required)."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    lm_raw = raw["landmarks"] if isinstance(raw, dict) and "landmarks" in raw else raw
    if not isinstance(lm_raw, dict):
        raise ValueError("Landmarks JSON must contain a dict or 'landmarks' dict.")
    required = ("shoulder_l", "elbow_l", "wrist_l", "hip_l", "knee_l", "ankle_l", "neck", "head_base")
    missing = [k for k in required if k not in lm_raw]
    if missing:
        raise ValueError(f"Missing required biped landmarks for joint audit: {missing}")
    out: dict[str, Vec3] = {}
    for k, val in lm_raw.items():
        if not isinstance(val, (list, tuple)) or len(val) != 3:
            raise ValueError(f"Landmark {k!r} must be [x, y, z], got {val!r}")
        coords = (float(val[0]), float(val[1]), float(val[2]))
        if not all(math.isfinite(c) for c in coords):
            raise ValueError(f"Landmark {k!r} has non-finite coordinates: {coords}")
        out[k] = coords
    return out


def audit_biped_joint_topology(
    verts: list[Vec3],
    edges: list[tuple[int, int]],
    landmarks: dict[str, Vec3],
) -> dict:
    """Pure-Python landmark-aware biped joint deformation readiness audit (zero `bpy`).

    Evaluates physical deformation-readiness metrics across Stage 5 biped joints without brittle
    heuristic graph isomorphism:
      1. Axial twist-segment slice coverage & max axial edge span (`forearm.L/R`, `shin.L/R`, `upper_arm.L/R`)
      2. Joint-core spherical vertex density & max spanning edge length (`shoulder/elbow/wrist/hip/knee/ankle.L/R`, `neck`)
    """
    failures: list[str] = []
    if not verts or not edges:
        return {
            "segments": {},
            "joints": {},
            "failures": ["mesh has no vertices or edges for joint audit"],
            "status": "FAIL",
        }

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

    # 1. Axial twist-segment ring coverage & spanning edge check
    segment_specs = [
        # (name, p0_l, p1_l, radius_ratio, n_bins, min_bins, max_t_span)
        ("upper_arm", sh_l, el_l, 0.42, 4, 3, 0.50),
        ("forearm", el_l, wr_l, 0.40, 5, 4, 0.45),
        ("shin", kn_l, an_l, 0.36, 4, 3, 0.50),
    ]
    seg_reports: dict[str, dict] = {}
    for base_name, p0_l, p1_l, rad_ratio, n_bins, min_bins, max_t_span in segment_specs:
        for side, sgn in (("L", +1.0), ("R", -1.0)):
            p0 = _mirror_x(p0_l, sgn)
            p1 = _mirror_x(p1_l, sgn)
            axis = _vsub(p1, p0)
            seg_len = _vlen(axis)
            if seg_len < 1e-4:
                failures.append(f"{base_name}.{side}: degenerate bone segment length {seg_len:.4f}m")
                continue
            inv_len = 1.0 / seg_len
            ax_u = (axis[0] * inv_len, axis[1] * inv_len, axis[2] * inv_len)
            cyl_r = seg_len * rad_ratio

            in_cyl_t: dict[int, float] = {}
            bins = [0] * n_bins
            for vi, pt in enumerate(verts):
                rel = _vsub(pt, p0)
                t = _vdot(rel, ax_u) * inv_len
                if 0.10 <= t <= 0.90:
                    proj = (ax_u[0] * (t * seg_len), ax_u[1] * (t * seg_len), ax_u[2] * (t * seg_len))
                    perp_d = _vlen(_vsub(rel, proj))
                    if perp_d <= cyl_r:
                        in_cyl_t[vi] = t
                        b_idx = min(n_bins - 1, int(((t - 0.10) / 0.80) * n_bins))
                        bins[b_idx] += 1

            populated = sum(1 for c in bins if c >= 4)
            max_span = 0.0
            for u, v in edges:
                if u in in_cyl_t and v in in_cyl_t:
                    span = abs(in_cyl_t[u] - in_cyl_t[v])
                    if span > max_span:
                        max_span = span

            key = f"{base_name}.{side}"
            seg_ok = populated >= min_bins and max_span <= max_t_span
            seg_reports[key] = {
                "axial_bins": bins,
                "populated_bins": populated,
                "min_bins": min_bins,
                "max_axial_edge_span": round(max_span, 3),
                "max_allowed_span": max_t_span,
                "pass": seg_ok,
            }
            if populated < min_bins:
                failures.append(
                    f"{key}: populated axial twist bins={populated}/{n_bins} < min {min_bins} (bins={bins})"
                )
            if max_span > max_t_span:
                failures.append(
                    f"{key}: max axial edge span={max_span:.3f} > {max_t_span:.2f} (segment too coarse for twist)"
                )

    # 2. Joint-core spherical vertex density & cross-joint spanning edge check
    joint_specs: list[tuple[str, Vec3, float, int]] = []
    for side, sgn in (("L", +1.0), ("R", -1.0)):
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
            if u in in_sphere and v in in_sphere:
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


def _count_boundary_loops(bm) -> int:
    b_edges = [e for e in bm.edges if e.is_boundary]
    visited: set[int] = set()
    loops = 0
    for e in b_edges:
        if e.index in visited:
            continue
        loops += 1
        q = deque([e])
        visited.add(e.index)
        while q:
            cur = q.popleft()
            for v in cur.verts:
                for ne in v.link_edges:
                    if ne.is_boundary and ne.index not in visited:
                        visited.add(ne.index)
                        q.append(ne)
    return loops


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
    boundary_loops = _count_boundary_loops(bm) if boundary_edges > 0 else 0
    components = _count_connected_components(bm) if n_verts > 0 else 0
    bm.free()

    is_watertight = (
        (boundary_edges == 0)
        and (non_manifold_edges == 0)
        and (non_manifold_verts == 0)
        and (loose_verts == 0)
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
        help="Optional biped landmarks JSON to run local joint deformation-readiness diagnostics",
    )
    ap.add_argument(
        "--strict-joints",
        action="store_true",
        help="Promote --landmarks joint audit diagnostics into fail-closed CLI failures",
    )
    ap.add_argument("--json-out", default="", help="Optional output path for JSON topology report")
    args = ap.parse_args(argv)

    if args.strict_joints and not args.landmarks:
        ap.error("--strict-joints requires --landmarks <json>")

    landmarks = load_biped_landmarks_json(args.landmarks) if args.landmarks else None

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
        if landmarks is not None:
            verts_world = [tuple(obj.matrix_world @ v.co) for v in obj.data.vertices]
            edges_idx = [(e.vertices[0], e.vertices[1]) for e in obj.data.edges]
            jrep = audit_biped_joint_topology(verts_world, edges_idx, landmarks)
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
                f"{rep['mesh']}: not watertight (boundary_edges={rep['boundary_edges']}, non_manifold={rep['non_manifold_edges']}, loose={rep['loose_verts']})"
            )
        if args.max_boundary_loops is not None and rep["boundary_loops"] > args.max_boundary_loops:
            failures.append(f"{rep['mesh']}: boundary_loops={rep['boundary_loops']} > {args.max_boundary_loops}")

    summary = {"input": str(in_p), "meshes": results, "failures": failures, "status": "PASS" if not failures else "FAIL"}
    if args.json_out:
        out_p = Path(args.json_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        print(f"TOPO_AUDIT_REPORT={out_p}", flush=True)

    if failures:
        print("Topology audit FAILED:\n  - " + "\n  - ".join(failures), file=sys.stderr, flush=True)
        raise SystemExit(1)
    print("BYORIG_TOPO_AUDIT=PASS", flush=True)


if __name__ == "__main__":
    main()
