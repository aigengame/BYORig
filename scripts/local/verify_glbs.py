#!/usr/bin/env python3
"""BYORig — Gate-3B Binary glTF 2.0 Contract Validator (Zero External Dependencies).

Validates exported glTF 2.0 deliverables directly against a `RigProfile` (`--rig-profile`)
or explicit CLI expectations for both humanoid and non-humanoid game assets:
  - `--model <glb>`: Verifies pure `DEF-*` skeleton (0 CTRL/MCH/ORG leaks), Pure-LBS `<= 4`
    bone weights per vertex (forbids `JOINTS_1`/`WEIGHTS_1`), optional `TANGENT` attributes,
    optional WeaponSocket parent invariant (`DEF-weapon_root -> DEF-spine.001`), and animation count.
  - `--anims <glb>`: Verifies animation-only `.glb` (0 meshes, pure `DEF-*` joints catching
    CTRL/MCH/ORG/WGT/`root` leaks, expected clips, optional WeaponSocket track check).
  - `--prop <glb>`: Verifies standalone static prop/weapon `.glb` (mesh count, optional `TANGENT`,
    and node-transformed Y-up bounding-box extents).
"""
from __future__ import annotations

import argparse
import json
import struct
import sys
from pathlib import Path

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

import contract_schemas as cs  # noqa: E402

# Gate-3B glTF 2.0 binary header constants (policy defaults live in contract_schemas.py)
GLB_HEADER_MIN_BYTES = 20  # 12-byte GLB header + 8-byte first chunk header
GLB_CHUNK_OFFSET_BYTES = 12  # Byte offset where the first GLB chunk header starts
GLB_VERSION_2 = 2  # Binary glTF 2.0 format version
GLB_JSON_CHUNK_TYPE = 0x4E4F534A  # ASCII 'JSON' little-endian chunk tag
DEFAULT_PURE_LBS_MAX_WEIGHTS = cs.DEFAULT_PURE_LBS_MAX_WEIGHTS
DEFAULT_PROP_EXTENT_TOL_RATIO = cs.DEFAULT_PROP_EXTENT_TOL_RATIO
PROP_EXTENT_DECIMALS = cs.PROP_EXTENT_DECIMALS


def read_glb_json(path: Path) -> dict:
    data = path.read_bytes()
    if len(data) < GLB_HEADER_MIN_BYTES:
        raise ValueError(f"File too small to be a valid GLB: {path}")
    magic, version, _length = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF" or version != GLB_VERSION_2:
        raise ValueError(f"Invalid GLB header in {path}: magic={magic!r}, version={version}")
    chunk_len, chunk_type = struct.unpack_from("<II", data, GLB_CHUNK_OFFSET_BYTES)
    if chunk_type != GLB_JSON_CHUNK_TYPE:
        raise ValueError(f"Missing JSON chunk in {path}: chunk_type=0x{chunk_type:08x}")
    if GLB_HEADER_MIN_BYTES + chunk_len > len(data):
        raise ValueError(f"Truncated JSON chunk in {path}: chunk_len={chunk_len}, file_len={len(data)}")
    return json.loads(data[GLB_HEADER_MIN_BYTES : GLB_HEADER_MIN_BYTES + chunk_len].decode("utf-8"))


def parent_map(gltf: dict) -> dict[int, int]:
    pm: dict[int, int] = {}
    for idx, node in enumerate(gltf.get("nodes", [])):
        for ch in node.get("children", []):
            pm[ch] = idx
    return pm


def _mat4_identity() -> list[float]:
    return [
        1.0, 0.0, 0.0, 0.0,
        0.0, 1.0, 0.0, 0.0,
        0.0, 0.0, 1.0, 0.0,
        0.0, 0.0, 0.0, 1.0,
    ]


def _mat4_mul(a: list[float], b: list[float]) -> list[float]:
    # Column-major 4x4 multiplication (glTF convention)
    out = [0.0] * 16
    for col in range(4):
        for row in range(4):
            out[col * 4 + row] = (
                a[0 * 4 + row] * b[col * 4 + 0]
                + a[1 * 4 + row] * b[col * 4 + 1]
                + a[2 * 4 + row] * b[col * 4 + 2]
                + a[3 * 4 + row] * b[col * 4 + 3]
            )
    return out


