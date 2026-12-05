# Third-Party Models, Tools, and Licenses

`BYORig` source code, configuration templates, documentation, and pipeline contracts in this repository are licensed under the **MIT License** (`LICENSE`).

**No third-party AI model weights, proprietary character meshes, or `.blend` project assets are distributed in this repository.** Users must obtain upstream weights independently and comply with each upstream project's license terms:

| Component | Upstream Project / Source | License / Usage Notes |
|---|---|---|
| **Pixal3D (Multi-View 3D)** | [`TencentARC/Pixal3D`](https://huggingface.co/TencentARC) / ComfyUI repack [`Comfy-Org/Pixal3D`](https://huggingface.co/Comfy-Org/Pixal3D) | Verify upstream base-model commercial/regional license terms before commercial deployment |
| **TRELLIS.2 (Shape & Texture VAEs)** | Microsoft [`microsoft/TRELLIS.2-4B`](https://huggingface.co/microsoft/TRELLIS.2-4B) / `Comfy-Org/Pixal3D` repack | MIT License (check upstream model card for any component-specific notices) |
| **DINOv3 + NAF Vision Backbone** | Meta [`facebookresearch/dinov3`](https://github.com/facebookresearch/dinov3) + [`valeoai/NAF`](https://github.com/valeoai/NAF) (`dino_v3_L_naf_fp32`) | Upstream Meta DINOv3 license + NAF Apache-2.0 — review before commercial deployment |
| **BiRefNet (Background Removal)** | [`ZhengPeng7/BiRefNet`](https://github.com/ZhengPeng7/BiRefNet) / [`Comfy-Org/BiRefNet`](https://huggingface.co/Comfy-Org/BiRefNet) | MIT License |
| **ComfyUI Official Workflow Template** *(bundled)* | [`Comfy-Org/workflow_templates`](https://github.com/Comfy-Org/workflow_templates) (`workflows/3d_pixal3d_multi_views_official.json`) | MIT License — Copyright (c) Comfy-Org; redistributed unchanged as interactive GUI reference template |
| **ComfyUI** | [`comfyanonymous/ComfyUI`](https://github.com/comfyanonymous/ComfyUI) | GPL-3.0 (external visual/API orchestration host; BYORig-authored CLI wrappers remain MIT) |
| **Blender 5.2 LTS** | Blender Foundation (`Blender 5.2 LTS`) | GPL-3.0 (executed externally via CLI; standalone Python scripts in this repo remain MIT) |
| **rclone** *(optional Drive mirror tool)* | [`rclone/rclone`](https://github.com/rclone/rclone) | MIT License (invoked externally via CLI for optional Google Drive mirror sync) |
| **Hunyuan3D-2 / 2.1** *(optional swappable Stage 3)* | Tencent [`Tencent-Hunyuan/Hunyuan3D-2`](https://github.com/Tencent-Hunyuan/Hunyuan3D-2) & [`Hunyuan3D-2.1`](https://github.com/Tencent-Hunyuan/Hunyuan3D-2.1) | Tencent Hunyuan Community License — review commercial, MAU, and regional clauses before deployment |
| **TripoSG** *(optional swappable Stage 3)* | VAST [`VAST-AI-Research/TripoSG`](https://github.com/VAST-AI-Research/TripoSG) | MIT License |

## Showcase Media Notice
- `showcase/humanoid/` and `showcase/tiger/` contain sanitized preview images and rendered animations (`ROM_Test`, `Pounce`, standalone polearm prop) demonstrating end-to-end `BYORig` quality gates across humanoid, non-humanoid quadruped, and prop assets.
- No underlying proprietary character `.blend` files, textures, or `.glb` game assets are redistributed in this repository.
