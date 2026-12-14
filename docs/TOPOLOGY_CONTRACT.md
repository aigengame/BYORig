# BYORig — Stage 4 Pure-LBS Joint Topology Contract

This document defines the Single Source of Truth (SSOT) for Stage 4 game-ready deformation topology (**Gate-2B**) in **BYORig** (**B**uild **Y**our **O**wn **Rig**), aligning mesh edge flow directly with Stage 5's Pure-LBS rigs (`scripts/local/rig_biped_core.py` and `scripts/local/rig_quadruped_core.py`, `Preserve Volume = False`, `<= 4` deform bone weights per vertex). Canonical domain terminology (`AssetRole`, `Archetype`, `RigSpec`, `RigProfile`, `Pure-DEF`, `Pure-LBS`, and Gate numbering) is defined in [`CONTEXT.md`](../CONTEXT.md).

---

## 1. Why Pure-LBS Requires Joint-Specific Topology

Stage 5 enforces **Pure-LBS (Linear Blend Skinning)** for 1:1 runtime parity across Godot 4, Unity, and Unreal Engine without relying on Dual Quaternion Skinning (DQS) or corrective blendshapes. Under Pure-LBS, each vertex linearly blends weighted bone transform matrices—shrinking radial cross-sections ("candy-wrapper" collapse) and pinching inner creases under large rotations unless Stage 4 provides dedicated edge-loop carriers matching Stage 5's deform, twist, and push-helper bones.

---

## 2. Target Biped 8-Zone Authoring Contract

Every humanoid base mesh targeting `rig_biped_core.py` (64-bone `DEF-*` armed skeleton / 63-bone unarmed) should follow these 8 target deformation zone standards (for both sculpted/custom retopology and procedural base cages; see Section 5 for what `build_biped_cage.py` and `audit_topology.py` enforce automatically):

| # | Deformation Zone | Target `DEF-*` Bones (`rig_biped_core.py`) | Target Edge-Loop & Pole Pattern | Deformation Purpose |
|---|---|---|---|---|
| **1** | **Shoulder, Clavicle & Armpit** | `DEF-clavicle.L/R`, `DEF-shoulder_helper.L/R`, `DEF-upper_arm_twist.01.L/R`, `DEF-upper_arm.L/R` | **Target authoring flow**: diagonal shoulder-strap loops wrapping from chest/clavicle over the deltoid cap into the armpit + **≥ 3 concentric armpit buffer rings**; keep 5-poles off the axillary crease center *(note: `build_biped_cage.py` provides a parametric base approximation—see Section 5)* | Preserves deltoid roundness and prevents armpit webbing shear during `150°` overhead arm raises |
| **2** | **Elbow Hinge** | `DEF-upper_arm.L/R`, `DEF-forearm.L/R`, `DEF-elbow_helper.L/R` | **3-outside / 1-inside pure-quad diamond reduction**: 3 dense rings across the posterior olecranon extension arc reducing via symmetric lateral diamond quads to 1 ring in the anterior antecubital crease | Sustains smooth outer elbow silhouette under `DEF-elbow_helper` push while preventing inner-crease self-intersection at `135°` flexion |
| **3** | **Upper Arm & Forearm Twist** | `DEF-upper_arm_twist.01.L/R`, `DEF-forearm_twist.01/.02.L/R` | **≥ 3 uniform axial upper-arm rings** (default `4` in `build_biped_cage.py`) and **4–6 uniform equidistant axial forearm rings** (minimum `4`, default `6`) | Distributes `±90°` pronation/supination smoothly across `DEF-forearm_twist.01/.02` (`45%` / `85%` `SWING_TWIST_Y` twist-bone rotation drivers) without candy-wrapper collapse |
| **4** | **Wrist** | `DEF-forearm_twist.02.L/R`, `DEF-hand.L/R` | **≥ 3 tightly spaced concentric rings** bracketing the wrist pivot | Clean flexion/deviation transition and clean wrist ring perimeter (`16` verts in `build_biped_cage.py`; see Section 7 for the modular hand splicing boundary contract) |
| **5** | **Hip, Pelvis & Glutes** | `DEF-hips`, `DEF-thigh.L/R` | **Oblique pelvic / brief-line loops** wrapping from the groin/pubis diagonally over the iliac crest and under the gluteal fold + quad-width perineal bridge (never a zero-width razor seam) | Prevents crotch crushing and glute flattening during deep squats, high kicks, and wide stances |
| **6** | **Knee Hinge** | `DEF-thigh.L/R`, `DEF-shin.L/R` | **3-outside / 1-inside pure-quad diamond reduction**: 3 dense rings across the **anterior patella** extension arc reducing via symmetric lateral diamond quads to 1 ring in the **posterior popliteal crease** | Preserves patella contour and minimizes behind-the-knee pinching during deep flexion |
| **7** | **Shin & Ankle** | `DEF-shin.L/R`, `DEF-foot.L/R`, `DEF-toe.L/R` | **≥ 4 uniform axial shin rings** (default `4`) + **≥ 3 concentric ankle rings** bracketing plantar/dorsiflexion | Clean axial shin profile, ankle hinge deformation, and footwear alignment |
| **8** | **Spine, Waist & Neck** | `DEF-spine.001..003`, `DEF-neck`, `DEF-head` | Evenly spaced circumferential torso/waist bending loops + **≥ 3 uniform neck rings** (default `4`) | Smooth torso twist, lateral bend, and multi-axis head rotation |

