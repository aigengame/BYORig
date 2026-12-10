#!/usr/bin/env python3
"""BYORig — Stage 3 Model Cacher (HuggingFace -> Google Drive shared infra root).

Caches ComfyUI Pixal3D Multi-View, TRELLIS.2 Shape/Texture VAEs, DINOv3 CLIP Vision,
and BiRefNet background removal weights to `gdrive:byorig/01_models/`.
Asset-agnostic: works identically for humanoids, creatures, garments, weapons, and props.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path


def run(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess:
    print(f"$ {' '.join(cmd)}", flush=True)
    return subprocess.run(cmd, check=check)


def ensure_huggingface_hub() -> None:
    try:
        import huggingface_hub  # noqa: F401
        return
    except ImportError:
        pass
    if shutil.which("uv"):
        run(["uv", "pip", "install", "--python", sys.executable, "-q", "-U", "huggingface_hub", "hf_transfer"])
    else:
        run([sys.executable, "-m", "pip", "install", "-q", "-U", "huggingface_hub", "hf_transfer"])


def ensure_tools(rclone_conf: Path) -> None:
    if not shutil.which("rclone"):
        raise FileNotFoundError(
            "Missing `rclone` binary on PATH. Install via `apt-get install -y rclone` (Linux/Colab) or `brew install rclone` (macOS)."
        )
    if not rclone_conf.exists():
        raise FileNotFoundError(
            f"Missing rclone config at {rclone_conf}; pass --rclone-conf <path> (e.g. ~/.rclone.conf or /content/.rclone.conf)."
        )
    ensure_huggingface_hub()
    os.environ["HF_HUB_ENABLE_HF_TRANSFER"] = "1"
    os.environ["HF_XET_HIGH_PERFORMANCE"] = "1"


def drive_has_file(remote: str, rclone_conf: Path, rel_path: str, min_bytes: int = 10_000_000) -> bool:
    res = subprocess.run(
        ["rclone", "--config", str(rclone_conf), "lsjson", f"{remote}/{rel_path}"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if res.returncode != 0 or not res.stdout.strip():
        return False
    try:
        items = json.loads(res.stdout)
        return bool(items) and int(items[0].get("Size", 0)) >= min_bytes
    except Exception:
        return False


def build_download_list(precision: str) -> list[tuple[str, str, str, str]]:
    downloads: list[tuple[str, str, str, str]] = []
    if precision in ("bf16", "both"):
        downloads.append(
            (
                "Comfy-Org/Pixal3D",
                "diffusion_models/pixal3d_multiview_bf16.safetensors",
                "01_models/diffusion_models",
                "pixal3d_multiview_bf16.safetensors",
            )
        )
    if precision in ("int8", "both"):
        downloads.append(
            (
                "Comfy-Org/Pixal3D",
                "diffusion_models/pixal3d_multiview_int8_convrot.safetensors",
                "01_models/diffusion_models",
                "pixal3d_multiview_int8_convrot.safetensors",
            )
        )
    downloads.extend(
        [
            (
                "Comfy-Org/Pixal3D",
                "clip_vision/dino_v3_L_naf_fp32.safetensors",
                "01_models/clip_vision",
                "dino_v3_L_naf_fp32.safetensors",
            ),
            (
                "Comfy-Org/Pixal3D",
                "vae/trellis_2_shape_vae_bf16.safetensors",
                "01_models/vae",
                "trellis_2_shape_vae_bf16.safetensors",
            ),
            (
                "Comfy-Org/Pixal3D",
                "vae/trellis_2_texture_vae_bf16.safetensors",
                "01_models/vae",
                "trellis_2_texture_vae_bf16.safetensors",
            ),
            (
                "Comfy-Org/BiRefNet",
                "background_removal/birefnet.safetensors",
                "01_models/background_removal",
                "birefnet.safetensors",
            ),
        ]
    )
    return downloads


def main() -> None:
    ap = argparse.ArgumentParser(description="BYORig — Cache 3D generation weights to Google Drive")
    ap.add_argument("--drive-remote", default="gdrive:byorig", help="Shared BYORig Drive root (default: gdrive:byorig)")
    ap.add_argument("--rclone-conf", default="/content/.rclone.conf", help="Path to rclone.conf")
    ap.add_argument("--stage-dir", default="/content/byorig_dl_stage", help="Temporary local staging dir")
    ap.add_argument(
        "--precision",
        choices=("bf16", "int8", "both"),
        default="bf16",
        help="Pixal3D UNet precision weights to cache (bf16 for G4 >=36GB, int8 for L4 24GB, or both)",
    )
    args = ap.parse_args()

    remote = args.drive_remote.rstrip("/")
    rclone_conf = Path(args.rclone_conf)
    stage = Path(args.stage_dir)
    stage.mkdir(parents=True, exist_ok=True)

    ensure_tools(rclone_conf)
    from huggingface_hub import hf_hub_download

    manifest = []
    for repo, hf_fn, sub, out_fn in build_download_list(args.precision):
        rel = f"{sub}/{out_fn}"
        if drive_has_file(remote, rclone_conf, rel):
            print(f"[SKIP] Already on Drive: {rel}", flush=True)
            manifest.append({"file": rel, "status": "cached"})
            continue

        t0 = time.time()
        print(f"\n[DL] {repo} :: {hf_fn} -> {rel}", flush=True)
        try:
            local_p = Path(hf_hub_download(repo_id=repo, filename=hf_fn, local_dir=str(stage)))
            sz_gb = local_p.stat().st_size / 1e9
            print(f"[PUSH] {sz_gb:.2f} GB -> {remote}/{rel} ...", flush=True)
            run(
                [
                    "rclone",
                    "--config",
                    str(rclone_conf),
                    "copyto",
                    str(local_p),
                    f"{remote}/{rel}",
                    "--drive-chunk-size=64M",
                    "--stats=15s",
                    "--stats-one-line",
                    "-v",
                ]
            )
            local_p.unlink(missing_ok=True)
            stage_hf_cache = stage / ".cache"
            if stage_hf_cache.exists():
                shutil.rmtree(stage_hf_cache, ignore_errors=True)
            dt = time.time() - t0
            print(f"[OK] {rel} ({sz_gb:.2f} GB in {dt:.1f}s)", flush=True)
            manifest.append({"file": rel, "size_gb": round(sz_gb, 3), "status": "uploaded"})
        except Exception as exc:
            print(f"[ERR] {repo}::{hf_fn} -> {exc}", flush=True)
            manifest.append({"file": rel, "status": f"ERROR: {exc}"})

    mpath = stage / "byorig_models_manifest.json"
    mpath.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    run(["rclone", "--config", str(rclone_conf), "copyto", str(mpath), f"{remote}/01_models/byorig_models_manifest.json"])
    print("\n=== FINAL BYORIG DRIVE MODEL TREE ===", flush=True)
    run(["rclone", "--config", str(rclone_conf), "ls", f"{remote}/01_models"])
    failed = [m for m in manifest if str(m.get("status", "")).startswith("ERROR:")]
    if failed:
        raise RuntimeError(f"Failed to cache {len(failed)} model(s): {[m['file'] for m in failed]}")
    print("BYORIG_MODEL_CACHE_COMPLETE=OK", flush=True)


if __name__ == "__main__":
    main()