def _node_local_matrix(node: dict) -> list[float]:
    if "matrix" in node and len(node["matrix"]) == 16:
        return [float(v) for v in node["matrix"]]
    tx, ty, tz = [float(v) for v in node.get("translation", [0.0, 0.0, 0.0])]
    qx, qy, qz, qw = [float(v) for v in node.get("rotation", [0.0, 0.0, 0.0, 1.0])]
    sx, sy, sz = [float(v) for v in node.get("scale", [1.0, 1.0, 1.0])]

    r00 = 1.0 - 2.0 * (qy * qy + qz * qz)
    r01 = 2.0 * (qx * qy - qz * qw)
    r02 = 2.0 * (qx * qz + qy * qw)
    r10 = 2.0 * (qx * qy + qz * qw)
    r11 = 1.0 - 2.0 * (qx * qx + qz * qz)
    r12 = 2.0 * (qy * qz - qx * qw)
    r20 = 2.0 * (qx * qz - qy * qw)
    r21 = 2.0 * (qy * qz + qx * qw)
    r22 = 1.0 - 2.0 * (qx * qx + qy * qy)

    # Column-major T * R * S
    return [
        r00 * sx, r10 * sx, r20 * sx, 0.0,
        r01 * sy, r11 * sy, r21 * sy, 0.0,
        r02 * sz, r12 * sz, r22 * sz, 0.0,
        tx, ty, tz, 1.0,
    ]


def _mat4_transform_point(m: list[float], p: tuple[float, float, float]) -> tuple[float, float, float]:
    x, y, z = p
    return (
        m[0] * x + m[4] * y + m[8] * z + m[12],
        m[1] * x + m[5] * y + m[9] * z + m[13],
        m[2] * x + m[6] * y + m[10] * z + m[14],
    )


def _compute_world_matrices(gltf: dict) -> dict[int, list[float]]:
    nodes = gltf.get("nodes", [])
    pm = parent_map(gltf)
    cache: dict[int, list[float]] = {}

    def world(idx: int) -> list[float]:
        if idx in cache:
            return cache[idx]
        loc = _node_local_matrix(nodes[idx])
        res = _mat4_mul(world(pm[idx]), loc) if idx in pm else loc
        cache[idx] = res
        return res

    for i in range(len(nodes)):
        world(i)
    return cache


def _verify_weapon_socket_parent(
    nodes: list[dict],
    pm: dict[int, int],
    weapon_socket: str,
    weapon_parent: str,
    file_name: str,
    *,
    require_parent: bool = True,
) -> tuple[int, str | None]:
    matches = [i for i, n in enumerate(nodes) if n.get("name") == weapon_socket]
    if not matches:
        raise AssertionError(f"Missing required WeaponSocket bone {weapon_socket!r} in {file_name}")
    idx = matches[0]
    if idx not in pm:
        if require_parent:
            raise AssertionError(f"WeaponSocket bone {weapon_socket!r} has no parent in {file_name}")
        actual_parent = None
    else:
        actual_parent = nodes[pm[idx]].get("name", f"<unnamed:{pm[idx]}>")
    if weapon_parent and actual_parent != weapon_parent:
        raise AssertionError(
            f"{weapon_socket} parent is {actual_parent!r}, expected {weapon_parent!r} in {file_name}"
        )
    return idx, actual_parent