---

## 3. Global Mesh Integrity & Pole Invariants

1. **Pure-Quad Topology**: Target `100%` quads (`quad_ratio_pct == 100.0`) on base cages and articulated bodies—zero triangles or N-gons in deformation zones.
2. **Watertight & Manifold**: Solid base bodies and closed props must be strictly watertight (`0` boundary edges, `0` non-manifold edges/vertices, `0` loose vertices, and `0` degenerate zero-area faces). Valid open garment shells (such as tunics or bracers) must pass `--max-boundary-loops` with `0` non-manifold edges.
3. **Bilateral Symmetry**: Both biped (`35°–45°` A-Pose, `5°–10°` posterior elbow micro-bend) and quadruped (neutral four-legged standing pose with straight horizontal tail) base cages are authored symmetrically across `X = 0`.
4. **Pole Discipline**: Any 5-valent or 3-valent poles required for edge-flow redirection (armhole/shoulder transitions, diamond hinge lateral transitions, pelvic bridge corners) must be kept off the center line of an active bending crease.

---

## 4. Scope Boundaries (Explicit Exclusions)

- **Articulated Hands & Optional Facial Loops**: High-detail articulated hands (15 deform bones/hand) and optional facial concentric loops are specified in **Sections 7–8** below and attached onto the biped base cage via Stage 4 modular part splicing (`scripts/local/splice_parts.py`). Articulated hand cage generation (`build_hand_cage.py`), wrist-matching open 16-vert wrist-ring export (`build_biped_cage.py --open-wrist`), and finger-joint auditing (`audit_topology.py --audit-hands`) ship in this contract; facial concentric loops are documented as an **authoring-only specification** (no Stage 5 facial rig or procedural face cage in `v0.2`).
- **Quadruped & Non-Humanoid Creatures**: Quadruped joint topology (`digitigrade` & `plantigrade` stances), `build_quadruped_cage.py`, and `rig_quadruped_core.py` are specified in **Section 6** below (hoofed `unguligrade` quadrupeds and non-quadruped creatures remain outside the parametric cage/rig archetypes).
- **Garments, Armor, Weapons & Static Props**: Non-body assets are exempt from biped/quadruped landmark joint checks unless explicitly audited with `--rig-spec`.

---

## 5. Source Generation vs. Automated Verification

Rather than relying on brittle static graph heuristics to recognize arbitrary hand-drawn edge flow, **BYORig** separates **generator-guaranteed invariants** from **CLI-audited readiness checks**:

1. **Parametric Base Cage Generator (`scripts/local/build_biped_cage.py`)**:
   Consumes the exact Stage 5 `RigSpec` (`configs/landmarks/*.json`, SSOT) to build a deterministic, `100%` pure-quad, bilaterally symmetric biped base cage (strictly watertight by default, or with exact `16`-vert `--open-wrist` boundary loops for Section 7 hand welding) with zero binary `.blend` templates in Git and optional `--high-poly` Shrinkwrap onto Stage 3 raw geometry.
   - **Generator-guaranteed invariants**: `100%` quads, strict watertightness by default (`0` boundary / non-manifold / loose / degenerate; or exact `2` open `16`-vert wrist loops / `32` boundary edges with `--open-wrist`), outward signed volume (closed mode), bilateral `X=0` symmetry, true 3-outside / 1-inside pure-quad diamond elbows & knees, 4 upper-arm / 6 forearm / 4 shin / 4 neck / 3 wrist / 3 ankle axial rings, quad-width perineal bridge + 3 oblique hip rings, and torso/waist loops.
   - **Zone 1 parametric approximation**: Uses a 4-quad shoulder-strap roof + 16-vert rectangular armhole (4-valent axillary floor center, 5-poles at the 4 armhole corners) + 3 concentric outward shoulder-cap/armpit buffer rings rather than sculpted diagonal pectoral-to-axilla strap loops.
   ```bash
   blender -b --factory-startup --python-exit-code 1 --python scripts/local/build_biped_cage.py -- \
     --rig-spec configs/landmarks/biped_humanoid.example.json \
     --high-poly outputs/stage3/raw/raw_hero_body_apose.glb \
     --out outputs/retopo_body.blend
   ```

2. **Watertight & Landmark-Aware Joint Readiness Auditor (`scripts/local/audit_topology.py`)**:
   Audits universal mesh integrity (`is_watertight`, boundary loops, non-manifold edges/verts, loose verts, degenerate faces, quad ratio %) on any `.blend`/`.glb`. When `--rig-spec <json>` is supplied, it auto-dispatches on `archetype` (`"quadruped"` vs default biped) to audit quantitative physical deformation readiness:
   - **Biped (`audit_biped_joint_topology`)**: **3 limb segments** (`upper_arm`, `forearm`, `shin` L/R: axial bin coverage, circumferential quadrant spread, and axial edge span) and **7 joint zones** (`shoulder`, `elbow`, `wrist`, `hip`, `knee`, `ankle` L/R + `neck`: local spherical vertex density and cross-joint spanning edges, including straddling edges). *(Note: Zone 8 spine/waist loops, `100%` quad-only enforcement, bilateral symmetry, and custom edge-flow routing are enforced by `build_biped_cage.py`, not by `audit_topology.py --rig-spec`.)*
   - **Quadruped (`audit_quadruped_joint_topology`)**: `spine`, `upper_arm.L/R`, `forearm.L/R`, `thigh.L/R`, `shin.L/R`, optional `metatarsal.L/R` (`digitigrade` only), and optional polyline `tail` (`tail_segments > 0`), plus **7 joint zones** (`shoulder`, `elbow`, `wrist`, `hip`, `stifle`, `hock` L/R + `neck`). *(Note: `100%` quad-only enforcement, bilateral symmetry, diamond hinge kite poles, and 0 BVH self-intersections are enforced by `build_quadruped_cage.py`, not by `audit_topology.py --rig-spec`.)*
   Pass `--strict-joints` to enforce a fail-closed CLI gate (`exit 1` on failure).
   ```bash
   blender -b --factory-startup --python-exit-code 1 --python scripts/local/audit_topology.py -- \
     --in outputs/retopo_body.blend \
     --expect-watertight \
     --rig-spec configs/landmarks/biped_humanoid.example.json \
     --strict-joints \
     --json-out outputs/topo_audit.json
   ```

---

## 6. Quadruped Archetype (`v0.2`) Pure-LBS Topology Contract

