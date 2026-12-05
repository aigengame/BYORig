#!/usr/bin/env python3
"""BYORig — Gate-3 Binary glTF 2.0 Contract Validator (Zero External Dependencies).

Supports BOTH humanoid AND non-humanoid game assets:
  - `--model <glb>`: Validates pure `DEF-*` skeleton (0 CTRL/MCH contamination), optional joint/mesh count,
    optional attachment bone parent invariant (e.g. `DEF-weapon_root -> DEF-spine.001`), and 0 animations.
  - `--anims <glb>`: Validates animation-only `.glb` (0 meshes, pure `DEF-*` joints, expected clips, optional track check).
  - `--prop <glb>`: Validates standalone non-humanoid / static prop or weapon `.glb` (mesh count & Y-up bbox extents).
"""
from __future__ import annotations

import argparse
import json
import struct
from pathlib import Path


def read_glb_json(path: Path) -> dict:
    data = path.read_bytes()
    if len(data) < 20:
        raise ValueError(f"File too small to be a valid GLB: {path}")
    magic, version, _length = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF" or version != 2:
        raise ValueError(f"Invalid GLB header in {path}: magic={magic!r}, version={version}")
    chunk_len, chunk_type = struct.unpack_from("<II", data, 12)
    if chunk_type != 0x4E4F534A:
        raise ValueError(f"Missing JSON chunk in {path}: chunk_type=0x{chunk_type:08x}")
    if 20 + chunk_len > len(data):
        raise ValueError(f"Truncated JSON chunk in {path}: chunk_len={chunk_len}, file_len={len(data)}")
    return json.loads(data[20 : 20 + chunk_len].decode("utf-8"))


def parent_map(gltf: dict) -> dict[int, int]:
    pm: dict[int, int] = {}
    for idx, node in enumerate(gltf.get("nodes", [])):
        for ch in node.get("children", []):
            pm[ch] = idx
    return pm


def verify_rigged_model(
    path: Path,
    def_prefix: str = "DEF-",
    expected_joints: int | None = None,
    expected_meshes: int | None = None,
    attach_bone: str = "",
    attach_parent: str = "",
    allow_animations: bool = False,
) -> dict:
    g = read_glb_json(path)
    nodes = g.get("nodes", [])
    skins = g.get("skins", [])
    if len(skins) != 1:
        raise AssertionError(f"Expected 1 skin in {path.name}, got {len(skins)}")
    joints = [nodes[j]["name"] for j in skins[0]["joints"]]
    bad = [n for n in joints if def_prefix and not n.startswith(def_prefix)]
    if bad:
        raise AssertionError(f"Non-{def_prefix}* joints exported in {path.name}: {bad}")
    if expected_joints is not None and len(joints) != expected_joints:
        raise AssertionError(f"Joint count mismatch in {path.name}: got {len(joints)}, expected {expected_joints}")

    attach_actual_parent = None
    if attach_bone:
        pm = parent_map(g)
        matches = [i for i, n in enumerate(nodes) if n.get("name") == attach_bone]
        if not matches:
            raise AssertionError(f"Missing required attachment bone {attach_bone!r} in {path.name}")
        idx = matches[0]
        if idx not in pm:
            raise AssertionError(f"Attachment bone {attach_bone!r} has no parent in {path.name}")
        attach_actual_parent = nodes[pm[idx]]["name"]
        if attach_parent and attach_actual_parent != attach_parent:
            raise AssertionError(
                f"{attach_bone} parent is {attach_actual_parent!r}, expected {attach_parent!r} in {path.name}"
            )

    meshes = [m["name"] for m in g.get("meshes", [])]
    if expected_meshes is not None and len(meshes) != expected_meshes:
        raise AssertionError(f"Mesh count mismatch in {path.name}: got {len(meshes)} ({meshes}), expected {expected_meshes}")

    anims = g.get("animations", [])
    if not allow_animations and len(anims) != 0:
        raise AssertionError(f"Model GLB {path.name} should have 0 animations, got {len(anims)}")

    return {
        "file": str(path),
        "joints": len(joints),
        "meshes": len(meshes),
        "mesh_names": meshes,
        "animations": len(anims),
        "attach_bone": attach_bone or None,
        "attach_parent": attach_actual_parent,
        "status": "PASS",
    }