def verify_rigged_model(
    path: Path,
    def_prefix: str = "DEF-",
    expected_joints: int | None = None,
    expected_meshes: int | None = None,
    weapon_socket: str = "",
    weapon_parent: str = "",
    allow_animations: bool = False,
    expected_anims: list[str] | None = None,
    *,
    require_pure_lbs_4weights: bool = True,
    require_tangents: bool = False,
) -> dict:
    g = read_glb_json(path)
    nodes = g.get("nodes", [])
    skins = g.get("skins", [])
    if len(skins) != 1:
        raise AssertionError(f"Expected 1 skin in {path.name}, got {len(skins)}")
    joints = [nodes[j].get("name", f"<unnamed:{j}>") for j in skins[0]["joints"]]
    bad = [n for n in joints if def_prefix and not n.startswith(def_prefix)]
    if bad:
        raise AssertionError(f"Non-{def_prefix}* joints exported in {path.name}: {bad}")
    if expected_joints is not None and len(joints) != expected_joints:
        raise AssertionError(f"Joint count mismatch in {path.name}: got {len(joints)}, expected {expected_joints}")

    weapon_actual_parent = None
    if weapon_socket:
        pm = parent_map(g)
        _, weapon_actual_parent = _verify_weapon_socket_parent(
            nodes, pm, weapon_socket, weapon_parent, path.name, require_parent=True
        )

    mesh_objs = g.get("meshes", [])
    meshes = [m.get("name", f"<unnamed_mesh:{i}>") for i, m in enumerate(mesh_objs)]
    if expected_meshes is not None and len(meshes) != expected_meshes:
        raise AssertionError(f"Mesh count mismatch in {path.name}: got {len(meshes)} ({meshes}), expected {expected_meshes}")

    # Pure-LBS <=4 weights/vert & optional TANGENT attribute verification across all mesh primitives
    checked_prims = 0
    pure_lbs_4weights_ok = True
    tangents_all_present = True
    for m in mesh_objs:
        mname = m.get("name", "<unnamed>")
        for pi, prim in enumerate(m.get("primitives", [])):
            attrs = prim.get("attributes", {})
            if not attrs:
                continue
            checked_prims += 1
            if "JOINTS_1" in attrs or "WEIGHTS_1" in attrs:
                pure_lbs_4weights_ok = False
                if require_pure_lbs_4weights:
                    raise AssertionError(
                        f"Pure-LBS violation in {path.name}: mesh {mname!r} primitive {pi} exports >4 bone weights/vert (JOINTS_1/WEIGHTS_1)."
                    )
            if "TANGENT" not in attrs:
                tangents_all_present = False
                if require_tangents:
                    raise AssertionError(
                        f"Missing TANGENT attribute in {path.name}: mesh {mname!r} primitive {pi} (enable export_tangents=True)."
                    )

    anims = g.get("animations", [])
    if expected_anims and not allow_animations:
        raise ValueError(
            f"expected_anims={expected_anims!r} requires allow_animations=True when verifying {path.name}."
        )
    if not allow_animations and len(anims) != 0:
        raise AssertionError(f"Model GLB {path.name} should have 0 animations, got {len(anims)}")
    anim_names = sorted(a.get("name", "") for a in anims)
    if allow_animations and expected_anims:
        missing = set(expected_anims) - set(anim_names)
        if missing:
            raise AssertionError(f"Missing animations in {path.name}: {sorted(missing)}")

    return {
        "file": str(path),
        "joints": len(joints),
        "meshes": len(meshes),
        "mesh_names": meshes,
        "animations": len(anims),
        "animation_names": anim_names,
        "weapon_socket": weapon_socket or None,
        "weapon_parent": weapon_actual_parent,
        "pure_lbs_4weights_ok": pure_lbs_4weights_ok,
        "tangents_all_present": tangents_all_present if checked_prims > 0 else None,
        "status": "PASS",
    }


