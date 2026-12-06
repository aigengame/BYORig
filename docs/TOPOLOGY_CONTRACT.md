# BYORig — Stage 4 Pure-LBS Joint Topology Contract

This document defines the Single Source of Truth (SSOT) for Stage 4 game-ready deformation topology in **BYORig** (**B**uild **Y**our **O**wn **Rig**), aligning mesh edge flow directly with Stage 5's Pure-LBS dual-layer rig (`scripts/local/rig_biped_core.py`, `Preserve Volume = False`, `<= 4` deform bone weights per vertex).

---

## 1. Why Pure-LBS Requires Joint-Specific Topology

Stage 5 enforces **Pure-LBS (Linear Blend Skinning)** for 1:1 runtime parity across Godot 4, Unity, and Unreal Engine without relying on Dual Quaternion Skinning (DQS) or corrective blendshapes. Under Pure-LBS, rigid bone rotations linearly interpolate vertex positions—causing severe volume loss ("candy-wrapper" collapse) and crease pinching unless Stage 4 provides dedicated edge-loop carriers matching Stage 5's deform, twist, and push-helper bones.

---

## 2. Core Biped 8-Zone Deformation Contract

Every humanoid base mesh targeting `rig_biped_core.py` (64-bone `DEF-*` skeleton) must satisfy the following 8 deformation zone standards:

| # | Deformation Zone | Target `DEF-*` Bones (`rig_biped_core.py`) | Required Edge-Loop & Pole Pattern | Deformation Purpose |
|---|---|---|---|---|
| **1** | **Shoulder, Clavicle & Armpit** | `DEF-clavicle.L/R`, `DEF-shoulder_helper.L/R`, `DEF-upper_arm_twist.01.L/R`, `DEF-upper_arm.L/R` | **Diagonal shoulder-strap loops** wrapping from chest/clavicle over the deltoid cap into the armpit + **≥ 3 concentric armpit buffer rings**; keep 5-poles off the axillary crease (place on upper pectoral / scapular corners) | Preserves deltoid roundness and prevents armpit webbing shear during `150°` overhead arm raises |
| **2** | **Elbow Hinge** | `DEF-upper_arm.L/R`, `DEF-forearm.L/R`, `DEF-elbow_helper.L/R` | **3-outside / 1-inside pure-quad diamond reduction**: 3 dense rings across the posterior olecranon extension arc reducing via symmetric lateral diamond quads to 1 ring in the anterior antecubital crease | Sustains smooth outer elbow silhouette under `DEF-elbow_helper` push while preventing inner-crease self-intersection at `135°` flexion |
| **3** | **Upper Arm & Forearm Twist** | `DEF-upper_arm_twist.01.L/R`, `DEF-forearm_twist.01/.02.L/R` | **≥ 3–4 uniform axial rings** along the upper arm and **4–6 uniform equidistant axial rings** along the forearm (default `6` in `build_biped_cage.py`) | Distributes `±90°` pronation/supination across linear 45% / 85% twist bone weights without candy-wrapper collapse |
| **4** | **Wrist** | `DEF-forearm_twist.02.L/R`, `DEF-hand.L/R` | **≥ 3 tightly spaced concentric rings** bracketing the wrist pivot | Clean flexion/deviation transition and matching ring perimeter (`16` verts) for modular hand splicing (`splice_parts.py`) |
| **5** | **Hip, Pelvis & Glutes** | `DEF-hips`, `DEF-thigh.L/R` | **Oblique pelvic / brief-line loops** wrapping from the groin/pubis diagonally over the iliac crest and under the gluteal fold + quad-width perineal bridge (never a zero-width razor seam) | Prevents crotch crushing and glute flattening during deep squats, high kicks, and wide stances |
| **6** | **Knee Hinge** | `DEF-thigh.L/R`, `DEF-shin.L/R` | **3-outside / 1-inside pure-quad diamond reduction**: 3 dense rings across the **anterior patella** extension arc reducing via symmetric lateral diamond quads to 1 ring in the **posterior popliteal crease** | Preserves patella contour and minimizes behind-the-knee pinching during deep flexion |
| **7** | **Shin & Ankle** | `DEF-shin.L/R`, `DEF-foot.L/R`, `DEF-toe.L/R` | **≥ 4 uniform axial shin rings** + **≥ 3 concentric ankle rings** bracketing plantar/dorsiflexion | Clean ankle hinge deformation and boot/footwear alignment |
| **8** | **Spine, Waist & Neck** | `DEF-spine.001..003`, `DEF-neck`, `DEF-head` | Evenly spaced circumferential torso/waist bending loops + **≥ 3–4 uniform neck rings** | Smooth torso twist, lateral bend, and multi-axis head rotation |