def verify_anims_glb(
    path: Path,
    def_prefix: str = "DEF-",
    expected_joints: int | None = None,
    expected_anims: list[str] | None = None,
    attach_bone: str = "",
    attach_parent: str = "",
    require_attach_track: bool = False,
    attach_track_exempt: set[str] | None = None,
) -> dict:
    g = read_glb_json(path)
    nodes = g.get("nodes", [])
    anims = g.get("animations", [])
    animated_node_idxs = {
        ch["target"]["node"]
        for a in anims
        for ch in a.get("channels", [])
        if "node" in ch.get("target", {})
    }
    bone_nodes = [
        n.get("name", f"<unnamed:{i}>")
        for i, n in enumerate(nodes)
        if i in animated_node_idxs or n.get("name", "").startswith(("DEF-", "CTRL-", "MCH-"))
    ]
    bad = [n for n in bone_nodes if def_prefix and not n.startswith(def_prefix)]
    if bad:
        raise AssertionError(f"Non-{def_prefix}* bone nodes in {path.name}: {bad}")
    if expected_joints is not None and len(bone_nodes) != expected_joints:
        raise AssertionError(f"Anims joint count mismatch in {path.name}: got {len(bone_nodes)}, expected {expected_joints}")
    if len(g.get("meshes", [])) != 0:
        raise AssertionError(f"Anims GLB {path.name} must have 0 meshes, got {len(g.get('meshes', []))}")

    attach_idx = None
    attach_actual_parent = None
    if attach_bone:
        pm = parent_map(g)
        matches = [i for i, n in enumerate(nodes) if n.get("name") == attach_bone]
        if not matches:
            raise AssertionError(f"Missing bone {attach_bone!r} in {path.name}")
        attach_idx = matches[0]
        if attach_idx in pm:
            attach_actual_parent = nodes[pm[attach_idx]]["name"]
        if attach_parent and attach_actual_parent != attach_parent:
            raise AssertionError(f"{attach_bone} parent is {attach_actual_parent!r}, expected {attach_parent!r}")

    anim_names = {a.get("name", "") for a in anims}
    if expected_anims:
        missing = set(expected_anims) - anim_names
        if missing:
            raise AssertionError(f"Missing animations in {path.name}: {sorted(missing)}")

    accessors = g.get("accessors", [])
    exempt = attach_track_exempt or set()
    clip_reports = []
    for a in sorted(anims, key=lambda x: x.get("name", "")):
        aname = a.get("name", "")
        samplers = a.get("samplers", [])
        dur = 0.0
        for smp in samplers:
            t_acc = accessors[smp["input"]]
            if "max" in t_acc and "min" in t_acc:
                dur = max(dur, float(t_acc["max"][0] - t_acc["min"][0]))
        dur = round(dur, 3)
        channels = a.get("channels", [])
        has_attach = attach_idx is not None and any(ch.get("target", {}).get("node") == attach_idx for ch in channels)
        if require_attach_track and attach_idx is not None and aname not in exempt and not has_attach:
            raise AssertionError(f"Animation {aname!r} in {path.name} missing {attach_bone} track!")
        clip_reports.append(
            {"name": aname, "duration_s": dur, "channels": len(channels), "has_attach_track": has_attach}
        )

    return {
        "file": str(path),
        "joints": len(bone_nodes),
        "meshes": 0,
        "attach_bone": attach_bone or None,
        "attach_parent": attach_actual_parent,
        "animations": clip_reports,
        "status": "PASS",
    }