def verify_anims_glb(
    path: Path,
    def_prefix: str = "DEF-",
    expected_joints: int | None = None,
    expected_anims: list[str] | None = None,
    weapon_socket: str = "",
    weapon_parent: str = "",
    require_weapon_socket_track: bool = False,
    weapon_socket_track_exempt: set[str] | None = None,
) -> dict:
    g = read_glb_json(path)
    nodes = g.get("nodes", [])
    anims = g.get("animations", [])
    pm = parent_map(g)
    animated_node_idxs = {
        ch["target"]["node"]
        for a in anims
        for ch in a.get("channels", [])
        if "node" in ch.get("target", {})
    }
    suspicious_prefixes = tuple(dict.fromkeys((*(("DEF-", "CTRL-", "MCH-", "ORG-", "WGT-")), *([def_prefix] if def_prefix else []))))
    # Flag animated nodes, any bone-prefixed or Rigify `root` nodes, AND any child of a bone-prefixed node
    bone_node_idxs: set[int] = set()
    for i, n in enumerate(nodes):
        nm = n.get("name", "")
        if i in animated_node_idxs or nm.startswith(suspicious_prefixes) or nm == "root":
            bone_node_idxs.add(i)
    # Propagate down from any bone-prefixed node to catch unnamed/custom-prefixed leaked child bones
    changed = True
    while changed:
        changed = False
        for i, parent_idx in pm.items():
            if parent_idx in bone_node_idxs and i not in bone_node_idxs:
                bone_node_idxs.add(i)
                changed = True

    bone_nodes = [nodes[i].get("name", f"<unnamed:{i}>") for i in sorted(bone_node_idxs)]
    bad = [n for n in bone_nodes if def_prefix and not n.startswith(def_prefix)]
    if bad:
        raise AssertionError(f"Non-{def_prefix}* bone nodes in {path.name}: {bad}")
    if expected_joints is not None and len(bone_nodes) != expected_joints:
        raise AssertionError(f"Anims joint count mismatch in {path.name}: got {len(bone_nodes)}, expected {expected_joints}")
    if len(g.get("meshes", [])) != 0:
        raise AssertionError(f"Anims GLB {path.name} must have 0 meshes, got {len(g.get('meshes', []))}")

    if require_weapon_socket_track and not weapon_socket:
        raise ValueError(
            f"require_weapon_socket_track=True requires a non-empty weapon_socket when verifying {path.name}."
        )
    socket_idx = None
    weapon_actual_parent = None
    if weapon_socket:
        socket_idx, weapon_actual_parent = _verify_weapon_socket_parent(
            nodes, pm, weapon_socket, weapon_parent, path.name, require_parent=False
        )

    anim_names = {a.get("name", "") for a in anims}
    if expected_anims:
        missing = set(expected_anims) - anim_names
        if missing:
            raise AssertionError(f"Missing animations in {path.name}: {sorted(missing)}")

    accessors = g.get("accessors", [])
    exempt = weapon_socket_track_exempt or set()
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
        has_socket = socket_idx is not None and any(ch.get("target", {}).get("node") == socket_idx for ch in channels)
        if require_weapon_socket_track and socket_idx is not None and aname not in exempt and not has_socket:
            raise AssertionError(f"Animation {aname!r} in {path.name} missing {weapon_socket} track!")
        clip_reports.append(
            {"name": aname, "duration_s": dur, "channels": len(channels), "has_weapon_socket_track": has_socket}
        )

    return {
        "file": str(path),
        "joints": len(bone_nodes),
        "meshes": 0,
        "weapon_socket": weapon_socket or None,
        "weapon_parent": weapon_actual_parent,
        "animations": clip_reports,
        "status": "PASS",
    }


def verify_static_prop(
    path: Path,
    expected_meshes: int | None = None,
    min_max_extent_m: float | None = None,
    max_max_extent_m: float | None = None,
    *,
    require_tangents: bool = False,
) -> dict:
    min_ext = (
        cs.validate_non_negative_float(min_max_extent_m, "min_max_extent_m")
        if min_max_extent_m is not None
        else None
    )
    max_ext_bound = (
        cs.validate_non_negative_float(max_max_extent_m, "max_max_extent_m")
        if max_max_extent_m is not None
        else None
    )
    if min_ext is not None and max_ext_bound is not None and min_ext > max_ext_bound:
        raise ValueError(
            f"Invalid prop extent bounds: min_max_extent_m ({min_ext}) > max_max_extent_m ({max_ext_bound})."
        )
    g = read_glb_json(path)
    meshes = g.get("meshes", [])
    if not meshes:
        raise AssertionError(f"Prop GLB {path.name} contains 0 meshes!")
    if expected_meshes is not None and len(meshes) != expected_meshes:
        raise AssertionError(f"Prop GLB {path.name} mesh count={len(meshes)}, expected {expected_meshes}")

    nodes = g.get("nodes", [])
    world_mats = _compute_world_matrices(g) if nodes else {}
    mesh_node_mats: dict[int, list[list[float]]] = {}
    for ni, node in enumerate(nodes):
        if "mesh" in node:
            mesh_node_mats.setdefault(int(node["mesh"]), []).append(world_mats[ni])

    mins = [float("inf")] * 3
    maxs = [float("-inf")] * 3
    found_pos = False
    tangents_all_present = True
    checked_prims = 0

    for mi, m in enumerate(meshes):
        mname = m.get("name", f"mesh_{mi}")
        mats = mesh_node_mats.get(mi) or [_mat4_identity()]
        for pi, prim in enumerate(m.get("primitives", [])):
            attrs = prim.get("attributes", {})
            if attrs:
                checked_prims += 1
                if "TANGENT" not in attrs:
                    tangents_all_present = False
                    if require_tangents:
                        raise AssertionError(
                            f"Missing TANGENT attribute in prop {path.name}: mesh {mname!r} primitive {pi}."
                        )
            pos_idx = attrs.get("POSITION")
            if pos_idx is None:
                continue
            acc = g["accessors"][pos_idx]
            if "min" not in acc or "max" not in acc:
                continue
            found_pos = True
            lo = [float(v) for v in acc["min"]]
            hi = [float(v) for v in acc["max"]]
            corners = (
                (lo[0], lo[1], lo[2]),
                (lo[0], lo[1], hi[2]),
                (lo[0], hi[1], lo[2]),
                (lo[0], hi[1], hi[2]),
                (hi[0], lo[1], lo[2]),
                (hi[0], lo[1], hi[2]),
                (hi[0], hi[1], lo[2]),
                (hi[0], hi[1], hi[2]),
            )
            for mat in mats:
                for c in corners:
                    wx, wy, wz = _mat4_transform_point(mat, c)
                    mins[0] = min(mins[0], wx)
                    mins[1] = min(mins[1], wy)
                    mins[2] = min(mins[2], wz)
                    maxs[0] = max(maxs[0], wx)
                    maxs[1] = max(maxs[1], wy)
                    maxs[2] = max(maxs[2], wz)

    if not found_pos:
        raise AssertionError(f"Prop GLB {path.name} has no POSITION accessor bounds!")
    ext = [round(maxs[i] - mins[i], PROP_EXTENT_DECIMALS) for i in range(3)]
    max_ext = max(ext)
    if min_ext is not None and max_ext < min_ext:
        raise AssertionError(f"Prop {path.name} max extent {max_ext}m < min {min_ext}m")
    if max_ext_bound is not None and max_ext > max_ext_bound:
        raise AssertionError(f"Prop {path.name} max extent {max_ext}m > max {max_ext_bound}m")

    return {
        "file": str(path),
        "meshes": len(meshes),
        "mesh_names": [m.get("name", "") for m in meshes],
        "bbox_extents_m_yup": ext,
        "max_extent_m": max_ext,
        "tangents_all_present": tangents_all_present if checked_prims > 0 else None,
        "status": "PASS",
    }