Quadruped base meshes targeting `scripts/local/rig_quadruped_core.py` (hybrid Blender built-in Rigify quadruped controls + BYORig pure-`DEF-*` hierarchy reparenting & Pure-LBS anti-collapse push helpers) follow the same Pure-LBS principles across **9 core deformation zones** (coordinate convention: `+X = Left`, `-Y = Front/Snout`, `+Z = Up`, horizontal spine from `+Y` sacrum to `-Y` chest).

Rigify's `limbs.front_paw` and `limbs.rear_paw` default to **2-segment limb deform chains** (`*.L/R` proximal + `*.L/R.001` distal twist split on `upper_arm`, `forearm`, `hand`, `thigh`, `shin`, and `foot`), and `rig_quadruped_core.py` inserts `DEF-root` at the origin plus Pure-LBS push helpers — yielding **56** exported `DEF-*` joints on the default `digitigrade` feline reference (`1` `DEF-root` + `8` spine/neck/head `DEF-spine..007` + `6` tail `DEF-tail.001..006` + `3` optional head parts `DEF-jaw`, `DEF-ear.L/R` + `4` girdle `DEF-shoulder/pelvis.L/R` + `24` 2-segment limb bones + `4` paw toe bones `DEF-f_toe/r_toe.L/R` + `6` push helpers; **`54`** for `plantigrade`, **`50`** for `tail_segments=0` with jaw/ears, **`47`** when omitting tail, jaw, and ears):

| # | Deformation Zone | Target `DEF-*` Bones (`rig_quadruped_core.py`) | Target Edge-Loop & Stance Pattern | Deformation Purpose |
|---|---|---|---|---|
| **1** | **Scapula & Fore-Shoulder** | `DEF-shoulder.L/R`, `DEF-upper_arm.L/R` (+ `.001`) | Concentric shoulder-pocket loops radiating from the thoracic ribcage with **≥ 3 outward shoulder/axilla buffer rings** (parametric approximation in `build_quadruped_cage.py`: 2-quad ventral chest bridge + 4×4 ventral-lateral foreleg socket + 3 Bezier outward buffer rings + 3 upper-arm rings) | Absorbs large longitudinal scapula gliding & foreleg protraction during gallop/pounce |
| **2** | **Forelimb Elbow Hinge** | `DEF-upper_arm.L/R` (+ `.001`), `DEF-forearm.L/R` (+ `.001`), `DEF-elbow_helper.L/R` | **3-outside / 1-inside pure-quad diamond reduction**: 3 dense rings on the posterior (`+Y`) olecranon extension arc collapsing via lateral diamond kites to 1 ring in the anterior (`-Y`) crease | Preserves outer elbow contour under `DEF-elbow_helper` push while preventing anterior crease pinch |
| **3** | **Forearm & Front Wrist/Paw** | `DEF-forearm.L/R` (+ `.001`), `DEF-hand.L/R` (+ `.001`), `DEF-f_toe.L/R` | **≥ 4 uniform axial forearm rings** + **≥ 3 concentric wrist/carpus rings** + unified pure-quad paw cap | Clean wrist dorsiflexion/plantarflexion and ground contact without twist collapse |
| **4** | **Pelvis, Hip & Flank** | `DEF-spine`, `DEF-pelvis.L/R`, `DEF-thigh.L/R` (+ `.001`) | **Target authoring flow**: ventral pelvic bridge + oblique hip/flank buffer rings stepping below the ventral rim *(parametric approximation in `build_quadruped_cage.py`: 2-quad ventral pelvic bridge + 4×4 ventral-lateral hindleg socket + 3 Bezier outward buffer rings + 3 thigh rings, mirroring Zone 1)* | Prevents groin/flank pinching during deep hindleg coil and explosive leap extension |
| **5** | **Hindlimb Stifle (Knee) & Shin** | `DEF-thigh.L/R` (+ `.001`), `DEF-shin.L/R` (+ `.001`), `DEF-stifle_helper.L/R` | **3-outside / 1-inside pure-quad diamond reduction**: 3 dense rings on the **anterior (`-Y`) patella** extension arc collapsing to 1 ring in the **posterior (`+Y`) popliteal crease**, followed by **≥ 4 uniform axial shin rings** | Maintains forward stifle volume under `DEF-stifle_helper` push and clean axial shin profile during crouch/pounce |
| **6** | **Hindlimb Hock (Ankle/Tarsus) & Paw** | `DEF-shin.L/R` (+ `.001`), `DEF-foot.L/R` (+ `.001`), `DEF-r_toe.L/R`, `DEF-hock_helper.L/R` *(digitigrade)* | **Digitigrade (`stance="digitigrade"`, default)**: **3-outside / 1-inside pure-quad diamond reduction** with 3 dense rings on the **posterior (`+Y`) calcaneus/hock** apex collapsing to 1 ring in the anterior crease, followed by ≥ 3 uniform metatarsal rings + unified pure-quad paw cap.<br>**Plantigrade (`stance="plantigrade"`)**: `hock_l` sits near ground height; compact ankle hinge transitions directly into a flat planted foot | Models the iconic 3-segment digitigrade rear leg cleanly while remaining data-driven for plantigrade species (e.g., bears) |
| **7** | **Flexible Spine & Barrel** | `DEF-root`, `DEF-spine`, `DEF-spine.001..003` | Evenly spaced circumferential barrel loops from sacrum (`+Y`) through lumbar/ribcage to chest (`-Y`) | Supports strong sagittal gallop arch/extension and lateral torso bend |
| **8** | **Neck & Head** | `DEF-spine.004..007` (`DEF-spine.007` = Head), optional `DEF-jaw` & `DEF-ear.L/R` | **≥ 4 uniform neck rings** + pure-quad cranial/snout volume capped cleanly by a `4×4` muzzle grid | Smooth head pitch/yaw/roll and modular head/claw splicing (`splice_parts.py`) |
| **9** | **Multi-Segment Tail** | `DEF-tail.001..{N:03d}` (`tail_segments` = `0` or `2..10`, default `6`) | `2` uniform axial quad rings per bone segment (`2 × tail_segments`, i.e., `12` rings for default 6-bone tail) along `tail_points` capped by a `4×4` pure-quad tip (`tail_segments=0` caps the sacrum cleanly with a `4×4` grid) | Smooth sinusoidal whip/sway deformation across arbitrary tail lengths |

