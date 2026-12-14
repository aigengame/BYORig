#!/usr/bin/env python3
"""BYORig — Stage 3 Multi-View 3D Generation & Gate-2 Geometry Audit (ComfyUI Pixal3D + TRELLIS.2).

Manifest-driven & asset-agnostic: generates raw textured `.glb` meshes for humanoids,
garments, weapons, props, and quadruped/non-humanoid creatures on Colab G4 (BF16) or L4 (INT8).

Fail-closed policy: NEVER silently falls back to non-Pixal3D/TRELLIS.2 3D models on error.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

# Stage 3 operational defaults & Gate-2 humanoid geometry audit constants
DEFAULT_COMFY_PORT = 8188  # Local ComfyUI HTTP API port
DEFAULT_TARGET_FACES = 100000  # Default TRELLIS.2 remesh target face budget
DEFAULT_TEX_SIZE = 2048  # Default TRELLIS.2 PBR texture resolution (px)
DEFAULT_SEED = 42  # Deterministic generation seed when omitted
DEFAULT_FOV_DEG = 20.0  # Default multi-view camera vertical FOV (deg)
DEFAULT_JOB_TIMEOUT_S = 600  # Per-job ComfyUI inference timeout (s)
VALID_ASSET_ROLES: tuple[str, ...] = ("body", "garment", "prop", "creature")
NORM_DIM_EPS_M = 1e-4  # Floor denominator (m) avoiding division by zero during metric scaling
BYTES_PER_MB = 1e6  # Decimal megabyte divisor for GLB size telemetry
METERS_TO_CM = 100.0  # Metric unit conversion (m -> cm)
HUMANOID_TORSO_Z_MIN_RATIO = 0.40  # Lower torso height fraction for L/R symmetry median
HUMANOID_TORSO_Z_MAX_RATIO = 0.75  # Upper torso height fraction for L/R symmetry median
HUMANOID_MIN_BAND_VERTS = 50  # Minimum vertex samples required in a torso/armpit slice
HUMANOID_ARMPIT_HEIGHT_FRACS: tuple[float, ...] = (0.66, 0.68, 0.70, 0.725)  # Armpit clearance probe heights
HUMANOID_ARMPIT_BAND_HALF_M = 0.015  # Vertical half-thickness (m) of armpit slice band
HUMANOID_ARMPIT_MIN_GAP_M = 0.025  # Minimum horizontal gap (m) counted as an armpit separation
COMFY_SHUTDOWN_WAIT_S = 10  # Graceful wait (s) before killing ComfyUI child process
API_GET_TIMEOUT_S = 60  # HTTP GET timeout (s) for local ComfyUI API
API_POST_TIMEOUT_S = 120  # HTTP POST timeout (s) for local ComfyUI API
HTTP_ERR_LOG_CHARS = 2000  # Max HTTP error response chars logged on failure
COMFY_VRAM_FREE_WAIT_S = 2.0  # Delay (s) after /free before queueing next job
COMFY_POLL_INTERVAL_S = 3.0  # Polling interval (s) for ComfyUI /history/{prompt_id}
BF16_MIN_VRAM_MB = 36000  # Minimum GPU VRAM (MB) to run BF16 Pixal3D UNet instead of INT8
MIN_MODEL_FILE_BYTES = 10_000_000  # Minimum cached weight size (bytes) treated as valid
BYTES_PER_GB = 1e9  # Decimal gigabyte divisor for model download telemetry
COMFY_STARTUP_POLL_ATTEMPTS = 90  # Max startup readiness probes before failing ComfyUI launch
COMFY_STARTUP_POLL_INTERVAL_S = 2.0  # Delay (s) between ComfyUI startup readiness probes
COMFY_LOG_TAIL_CHARS = 4000  # Tail chars printed from ComfyUI log on startup failure
PIXAL3D_REQUIRED_VIEWS = 4  # Exact orthographic view count [front, left, back, right]
PIXAL3D_CROP_SIZE_PX = 1024  # Pixal3D ImageCropToMask & Save3DAdvanced preview resolution (px)
PIXAL3D_CROP_PAD_FACTOR = 1.1  # Mask crop padding factor for multi-view conditioning
TRELLIS2_MAX_AO_RES_PX = 2048  # Upper cap (px) on TRELLIS.2 BakeAmbientOcclusion resolution


def validate_manifest_target_height_m(job: dict) -> float:
    """Require an explicit finite positive non-bool `target_height_m` on every AssetManifest job."""
    job_name = job.get("name", "<unnamed>")
    if "target_height_m" not in job or job["target_height_m"] is None:
        raise ValueError(
            f"Missing required field 'target_height_m' in AssetManifest job {job_name!r} "
            "(asset-instance dimensions must be explicitly configured; zero code fallback)."
        )
    raw = job["target_height_m"]
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise ValueError(
            f"AssetManifest job {job_name!r} target_height_m must be a finite positive number, got {raw!r}"
        )
    val = float(raw)
    if not math.isfinite(val) or val <= 0.0:
        raise ValueError(
            f"AssetManifest job {job_name!r} target_height_m must be a finite positive number, got {raw!r}"
        )
    return val


def run(cmd: list[str], check: bool = True, cwd: str | None = None) -> subprocess.CompletedProcess:
    print(f"$ {' '.join(cmd)}", flush=True)
    return subprocess.run(cmd, check=check, cwd=cwd)


def api_get(port: int, path: str) -> dict:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=API_GET_TIMEOUT_S) as r:
        return json.loads(r.read().decode())


def api_post(port: int, path: str, payload: dict) -> dict:
    data = json.dumps(payload).encode()
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=API_POST_TIMEOUT_S) as r:
            body = r.read().decode().strip()
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as e:
        err_body = e.read().decode(errors="replace")
        print(f"[HTTP {e.code}] {path} -> {err_body[:HTTP_ERR_LOG_CHARS]}", flush=True)
        raise


def free_vram(port: int) -> None:
    try:
        api_post(port, "/free", {"unload_models": True, "free_memory": True})
        time.sleep(COMFY_VRAM_FREE_WAIT_S)
    except Exception as e:
        print(f"[WARN] /free failed: {e}", flush=True)


def submit_and_wait(port: int, prompt_dict: dict, label: str, timeout_s: int = DEFAULT_JOB_TIMEOUT_S) -> dict:
    t0 = time.time()
    resp = api_post(port, "/prompt", {"prompt": prompt_dict})
    pid = resp["prompt_id"]
    print(f"[COMFY] Queued {label} -> prompt_id={pid}", flush=True)
    while True:
        hist = api_get(port, f"/history/{pid}")
        if pid in hist:
            entry = hist[pid]
            status = entry.get("status", {})
            if status.get("status_str") == "error":
                print(f"[ERROR] ComfyUI execution failed for {label}:", flush=True)
                print(json.dumps(status, indent=2), flush=True)
                raise RuntimeError(f"ComfyUI failed on {label}")
            print(f"[COMFY] Completed {label} in {time.time() - t0:.1f}s", flush=True)
            return entry.get("outputs", {})
        if time.time() - t0 > timeout_s:
            raise TimeoutError(f"ComfyUI timeout ({timeout_s}s) on {label}")
        time.sleep(COMFY_POLL_INTERVAL_S)


def check_gpu() -> tuple[str, int]:
    gpu_raw = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"],
        text=True,
        encoding="utf-8",
        errors="replace",
    ).strip()
    vram_mb = int(
        subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        .strip()
        .splitlines()[0]
    )
    print(f"[GPU] {gpu_raw} | VRAM={vram_mb} MB", flush=True)
    return gpu_raw, vram_mb


def select_unet_name(vram_mb: int, unet_override: str = "") -> str:
    if unet_override:
        return unet_override
    return "pixal3d_multiview_bf16.safetensors" if vram_mb >= BF16_MIN_VRAM_MB else "pixal3d_multiview_int8_convrot.safetensors"


def _rclone_pull_model(rclone_remote: str, rclone_conf: Path, rel_p: Path, dst_p: Path) -> bool:
    """Copy a cached model from Google Drive onto local NVMe via rclone (never slow FUSE)."""
    if not rclone_remote:
        return False
    if not rclone_conf.exists():
        print(f"[WARN] --rclone-remote set, but missing rclone config at {rclone_conf}; skipping rclone.", flush=True)
        return False
    if not shutil.which("rclone"):
        print("[WARN] --rclone-remote set, but `rclone` binary is not on PATH; skipping rclone.", flush=True)
        return False
    remote_path = f"{rclone_remote.rstrip('/')}/01_models/{rel_p.as_posix()}"
    t0 = time.time()
    print(f"[RCLONE-DL] {remote_path} -> {dst_p} ...", flush=True)
    res = subprocess.run(
        ["rclone", "--config", str(rclone_conf), "copyto", remote_path, str(dst_p), "--stats=15s", "--stats-one-line"],
        check=False,
    )
    if res.returncode == 0 and dst_p.exists() and dst_p.stat().st_size > MIN_MODEL_FILE_BYTES:
        print(f"[RCLONE-OK] {dst_p.name} ({dst_p.stat().st_size / BYTES_PER_GB:.2f} GB in {time.time() - t0:.1f}s)", flush=True)
        return True
    dst_p.unlink(missing_ok=True)
    return False


def stage_models(
    comfy_dir: Path,
    unet_name: str,
    local_model_root: Path | None = None,
    rclone_remote: str = "",
    rclone_conf: Path | None = None,
    prefer_rclone: bool = False,
) -> None:
    """Stage required weights onto local NVMe.

    Default fast path on Colab GPU: direct HuggingFace Xet download to local NVMe (~15-45s),
    with optional automatic `rclone copyto` fallback from `gdrive:byorig/01_models/`.
    Avoid symlinking directly from a FUSE-mounted `/content/drive/` path (4-8x slower I/O).
    """
    os.environ["HF_XET_HIGH_PERFORMANCE"] = "1"
    hf_hub_download = None

    if local_model_root and str(local_model_root).startswith("/content/drive"):
        print(
            f"[WARN] --model-cache-dir points to a Google Drive FUSE mount ({local_model_root}). "
            "FUSE reads are 4-8x slower than local NVMe; prefer direct HF Xet (default) or --rclone-remote.",
            flush=True,
        )

    conf_path = rclone_conf or Path("/content/.rclone.conf")
    specs = [
        ("Comfy-Org/Pixal3D", f"diffusion_models/{unet_name}", Path("diffusion_models") / unet_name),
        ("Comfy-Org/Pixal3D", "clip_vision/dino_v3_L_naf_fp32.safetensors", Path("clip_vision/dino_v3_L_naf_fp32.safetensors")),
        ("Comfy-Org/Pixal3D", "vae/trellis_2_shape_vae_bf16.safetensors", Path("vae/trellis_2_shape_vae_bf16.safetensors")),
        ("Comfy-Org/Pixal3D", "vae/trellis_2_texture_vae_bf16.safetensors", Path("vae/trellis_2_texture_vae_bf16.safetensors")),
        ("Comfy-Org/BiRefNet", "background_removal/birefnet.safetensors", Path("background_removal/birefnet.safetensors")),
    ]
    for repo, remote_fn, rel_p in specs:
        dst_p = comfy_dir / "models" / rel_p
        dst_p.parent.mkdir(parents=True, exist_ok=True)
        if dst_p.exists() and dst_p.stat().st_size > MIN_MODEL_FILE_BYTES:
            print(f"[SKIP] Cached on NVMe: {dst_p.name}", flush=True)
            continue
        if local_model_root:
            cached = local_model_root / rel_p
            if cached.exists() and cached.stat().st_size > MIN_MODEL_FILE_BYTES:
                if dst_p.is_symlink() or dst_p.exists():
                    dst_p.unlink()
                dst_p.symlink_to(cached)
                print(f"[CACHE-LINK] {dst_p.name} -> {cached}", flush=True)
                continue

        if prefer_rclone and _rclone_pull_model(rclone_remote, conf_path, rel_p, dst_p):
            continue

        t0 = time.time()
        print(f"[HF-DL] {repo} :: {remote_fn} ...", flush=True)
        try:
            if hf_hub_download is None:
                from huggingface_hub import hf_hub_download as _hf_dl

                hf_hub_download = _hf_dl
            src_p = Path(hf_hub_download(repo_id=repo, filename=remote_fn))
            if dst_p.is_symlink() or dst_p.exists():
                dst_p.unlink()
            dst_p.symlink_to(src_p)
            print(f"[HF-OK] {dst_p.name} ({src_p.stat().st_size / BYTES_PER_GB:.2f} GB in {time.time() - t0:.1f}s)", flush=True)
        except Exception as exc:
            if not prefer_rclone and _rclone_pull_model(rclone_remote, conf_path, rel_p, dst_p):
                print(f"[WARN] HF download failed ({exc}); recovered from {rclone_remote}.", flush=True)
                continue
            raise


def stage_inputs(comfy_dir: Path, input_dir: Path, jobs: list[dict]) -> list[str]:
    """Copy ONLY view images explicitly referenced by `jobs` (plus mirror sources) into `comfy_dir/input`."""
    from PIL import Image, ImageOps

    comfy_in = comfy_dir / "input"
    comfy_in.mkdir(parents=True, exist_ok=True)
    needed: set[str] = set()
    for job in jobs:
        mirror_targets = set((job.get("mirror_from") or {}).keys())
        for v in job.get("views", []):
            if v not in mirror_targets:
                needed.add(v)
        for src_name in (job.get("mirror_from") or {}).values():
            needed.add(src_name)

    staged: list[str] = []
    for fname in sorted(needed):
        src = input_dir / fname
        if not src.is_file():
            raise FileNotFoundError(f"Missing required job view image: {src}")
        shutil.copy2(src, comfy_in / fname)
        staged.append(fname)

    for job in jobs:
        for dst_name, src_name in (job.get("mirror_from") or {}).items():
            src_p = comfy_in / src_name
            dst_p = comfy_in / dst_name
            if not src_p.is_file():
                raise FileNotFoundError(f"Missing mirror source image: {src_p}")
            with Image.open(src_p) as src_im:
                ImageOps.mirror(src_im).save(dst_p)
            staged.append(dst_name)
            print(f"[MIRROR] {src_name} -> {dst_name}", flush=True)
    return staged


def find_fresh_job_glb(search_root: Path, job_name: str, min_mtime: float) -> Path | None:
    """Locate the newest GLB produced for `job_name` without prefix-colliding with sibling jobs (e.g. hero vs hero_tunic).

    Matches exact `<job_name>.glb`, `<job_name>_00001.glb`, and ComfyUI Save3DAdvanced's `<job_name>_00001_.glb`.
    """
    pat = re.compile(rf"^{re.escape(job_name)}(?:_\d+_?)?$")
    matches = sorted(
        (p for p in search_root.rglob("*.glb") if pat.fullmatch(p.stem) and p.stat().st_mtime >= min_mtime),
        key=lambda x: x.stat().st_mtime,
        reverse=True,
    )
    return matches[0] if matches else None


def start_comfy_server(comfy_dir: Path, comfy_python: str, port: int, log_path: Path) -> tuple[subprocess.Popen, object]:
    logf = open(log_path, "w", encoding="utf-8")  # noqa: SIM115
    proc = subprocess.Popen(
        [comfy_python, "main.py", "--listen", "127.0.0.1", "--port", str(port), "--disable-auto-launch"],
        cwd=str(comfy_dir),
        stdout=logf,
        stderr=subprocess.STDOUT,
    )
    for _ in range(COMFY_STARTUP_POLL_ATTEMPTS):
        try:
            info = api_get(port, "/object_info/Pixal3DMultiViewConditioning")
            if "Pixal3DMultiViewConditioning" in info:
                print(f"[COMFY] Server READY on :{port} & native Pixal3DMultiViewConditioning verified!", flush=True)
                return proc, logf
        except Exception:
            pass
        if proc.poll() is not None:
            logf.close()
            print(log_path.read_text(encoding="utf-8", errors="replace")[-COMFY_LOG_TAIL_CHARS:], flush=True)
            raise RuntimeError("ComfyUI server exited prematurely!")
        time.sleep(COMFY_STARTUP_POLL_INTERVAL_S)
    proc.terminate()
    try:
        proc.wait(timeout=COMFY_SHUTDOWN_WAIT_S)
    except subprocess.TimeoutExpired:
        proc.kill()
    logf.close()
    print(log_path.read_text(encoding="utf-8", errors="replace")[-COMFY_LOG_TAIL_CHARS:], flush=True)
    startup_timeout_s = int(COMFY_STARTUP_POLL_ATTEMPTS * COMFY_STARTUP_POLL_INTERVAL_S)
    raise RuntimeError(f"ComfyUI server failed to expose Pixal3DMultiViewConditioning within {startup_timeout_s}s!")


def inspect_required_nodes(port: int) -> dict:
    needed = [
        "Pixal3DMultiViewConditioning",
        "EmptyTrellis2LatentStructure",
        "Trellis2ShapeStage",
        "Trellis2UpsampleStage",
        "Trellis2TextureStage",
        "VaeDecodeStructureTrellis2",
        "VaeDecodeShapeTrellis",
        "VaeDecodeTextureTrellis",
        "RemeshMesh",
        "DecimateMesh",
        "MeshSmoothNormals",
        "UnwrapMesh",
        "BakeTextureFromVoxel",
        "BakeNormalMapFromMesh",
        "BakeAmbientOcclusion",
        "ApplyTextureToMesh",
        "MeshToFile3D",
        "Save3DAdvanced",
        "LoadBackgroundRemovalModel",
        "RemoveBackground",
        "ImageCropToMask",
        "CFGOverride",
        "RescaleCFG",
        "ModelSamplingSD3",
    ]
    missing = []
    node_sigs = {}
    for nm in needed:
        try:
            d = api_get(port, f"/object_info/{nm}")
            if nm not in d:
                missing.append(nm)
            else:
                node_sigs[nm] = d[nm].get("input", {})
        except Exception:
            missing.append(nm)
    print(f"[NODES] Checked {len(needed)} core nodes, missing={missing}", flush=True)
    if missing:
        raise RuntimeError(f"Missing required ComfyUI nodes (FAIL-CLOSED): {missing}")
    return node_sigs


def build_pixal3d_multiview_prompt(
    node_sigs: dict,
    unet_name: str,
    views: list[str],
    out_prefix: str,
    target_faces: int = DEFAULT_TARGET_FACES,
    tex_size: int = DEFAULT_TEX_SIZE,
    fov: float = DEFAULT_FOV_DEG,
    seed: int = DEFAULT_SEED,
) -> dict:
    """Build ComfyUI API prompt matching `workflows/3d_pixal3d_multi_views_official.json`."""
    if len(views) != PIXAL3D_REQUIRED_VIEWS:
        raise ValueError(
            f"Pixal3DMultiViewConditioning requires {PIXAL3D_REQUIRED_VIEWS} views [front, left, back, right], got {len(views)}"
        )

    def fill_defaults(cls: str, overrides: dict) -> dict:
        req = node_sigs.get(cls, {}).get("required", {})
        opt = node_sigs.get(cls, {}).get("optional", {})
        res = {}
        for k, spec in {**req, **opt}.items():
            if k in overrides:
                res[k] = overrides[k]
            elif isinstance(spec, list) and len(spec) >= 2 and isinstance(spec[1], dict) and "default" in spec[1]:
                res[k] = spec[1]["default"]
        res.update(overrides)
        return res

    f_img, l_img, b_img, r_img = views
    return {
        "193": {"class_type": "LoadBackgroundRemovalModel", "inputs": {"bg_removal_name": "birefnet.safetensors"}},
        "15": {"class_type": "CLIPVisionLoader", "inputs": {"clip_name": "dino_v3_L_naf_fp32.safetensors"}},
        "117": {"class_type": "VAELoader", "inputs": {"vae_name": "trellis_2_shape_vae_bf16.safetensors"}},
        "118": {"class_type": "VAELoader", "inputs": {"vae_name": "trellis_2_texture_vae_bf16.safetensors"}},
        "319": {"class_type": "UNETLoader", "inputs": {"unet_name": unet_name, "weight_dtype": "default"}},
        "401": {"class_type": "LoadImage", "inputs": {"image": f_img}},
        "402": {"class_type": "LoadImage", "inputs": {"image": l_img}},
        "403": {"class_type": "LoadImage", "inputs": {"image": b_img}},
        "404": {"class_type": "LoadImage", "inputs": {"image": r_img}},
        "411": {"class_type": "RemoveBackground", "inputs": {"bg_removal_model": ["193", 0], "image": ["401", 0]}},
        "412": {"class_type": "RemoveBackground", "inputs": {"bg_removal_model": ["193", 0], "image": ["402", 0]}},
        "413": {"class_type": "RemoveBackground", "inputs": {"bg_removal_model": ["193", 0], "image": ["403", 0]}},
        "414": {"class_type": "RemoveBackground", "inputs": {"bg_removal_model": ["193", 0], "image": ["404", 0]}},
        "421": {"class_type": "ImageCropToMask", "inputs": {"images": ["401", 0], "masks": ["411", 0], "width": PIXAL3D_CROP_SIZE_PX, "height": PIXAL3D_CROP_SIZE_PX, "pad_factor": PIXAL3D_CROP_PAD_FACTOR, "grow_mask": 0, "background": "#000000"}},
        "422": {"class_type": "ImageCropToMask", "inputs": {"images": ["402", 0], "masks": ["412", 0], "width": PIXAL3D_CROP_SIZE_PX, "height": PIXAL3D_CROP_SIZE_PX, "pad_factor": PIXAL3D_CROP_PAD_FACTOR, "grow_mask": 0, "background": "#000000"}},
        "423": {"class_type": "ImageCropToMask", "inputs": {"images": ["403", 0], "masks": ["413", 0], "width": PIXAL3D_CROP_SIZE_PX, "height": PIXAL3D_CROP_SIZE_PX, "pad_factor": PIXAL3D_CROP_PAD_FACTOR, "grow_mask": 0, "background": "#000000"}},
        "424": {"class_type": "ImageCropToMask", "inputs": {"images": ["404", 0], "masks": ["414", 0], "width": PIXAL3D_CROP_SIZE_PX, "height": PIXAL3D_CROP_SIZE_PX, "pad_factor": PIXAL3D_CROP_PAD_FACTOR, "grow_mask": 0, "background": "#000000"}},
        "324": {
            "class_type": "Pixal3DMultiViewConditioning",
            "inputs": {
                "clip_vision_model": ["15", 0],
                "front": ["421", 0],
                "left": ["422", 0],
                "back": ["423", 0],
                "right": ["424", 0],
                "fov": fov,
            },
        },
        "199": {"class_type": "CFGOverride", "inputs": {"model": ["319", 0], "cfg": 1.0, "start_percent": 0.667, "end_percent": 1.0}},
        "125": {"class_type": "RescaleCFG", "inputs": {"model": ["199", 0], "multiplier": 0.7}},
        "108": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["125", 0], "shift": 5.0}},
        "87": {"class_type": "EmptyTrellis2LatentStructure", "inputs": {"batch_size": 1}},
        "3": {"class_type": "KSampler", "inputs": {"model": ["108", 0], "positive": ["324", 0], "negative": ["324", 1], "latent_image": ["87", 0], "seed": seed + 14, "steps": 12, "cfg": 7.5, "sampler_name": "euler", "scheduler": "normal", "denoise": 1.0}},
        "119": {"class_type": "VaeDecodeStructureTrellis2", "inputs": {"samples": ["3", 0], "vae": ["117", 0], "resolution": "32"}},
        "279": {"class_type": "CFGOverride", "inputs": {"model": ["319", 0], "cfg": 1.0, "start_percent": 0.769, "end_percent": 1.0}},
        "126": {"class_type": "RescaleCFG", "inputs": {"model": ["279", 0], "multiplier": 0.5}},
        "91": {"class_type": "Trellis2ShapeStage", "inputs": {"positive": ["324", 0], "negative": ["324", 1], "voxel": ["119", 0]}},
        "18": {"class_type": "KSampler", "inputs": {"model": ["126", 0], "positive": ["91", 0], "negative": ["91", 1], "latent_image": ["91", 2], "seed": seed, "steps": 20, "cfg": 7.5, "sampler_name": "euler", "scheduler": "normal", "denoise": 1.0}},
        "94": {"class_type": "Trellis2UpsampleStage", "inputs": {"positive": ["91", 0], "negative": ["91", 1], "shape_latent": ["18", 0], "vae": ["117", 0], "target_resolution": 1024}},
        "23": {"class_type": "KSampler", "inputs": {"model": ["126", 0], "positive": ["94", 0], "negative": ["94", 1], "latent_image": ["94", 2], "seed": seed, "steps": 12, "cfg": 7.5, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
        "92": {"class_type": "VaeDecodeShapeTrellis", "inputs": {"samples": ["23", 0], "vae": ["117", 0]}},
        "98": {"class_type": "Trellis2TextureStage", "inputs": {"positive": ["94", 0], "negative": ["94", 1], "shape_latent": ["23", 0]}},
        "12": {"class_type": "KSampler", "inputs": {"model": ["319", 0], "positive": ["98", 0], "negative": ["98", 1], "latent_image": ["98", 2], "seed": seed + 1, "steps": 12, "cfg": 1.0, "sampler_name": "euler", "scheduler": "normal", "denoise": 1.0}},
        "93": {"class_type": "VaeDecodeTextureTrellis", "inputs": {"samples": ["12", 0], "vae": ["118", 0], "shape_subdivides": ["92", 1]}},
        "241": {"class_type": "RemeshMesh", "inputs": fill_defaults("RemeshMesh", {"mesh": ["92", 0], "resolution": 512, "sign_mode": "solid", "sign_mode.fill": 20, "sign_mode.qef": False, "band": 1.0, "project_back": 0.0, "fix_poles": False, "smooth_iters": 12, "drop_small_components": 0.01, "precluster_max_verts": 20000000})},
        "186": {"class_type": "DecimateMesh", "inputs": fill_defaults("DecimateMesh", {"mesh": ["241", 0], "target_face_count": target_faces, "placement_mode": "midpoint"})},
        "238": {"class_type": "MeshSmoothNormals", "inputs": {"mesh": ["186", 0], "crease_angle": 180.0}},
        "196": {"class_type": "UnwrapMesh", "inputs": {"mesh": ["238", 0], "segmenter": "pec", "resolution": tex_size, "padding": 1, "weld_distance": 0.0002}},
        "147": {"class_type": "BakeTextureFromVoxel", "inputs": {"mesh": ["196", 0], "voxel_colors": ["93", 0], "reference_mesh": ["92", 0], "texture_size": tex_size}},
        "224": {"class_type": "BakeNormalMapFromMesh", "inputs": {"low_poly": ["196", 0], "high_poly": ["241", 0], "resolution": tex_size, "cage_distance": 0.05, "ignore_backfaces": True}},
        "233": {"class_type": "BakeAmbientOcclusion", "inputs": {"low_poly": ["196", 0], "high_poly": ["241", 0], "resolution": min(tex_size, TRELLIS2_MAX_AO_RES_PX), "samples": 64, "max_distance": 0.71, "strength": 1.0, "bias": 0.01}},
        "210": {"class_type": "ApplyTextureToMesh", "inputs": {"mesh": ["196", 0], "base_color": ["147", 0], "metallic": ["147", 1], "roughness": ["147", 2], "occlusion": ["233", 0], "normal_map": ["224", 0]}},
        "260": {"class_type": "MeshSmoothNormals", "inputs": {"mesh": ["210", 0], "crease_angle": 180.0}},
        "285": {"class_type": "MeshToFile3D", "inputs": {"mesh": ["260", 0]}},
        "372": {"class_type": "Save3DAdvanced", "inputs": {"model_3d": ["285", 0], "filename_prefix": f"byorig_3d/{out_prefix}", "viewport_state": "", "width": PIXAL3D_CROP_SIZE_PX, "height": PIXAL3D_CROP_SIZE_PX}},
    }


def audit_glb(glb_path: Path, asset_role: str, target_height_m: float) -> dict:
    if isinstance(target_height_m, bool) or not isinstance(target_height_m, (int, float)):
        raise ValueError(f"target_height_m must be a finite positive number, got {target_height_m!r}")
    target_h = float(target_height_m)
    if not math.isfinite(target_h) or target_h <= 0.0:
        raise ValueError(f"target_height_m must be a finite positive number, got {target_height_m!r}")

    import numpy as np
    import trimesh

    scene_or_mesh = trimesh.load(str(glb_path))
    mesh = scene_or_mesh.dump(concatenate=True) if isinstance(scene_or_mesh, trimesh.Scene) else scene_or_mesh
    verts = np.asarray(mesh.vertices, dtype=np.float32)
    bmin, bmax = verts.min(axis=0), verts.max(axis=0)
    ext = bmax - bmin
    info: dict = {
        "file": glb_path.name,
        "asset_role": asset_role,
        "size_mb": round(glb_path.stat().st_size / BYTES_PER_MB, 2),
        "verts": len(verts),
        "tris": len(mesh.faces),
        "extents": [round(float(x), 4) for x in ext],
        "watertight": bool(mesh.is_watertight),
    }
    if asset_role == "body":
        up_ax = int(np.argmax(ext))
        scale = target_h / max(float(ext[up_ax]), NORM_DIM_EPS_M)
        v = verts * scale
        horiz = [ax for ax in (0, 1, 2) if ax != up_ax]
        x_ax = horiz[0] if ext[horiz[0]] >= ext[horiz[1]] else horiz[1]
        y_min = float(v[:, up_ax].min())
        torso = v[
            (v[:, up_ax] - y_min >= target_h * HUMANOID_TORSO_Z_MIN_RATIO)
            & (v[:, up_ax] - y_min <= target_h * HUMANOID_TORSO_Z_MAX_RATIO)
        ]
        x_mid = float(np.median(torso[:, x_ax])) if len(torso) > HUMANOID_MIN_BAND_VERTS else float(np.median(v[:, x_ax]))
        l_max = float(v[:, x_ax].max() - x_mid)
        r_max = float(x_mid - v[:, x_ax].min())
        sym_pct = abs(l_max - r_max) / max(l_max, r_max, NORM_DIM_EPS_M) * METERS_TO_CM
        armpit_gaps_cm = []
        for frac in HUMANOID_ARMPIT_HEIGHT_FRACS:
            h_m = target_h * frac
            band = v[np.abs((v[:, up_ax] - y_min) - h_m) < HUMANOID_ARMPIT_BAND_HALF_M]
            if len(band) > HUMANOID_MIN_BAND_VERTS:
                xs = np.sort(band[:, x_ax])
                diffs = np.diff(xs)
                big = sorted(diffs[diffs > HUMANOID_ARMPIT_MIN_GAP_M], reverse=True)
                if len(big) >= 2:
                    armpit_gaps_cm.append(
                        (round(h_m, 2), round(float(big[0]) * METERS_TO_CM, 2), round(float(big[1]) * METERS_TO_CM, 2))
                    )
        info["lr_symmetry_err_pct"] = round(sym_pct, 2)
        info["armpit_gaps_cm"] = armpit_gaps_cm
        print(f"[GATE2-HUMANOID] sym_err={sym_pct:.2f}% | armpit_gaps_cm={armpit_gaps_cm}", flush=True)
    print(f"[AUDIT] {json.dumps(info)}", flush=True)
    return info


def main() -> None:
    ap = argparse.ArgumentParser(description="BYORig — Stage 3 Multi-View 3D Generation (Pixal3D + TRELLIS.2)")
    ap.add_argument("--manifest", required=True, help="JSON AssetManifest listing 3D generation jobs (asset_role: body/garment/prop/creature)")
    ap.add_argument("--input-dir", required=True, help="Directory containing prepared orthographic view images")
    ap.add_argument("--out-dir", required=True, help="Output directory for raw .glb files and gate2_metrics.json")
    ap.add_argument("--comfy-dir", default="/content/ComfyUI", help="Path to ComfyUI installation")
    ap.add_argument("--comfy-python", default=sys.executable, help="Python executable for ComfyUI server")
    ap.add_argument("--model-cache-dir", default="", help="Optional local SSD/NVMe model cache dir (avoid Drive FUSE mounts)")
    ap.add_argument("--rclone-remote", default="", help="Optional Drive mirror remote (e.g. gdrive:byorig) for fallback/private models")
    ap.add_argument("--rclone-conf", default="/content/.rclone.conf", help="Path to rclone.conf when --rclone-remote is set")
    ap.add_argument("--prefer-rclone", action="store_true", help="Pull from --rclone-remote to NVMe before HuggingFace Xet")
    ap.add_argument("--port", type=int, default=DEFAULT_COMFY_PORT, help="ComfyUI server port")
    ap.add_argument("--unet-override", default="", help="Explicit Pixal3D UNet filename (overrides VRAM auto-selection)")
    ap.add_argument("--job-filter", default="", help="Optional comma-separated job names to run from manifest")
    args = ap.parse_args()

    manifest_data = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    jobs = manifest_data["jobs"] if isinstance(manifest_data, dict) else manifest_data
    if args.job_filter:
        allow = {s.strip() for s in args.job_filter.split(",") if s.strip()}
        jobs = [j for j in jobs if j["name"] in allow]
        if not jobs:
            raise ValueError(f"No job in {args.manifest} matched --job-filter={args.job_filter!r}")

    comfy_dir = Path(args.comfy_dir)
    out_dir = Path(args.out_dir)
    raw_dir = out_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    gpu_raw, vram_mb = check_gpu()
    unet_name = select_unet_name(vram_mb, args.unet_override)
    print(f"[MODEL] Selected {unet_name} for VRAM={vram_mb} MB ({gpu_raw})", flush=True)

    stage_models(
        comfy_dir,
        unet_name,
        local_model_root=Path(args.model_cache_dir) if args.model_cache_dir else None,
        rclone_remote=args.rclone_remote,
        rclone_conf=Path(args.rclone_conf),
        prefer_rclone=args.prefer_rclone,
    )
    stage_inputs(comfy_dir, Path(args.input_dir), jobs)

    proc, logf = start_comfy_server(comfy_dir, args.comfy_python, args.port, out_dir / "comfy_byorig.log")
    try:
        node_sigs = inspect_required_nodes(args.port)
        (out_dir / "node_schemas.json").write_text(json.dumps(node_sigs, indent=2, default=str), encoding="utf-8")

        audits: dict = {"gpu": gpu_raw, "vram_mb": vram_mb, "unet": unet_name, "assets": []}
        for job in jobs:
            name = job["name"]
            views = job["views"]
            faces = int(job.get("target_faces", DEFAULT_TARGET_FACES))
            tex_size = int(job.get("tex_size", DEFAULT_TEX_SIZE))
            if "asset_type" in job:
                raise ValueError(
                    f"Legacy manifest key 'asset_type' in job {name!r} is unsupported; "
                    f"use 'asset_role' ({', '.join(VALID_ASSET_ROLES)})."
                )
            asset_role = job.get("asset_role", "prop")
            if asset_role not in VALID_ASSET_ROLES:
                raise ValueError(
                    f"Invalid asset_role={asset_role!r} in job {name!r}; expected one of {VALID_ASSET_ROLES}."
                )
            target_h = validate_manifest_target_height_m(job)
            seed = int(job.get("seed", DEFAULT_SEED))

            free_vram(args.port)
            prompt = build_pixal3d_multiview_prompt(
                node_sigs,
                unet_name,
                views,
                name,
                target_faces=faces,
                tex_size=tex_size,
                fov=float(job.get("fov", DEFAULT_FOV_DEG)),
                seed=seed,
            )
            job_t0 = time.time() - 1.0
            (out_dir / f"workflow_{name}.json").write_text(json.dumps(prompt, indent=2), encoding="utf-8")
            outs = submit_and_wait(args.port, prompt, f"Pixal3D_TRELLIS2_{name}", timeout_s=DEFAULT_JOB_TIMEOUT_S)

            out_root_3d = comfy_dir / "output" / "byorig_3d"
            search_root = out_root_3d if out_root_3d.exists() else (comfy_dir / "output")
            fresh_glb = find_fresh_job_glb(search_root, name, job_t0)
            if fresh_glb is None:
                raise RuntimeError(f"No fresh GLB matching {name}(_NNNNN)?.glb produced for {name}! outputs={outs}")
            dst_glb = raw_dir / f"{name}.glb"
            shutil.copy2(fresh_glb, dst_glb)
            audits["assets"].append(audit_glb(dst_glb, asset_role=asset_role, target_height_m=target_h))

        (out_dir / "gate2_metrics.json").write_text(json.dumps(audits, indent=2), encoding="utf-8")
        print("BYORIG_STAGE3_COMPLETE=OK", flush=True)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=COMFY_SHUTDOWN_WAIT_S)
        except subprocess.TimeoutExpired:
            proc.kill()
        logf.close()


if __name__ == "__main__":
    main()
