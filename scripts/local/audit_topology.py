#!/usr/bin/env python3
"""BYORig — Stage 4 Optional Mesh Watertight & Topology Integrity Auditor (`audit_topology.py`).

Reusable Blender 5.2 LTS+ library & CLI (zero external dependencies) auditing `.blend` or `.glb` meshes:
  - Watertightness (`boundary_edges == 0 and non_manifold_edges == 0`)
  - Exact open boundary loop count (0 for solid bodies/props/welded meshes; e.g. 2 for cuffs, 4 for short-sleeve tunic)
  - Non-manifold edges, loose vertices, disconnected island count, degenerate faces, and quad topology ratio.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import deque
from pathlib import Path

import bmesh
import bpy


def check_blender_version() -> None:
    if bpy.app.version < (5, 2, 0):
        raise RuntimeError(
            f"BYORig requires Blender 5.2 LTS+ (verified on 5.2.1 LTS), got {bpy.app.version_string}."
        )


def _count_boundary_loops(bm: bmesh.types.BMesh) -> int:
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


def _count_connected_components(bm: bmesh.types.BMesh) -> int:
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
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description="BYORig — Stage 4 Watertight & Topology Integrity Auditor")
    ap.add_argument("--in", dest="in_path", required=True, help="Input .blend or .glb file")
    ap.add_argument("--mesh", default="", help="Optional comma-separated mesh object names (defaults to all visible meshes)")
    ap.add_argument("--expect-watertight", action="store_true", help="Fail if any audited mesh is not strictly watertight")
    ap.add_argument("--max-boundary-loops", type=int, default=None, help="Optional upper bound on open boundary loops (for open garments)")
    ap.add_argument("--max-non-manifold", type=int, default=0, help="Max allowed non-manifold edges (default: 0)")
    ap.add_argument("--json-out", default="", help="Optional output path for JSON topology report")
    args = ap.parse_args(argv)

    in_p = Path(args.in_path)
    if in_p.suffix.lower() == ".blend":
        bpy.ops.wm.open_mainfile(filepath=str(in_p))
    elif in_p.suffix.lower() in (".glb", ".gltf"):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=str(in_p))
    else:
        raise ValueError(f"Unsupported input format: {in_p.suffix}")

    allow = {s.strip() for s in args.mesh.split(",") if s.strip()}
    scene_meshes = [o for o in bpy.context.scene.objects if o.type == "MESH" and not o.hide_render]
    targets = [o for o in scene_meshes if not allow or o.name in allow]
    if allow:
        found = {o.name for o in targets}
        missing = sorted(allow - found)
        if missing:
            raise RuntimeError(f"Requested --mesh object(s) not found or hidden in {in_p}: {missing}")
    if not targets:
        raise RuntimeError(f"No matching meshes found in {in_p}")

    results = []
    failures: list[str] = []
    for obj in sorted(targets, key=lambda o: o.name):
        rep = audit_mesh_topology(obj)
        results.append(rep)
        print(
            f"[TOPO] {rep['mesh']:24s} | watertight={'YES' if rep['is_watertight'] else 'NO ':3s} | "
            f"loops={rep['boundary_loops']:2d} | b_edges={rep['boundary_edges']:4d} | "
            f"non_man={rep['non_manifold_edges']:3d} | quad={rep['quad_ratio_pct']:5.1f}% | "
            f"comps={rep['connected_components']}",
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
        raise AssertionError("Topology audit FAILED:\n  - " + "\n  - ".join(failures))
    print("BYORIG_TOPO_AUDIT=PASS", flush=True)


if __name__ == "__main__":
    main()