### Quadruped `RigSpec` JSON Schema (`configs/landmarks/quadruped_*.json`)
Reference template: [`configs/landmarks/quadruped_feline.example.json`](../configs/landmarks/quadruped_feline.example.json). Validated by `audit_topology.load_quadruped_spec()`:

| Field | Required | Contract / Invariants |
|---|---|---|
| `archetype` | Yes | Must be `"quadruped"` |
| `stance` | Optional (default `"digitigrade"`) | `"digitigrade"` or `"plantigrade"` (`"unguligrade"` rejected in `v0.2`) |
| `tail_segments` | Optional (default `6`) | `0` (tailless) or integer in `[2, 10]` |
| `tail_points` | Required if `tail_segments > 0` | List of `>= 2` finite `[x, y, z]` 3D polyline points along the tail |
| `armature_name`, `armature_data_name`, `character_mesh_prefix` | Optional | Defaults: `"Quadruped_Rig"`, `"Quadruped_Armature"`, `"Quadruped_"` |
| `rig_mechanics` | Optional | Quadruped deformation policy overrides validated fail-closed by `contract_schemas.QuadrupedRigMechanics` (`pelvis_head_x_ratio`, `joint_helper_off_ratio`, `joint_helper_len_ratio`, `joint_helper_push_gain_ratio`; omitted uses defaults) |
| `landmarks` (20 required keys) | Yes | Spine/head (strictly decreasing `Y` along `-Y` front): `hips`, `spine_001`, `spine_002`, `spine_003`, `chest_front`, `neck_001`, `neck_002`, `head_base`, `head_tip`. Left forelimb (`x > 0`): `scapula_l`, `shoulder_l`, `elbow_l`, `wrist_l`, `fore_paw_l`, `fore_toe_l`. Left hindlimb (`x > 0`): `hip_l`, `stifle_l`, `hock_l`, `hind_paw_l`, `hind_toe_l`. |
| `landmarks` (optional keys) | Optional | `root_head` (default `[0,0,0]`); `jaw_base` + `jaw_tip` (must appear as a pair → enables `DEF-jaw`); `ear_l_base` + `ear_l_tip` (`ear_l_base.x > 0`, pair → enables `DEF-ear.L/R`) |

