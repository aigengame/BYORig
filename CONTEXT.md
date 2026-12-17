# BYORig

Modular asset production pipeline that turns orthogonal 2D reference sheets into game-ready pure-quad meshes, de-lit PBR textures, Pure-LBS dual-layer skeletons, and engine-ready glTF 2.0 assets for BYOMocap and real-time game engines.

## Language

### Assets & Contracts

**AssetRole**:
The functional category of a 3D asset in production — one of body, garment, prop, or creature.
_Avoid_: asset_type, asset type, mesh type, object kind

**Archetype**:
The skeletal and joint-topology template governing base-cage construction, rigging, and range-of-motion validation — armed biped, unarmed biped, or quadruped.
_Avoid_: rig type, species template, skeleton kind

**AssetManifest**:
A declarative list of multi-view 3D reconstruction jobs specifying each part's `AssetRole`, source view images, target triangle budget, texture resolution, and metric scale.
_Avoid_: batch spec, generation list

**BaseCage**:
A deterministic, bilaterally symmetric, pure-quad base mesh generated from a `RigSpec` whose edge loops align directly with deformation zones.
_Avoid_: template mesh, proxy body

**RigSpec**:
The upstream declarative input specification defining an asset's `Archetype`, 3D joint landmarks, optional weapon dimensions, optional deformation `rig_mechanics` overrides, stance or tail parameters, skinning plan, and export naming.
_Avoid_: landmarks.json, landmarks config, skeleton config

**RigProfile**:
The downstream Single Source of Truth contract emitted after rigging that describes an asset's armature name, deform and control bone mappings, weapon geometry, and engine handoff metadata for BYOMocap and `Gate-3B` validation.
_Avoid_: rig config, bone map, mocap profile

**BakeProfile**:
A declarative set of texture-baking and post-processing parameters controlling resolution, ray cage distance, color correction, roughness bounds, and channel packing.
_Avoid_: pbr settings, texture config

**EngineContract**:
Advisory handoff metadata embedded inside a `RigProfile` declaring `Pure-LBS` limits, `WeaponSocket` identity, and target engine importer expectations.
_Avoid_: engine hints, runtime metadata

**Gate3AContract**:
A named set of quantitative tolerances and structural assertions governing `Gate-3A` range-of-motion and `Pure-LBS` validation for an `Archetype`.
_Avoid_: rom thresholds, audit preset

### Skeleton, Deformation & Assembly

**Pure-DEF**:
The invariant that every exported skinning joint belongs to a contiguous deformation bone hierarchy carrying the canonical deformation prefix, with zero control or mechanism bones exported.
_Avoid_: PureDEF, clean skeleton, deform tree

**Pure-LBS**:
Linear Blend Skinning with volume preservation disabled and at most four bone influences per vertex so deformation matches 1:1 between DCC authoring and real-time game engines.
_Avoid_: PureLBS, basic skinning, non-DQS

**WeaponSocket**:
The canonical deform attachment bone parented inside the `Pure-DEF` hierarchy where a decoupled weapon prop mounts at runtime.
_Avoid_: attach_bone, weapon_bone, mount bone, prop joint

**SkinningStrategy**:
A named weighting algorithm — built-in or supplied by a `RigPlugin` — that binds meshes to a `Pure-DEF` skeleton before `Pure-LBS` normalization.
_Avoid_: weight mode, binding method

**RigPlugin**:
An external downstream module supplying custom `SkinningStrategy` or `Gate3AContract` definitions to rigging and validation.
_Avoid_: hook script, custom extension

**PartSplice**:
The operation that joins a high-detail modular mesh (such as hands, head, or armor) to a base mesh via concealed seam tucking or physical boundary welding.
_Avoid_: mesh merge, seam patch

### Quality Gates

**Gate-1**:
Orthogonal multi-view turnaround splitting, alignment spread, and humanoid A-Pose silhouette check performed before 3D reconstruction.
_Avoid_: view check, sheet audit

**Gate-2**:
Raw reconstructed 3D mesh normalization, symmetry, armpit clearance, and multi-view visual check performed after 3D generation.
_Avoid_: raw audit, preview check

**Gate-2B**:
Watertightness, manifold integrity, quad ratio, UV coverage, and landmark-aware joint topology check performed after retopology and splicing.
_Avoid_: topo check, mesh gate

**Gate-3A**:
Automated Range-of-Motion stress test and `Pure-DEF` / `Pure-LBS` verification performed on a rigged asset against a `Gate3AContract`.
_Avoid_: rom check, rig test

**Gate-3B**:
Binary glTF 2.0 validation verifying exported rigged models, animation libraries, and static props against a `RigProfile`.
_Avoid_: glb check, export gate

**Motion Quality Gate**:
Downstream motion-retargeting biomechanical, gameplay-contract, and weapon-lock validation performed by BYOMocap.
_Avoid_: Gate-4, gate4, mocap check, animation gate
