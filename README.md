# BYORig — Build Your Own Rig

<p align="center">
  <strong>Modular 2D-to-Game-Ready 3D Asset &amp; Rigging Pipeline for Humanoids, Creatures, Weapons, and Props</strong>
</p>

<p align="center">
  <a href="https://aigengame.xyz/byorig/">
    <img src="assets/byorig-hero.svg" alt="BYORig — Build Your Own Rig: Multi-View 2D to Game-Ready 3D &amp; Rig Pipeline" width="100%" />
  </a>
</p>

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/aigengame/BYORig)](https://github.com/aigengame/BYORig/releases)
[![CI](https://github.com/aigengame/BYORig/actions/workflows/ci.yml/badge.svg)](https://github.com/aigengame/BYORig/actions/workflows/ci.yml)
[![Multi-Asset 3D](https://img.shields.io/badge/Assets-Humanoids%20%7C%20Creatures%20%7C%20Props-F59E0B.svg)](#showcase-humanoids-creatures--props)
[![Blender 5.2 LTS](https://img.shields.io/badge/Blender-5.2%20LTS-orange.svg)](https://www.blender.org/)
[![Python 3.10–3.12](https://img.shields.io/badge/Python-3.10%E2%80%933.12-blue.svg)](https://www.python.org/)
[![Colab G4 / L4 Ready](https://img.shields.io/badge/Colab-G4%20BF16%20%2F%20L4%20INT8-yellow.svg)](docs/MODEL_DOWNLOADS.md)

**English** | [简体中文](README_zh-CN.md) | **[Website & Showcase](https://aigengame.xyz/byorig/)**

---

> **No messy auto-rigged AI slop. Build *Your Own Rig* — from 2D multi-view sheets to clean quad topology, shadowless PBR textures, Pure-LBS dual-layer rigs, and decoupled `glTF 2.0` game assets.**

**BYORig** (**B**uild **Y**our **O**wn **Rig**) is the geometry & rigging sister pipeline to **[BYOMocap](https://github.com/aigengame/BYOMocap)** (**B**uild **Y**our **O**wn **Mocap**). Rather than shipping raw, high-poly, un-riggable AI meshes straight into a game engine, **BYORig** enforces quantitative quality gates (**Gate-1 → Gate-2 → Gate-2B → Gate-3A → Gate-3B**, feeding downstream **Motion Quality Gate** in BYOMocap) across **both humanoid and non-humanoid assets** (characters, quadruped creatures, garments, weapons, and static props) and automatically emits the exact **`rig_profile.json`** contract consumed downstream by **BYOMocap** and game engines (Godot 4, Unity, Unreal).

---

## Showcase: Humanoids, Creatures & Props

### 1. Humanoid Character + Standalone Weapon Prop (`Warrior` & `Polearm Staff`)
*From a 4-view 2D A-Pose concept sheet (`0.29%` crown alignment spread) → `Pixal3D + TRELLIS.2` multi-view 3D generation, parametric quad retopology & Cycles `EMIT` PBR baking → 64-bone Pure-LBS dual-layer rig (`DEF-*` deform tree + `CTRL/MCH` Weapon-Driven IK, `120f` full-range `ROM_Test`) + decoupled `2.14 m` standalone weapon prop:*

| Stage 1–2 · 2D 4-View A-Pose Input (`ImageGen` + Gate-1) | Stage 3–4 · 3D Gen, Quad Retopo & Cycles `EMIT` PBR | Stage 5 · 64-Bone Pure-LBS Rig (`ROM_Test`) |
| :---: | :---: | :---: |
| ![Humanoid 4-View A-Pose Sheet](showcase/humanoid/warrior_4view_input.png) | ![Humanoid Retopo and PBR](showcase/humanoid/warrior_retopo_pbr.png) | ![Humanoid ROM_Test Animation](showcase/humanoid/warrior_rom.gif) |

**Decoupled Standalone Weapon Prop (`weapon_staff.glb` · `1,008 tris` · `2.14 m × Ø 3.8 cm` standardized grip zone):**

| Full-Length 3D Prop (`weapon_staff.glb`) | Iron Ferrule & Grip-Zone PBR Detail |
| :---: | :---: |
| ![Standalone Polearm Staff Full View](showcase/humanoid/weapon_prop_full.png) | ![Standalone Polearm Staff Close-Up Detail](showcase/humanoid/weapon_prop_detail.png) |

### 2. Non-Humanoid Quadruped Creature (`Tiger`)
***BYORig* is not humanoid-only.** Stages 1–4, the unified Pure-LBS export contract (`rig_contract.py`), and Gate-3B binary glTF verification (`verify_glbs.py`) are fully asset-agnostic—handling quadruped anatomy, articulated tails/jaws, and standalone weapons/props under the exact same pipeline discipline:

| Stage 1–2 · 2D 4-View Quadruped Sheet | Stage 3–4 · Modular 3D PBR Assembly | Stage 5 · 52-Bone Quadruped Rig (`Pounce`) |
| :---: | :---: | :---: |
| ![Tiger 4-View Turnaround](showcase/tiger/tiger_4view_input.png) | ![Tiger 3D PBR Assembly](showcase/tiger/tiger_3d_pbr.png) | ![Tiger 52-Bone Pounce Animation](showcase/tiger/tiger_pounce.gif) |

> **Archetype Scope Note**: Stages 1–3 (`docs/IMAGEGEN_GUIDE.md`, `prepare_views.py`, `run_multiview_3d.py`, `audit_raw_glbs.py`), Stage 4's asset-agnostic CLIs (`retopo_bake_core.py`, `unwrap_uv.py`, `fit_garment.py`, `audit_topology.py`, `pack_pbr_orm.py`, `splice_parts.py`), `rig_contract.py`, and `verify_glbs.py` support **all** `AssetRole` categories (`body`, `garment`, `prop`, `creature`) out of the box. Dedicated parametric pure-quad base cages, landmark-aware joint audits (`docs/TOPOLOGY_CONTRACT.md`, `audit_topology.py --rig-spec`), and Stage 5 procedural rig builders + 120f Gate-3A `ROM_Test` suites now ship for **both** **Biped** (`biped_weapon`, `biped_unarmed`: `build_biped_cage.py`, `build_hand_cage.py`, `rig_biped_core.py`) and **Quadruped** (`quadruped`: `build_quadruped_cage.py`, `rig_quadruped_core.py` — supporting data-driven `digitigrade` and `plantigrade` stances, configurable `tail_segments`, and optional jaw/ear chains; hoofed `unguligrade` limbs and individual multi-toe claws remain outside `v0.2` scope).

---

## BYORig Pipeline

<p>
  <img src="assets/byorig-pipeline.svg" alt="BYORig Modular 5-Stage Pipeline Architecture — ImageGen Sheets, View Prep &amp; Gate-1, Multi-View 3D &amp; Gate-2, Retopo/UV &amp; Gate-2B, Dual-Layer Rig &amp; Gate-3A/3B Contract" width="100%" />
</p>

Every stage is decoupled via explicit file contracts (`.png`, `.json`, `.glb`, `.blend`) and composed from **Standalone Modular CLIs** (`uv run --no-sync python ...` or headless **Blender 5.2 LTS+**) plus reusable Blender Python core libraries (`retopo_bake_core.py`, `rig_contract.py`). Gate-1 and Gate-2 produce quantitative diagnostic audits + visual QC sheets, while Gate-2B (`unwrap_uv.py`, `audit_topology.py`), Gate-3A, Gate-3B, and parametric cage builders (`build_biped_cage.py`, `build_hand_cage.py`, `build_quadruped_cage.py`) enforce hard fail-closed gates:

1. **Stage 1 — Multi-View Concept Sheet Generation ([`docs/IMAGEGEN_GUIDE.md`](docs/IMAGEGEN_GUIDE.md))**:
   - Generate **de-lit, orthographic 4-view turnarounds** (for humanoids & creatures) or **modular exploded/callout breakdown sheets** (for garments, weapons & props) using your preferred ImageGen model—enforcing flat shadowless diffuse lighting, solid neutral grey background, bilateral symmetry, 35°–45° A-Pose with clear armpit gaps (humanoids), and separated unheld parts.
2. **Stage 2 — Multi-View Normalization & Gate-1 Audit ([`scripts/local/prepare_views.py`](scripts/local/prepare_views.py))**:
   - Pure Python (`Pillow + NumPy`, zero Blender required). Splits 2/3/4-view turnaround sheets into equal-scale square orthographic views (`1024×1024`), supports bottom-anchored (`body`/`creature`) or center-anchored (`garment`/`prop`) alignment via `--asset-role`, and runs optional A-Pose armpit/abduction checks for `body`.
3. **Stage 3 — Manifest-Driven Multi-View 3D & PBR Texture Generation + Gate-2 Audit ([`scripts/colab/run_multiview_3d.py`](scripts/colab/run_multiview_3d.py), [`scripts/local/audit_raw_glbs.py`](scripts/local/audit_raw_glbs.py))**:
   - **Default stack**: ComfyUI native **Pixal3D Multi-View + TRELLIS.2 + BiRefNet** driven by a declarative JSON `AssetManifest` ([`configs/manifests/`](configs/manifests/)); `run_multiview_3d.py` stages only each job's referenced views, submits an equivalent headless API prompt (see [`workflows/3d_pixal3d_multi_views_official.json`](workflows/3d_pixal3d_multi_views_official.json) for the interactive ComfyUI GUI reference template), and matches outputs without prefix collisions. Synthesizes **both** high-poly 3D geometry **and** full `2048×2048` PBR textures (`Base Color`, `Metallic`, `Roughness`, `Normal`, `AO`) in a single pass—auto-selecting full-precision **BF16** (`>= 36 GB`, G4) or **INT8 ConvRot** (`24 GB`, L4) with strict fail-closed node verification.
   - **Swappable 3D generators**: Decoupled strictly by the `raw/<part>.glb` contract—swap in **Hunyuan3D-2/2.1**, **TripoSG / Tripo3D**, **Meshy / Rodin**, or manual DCC sculpts without modifying Stages 4–5 (see [`docs/MODEL_DOWNLOADS.md`](docs/MODEL_DOWNLOADS.md)). Local Blender 5.2 Gate-2 audit normalizes by Z-height (`body`/`garment`) or max extent (`prop`/`creature`) and renders multi-view QC sheets.
4. **Stage 4 — Retopology, Joint Topology Contract, UV Unwrapping, Garment Shrinkwrap, Watertight & Joint Audit, PBR Baking/ORM Packing & Optional Part Splicing ([`docs/TOPOLOGY_CONTRACT.md`](docs/TOPOLOGY_CONTRACT.md), [`scripts/local/build_biped_cage.py`](scripts/local/build_biped_cage.py), [`scripts/local/build_hand_cage.py`](scripts/local/build_hand_cage.py), [`scripts/local/build_quadruped_cage.py`](scripts/local/build_quadruped_cage.py), [`scripts/local/retopo_bake_core.py`](scripts/local/retopo_bake_core.py), [`scripts/local/unwrap_uv.py`](scripts/local/unwrap_uv.py), [`scripts/local/fit_garment.py`](scripts/local/fit_garment.py), [`scripts/local/audit_topology.py`](scripts/local/audit_topology.py), [`scripts/local/pack_pbr_orm.py`](scripts/local/pack_pbr_orm.py), [`scripts/local/splice_parts.py`](scripts/local/splice_parts.py))**:
   - **Parametric Pure-Quad Biped, Articulated Hand & Quadruped Base Cages ([`build_biped_cage.py`](scripts/local/build_biped_cage.py), [`build_hand_cage.py`](scripts/local/build_hand_cage.py), [`build_quadruped_cage.py`](scripts/local/build_quadruped_cage.py), [`docs/TOPOLOGY_CONTRACT.md`](docs/TOPOLOGY_CONTRACT.md))**: Deterministic, `RigSpec` JSON-driven pure-Python quad-mesh generators (zero binary `.blend` templates in Git) producing 100% pure-quad, bilaterally symmetric cages with optional `--high-poly` Shrinkwrap onto Stage 3 scans:
     - **Biped (8-zone contract)**: shoulder-strap roof + 3 concentric armpit buffer rings, true 3-outside/1-inside pure-quad diamond elbows & knees, 6 uniform forearm twist rings, 4 uniform axial shin & neck rings, oblique pelvic/hip loops, and wrist/ankle rings (pass `--open-wrist` for exact 16-vert weld seams).
     - **Modular Articulated Hands (`build_hand_cage.py`, Section 7) & Facial Loop Spec (Section 8)**: 5-finger pure-quad articulated hand cage aligned to Stage 5's 30 procedural finger deform bones (`15`/hand) with palmar-radial thumb CMC pocket, 3-outside/1-inside diamond MCP/PIP/DIP hinges (and thumb MCP & IP), and exact `16`-vert open wrist loops (`--wrist-mode open` for `splice_parts.py --mode weld`) or watertight tapered forearm stubs (`--wrist-mode closed-stub` for `--mode tuck-stub`); Section 8 adds an authoring-only concentric facial loop specification (`orbital` / `oral` / `nasolabial` / `brow`).
     - **Quadruped (9-zone contract, `digitigrade` & `plantigrade`)**: horizontal lumbar/thoracic barrel with landmark-aligned limb sockets, 3-outside/1-inside diamond hinges at fore-elbow, hind-stifle, and (`digitigrade`) hind-hock, 4 forearm/shin rings + 3 metatarsal rings (`digitigrade`), 4-ring neck + cranium/muzzle cap, and configurable `tail_segments` (`0` for tailless rump cap, or `2..10` with 2 uniform rings per bone segment).
   - **Retopo & Cycles `EMIT` PBR Re-Baking (`retopo_bake_core.py`)**: Asset-agnostic Blender 5.2 library & single-part baking CLI supporting declarative `--bake-profile <json>` (`BakeProfile` for color gain/gamma, roughness bounds, missed-normal fix, samples, and optional multi-material preservation), raw GLB normalization, twist-free parallel-transport quad tube cages (`build_tube_rings_bmesh`), open-boundary Laplacian smoothing, multi-pass shrinkwrap, and shadowless **Cycles `EMIT` Albedo + Normal + Roughness + AO + optional Metallic** baking delegating glTF 2.0 **ORM** packing (`R=AO, G=Roughness, B=Metallic`) to `pack_pbr_orm.py`. Delegates UV layout to `unwrap_uv.py` and supports `reunwrap=False` (`--no-reunwrap`) to preserve artist-authored UVs.
   - **Modular UV Unwrapping & Gate-2B UV Audit (`unwrap_uv.py`)**: Reusable Blender 5.2 CLI & library supporting `--method smart` and `--method seam`, texel-density normalization, contour packing, `--mesh`-scoped `.glb` export, and fail-closed `--audit-only` UV checks.
   - **Optional Garment Shrinkwrap & Anti-Poke-Through Fitting (`fit_garment.py`)**: Standalone CLI supporting `ON_SURFACE` high-poly projection (`--mode surface`) and `OUTSIDE_SURFACE` anti-poke-through body clearance (`--mode outside-clearance --offset-m 0.005`), plus optional boundary smoothing and KDTree body→garment Pure-LBS weight sync (`--sync-weights`).
   - **Gate-2B Watertight, Manifold & Landmark-Aware Joint Topology Auditor (`audit_topology.py`)**: Zero-external-dep Blender `bmesh` CLI auditing `.blend` or `.glb` meshes for strict watertightness (`--expect-watertight`), exact open boundary loop counts (`--max-boundary-loops`), `0` non-manifold edges/verts, loose vertices, degenerate faces, disconnected islands, and quad ratio %, plus optional `--rig-spec <json>` / `--strict-joints` auto-dispatching quantitative joint-readiness checks for **biped** and **quadruped** archetypes and `--audit-hands` for **articulated 5-finger hands + 16-vert wrist boundaries**.
   - **Standalone PBR ORM Packer (`pack_pbr_orm.py`)**: Pure-Python (`Pillow + NumPy`) CLI packing separate AO / Roughness / Metallic maps into a single glTF 2.0 / Godot / Unity / Unreal `*_orm.png` texture (3× fewer GPU texture fetches).
   - **Optional High-Detail Part Splicing (`splice_parts.py`)**: Reusable Blender 5.2 toolkit for attaching separately generated high-detail heads, articulated hands, paws, or armor onto a base body via **Seam Concealment** (`tuck-stub`, `tuck-core`), **Physical Watertight Welding** (`weld`, with optional `--weld-vgroup` boundary scoping), and **KDTree Pure-LBS Seam Weight Synchronization** (`sync-weights`).
5. **Stage 5 — Dual-Layer Rigging, Pluggable Skinning & Dual Gate-3A/3B Validation ([`scripts/local/rig_contract.py`](scripts/local/rig_contract.py), [`scripts/local/rig_biped_core.py`](scripts/local/rig_biped_core.py), [`scripts/local/rig_quadruped_core.py`](scripts/local/rig_quadruped_core.py), [`scripts/local/verify_glbs.py`](scripts/local/verify_glbs.py))**:
   - Enforces a strict **Pure-DEF** deform tree (`DEF-*` only, zero `CTRL`/`MCH`/`ORG` leaks), **Pure-LBS** skinning (`Preserve Volume = False`, `<= 4` weights/vert), built-in `SkinningStrategy` dispatch (`auto_heat`, `surface_transfer`, `rigid_bone`) plus `--plugin` extension for custom `SkinningStrategy` / `Gate3AContract`, dynamic **`RigProfile` SSOT emission** (complete for both biped and quadruped), decoupled/bundled `glTF 2.0` export (`--glb-out`), and unified **Gate-3A + Gate-3B** validation:
     - **Biped (`rig_biped_core.py`) & Quadruped (`rig_quadruped_core.py`) Gate-3A `ROM_Test`**: Both archetypes share the same Pure-LBS auditor, `RigRegistry` (`--plugin`), scale-proportional thresholds, unified Gate-3A JSON report schema, and RAII scene hygiene.
     - **Gate-3B (`verify_glbs.py` Binary glTF 2.0 Gate — All Assets)**: Zero-dependency binary validator accepting `--rig-profile` to auto-derive `Pure-DEF`, `WeaponSocket`, `Pure-LBS` (`<= 4` weights / zero `JOINTS_1`), `TANGENT`, `ORG-*`/`root` animation leak checks, and node-transformed static prop extents.

---

## Why BYORig?

| Dimension | Traditional DCC Pipeline | One-Click AI 3D Generators | **BYORig Approach** |
|---|---|---|---|
| **Asset Scope** | High per-asset manual labor across characters, creatures & props | Often produces fused, monolithic blobs with melted limbs/accessories | **Multi-Asset & Modular**: declarative manifests generate separate clean body/garment/creature/weapon parts across humanoids, quadrupeds, and static props |
| **Topology & PBR** | Manual retopo & baking (days per asset) | Dense soup triangles + baked lighting shadows in albedo | **Quad Cage Primitives + Shadowless Cycles `EMIT` PBR**: clean joint edge-loops, neutral tangent normals, calibrated matte/metal roughness |
| **Deformation & Engine Parity** | Easy to leak control bones or Dual-Quaternion (`Preserve Volume`) mismatches into game engines | Un-rigged or brittle auto-weights that collapse on `>90°` raises | **Contract-Enforced Pure-LBS + Dual-Layer Rig**: 0 `CTRL/MCH` leaks, `<= 4` weights/vert, `Preserve Volume = False`, 4 mechanical anti-collapse helpers |
| **Downstream Handoff** | Ad-hoc bone naming per artist; retargeting breaks between projects | Incompatible skeletons with zero motion-pipeline contract | **Direct `BYOMocap` Handshake**: automatically emits `rig_profile.json` + decoupled `model.glb` / `weapon.glb` verified by zero-dep Gate-3B binary audit |
| **Environment & Storage** | Fragile global Python installs & duplicated multi-GB weights per project | SaaS lock-in or monolithic notebooks | **`uv` + Blender 5.2 LTS + Fast HF Xet Runtime Fetch**: public weights stream directly to local NVMe at runtime (~15–45s on Colab), with optional `gdrive:byorig/` fallback mirror; per-game assets isolated cleanly in `gdrive:projects/<project>/` |

### Built-In Highlight: 4 Pure-LBS Anti-Collapse Deformation Mechanisms

Game engines (Godot 4, Unity, Unreal) evaluate **Pure Linear Blend Skinning (LBS)** (`Preserve Volume = False`, `<= 4` bone weights per vertex). Standard rigs that rely on Blender's Dual-Quaternion `Preserve Volume` look fine in Blender but collapse violently in-engine during `>90°` raises or wrist twists. `BYORig`'s biped rig (`scripts/local/rig_biped_core.py`) solves this non-destructively using **4 mechanical Pure-LBS mechanisms** baked cleanly into pure `DEF-*` bones on glTF export:

| # | Mechanism | Failure Mode Solved | Engineering Implementation in `rig_biped_core.py` |
|---|---|---|---|
| **1** | **Axis-Aligned Clavicle Auto-Follow** (`MCH-clavicle_auto` → `DEF-clavicle.L/R`) | Overhead arm raises (`>90°`) pinch and indent the shoulder/trapezius when the clavicle stays static | Reads `MCH-arm_dir` acyclically in world space with `0.36×` scapulohumeral rhythm, clamped in local space (`0°` axial roll, `-6°..+42°` elevation, forward protraction on chest hugs) while keeping `CTRL-clavicle` free for manual overrides |
| **2** | **Upper-Arm Reverse Twist Isolation** (`DEF-upper_arm_twist.01.L/R`) | Rotating the humerus around its axis twists the deltoid and upper sleeve into a pinched candy-wrapper | Parented directly to `DEF-clavicle` (bypassing `DEF-upper_arm` axial roll), driven by `COPY_LOCATION` (`DEF-upper_arm`) + `DAMPED_TRACK (+Y)` toward `DEF-forearm` — tracks 100% of swing with **0% humeral twist** |
| **3** | **2-Segment Forearm `Swing & Y Twist`** (`DEF-forearm_twist.01 / .02`) | Pronating/supinating the wrist (`±90°`) collapses wrist volume under Pure-LBS or suffers Euler gimbal flips | Keeps `DEF-forearm` a strict **1-DOF elbow hinge (`0.0°` axial twist)** while driving `.01` (`45%`) and `.02` (`85%`) via quaternion-safe `SWING_TWIST_Y` drivers reading `DEF-hand` local Y twist (`±40.5° / ±76.5°` at `±90°`) |
| **4** | **Anatomical Volume Push Helpers** (`DEF-shoulder_helper` & `DEF-elbow_helper`) | Extreme `150°` overhead raise creates a deltoid trough; `135°` elbow flexion flattens the olecranon tip under LBS | **4A (`DEF-shoulder_helper`)**: 50% midpoint bisect between `DEF-clavicle` and `DEF-upper_arm_twist.01` (halving per-segment LBS angle from `~70°` to `~34°`) + conditional `+1.2 cm` radial deltoid lift above T-Pose.<br>**4B (`DEF-elbow_helper`)**: Driven outward `+1.5 cm` along the posterior olecranon normal as elbow flexion passes `60°..135°` |

---

## Quantitative Gate Benchmarks

Measured across real production builds (a `Humanoid Warrior` + `Polearm Staff` prop, and a `Quadruped Tiger`):

| Asset & Gate | Metric | Measured Result | Engineering Target / Impact |
|---|---|---:|---|
| **Humanoid Warrior · Gate-1** | 4-View Crown / Sole Alignment Spread | **`0.29%` / `0.14%`** | `< 1.0%` cross-view scale lock |
| **Humanoid Warrior · Gate-1** | Front A-Pose Arm Abduction (L / R) | **`32.6°` / `32.4°`** (`14/19` 3-seg slices) | Symmetric armpit clearance (prevents fused underarms) |
| **Humanoid Warrior · Gate-2** | Raw 3D Body Mesh (`Pixal3D + TRELLIS.2`) | **`119,994 tris` · `1.04 × 0.33 × 1.80 m`** | `10.78 / 10.64 cm` 3D armpit air-gap at `z = 1.12 m` |
| **Humanoid Warrior · Gate-2** | Modular Garment Parts (`Tunic / Sash / Bracer`) | **`80.0K / 40.0K / 40.0K tris`** | Clean independent high-poly baking sources |
| **Humanoid Warrior · Gate-3A (ROM)** | `150°` Overhead Symmetry & Shoulder Helper (`f029`) | **`37.38° / 37.38°` clav · `0.00 cm` dZ · `+1.05 cm` push** | `0.00°` L/R asymmetry, zero shoulder trough under Pure-LBS |
| **Humanoid Warrior · Gate-3A (ROM)** | `135°` Elbow Flex & `±90°` Forearm Twist (`f090/f105/f120`) | **`0.00°` elbow twist · `+1.38 cm` push · `±40.5° / ±76.5°`** | Exact `45% / 85%` `SWING_TWIST_Y` split, `Preserve Volume = False`, `<= 4` weights |
| **Humanoid Warrior · Gate-3B (glTF)** | Exported `character_model.glb` Contract | **`64` pure `DEF-*` · `10` meshes · `0` anims** | `DEF-weapon_root -> DEF-spine.001`, Pure-LBS 1:1 Godot parity |
| **Polearm Staff (Prop) · Gate-3B** | Exported `weapon_staff.glb` Contract | **`2.144 × 0.050 m` (`1,008 tris` in Blender)** | Standardized Ø `3.8 cm` grip zone, standalone `BoneAttachment3D` prop |
| **Quadruped Tiger · Gate-3B** | Exported `quadruped_model.glb` (`--allow-animations`) | **`52` joints · `3` meshes · `7` anims** | Full quadruped spine, 4 legs, articulated jaw & multi-segment tail |

---

## Quick Start

> **Important — No Model Weights Included**: This repository contains **zero** AI model weights or proprietary character `.blend` files. Follow **[docs/MODEL_DOWNLOADS.md](docs/MODEL_DOWNLOADS.md)** to configure environments — default `Pixal3D + TRELLIS.2 + BiRefNet` weights download automatically via HuggingFace Xet at runtime (with optional `gdrive:byorig/01_models/` fallback mirror), or swap in alternative 3D generators such as **Hunyuan3D** or **Tripo**. See **[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md)** for upstream model license terms.

### 0. Environment Setup (`uv` + Blender 5.2 LTS)

Install [`uv`](https://docs.astral.sh/uv/) if not already installed, then clone and sync:

```bash
git clone https://github.com/aigengame/BYORig.git
cd BYORig

# Core environment (Stage 2 View Prep + Stage 5 Gate-3B glTF Validator)
uv sync

# Add GPU / ComfyUI 3D-gen & Drive-cacher dependencies when running Stage 3
uv sync --extra gpu

# Optional: run unit tests, lint, and repository hygiene checks (Linux / macOS / Windows)
uv sync --extra dev
uv run --no-sync ruff check .
uv run --no-sync python scripts/ci/check_repo_hygiene.py
uv run --no-sync pytest -v

# Optional: run end-to-end headless Blender 5.2 LTS integration tests (requires Blender 5.2+ on PATH or BLENDER_BIN)
BYORIG_RUN_BLENDER_TESTS=1 uv run --no-sync pytest -v tests/test_blender_integration.py
# Windows PowerShell:
# $env:BYORIG_RUN_BLENDER_TESTS="1"; uv run --no-sync pytest -v tests/test_blender_integration.py
```

Install **Blender 5.2 LTS+** (`5.2.1 LTS` verified) for Stages 3–5 local geometry audit, baking, and rigging.

### 1. Stage 1 — Generate 2D Turnaround / Breakdown Sheets (`ImageGen`)

Before running any 3D model, generate clean 2D orthographic inputs using your preferred ImageGen tool (full copy-paste prompt templates in [`docs/IMAGEGEN_GUIDE.md`](docs/IMAGEGEN_GUIDE.md)):

- **De-Lit / Shadowless Diffuse Lighting (Mandatory)**: Prompt explicitly for *"flat even shadowless diffuse studio lighting, zero cast shadows, zero rim light, solid uniform neutral grey background"* so dark shadows are NEVER baked into your PBR Albedo.
- **Humanoid Characters (4-View Turnaround)**: Strict bilateral symmetry, **35°–45° relaxed A-Pose** with wide clear armpit air-gaps (prevents arm-to-torso fusion), subtle `5°–10°` posterior elbow micro-bend, neutral thumbs-forward forearms, and **bare/fitted base body separated from loose garments** (tunic/sash/armor on separate sheets).
- **Quadrupeds & Non-Humanoid Creatures (4-View Turnaround)**: Neutral standing pose with clear daylight gaps between all 4 legs, **straight horizontal tail** (never curled against flanks), plus an optional separate head/jaw close-up sheet.
- **Weapons, Garments & Props (Exploded / Callout Breakdown)**: Straight along principal axes, **unheld (zero hands)**, zero callout text overlapping silhouettes, and standardized grip geometry (e.g., `Ø 3.8 cm` cylindrical grip zone for polearms).

### 2. Stage 2 — Split Multi-View Turnaround & Gate-1 Audit
```bash
# Humanoid character turnaround (outputs body_apose_*.png matching biped_character.example.json)
uv run --no-sync python scripts/local/prepare_views.py \
  --sheet showcase/humanoid/warrior_4view_input.png \
  --out-dir outputs/views \
  --prefix body_apose \
  --views front,left,back,right \
  --asset-role body

# Non-humanoid quadruped or prop breakdown sheet
uv run --no-sync python scripts/local/prepare_views.py \
  --sheet path/to/creature_or_prop_sheet.png \
  --out-dir outputs/views \
  --prefix tiger \
  --views front,left,back,right \
  --asset-role creature   # or: prop | garment
```

### 3. Stage 3 — Run Multi-View 3D Generation & Gate-2 Audit
```bash
# Default (fastest on Colab GPU): streams Pixal3D + TRELLIS.2 + BiRefNet via HuggingFace Xet straight to NVMe
uv run --no-sync python scripts/colab/run_multiview_3d.py \
  --manifest configs/manifests/biped_character.example.json \
  --job-filter raw_hero_body_apose \
  --input-dir outputs/views \
  --out-dir outputs/stage3 \
  --comfy-dir /path/to/ComfyUI \
  --comfy-python /path/to/comfyui-venv/bin/python

# (Optional) One-time mirror cache to Google Drive (gdrive:byorig/01_models/) for outage fallback or private weights
uv run --no-sync python scripts/colab/cache_models_to_drive.py \
  --drive-remote gdrive:byorig --rclone-conf /content/.rclone.conf --precision both

# Local Blender 5.2 Gate-2 geometry + multi-view EEVEE audit (manifest mode reads required per-job `target_height_m`)
blender -b --factory-startup --python-exit-code 1 --python scripts/local/audit_raw_glbs.py -- \
  --manifest configs/manifests/biped_character.example.json \
  --job-filter raw_hero_body_apose \
  --raw-dir outputs/stage3/raw \
  --out-dir outputs/stage3/qc

# Or audit a single standalone raw .glb (`--target-height` is required in `--glb` mode; mutually exclusive with `--manifest`)
blender -b --factory-startup --python-exit-code 1 --python scripts/local/audit_raw_glbs.py -- \
  --glb outputs/stage3/raw/raw_prop.glb --asset-role prop --target-height 0.50 \
  --out-dir outputs/stage3/qc
```

### 4. Stage 4 & 5 — Cage/Retopo/UV/Bake/ORM/Fit/Topo/Splice, Dual-Layer Rig & Gate-3A/3B
> Note: Retopology/Cycles baking (`scripts/local/retopo_bake_core.py`) and mesh skinning/glTF export (`scripts/local/rig_contract.py`) are reusable Blender Python libraries invoked by your project's asset assembly script to turn `outputs/stage3/raw/*.glb` into `outputs/assembled.blend` and exported `outputs/character_model.glb` / `outputs/weapon_staff.glb`. Below are the standalone Stage 4–5 CLIs:

```bash
# Stage 4A (Parametric 100% Pure-Quad Biped, Articulated Hand, or Quadruped Base Cage + optional high-poly Shrinkwrap)
blender -b --factory-startup --python-exit-code 1 --python scripts/local/build_biped_cage.py -- \
  --rig-spec configs/landmarks/biped_humanoid.example.json \
  --high-poly outputs/stage3/raw/raw_hero_body_apose.glb \
  --out outputs/retopo_body.blend

# Optional modular 5-finger articulated hands (exact 16-vert wrist weld seam matching build_biped_cage --open-wrist)
blender -b --factory-startup --python-exit-code 1 --python scripts/local/build_hand_cage.py -- \
  --rig-spec configs/landmarks/biped_humanoid.example.json \
  --side both --wrist-mode open --out outputs/retopo_hands.blend

blender -b --factory-startup --python-exit-code 1 --python scripts/local/build_quadruped_cage.py -- \
  --rig-spec configs/landmarks/quadruped_feline.example.json \
  --out outputs/retopo_quadruped.blend

# Stage 4B (Standalone UV Unwrapping, UV Quality Audit & Single-Part Cycles PBR Re-Bake)
blender -b --factory-startup --python-exit-code 1 --python scripts/local/unwrap_uv.py -- \
  --in outputs/assembled.blend --out outputs/unwrapped.blend \
  --method smart --margin 0.008 --json-out outputs/uv_audit.json

# Or audit existing artist-authored UVs without modifying them (before baking with --no-reunwrap / reunwrap=False)
blender -b --factory-startup --python-exit-code 1 --python scripts/local/unwrap_uv.py -- \
  --in outputs/unwrapped.blend --audit-only --min-coverage-pct 30 --max-coverage-pct 100.5

# Single-part Cycles EMIT PBR + ORM re-bake (preserving existing UVs via --no-reunwrap;
# optionally pass --bake-profile configs/bake_profiles/default.example.json with color_gain / roughness_range / samples / keep_materials)
blender -b --factory-startup --python-exit-code 1 --python scripts/local/retopo_bake_core.py -- \
  --blend-in outputs/unwrapped.blend --high Raw_High --low Retopo_Low \
  --tex-prefix asset_part --tex-dir outputs/textures --res 2048 --no-reunwrap \
  --bake-profile configs/bake_profiles/default.example.json \
  --blend-out outputs/baked.blend

# Stage 4C (Standalone ORM Packer — pure Python, glTF 2.0 R=AO / G=Roughness / B=Metallic)
uv run --no-sync python scripts/local/pack_pbr_orm.py \
  --ao textures/asset_ao.png \
  --roughness textures/asset_roughness.png \
  --metallic textures/asset_metallic.png \
  --out textures/asset_orm.png

# Stage 4D (Optional Garment Shrinkwrap & Anti-Poke-Through Clearance over Body)
blender -b --factory-startup --python-exit-code 1 --python scripts/local/fit_garment.py -- \
  --blend-in outputs/assembled.blend --blend-out outputs/fitted.blend \
  --garment Character_Tunic --target Character_Body \
  --mode outside-clearance --offset-m 0.005 --sync-weights

# Stage 4E (Watertight, Manifold & Optional Landmark-Aware Joint Topology Audit — use --rig-spec --strict-joints for biped or quadruped bodies, --max-boundary-loops for open garments)
blender -b --factory-startup --python-exit-code 1 --python scripts/local/audit_topology.py -- \
  --in outputs/retopo_body.blend --expect-watertight \
  --rig-spec configs/landmarks/biped_humanoid.example.json --strict-joints

# Stage 4F (Optional Modular Part Splicing — tuck-core / tuck-stub / weld / sync-weights; pass --detail-blend to append directly)
blender -b --factory-startup --python-exit-code 1 --python scripts/local/splice_parts.py -- \
  --blend-in outputs/assembled.blend --blend-out outputs/spliced.blend \
  --mode tuck-core --base Character_Body --detail Character_Head --cavity-center 0,0,1.65

# Stage 5 — Add landmark-driven 64-bone Pure-DEF + CTRL/MCH biped rig onto your assembled .blend,
# apply SkinningStrategy (auto_heat / surface_transfer / rigid_bone or --plugin), run Gate-3A ROM,
# auto-emit complete RigProfile & export decoupled character_model.glb
blender -b --factory-startup --python-exit-code 1 --python scripts/local/rig_biped_core.py -- \
  --blend-in outputs/assembled.blend \
  --rig-spec configs/landmarks/biped_humanoid.example.json \
  --skinning auto_heat \
  --blend-out outputs/hero_rigged.blend \
  --glb-out outputs/character_model.glb \
  --profile-out outputs/hero_rig_profile.json \
  --rom-test \
  --rom-metrics-out outputs/gate3a_rom_metrics.json

# Or run standalone Gate-3A ROM audit on any already-skinned biped .blend (optionally refresh RigProfile without rebuilding)
blender -b --factory-startup --python-exit-code 1 --python scripts/local/rig_biped_core.py -- \
  --blend-in outputs/hero_rigged.blend \
  --rig-profile outputs/hero_rig_profile.json \
  --audit-rom-only \
  --profile-out outputs/hero_rig_profile.json \
  --rom-metrics-out outputs/gate3a_rom_metrics.json

# Stage 5 (Quadruped) — Build Hybrid Rigify + Pure-DEF quadruped rig, auto-skin with Pure-LBS,
# run 120f Gate-3A quadruped ROM audit, emit dynamic RigProfile & export game-ready .glb
blender -b --factory-startup --python-exit-code 1 --python scripts/local/rig_quadruped_core.py -- \
  --blend-in outputs/retopo_quadruped.blend \
  --rig-spec configs/landmarks/quadruped_feline.example.json \
  --blend-out outputs/quadruped_rigged.blend \
  --glb-out outputs/quadruped_model.glb \
  --bundle-animations \
  --profile-out outputs/quadruped_rig_profile.json \
  --rom-test \
  --rom-metrics-out outputs/gate3a_quadruped_rom.json

# Gate-3B binary glTF 2.0 contract verification (derives Pure-DEF, WeaponSocket, track, ±10% prop extent & Pure-LBS defaults from RigProfile)
uv run --no-sync python scripts/local/verify_glbs.py \
  --rig-profile outputs/hero_rig_profile.json \
  --model outputs/character_model.glb \
  --prop outputs/weapon_staff.glb \
  --require-tangents
```

### 5. Downstream Reuse Contract, Ubiquitous Language (`CONTEXT.md`) & Handoff to `BYOMocap` / Godot 4

**BYORig** is a stateless, asset-agnostic upstream pipeline governed by the canonical DDD domain glossary in **[`CONTEXT.md`](CONTEXT.md)** (Single Source of Truth for all BYORig domain terms and quality-gate names). Downstream game repositories integrate with BYORig through a **3-tier reuse model** symmetric with **[BYOMocap](https://github.com/aigengame/BYOMocap)**:

1. **Tier 1 — Declarative CLI & Contracts (default)**: Keep pure JSON data in your game repository and invoke BYORig CLIs as stateless build steps (zero hardcoded asset dimensions). Input contracts cover `AssetManifest` (explicit per-job `target_height_m`), `BakeProfile`, and `RigSpec` (explicit armed `weapon_spec` geometry/`rail_bounds_y` and optional `rig_mechanics` deformation overrides). Every contract is governed by zero-dependency, pure-stdlib frozen `@dataclass` schemas in [`scripts/local/contract_schemas.py`](scripts/local/contract_schemas.py) and mirrored with explicit defaults in `configs/{manifests,bake_profiles,landmarks}/*.example.json`. Stage 5 emits a complete `RigProfile` (`root_ctrl`, `def_bones` [17-key biped or dynamic quadruped], `ctrl_bones` [22-key canonical biped or dynamic quadruped], biped-only `ctrl_prefixes` and optional `clavicle_auto_bones`, `weapon_spec` including resolved `rail_bounds_y`, `engine_contract`, plus optional `export_names` when declared in `RigSpec`). Both `verify_glbs.py --rig-profile` and BYOMocap consume this file directly with zero hand-maintained duplicates.
2. **Tier 2 — Stage 5 Strategy Plugins (`--plugin <module.py>`)**: Register custom `SkinningStrategy` or `Gate3AContract` entries via `register(registry)` without modifying BYORig source:
   ```python
   import rig_contract as rc

   def my_plate_armor_skinning(arm, meshes, spec, ctx):
       return rc.skin_rigid_bone(arm, meshes, spec, {"bone": "DEF-spine.002", **ctx})

   def register(registry: rc.RigRegistry) -> None:
       registry.register_skinning_strategy("mygame:plate_armor", my_plate_armor_skinning)
       registry.register_gate3a_contract("mygame:giant_biped", {"preset": "biped", "max_clavicle_asym_deg": 0.5})
   ```
   Invoke via `--plugin path/to/my_rig_plugin.py --skinning mygame:plate_armor --gate3a-contract mygame:giant_biped`.
3. **Tier 3 — Blender Primitives SDK**: For bespoke multi-layer garment assembly or custom creature topology, import BYORig's RAII library modules (`retopo_bake_core.py`, `splice_parts.py`, `unwrap_uv.py`, `rig_contract.py`) directly while keeping project-specific orchestration inside your game repo.

Then pass `outputs/hero_rigged.blend` and `outputs/hero_rig_profile.json` directly into **[BYOMocap](https://github.com/aigengame/BYOMocap)**:

```bash
# Animation-only export:
blender -b --factory-startup --python-exit-code 1 --python /path/to/BYOMocap/scripts/local/retarget_coupled_ik.py -- \
  --blend-in outputs/hero_rigged.blend \
  --rig-profile outputs/hero_rig_profile.json \
  --config path/to/action_recipe.json \
  --anims-out outputs/anim_hero_combat.glb
```

#### Recommended Downstream Asset Taxonomy, Naming (`snake_case`) & Engine Contract
For multi-asset game projects, group exports by **asset domain** (`characters/`, `creatures/`, `weapons/`, `props/`; place `anim_*.glb` libraries beside their owning character folder or in a dedicated `animations/` folder) using `<prefix>_<subject>[_<variant_or_idx>][_<role_or_channel>].<ext>`:

| Domain | Prefix | Recommended Example | Downstream Engine Contract (Godot 4) |
|---|---|---|---|
| **Characters** | `chr_` | `chr_hero_base.glb` | `Import As: Scene` — skinned meshes + PBR + pure `DEF-*` skeleton (`0` anims) + abstract `DEF-weapon_root -> DEF-spine.001` socket (armed biped) |
| **Creatures** | `crt_` | `crt_tiger_iron_tail.glb` | `Import As: Scene` — custom non-humanoid Pure-LBS skeleton (pass `--allow-animations` in Gate-3B when clips are bundled) |
| **Weapons** | `wpn_` | `wpn_staff_polearm.glb` | `Import As: Scene` — static mesh authored with `(0,0,0)` at right-hand grip center and `scale=1.0` prior to `export_static_prop_glb()`, mounted via `BoneAttachment3D("DEF-weapon_root")` |
| **Props** | `prop_` | `prop_crate_wood_001.glb` | `Import As: Scene` — watertight static/interactive environment prop |
| **Motion Libs** (`BYOMocap`) | `anim_` | `anim_hero_combat.glb` | `Import As: Animation Library` (standalone `.res`, 60fps; iterating moves requires zero model reimport; keep **Humanoid Retarget OFF** so armed 64-bone twist/helper bones and 6-DOF `DEF-weapon_root` stay 1:1 intact; reserve `BoneMap` for optional third-party animations) |

---

## License

- `BYORig` source code, configuration templates, and documentation: **[MIT License](LICENSE)**.
- Upstream AI models, ComfyUI, and Blender are licensed separately by their respective authors: see **[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md)**.