---

## 3. Global Mesh Integrity & Pole Invariants

1. **Pure-Quad Topology**: Target `100%` quads (`quad_ratio_pct == 100.0`) on base cages and articulated bodies—zero triangles or N-gons in deformation zones.
2. **Watertight & Manifold**: Solid base bodies and closed props must be strictly watertight (`0` boundary edges, `0` non-manifold edges/vertices, `0` loose vertices, `0` degenerate zero-area faces). Valid open garment shells (such as tunics or bracers) must pass `--max-boundary-loops` with `0` non-manifold edges.
3. **Bilateral Symmetry**: Biped base cages are authored symmetrically across `X = 0` in neutral A-Pose (`35°–45°` arm abduction, slight `5°–10°` posterior elbow micro-bend).
4. **Pole Discipline**: Any 5-valent or 3-valent poles required for edge-flow redirection (shoulder strap corners, diamond hinge lateral transitions, pelvic bridge corners) must be placed on low-stretch neutral axes—never on the center line of an active bending crease.

---

## 4. Scope Boundaries (Explicit Exclusions)

- **Articulated Hands & Facial Loops**: High-detail hands (15 deform bones/hand) and heads are decoupled via Stage 4 modular part splicing (`scripts/local/splice_parts.py`) rather than baked into the body base cage. Dedicated hand/facial topology contracts are tracked in GitHub Issue `#7`.
- **Quadruped & Non-Humanoid Creatures**: Quadruped joint topology (scapula, stifle, digitigrade hock, tail) and `rig_quadruped_core.py` are scoped for `v0.2` and tracked in GitHub Issue `#8`.
- **Garments, Armor, Weapons & Static Props**: Non-body assets are exempt from biped landmark joint checks unless explicitly audited with `--landmarks`.

---

## 5. Source Generation & Automated Verification Workflow

Rather than relying on brittle static graph heuristics to recognize arbitrary hand-drawn edge flow, **BYORig** enforces joint topology through two complementary Stage 4 CLIs:

1. **Generate Compliant Base Topology from Landmarks (`scripts/local/build_biped_cage.py`)**:
   Consumes the exact Stage 5 `landmarks.json` (Single Source of Truth) to build a deterministic, strictly watertight, 100% pure-quad biped cage containing all 8 deformation zones above—with optional `--high-poly` Shrinkwrap onto Stage 3 raw geometry (zero binary `.blend` templates in Git).
   ```bash
   blender -b --python-exit-code 1 --python scripts/local/build_biped_cage.py -- \
     --landmarks configs/landmarks/biped_humanoid.example.json \
     --high-poly outputs/stage3/raw/hero_body.glb \
     --out outputs/retopo_body.blend
   ```

2. **Audit Global Integrity & Landmark Joint Readiness (`scripts/local/audit_topology.py`)**:
   Verifies watertightness/manifoldness universally, and when `--landmarks <json>` is supplied, evaluates quantitative per-joint deformation readiness (forearm/shin axial slice coverage, joint-sphere local density, and cross-joint spanning-edge limits). Pass `--strict-joints` to enforce a fail-closed CLI gate (`exit 1` on failure).
   ```bash
   blender -b --python-exit-code 1 --python scripts/local/audit_topology.py -- \
     --in outputs/retopo_body.blend \
     --expect-watertight \
     --landmarks configs/landmarks/biped_humanoid.example.json \
     --strict-joints \
     --json-out outputs/topo_audit.json
   ```
