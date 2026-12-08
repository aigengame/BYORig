# Environment Setup & Model Downloads Guide

`BYORig` distributes **code, ComfyUI workflow templates, configs, and showcase previews only** — no upstream AI model weights or proprietary `.blend` character files are bundled in Git. Follow this one-time checklist to configure your runtime environments and Stage 3 3D generation models.

---

## 1. Runtime & Orchestration Environments (Compute-Agnostic)

| Capability | Software / Framework | Where It Runs | Notes |
|---|---|---|---|
| **Stage 2 (View Prep) & Stage 5 (Gate-3B glTF Audit)** | **[uv](https://docs.astral.sh/uv/) + Python 3.12 (`.python-version`)** | macOS / Linux / Windows / Colab | Core deps in `pyproject.toml` / `uv.lock` (`numpy`, `pillow`); zero GPU required |
| **Stage 3 (Multi-View 3D + PBR Synthesis)** | **[ComfyUI](https://github.com/comfyanonymous/ComfyUI)** + `uv --extra gpu` | Local CUDA GPU (`24 GB+` VRAM) or Colab G4 (`BF16`) / L4 (`INT8`) | Default stack uses ComfyUI native `Pixal3D + TRELLIS.2 + BiRefNet` nodes (zero extra custom extensions needed); swappable for any `.glb`-producing 3D generator |
| **Stage 3 (Gate-2 Audit), Stage 4 (Retopo/PBR Bake) & Stage 5 (Rig + Gate-3A ROM)** | **Blender 5.2 LTS** *(verified on `5.2.1 LTS`)* | macOS / Linux / Windows / Colab | System binary invoked via `blender -b --python ... -- ...` |

### Python Environment Setup with `uv` (Identical on Local & Colab)
```bash
# 0. Install uv (if not already installed) and clone BYORig
curl -LsSf https://astral.sh/uv/install.sh | sh
git clone https://github.com/aigengame/BYORig.git && cd BYORig

# 1. Core cross-platform environment (Stage 2 View Prep + Stage 5 Gate-3B glTF Validator)
uv sync

# 2. On-demand GPU / 3D-processing stack for Stage 3 (Drive cacher + ComfyUI runner + trimesh audit)
uv sync --extra gpu

# 3. Optional dev / test tools
uv sync --extra dev
uv run --no-sync pytest -v
```

---

## 2. Default Stage 3 Models (`Pixal3D + TRELLIS.2 + BiRefNet`)

By default, `BYORig` runs **ComfyUI native `Pixal3D Multi-View` + `TRELLIS.2` (Shape + PBR Texture VAEs) + `BiRefNet`** (headless API prompt in `scripts/colab/run_multiview_3d.py`; interactive GUI template in [`workflows/3d_pixal3d_multi_views_official.json`](../workflows/3d_pixal3d_multi_views_official.json)), synthesizing both 3D geometry and embedded `2048×2048` PBR textures (`Base Color`, `Metallic`, `Roughness`, `Normal`, `AO`) in a single pass:

| # | Model File | HuggingFace Source | ComfyUI Folder | Target Hardware |
|---|---|---|---|---|
| 1a | `pixal3d_multiview_bf16.safetensors` | [`Comfy-Org/Pixal3D`](https://huggingface.co/Comfy-Org/Pixal3D) | `ComfyUI/models/diffusion_models/` | `>= 36 GB` VRAM (`G4`, `A100`, `RTX 6000`) — auto-selected by `run_multiview_3d.py` |
| 1b | `pixal3d_multiview_int8_convrot.safetensors` | [`Comfy-Org/Pixal3D`](https://huggingface.co/Comfy-Org/Pixal3D) | `ComfyUI/models/diffusion_models/` | `24 GB` VRAM (`L4`, `RTX 3090/4090`) — auto-selected when VRAM `< 36 GB` |
| 2 | `dino_v3_L_naf_fp32.safetensors` | [`Comfy-Org/Pixal3D`](https://huggingface.co/Comfy-Org/Pixal3D) | `ComfyUI/models/clip_vision/` | Required (multi-view visual conditioning) |
| 3 | `trellis_2_shape_vae_bf16.safetensors` | [`Comfy-Org/Pixal3D`](https://huggingface.co/Comfy-Org/Pixal3D) | `ComfyUI/models/vae/` | Required (sparse structure & shape decoding) |
| 4 | `trellis_2_texture_vae_bf16.safetensors` | [`Comfy-Org/Pixal3D`](https://huggingface.co/Comfy-Org/Pixal3D) | `ComfyUI/models/vae/` | Required (voxel PBR texture synthesis) |
| 5 | `birefnet.safetensors` | [`Comfy-Org/BiRefNet`](https://huggingface.co/Comfy-Org/BiRefNet) | `ComfyUI/models/background_removal/` | Required (clean alpha mask cropping for all views) |

---

## 3. Swappable Alternative 3D Generators (Hunyuan3D, Tripo, etc.)

**Stage 3 is strictly decoupled by a single file contract: `raw/<part_name>.glb` (textured high-poly `.glb`).**  
You are NOT locked into `Pixal3D + TRELLIS.2`. Any 3D generator or sculpting tool that produces a textured `.glb` plugs directly into `BYORig`'s Stage 3 Gate-2 audit (`audit_raw_glbs.py`), Stage 4 retopology, Gate-2B topology audit & Cycles `EMIT` PBR re-baking (`retopo_bake_core.py`), and Stage 5 dual-layer rigging + Gate-3A/3B validation:

| Alternative Generator | Integration Path | Notes |
|---|---|---|
| **[Hunyuan3D-2](https://github.com/Tencent-Hunyuan/Hunyuan3D-2) / [2.1](https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1)** | Export multi-view shape + Hunyuan3D-Paint textured `.glb` into `outputs/stage3/raw/` | Strong stylized character/creature & PBR paint quality; verify upstream Tencent license before commercial use |
| **[TripoSG](https://github.com/VAST-AI-Research/TripoSG) / Tripo3D / Meshy / Rodin** | Export high-poly textured `.glb` into `outputs/stage3/raw/` | Works immediately with `audit_raw_glbs.py` and Stages 4–5 |
| **Manual DCC Sculpts (Blender / ZBrush)** | Export high-poly textured `.glb` into `outputs/stage3/raw/` | Skip Stage 3 AI generation entirely and reuse Stages 4–5 (bake, dual-layer Pure-LBS rig, Gate-3A/3B) |

---

## 4. Runtime Model Loading Strategy (Colab GPU & Local Workstation)

All default `BYORig` weights (`Comfy-Org/Pixal3D` + `Comfy-Org/BiRefNet`) are **public, token-free HuggingFace Xet repositories**. On Google Colab GPU runtimes, direct download to local NVMe is dramatically faster than reading over Google Drive FUSE:

| Loading Strategy | Typical Bandwidth (Colab) | Cold Start (`L4 INT8 8.7 GB` / `G4 BF16 13.7 GB`) | Recommendation |
|---|---|---|---|
| **HuggingFace Xet → Local NVMe (Default)** | **300–800 MB/s** | **~15–30s / ~25–45s** | **Default & Recommended** — zero Drive quota needed; fast local `mmap` into VRAM |
| **`rclone copyto` (`gdrive:byorig`) → Local NVMe** | 80–180 MB/s | ~50–110s / ~80–170s | **Optional Fallback / Private Mirror** — use via `--rclone-remote gdrive:byorig` for HF outage resilience or custom/private weights |
| **`drive.mount` FUSE Symlink** | 30–70 MB/s | **~2.5–5+ min** | **Not Recommended** — FUSE lacks local `mmap` and stalls ComfyUI model loading |

### Option A — Default Zero-Config Runtime Download (Fastest on Colab & Local CUDA)
Simply run `scripts/colab/run_multiview_3d.py` with **no Drive pre-caching required**. It enables `HF_XET_HIGH_PERFORMANCE=1`, auto-selects BF16 (`>= 36 GB` VRAM) or INT8 (`24 GB` VRAM), and downloads only the 5 required weights straight onto local NVMe:

```bash
uv run --no-sync python scripts/colab/run_multiview_3d.py \
  --manifest configs/manifests/prop_or_creature.example.json \
  --input-dir outputs/views \
  --out-dir outputs/stage3 \
  --comfy-dir /content/ComfyUI \
  --comfy-python /content/ComfyUI/.venv/bin/python
```

On a persistent **local CUDA workstation**, pass `--model-cache-dir /path/to/local_ssd_models` to zero-copy symlink from local SSD.

### Option B — Optional Google Drive Mirror & Infra Cache (`gdrive:byorig/`)
If you want an **offline/outage fallback mirror** or want to host **private/custom weights** cleanly separated from per-game project assets (`gdrive:projects/<project>/`), install `rclone`, provide your `rclone.conf` (`--rclone-conf`, default `/content/.rclone.conf`), and run the model cacher once on a **0 Compute Units (0-CU) free Colab CPU runtime**:

```bash
uv run --no-sync python scripts/colab/cache_models_to_drive.py \
  --drive-remote gdrive:byorig \
  --rclone-conf /content/.rclone.conf \
  --precision both   # bf16 (G4) | int8 (L4) | both
```

This populates `01_models/` inside the shared read-only Drive root (to additionally cache headless Blender 5.2 LTS for Colab, upload `blender-5.2.1-linux-x64.tar.xz` separately to `gdrive:byorig/00_infra/blender/` via `rclone copyto`):
```text
<MyDrive>/byorig/
├── 00_infra/                                   # optional: upload Blender tarball manually via rclone
│   └── blender/
│       └── blender-5.2.1-linux-x64.tar.xz
└── 01_models/                                  # populated by cache_models_to_drive.py
    ├── byorig_models_manifest.json
    ├── background_removal/birefnet.safetensors
    ├── clip_vision/dino_v3_L_naf_fp32.safetensors
    ├── diffusion_models/
    │   ├── pixal3d_multiview_bf16.safetensors
    │   └── pixal3d_multiview_int8_convrot.safetensors
    └── vae/
        ├── trellis_2_shape_vae_bf16.safetensors
        └── trellis_2_texture_vae_bf16.safetensors
```

Pass `--rclone-remote gdrive:byorig --rclone-conf /content/.rclone.conf` to `run_multiview_3d.py` to enable **automatic NVMe fallback** whenever HuggingFace is unreachable (or add `--prefer-rclone` to pull from Drive onto local NVMe first).