def verify_static_prop(
    path: Path,
    expected_meshes: int | None = None,
    min_max_extent_m: float | None = None,
    max_max_extent_m: float | None = None,
) -> dict:
    g = read_glb_json(path)
    meshes = g.get("meshes", [])
    if not meshes:
        raise AssertionError(f"Prop GLB {path.name} contains 0 meshes!")
    if expected_meshes is not None and len(meshes) != expected_meshes:
        raise AssertionError(f"Prop GLB {path.name} mesh count={len(meshes)}, expected {expected_meshes}")

    mins = [float("inf")] * 3
    maxs = [float("-inf")] * 3
    found_pos = False
    for m in meshes:
        for prim in m.get("primitives", []):
            pos_idx = prim.get("attributes", {}).get("POSITION")
            if pos_idx is None:
                continue
            acc = g["accessors"][pos_idx]
            if "min" not in acc or "max" not in acc:
                continue
            found_pos = True
            for i in range(3):
                mins[i] = min(mins[i], float(acc["min"][i]))
                maxs[i] = max(maxs[i], float(acc["max"][i]))
    if not found_pos:
        raise AssertionError(f"Prop GLB {path.name} has no POSITION accessor bounds!")
    ext = [round(maxs[i] - mins[i], 4) for i in range(3)]
    max_ext = max(ext)
    if min_max_extent_m is not None and max_ext < min_max_extent_m:
        raise AssertionError(f"Prop {path.name} max extent {max_ext}m < min {min_max_extent_m}m")
    if max_max_extent_m is not None and max_ext > max_max_extent_m:
        raise AssertionError(f"Prop {path.name} max extent {max_ext}m > max {max_max_extent_m}m")

    return {
        "file": str(path),
        "meshes": len(meshes),
        "mesh_names": [m.get("name", "") for m in meshes],
        "bbox_extents_m_yup": ext,
        "max_extent_m": max_ext,
        "status": "PASS",
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="BYORig — Gate-3 Binary glTF 2.0 Contract Validator")
    ap.add_argument("--model", default="", help="Path to rigged character/creature model .glb")
    ap.add_argument("--anims", default="", help="Path to decoupled animation-only .glb")
    ap.add_argument("--prop", default="", help="Path to standalone non-humanoid / static prop or weapon .glb")
    ap.add_argument("--def-prefix", default="DEF-", help="Required deform joint prefix (empty string disables prefix check)")
    ap.add_argument("--expected-joints", type=int, default=None)
    ap.add_argument("--expected-meshes", type=int, default=None)
    ap.add_argument("--expected-prop-meshes", type=int, default=None)
    ap.add_argument("--min-max-extent", type=float, default=None, help="Optional min bound (m) on prop max bbox extent")
    ap.add_argument("--max-max-extent", type=float, default=None, help="Optional max bound (m) on prop max bbox extent")
    ap.add_argument("--allow-animations", action="store_true", help="Allow bundled animations inside --model (e.g. creature GLBs)")
    ap.add_argument("--attach-bone", default="", help="Optional attachment bone to verify (e.g. DEF-weapon_root)")
    ap.add_argument("--attach-parent", default="", help="Optional expected parent of --attach-bone (e.g. DEF-spine.001)")
    ap.add_argument("--require-attach-track", action="store_true")
    ap.add_argument("--attach-track-exempt", default="ROM_Test", help="Comma-separated animation names exempt from attach track check")
    ap.add_argument("--expected-anims", default="", help="Optional comma-separated animation names required in --anims")
    ap.add_argument("--json-out", default="", help="Optional output path for JSON audit report")
    args = ap.parse_args()

    if not (args.model or args.anims or args.prop):
        ap.error("Provide at least one of --model, --anims, or --prop")

    report: dict = {}
    if args.model:
        r_m = verify_rigged_model(
            Path(args.model),
            def_prefix=args.def_prefix,
            expected_joints=args.expected_joints,
            expected_meshes=args.expected_meshes,
            attach_bone=args.attach_bone,
            attach_parent=args.attach_parent,
            allow_animations=args.allow_animations,
        )
        report["model"] = r_m
        print(
            f"[PASS] model: {Path(args.model).name} | joints={r_m['joints']} | meshes={r_m['meshes']} | "
            f"attach={r_m['attach_bone']}->{r_m['attach_parent']}"
        )

    if args.anims:
        exp_a = [s.strip() for s in args.expected_anims.split(",") if s.strip()] or None
        exempt = {s.strip() for s in args.attach_track_exempt.split(",") if s.strip()}
        r_a = verify_anims_glb(
            Path(args.anims),
            def_prefix=args.def_prefix,
            expected_joints=args.expected_joints,
            expected_anims=exp_a,
            attach_bone=args.attach_bone,
            attach_parent=args.attach_parent,
            require_attach_track=args.require_attach_track,
            attach_track_exempt=exempt,
        )
        report["anims"] = r_a
        print(f"[PASS] anims: {Path(args.anims).name} | joints={r_a['joints']} | clips={len(r_a['animations'])}")

    if args.prop:
        r_p = verify_static_prop(
            Path(args.prop),
            expected_meshes=args.expected_prop_meshes,
            min_max_extent_m=args.min_max_extent,
            max_max_extent_m=args.max_max_extent,
        )
        report["prop"] = r_p
        print(f"[PASS] prop:  {Path(args.prop).name} | meshes={r_p['meshes']} | extents_yup={r_p['bbox_extents_m_yup']}m")

    if args.json_out:
        out_p = Path(args.json_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print("BYORIG_GLB_VERIFY=OK")


if __name__ == "__main__":
    main()