def resolve_contract_from_rig_profile(profile_path: str | Path) -> cs.Gate3BContract:
    """Derive typed Gate-3B validation expectations directly from a BYORig/BYOMocap `RigProfile` JSON."""
    return cs.Gate3BContract.from_rig_profile_file(profile_path)


def main() -> None:
    ap = argparse.ArgumentParser(description="BYORig — Gate-3B Binary glTF 2.0 Contract Validator")
    ap.add_argument("--rig-profile", default="", help="Optional RigProfile JSON deriving def_prefix, WeaponSocket, Pure-LBS, extent & importer defaults")
    ap.add_argument("--model", default="", help="Path to rigged character/creature model .glb")
    ap.add_argument("--anims", default="", help="Path to decoupled animation-only .glb")
    ap.add_argument("--prop", default="", help="Path to standalone non-humanoid / static prop or weapon .glb")
    ap.add_argument("--def-prefix", default=None, help="Required deform joint prefix (default: DEF-; empty string disables check)")
    ap.add_argument("--expected-joints", type=int, default=None)
    ap.add_argument("--expected-meshes", type=int, default=None)
    ap.add_argument("--expected-prop-meshes", type=int, default=None)
    ap.add_argument("--min-max-extent", type=float, default=None, help="Optional min bound (m) on prop max bbox extent (defaults to 0.9x weapon_spec.length_m when RigProfile weapon_spec.enabled is true)")
    ap.add_argument("--max-max-extent", type=float, default=None, help="Optional max bound (m) on prop max bbox extent (defaults to 1.1x weapon_spec.length_m when RigProfile weapon_spec.enabled is true)")
    ap.add_argument(
        "--allow-animations",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Allow/forbid bundled animations inside --model (overrides RigProfile importer default)",
    )
    ap.add_argument("--require-tangents", action="store_true", help="Require TANGENT attributes on all exported mesh primitives")
    ap.add_argument("--weapon-socket", default=None, help="Optional WeaponSocket bone to verify (e.g. DEF-weapon_root)")
    ap.add_argument("--weapon-parent", default=None, help="Optional expected parent of WeaponSocket (e.g. DEF-spine.001)")
    ap.add_argument(
        "--require-weapon-socket-track",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Require WeaponSocket animation track in --anims (defaults to true when --rig-profile enables WeaponSocket; false otherwise)",
    )
    ap.add_argument("--weapon-socket-track-exempt", default="ROM_Test", help="Comma-separated animation names exempt from WeaponSocket track check")
    ap.add_argument("--expected-anims", default="", help="Optional comma-separated animation names required in --anims (or bundled --model when --allow-animations is enabled and --anims is omitted)")
    ap.add_argument("--json-out", default="", help="Optional output path for JSON audit report")
    args = ap.parse_args()

    if not (args.model or args.anims or args.prop):
        ap.error("Provide at least one of --model, --anims, or --prop")

    prof_defaults = resolve_contract_from_rig_profile(args.rig_profile) if args.rig_profile else cs.Gate3BContract()
    def_prefix = args.def_prefix if args.def_prefix is not None else prof_defaults.def_prefix
    weapon_socket = args.weapon_socket if args.weapon_socket is not None else prof_defaults.weapon_socket
    weapon_parent = args.weapon_parent if args.weapon_parent is not None else prof_defaults.weapon_parent
    expected_joints = args.expected_joints if args.expected_joints is not None else prof_defaults.expected_joints
    allow_animations = (
        bool(args.allow_animations) if args.allow_animations is not None else prof_defaults.allow_animations
    )
    require_weapon_socket_track = (
        bool(args.require_weapon_socket_track)
        if args.require_weapon_socket_track is not None
        else prof_defaults.require_weapon_socket_track
    )
    min_max_extent = args.min_max_extent if args.min_max_extent is not None else prof_defaults.min_max_extent_m
    max_max_extent = args.max_max_extent if args.max_max_extent is not None else prof_defaults.max_max_extent_m
    require_pure_lbs_4weights = prof_defaults.require_pure_lbs_4weights
    require_tangents = bool(args.require_tangents)
    exp_a = [s.strip() for s in args.expected_anims.split(",") if s.strip()] or None

    if exp_a and not args.anims and not (args.model and allow_animations):
        ap.error("--expected-anims requires --anims or (--model with --allow-animations enabled).")
    if args.anims and require_weapon_socket_track and not weapon_socket:
        ap.error("--require-weapon-socket-track requires a non-empty --weapon-socket (or armed --rig-profile).")
    if args.prop:
        try:
            if min_max_extent is not None:
                min_max_extent = cs.validate_non_negative_float(min_max_extent, "--min-max-extent")
            if max_max_extent is not None:
                max_max_extent = cs.validate_non_negative_float(max_max_extent, "--max-max-extent")
        except ValueError as exc:
            ap.error(str(exc))
        if min_max_extent is not None and max_max_extent is not None and min_max_extent > max_max_extent:
            ap.error(f"--min-max-extent ({min_max_extent}) cannot exceed --max-max-extent ({max_max_extent}).")

    report: dict = {}
    if args.model:
        r_m = verify_rigged_model(
            Path(args.model),
            def_prefix=def_prefix,
            expected_joints=expected_joints,
            expected_meshes=args.expected_meshes,
            weapon_socket=weapon_socket,
            weapon_parent=weapon_parent,
            allow_animations=allow_animations,
            expected_anims=(exp_a if (allow_animations and not args.anims) else None),
            require_pure_lbs_4weights=require_pure_lbs_4weights,
            require_tangents=require_tangents,
        )
        report["model"] = r_m
        print(
            f"[PASS] model: {Path(args.model).name} | joints={r_m['joints']} | meshes={r_m['meshes']} | "
            f"weapon_socket={r_m['weapon_socket']}->{r_m['weapon_parent']}"
        )

    if args.anims:
        exempt = {s.strip() for s in args.weapon_socket_track_exempt.split(",") if s.strip()}
        r_a = verify_anims_glb(
            Path(args.anims),
            def_prefix=def_prefix,
            expected_joints=expected_joints,
            expected_anims=exp_a,
            weapon_socket=weapon_socket,
            weapon_parent=weapon_parent,
            require_weapon_socket_track=require_weapon_socket_track,
            weapon_socket_track_exempt=exempt,
        )
        report["anims"] = r_a
        print(f"[PASS] anims: {Path(args.anims).name} | joints={r_a['joints']} | clips={len(r_a['animations'])}")

    if args.prop:
        r_p = verify_static_prop(
            Path(args.prop),
            expected_meshes=args.expected_prop_meshes,
            min_max_extent_m=min_max_extent,
            max_max_extent_m=max_max_extent,
            require_tangents=require_tangents,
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