### Quadruped Scope Boundaries & CLI Workflow
- **Data-driven stances & proportion bounds**: `digitigrade` (feline/canine default) and `plantigrade` (bear/badger) share one unified cage builder and rig builder (standard athletic quadruped limb proportions; extreme dwarf/dachshund body plans where barrel depth approaches leg length may require manual socket sculpting). Hoofed `unguligrade` (equine/cervid cannon+fetlock) and individual multi-toe claw rigs remain outside `v0.2`.
- **Stage 4–5 Quadruped CLIs**:
  ```bash
  # 1. Generate 100% pure-quad, watertight quadruped cage (+ optional --high-poly Shrinkwrap)
  blender -b --factory-startup --python-exit-code 1 --python scripts/local/build_quadruped_cage.py -- \
    --rig-spec configs/landmarks/quadruped_feline.example.json \
    --out outputs/retopo_quadruped.blend

  # 2. Audit watertightness + quadruped landmark joint readiness
  blender -b --factory-startup --python-exit-code 1 --python scripts/local/audit_topology.py -- \
    --in outputs/retopo_quadruped.blend --expect-watertight \
    --rig-spec configs/landmarks/quadruped_feline.example.json --strict-joints

  # 3. Build hybrid Rigify + Pure-DEF Pure-LBS quadruped rig, run 120f Gate-3A ROM,
  #    emit rig_profile.json & export game-ready .glb (pass --bundle-animations for bundled creature clips)
  blender -b --factory-startup --python-exit-code 1 --python scripts/local/rig_quadruped_core.py -- \
    --blend-in outputs/retopo_quadruped.blend \
    --rig-spec configs/landmarks/quadruped_feline.example.json \
    --blend-out outputs/quadruped_rigged.blend \
    --glb-out outputs/quadruped_model.glb \
    --bundle-animations \
    --profile-out outputs/quadruped_rig_profile.json \
    --rom-test --rom-metrics-out outputs/gate3a_quadruped_rom.json
  ```

---

## 7. Modular Articulated Hand Pure-LBS Topology Contract

High-detail humanoid hands targeting Stage 5's **30 procedural finger deform bones** (`15` deform bones per hand in `scripts/local/rig_biped_core.py`: `DEF-thumb/index/middle/ring/pinky.01..03.L/R`, plus `DEF-hand.L/R`) follow a dedicated pure-quad modular contract that connects 1:1 with `scripts/local/build_biped_cage.py` and `scripts/local/splice_parts.py`:

