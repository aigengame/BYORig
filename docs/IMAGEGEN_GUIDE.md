# BYORig Stage 1 — Multi-View ImageGen Prompt & Composition Guide

High-precision 3D reconstruction (`Pixal3D + TRELLIS.2`) and clean game-ready rigging start in **Stage 1**. Fixing lighting, symmetry, occlusion, and pose in 2D takes seconds; fixing baked shadows or fused armpits in 3D takes hours.

---

## Universal Rules (All Assets: Humanoids, Creatures & Props)

1. **De-Lit / Flat Diffuse Studio Lighting (Zero Baked Shadows)**:
   - Prompt explicitly for **flat, shadowless, even studio diffuse lighting** so downstream `Cycles EMIT` Albedo baking captures pure surface color without dark shadow stains or specular burn-in.
   - **Avoid**: dramatic rim lights, directional sun/key shadows, heavy ambient occlusion, dark moody backgrounds, reflective studio floors.
2. **Solid Uniform Neutral Grey Background**:
   - Use a clean, uniform neutral grey (`~#9A9A9A–#C8C8C8`) background with zero gradients, floor lines, or text overlapping the silhouette so `prepare_views.py` (Gate-1) and `BiRefNet` produce razor-clean alpha masks.
3. **Strict Orthographic Projection & Cross-View Scale Lock**:
   - Zero perspective foreshortening; identical top/bottom horizontal alignment across all views (Gate-1 target: **`< 1.0%`** top/bottom spread).
4. **Separate Modular Parts Instead of Fusing Them**:
   - Generate bare base bodies, loose garments (tunics, capes, sashes, armor, bracers), and held weapons/props on **separate sheets**. Never let a character hold a weapon in their Stage 1 turnaround (hands and shafts will fuse into one solid blob!).

---

## Asset-Specific Production Templates

### A. Humanoid Character — 4-View Bare A-Pose Turnaround
- **Pose Invariants**:
  - **Strict bilateral symmetry** (`0°` twist, facing dead center).
  - **35°–45° relaxed A-Pose** (NEVER arms pressed to sides, NEVER extreme 90° T-Pose that over-stretches deltoid skinning). Wide visible grey air-gap under both armpits.
  - **5°–10° subtle elbow micro-bend** (posterior) + **neutral semi-pronated forearms (thumbs forward)** + cleanly separated straight fingers for accurate 2-bone IK pole calculation and Pure-LBS deformation.
  - **Minimal fitted base shorts/undergarment** on the base body; put outer tunics, belts, and armor on a separate breakdown sheet.

```text
Positive Prompt Template:
Orthographic 4-view character turnaround sheet (front, left side, back, right side) arranged side by side on a solid uniform neutral grey background. [CHARACTER DESCRIPTION: build, age, hairstyle, skin tone] wearing only fitted dark base shorts. Strict symmetrical 45-degree A-pose with wide clear air-gap under both armpits, slight natural 8-degree elbow micro-bend, neutral thumbs-forward forearms, separated relaxed fingers, feet shoulder-width apart and flat on the same horizontal ground line. Identical crown and sole height across all four views, zero perspective distortion, flat even shadowless diffuse studio lighting, stylized PBR game character model sheet, crisp anatomical detail, no cast shadows, no rim light, no text, no labels.

Negative Prompt:
perspective view, 3/4 view, dynamic action pose, T-pose, arms down touching torso, fused armpits, holding weapon, loose cloak, dramatic lighting, harsh shadows, strong specular highlights, ambient occlusion shadows, uneven scale between views, cropped feet, watermark, text, annotations.
```

---

### B. Garments, Weapons & Static Props — Exploded / Callout Breakdown Sheet
- **Composition Invariants**:
  - Generate standalone parts **unworn / unheld** along straight principal axes (`Front / Left Side / Back` orthographic panels; Stage 3 `Pixal3DMultiViewConditioning` requires 4 view slots `[front, left, back, right]`, so symmetrical props/garments can supply 3 views and synthesize the 4th via `mirror_from` in the manifest — see `configs/manifests/biped_character.example.json`).
  - For hollow garments (tunics, bracers, sashes), show clear open cuffs/collars on an invisible mannequin form so `Pixal3D` reconstructs clean interior boundaries.
  - For weapons/staves/swords, align straight vertically or horizontally with **clear cylindrical grip zones** (e.g., standardized `Ø 3.8 cm` grip diameter for two-handed polearms so downstream `BYOMocap` hand-pose libraries lock cleanly).
  - Keep any callout insets or labels strictly outside the main orthographic panel ROI (or omit text entirely).

```text
Positive Prompt Template (Weapon / Prop):
Clean orthographic 3-view game prop sheet (front, left side, back) of [PROP / WEAPON DESCRIPTION, e.g., 2.14m hardwood martial polearm staff with brushed iron end ferrules and wrapped crimson leather grip bands], aligned strictly straight, centered on a solid uniform neutral grey background. Flat even shadowless diffuse studio lighting, PBR game asset design, crisp material separation (matte wood, wrapped leather, brushed dark iron), zero cast shadows, zero glare, no hands holding it, no text, no watermark.
```

---

### C. Non-Humanoid Quadruped Creature — 4-View Orthographic Turnaround
- **Anatomy Invariants**:
  - Neutral standing **4-view orthographic turnaround** (`Front / Left Side / Back / Right Side` — matching Stage 3's 4 canonical `Pixal3DMultiViewConditioning` slots; generate a `3/4` view only as a *separate* visual reference, never inside the `right` orthographic slot) with **clear daylight gaps between all four legs** (never overlapping silhouettes that fuse legs together).
  - **Straight horizontal tail** extending cleanly away from the body (NEVER curled against hind legs or flanks!).
  - Optional dedicated **head / open-jaw close-up sheet** if the creature requires articulated jaw, teeth, or facial blendshape rigging.

```text
Positive Prompt Template (Quadruped):
Orthographic 4-view creature turnaround sheet (front, left side, back, right side) of [CREATURE DESCRIPTION, e.g., muscular stylized tiger], standing neutrally on all four paws with clear visible space between front and hind legs, tail extended straight back horizontally away from the body, solid uniform neutral grey background. Flat even shadowless diffuse studio lighting, stylized PBR game creature model sheet, crisp fur/stripe albedo with zero baked directional shadows, zero rim light, no ground shadow, no text.
```

---

## Pre-Gate-1 Visual Sanity Checklist
Before running Stage 2 (`scripts/local/prepare_views.py`):
- [ ] **No cast shadows or bright rim highlights** on skin, fur, cloth, or metal?
- [ ] **Uniform solid background** with clean separation from silhouette?
- [ ] **All views share identical top/bottom horizontal alignment**?
- [ ] **Humanoids**: clear daylight triangle under both armpits + symmetrical 35°–45° A-Pose?
- [ ] **Creatures**: tail clearly separated from body + daylight gap between legs?
- [ ] **Props/Weapons**: unheld, straight along principal axis, no text intersecting the mesh?
