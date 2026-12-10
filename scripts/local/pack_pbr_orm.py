#!/usr/bin/env python3
"""BYORig — Stage 4 glTF 2.0 PBR ORM Channel Packer (`pack_pbr_orm.py`).

Pure Python (Pillow + NumPy; zero Blender required). Packs up to 3 grayscale PBR maps into a
single glTF 2.0 / Godot 4 / Unity / Unreal standard ORM texture:
  - R channel: Ambient Occlusion (default 1.0 = unoccluded)
  - G channel: Roughness         (default 0.75)
  - B channel: Metallic          (default 0.0 = dielectric)

Works for humanoids, creatures, garments, weapons, and props. Cuts GPU texture fetches 3x.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np


def _load_gray(path: Path, size: tuple[int, int] | None) -> tuple[np.ndarray, tuple[int, int]]:
    from PIL import Image

    with Image.open(path) as raw:
        im = raw.convert("L")
        if size is not None and im.size != size:
            im = im.resize(size, Image.Resampling.LANCZOS)
        return np.asarray(im, dtype=np.float32) / 255.0, im.size


def pack_orm_arrays(
    ao: np.ndarray | None = None,
    roughness: np.ndarray | None = None,
    metallic: np.ndarray | None = None,
    size: tuple[int, int] | None = None,
    default_ao: float = 1.0,
    default_roughness: float = 0.75,
    default_metallic: float = 0.0,
    ao_strength: float = 1.0,
    roughness_range: tuple[float, float] | None = None,
) -> np.ndarray:
    """Pack `(ao, roughness, metallic)` float32 [0..1] arrays into an RGB uint8 ORM image array."""
    if size is None:
        ref = next((a for a in (ao, roughness, metallic) if a is not None), None)
        w, h = (int(ref.shape[1]), int(ref.shape[0])) if ref is not None else (2048, 2048)
    else:
        w, h = size
    r = np.full((h, w), default_ao, dtype=np.float32) if ao is None else ao.astype(np.float32)
    g = np.full((h, w), default_roughness, dtype=np.float32) if roughness is None else roughness.astype(np.float32)
    b = np.full((h, w), default_metallic, dtype=np.float32) if metallic is None else metallic.astype(np.float32)

    if ao is not None and abs(ao_strength - 1.0) > 1e-4:
        r = 1.0 - (1.0 - r) * ao_strength
    if roughness_range is not None:
        r_min, r_max = roughness_range
        g = np.clip(g, r_min, r_max)

    rgb = np.stack([np.clip(r, 0.0, 1.0), np.clip(g, 0.0, 1.0), np.clip(b, 0.0, 1.0)], axis=-1)
    return (rgb * 255.0).round().astype(np.uint8)


def pack_orm_files(
    out_path: Path,
    ao_path: Path | None = None,
    roughness_path: Path | None = None,
    metallic_path: Path | None = None,
    size: int | None = None,
    default_ao: float = 1.0,
    default_roughness: float = 0.75,
    default_metallic: float = 0.0,
    ao_strength: float = 1.0,
    roughness_range: tuple[float, float] | None = None,
) -> Path:
    """Load optional AO/Roughness/Metallic PNGs and save a clean, metadata-free glTF 2.0 ORM PNG."""
    from PIL import Image

    target_size: tuple[int, int] | None = (size, size) if size else None
    ao_arr = rough_arr = metal_arr = None

    for label, candidate in (("ao", ao_path), ("roughness", roughness_path), ("metallic", metallic_path)):
        if candidate is not None and not candidate.exists():
            raise FileNotFoundError(f"Missing {label} input map: {candidate}")

    for candidate in (roughness_path, ao_path, metallic_path):
        if target_size is None and candidate is not None:
            with Image.open(candidate) as im_probe:
                target_size = im_probe.size
            break
    if target_size is None:
        target_size = (2048, 2048)

    if ao_path is not None:
        ao_arr, target_size = _load_gray(ao_path, target_size)
    if roughness_path is not None:
        rough_arr, target_size = _load_gray(roughness_path, target_size)
    if metallic_path is not None:
        metal_arr, target_size = _load_gray(metallic_path, target_size)

    orm_u8 = pack_orm_arrays(
        ao=ao_arr,
        roughness=rough_arr,
        metallic=metal_arr,
        size=target_size,
        default_ao=default_ao,
        default_roughness=default_roughness,
        default_metallic=default_metallic,
        ao_strength=ao_strength,
        roughness_range=roughness_range,
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(orm_u8, mode="RGB").save(out_path, format="PNG", optimize=True)
    print(f"[ORM-PACK] Saved {out_path} ({target_size[0]}x{target_size[1]}, R=AO G=Rough B=Metal)", flush=True)
    return out_path


def main() -> None:
    ap = argparse.ArgumentParser(description="BYORig — Stage 4 glTF 2.0 PBR ORM Channel Packer (R=AO, G=Roughness, B=Metallic)")
    ap.add_argument("--out", required=True, help="Output ORM PNG path (e.g. textures/asset_orm.png)")
    ap.add_argument("--ao", default="", help="Optional Ambient Occlusion map path (R channel)")
    ap.add_argument("--roughness", default="", help="Optional Roughness map path (G channel)")
    ap.add_argument("--metallic", default="", help="Optional Metallic map path (B channel)")
    ap.add_argument("--size", type=int, default=0, help="Optional square output size (defaults to first input map size)")
    ap.add_argument("--default-ao", type=float, default=1.0)
    ap.add_argument("--default-roughness", type=float, default=0.75)
    ap.add_argument("--default-metallic", type=float, default=0.0)
    ap.add_argument("--ao-strength", type=float, default=1.0, help="AO contrast blend in [0..1] (default: 1.0)")
    ap.add_argument("--roughness-range", default="", help="Optional clamp min,max (e.g. 0.55,0.92)")
    args = ap.parse_args()

    r_range = None
    if args.roughness_range:
        parts = [float(x) for x in args.roughness_range.split(",")]
        if len(parts) != 2:
            ap.error("--roughness-range must be two comma-separated floats: min,max")
        r_range = (parts[0], parts[1])

    pack_orm_files(
        out_path=Path(args.out),
        ao_path=Path(args.ao) if args.ao else None,
        roughness_path=Path(args.roughness) if args.roughness else None,
        metallic_path=Path(args.metallic) if args.metallic else None,
        size=args.size or None,
        default_ao=args.default_ao,
        default_roughness=args.default_roughness,
        default_metallic=args.default_metallic,
        ao_strength=args.ao_strength,
        roughness_range=r_range,
    )
    print("BYORIG_ORM_PACK=OK")


if __name__ == "__main__":
    main()