| # | Hand Deformation Zone | Target `DEF-*` Bones (`rig_biped_core.py`) | Target Edge-Loop & Pole Pattern | Deformation Purpose |
|---|---|---|---|---|
| **1** | **Wrist Splicing Boundary** | `DEF-forearm_twist.02.L/R`, `DEF-hand.L/R` | **Strategy B (`weld`, `--wrist-mode open`)**: exact **`16`-vertex open wrist ring** matching `build_biped_cage.py --open-wrist` vertex-for-vertex for watertight `splice_parts.py --mode weld`.<br>**Strategy A (`conceal`, `--wrist-mode closed-stub`)**: tapered watertight forearm stub (`cap_loop_16`) tucked inside bracers/cuffs via `splice_parts.py --mode tuck-stub` (pass `--x-side-filter L` / `R` on two-hand meshes, or generate single-side `--side L` / `R`) | Guarantees zero-gap physical welding on bare wrists or zero-hole concealment under armor/cuffs with lockstep KDTree Pure-LBS weights |
| **2** | **Palm Arch & Metacarpal Fan** | `DEF-hand.L/R` | Pure-quad radial expansion from the `16`-vert wrist ring (`6` dorsal + `2` ulnar + `6` palmar + `2` radial) through `20 → 24 → 28`-vert palm loops into `4` non-touching `2×2` (`8`-vert) finger bays separated by `1`-quad-wide (`1×2`) inter-finger web bridges (`0` shared corners between adjacent fingers) | Supports palmar cupping/grip arching and clean inter-finger webs without pinching when fingers spread or close around weapons |
| **3** | **Thumb CMC Radial Pocket** | `DEF-hand.L/R`, `DEF-thumb.01.L/R` | `2×2` (`8`-vert) palmar-radial socket window on the proximal thumb eminence surrounded by **≥ 2 concentric radial buffer rings** (`3` monotonic collar rings in `build_hand_cage.py`) stepping strictly exterior to the palm | Absorbs wide multi-axis thumb opposition/abduction (polearm/sword grip) without collapsing the thenar web |
| **4** | **Phalangeal Tubes & Fingertip Domes** | `DEF-{finger}.01..03.L/R` | **8-vertex pure-quad tubes** per finger (`thumb`, `index`, `middle`, `ring`, `pinky`) with `≥ 2` axial rings per phalanx, capped cleanly by a `2×2` (`4`-quad) fingertip dome (`_cap_loop_8`) | Preserves circular finger cross-sections under Pure-LBS `<= 4` weights/vert while keeping inter-finger clearance (`0` BVH self-intersections) |
| **5** | **MCP, PIP & DIP Finger Hinges (and Thumb MCP & IP)** | `DEF-{finger}.01 → .02 → .03.L/R` | **3-outside / 1-inside pure-quad diamond reduction (`_bridge_diamond_hinge_8`)**: `3` dense rings across the dorsal knuckle extension arc reducing via symmetric lateral diamond kites to `1` ring in the palmar flexion crease (`5`-poles strictly on lateral neutral axes, aligned `0.0°` with Stage 5 bone flexion roll on all 5 fingers including thumb) | Sustains crisp dorsal knuckle silhouette at `90°–110°` fist curl while preventing palmar crease self-intersection |

### Articulated Hand Generator vs. Auditor Boundary & CLI Workflow
- **Parametric Hand Cage Generator (`scripts/local/build_hand_cage.py`)**: Consumes the full biped `RigSpec` (`configs/landmarks/*.json`: all 16 `CAGE_REQUIRED_LANDMARKS` to match `build_biped_cage.py`'s 16-vert wrist ring via `get_biped_wrist_ring_points()`, plus `wrist_l`, `elbow_l`, and optional `hand_scale`, recommended `0.7–1.5`) and shared pure-Python finger bone layout (`audit_topology.compute_biped_finger_layout()`) used by `rig_biped_core.py`, guaranteeing zero drift between mesh knuckles and Stage 5 finger pivots. Supports `--side both|L|R`, `--wrist-mode open|closed-stub`, `--hand-scale`, and optional `--high-poly` Shrinkwrap (pins the 16 open-wrist vertices under `--wrist-mode open` and auto-mirrors single-hand `.glb` scans under `--side both`).
- **Hand Joint & Wrist Boundary Auditor (`scripts/local/audit_topology.py --audit-hands`)**: Audits all 5 fingers × 3 phalanges (`15` segments/hand: axial bin coverage & circumferential quadrant spread), all `15` finger joint spheres (`CMC`/`MCP`/`IP` on thumb; `MCP`/`PIP`/`DIP` on fingers 2–5) + `1` `palm.L/R` sphere (`16` spheres/hand), and the wrist boundary contract via `--hand-side both|L|R`, `--hand-scale`, and `--wrist-mode any|open|closed-stub` (default `any`; `open` enforces exact per-loop `16`-vert boundary loops positioned at `wrist_l`/`wrist_r`; `closed-stub` enforces `0` boundary loops/edges — pair with `--expect-watertight` for full watertightness including non-manifold/loose/degenerate checks).
```bash
# 1. Build biped base cage with open 16-vert wrist loops + matching pure-quad 5-finger hands
blender -b --factory-startup --python-exit-code 1 --python scripts/local/build_biped_cage.py -- \
  --rig-spec configs/landmarks/biped_humanoid.example.json \
  --open-wrist --out outputs/retopo_body_open_wrist.blend

blender -b --factory-startup --python-exit-code 1 --python scripts/local/build_hand_cage.py -- \
  --rig-spec configs/landmarks/biped_humanoid.example.json \
  --side both --wrist-mode open --out outputs/retopo_hands.blend

# 2. Audit articulated hand finger-joint density & 16-vert wrist boundary contract
blender -b --factory-startup --python-exit-code 1 --python scripts/local/audit_topology.py -- \
  --in outputs/retopo_hands.blend \
  --rig-spec configs/landmarks/biped_humanoid.example.json \
  --audit-hands --hand-side both --wrist-mode open --strict-joints

# 3. Physically weld hands onto body via splice_parts.py (produces 100% pure-quad, watertight articulated body)
blender -b --factory-startup --python-exit-code 1 --python scripts/local/splice_parts.py -- \
  --blend-in outputs/retopo_body_open_wrist.blend \
  --detail-blend outputs/retopo_hands.blend \
  --mode weld --base Character_Body --detail Character_Hands \
  --weld-dist-m 0.004 --blend-out outputs/retopo_body_with_hands.blend
```

---

## 8. Optional Facial Concentric Loop Authoring Specification (Docs-Only)

> **Scope Decision (`#7` HITL)**: Facial concentric loops are documented here as a **Stage 4 authoring reference specification only**. Because Stage 5 does not yet ship a facial rig or blendshape contract in `v0.2`, no procedural face cage generator or automated facial-loop auditor is included in this slice. High-detail heads continue to attach via `scripts/local/splice_parts.py --mode tuck-core` (directly onto `build_biped_cage.py`'s closed head/neck cage) or `--mode weld` (after manually opening a matching `16`-vert neck loop on the base body).

When authoring or retopologizing expressive humanoid heads intended for future facial rigging or blendshapes, structure pure-quad face loops around **4 concentric anatomical mask regions**:

| # | Facial Mask Region | Target Concentric Loop Flow | Pole Placement & Authoring Rules |
|---|---|---|---|
| **1** | **Orbital (Eyes & Eyelids)** | `≥ 4` concentric quad rings radiating outward from each palpebral fissure (`eyelid margin → crease → orbital rim`), bridged across the nasal bridge into a unified **goggle/raccoon mask loop** | Keep `5`-poles at the lateral orbital rim (outer cheekbone) and glabella—never on the eyelid crease or inner canthus |
| **2** | **Oral (Lips & Mouth)** | `≥ 5` concentric quad rings radiating from the inner lip contact seam (`wet line → vermilion border → perioral pad`) with an even vertex count across upper/lower lips (`1:1` pairing across the mouth closure seam) | Keep mouth-corner (`modiolus`) poles 1–2 rings lateral to the commissure so smiling/sneering does not crease the lip corner |
| **3** | **Nasolabial Fold & Cheek** | Continuous horseshoe/keyhole loop wrapping from the **glabella → nasal bridge → alar wing → nasolabial crease → under the chin**, isolating the central mouth/nose block from the lateral cheek and jaw | Align edge flow strictly parallel to the nasolabial crease so smile compression folds cleanly along quad edges rather than diagonally across faces |
| **4** | **Forehead, Brow & Jawline / Neck Seam** | Horizontal brow loops feeding cleanly into the cranial cap; jawline loop following the mandibular border into a clean `16`-vertex neck base ring matching `build_biped_cage.py`'s `16`-vert neck column (attach via `--mode tuck-core` on the closed cage, or manually open the neck ring for `--mode weld`) | Keep `100%` quads across the entire anterior face mask (`0` triangles/N-gons); route any density reductions behind the ear or under the hairline/occiput |
