# BYORig

Modular asset production pipeline that turns orthogonal 2D reference sheets into game-ready pure-quad meshes, de-lit PBR textures, Pure-LBS dual-layer skeletons, and engine-ready glTF 2.0 assets for BYOMocap and real-time game engines.

## Language

### Assets & Contracts

**AssetRole**:
The functional category of a 3D asset in production — one of `body`, `garment`, `prop`, or `creature`.
_Avoid_: asset_type, mesh_type, object_kind

**Archetype**:
The skeletal and joint-topology template governing cage construction, rigging, and ROM validation — one of `biped_weapon`, `biped_unarmed`, or `quadruped`.
_Avoid_: rig_type, species_template, skeleton_kind

**AssetManifest**:
A declarative list of multi-view 3D reconstruction jobs specifying each part's `AssetRole`, source view images, target triangle budget, texture size, and metric scale.
_Avoid_: stage3_config, batch_spec

**BaseCage**:
A deterministic, bilaterally symmetric, pure-quad base mesh generated from a `RigSpec` whose edge loops align directly with deformation zones.
_Avoid_: template_mesh, proxy_body

**RigSpec**:
The upstream declarative input specification defining an asset's `Archetype`, 3D joint landmarks, optional weapon dimensions, stance or tail parameters, and export naming.
_Avoid_: landmarks_config, skeleton_json

**RigProfile**:
The downstream Single Source of Truth contract emitted after rigging that describes an asset's armature name, deform and control bone mappings, weapon geometry, and engine handoff metadata for BYOMocap and Gate-3B validation.
_Avoid_: rig_config, bone_map, mocap_profile

**BakeProfile**:
A declarative set of texture-baking and post-processing parameters controlling resolution, ray cage distance, color correction, roughness bounds, and channel packing.
_Avoid_: pbr_settings, texture_config

**ExportProfile**:
The packaging shape of an exported glTF 2.0 deliverable — `decoupled_model` (rigged meshes with zero animations), `bundled_creature` (rigged meshes with embedded animations), or `static_prop` (unskinned prop or weapon).
_Avoid_: glb_mode, export_preset

**EngineContract**:
Advisory handoff metadata embedded inside a `RigProfile` declaring Pure-LBS limits, weapon socket identity, and target engine importer expectations.
_Avoid_: godot_hints, runtime_meta

### Skeleton, Deformation & Assembly

**PureDEF**:
The invariant that every exported skinning joint belongs to a contiguous deformation bone hierarchy carrying the `DEF-` prefix, with zero control or mechanism bones exported.
_Avoid_: clean_skeleton, deform_tree

**PureLBS**:
Linear Blend Skinning with volume preservation disabled and at most four bone influences per vertex so deformation matches 1:1 between DCC authoring and real-time game engines.
_Avoid_: basic_skinning, non_dqs

**WeaponSocket**:
The canonical deform attachment bone (such as `DEF-weapon_root`) parented inside the `PureDEF` hierarchy where a decoupled weapon prop mounts at runtime.
_Avoid_: attach_bone, mount_bone, prop_joint

**SkinningStrategy**:
A named weighting algorithm — built-in (`auto_heat`, `surface_transfer`, `rigid_bone`) or plugin-supplied — that binds meshes to a `PureDEF` skeleton before PureLBS normalization.
_Avoid_: weight_mode, binding_method

**RigPlugin**:
An external downstream module loaded into the Stage 5 registry to supply custom `SkinningStrategy` or `Gate3AContract` entries without modifying BYORig source.
_Avoid_: hook_script, custom_extension

**PartSplice**:
The operation that joins a high-detail modular mesh (such as hands, head, or armor) to a base mesh via concealed tucking (`tuck-core`, `tuck-stub`) or physical boundary welding (`weld`).
_Avoid_: mesh_merge, seam_patch

### Quality Gates

**Gate-1**:
Orthogonal multi-view turnaround splitting, alignment spread, and humanoid A-Pose silhouette check performed before 3D reconstruction.
_Avoid_: view_check, sheet_audit

**Gate-2**:
Raw reconstructed 3D mesh normalization, symmetry, armpit clearance, and multi-view visual check performed after 3D generation.
_Avoid_: raw_audit, glb_preview

**Gate-2B**:
Watertightness, manifold integrity, quad ratio, UV coverage, and landmark-aware joint topology check performed after retopology and splicing.
_Avoid_: topo_check, mesh_gate

**Gate-3A**:
Automated Range-of-Motion stress test and PureDEF / PureLBS verification performed on a rigged asset against a `Gate3AContract`.
_Avoid_: rom_check, rig_test

**Gate-3B**:
Zero-dependency binary glTF 2.0 validation verifying exported model, animation, and prop deliverables against a `RigProfile`.
_Avoid_: glb_check, export_gate

**Gate-4**:
Downstream motion-retargeting biomechanical, gameplay, and weapon-lock validation performed by BYOMocap.
_Avoid_: mocap_check, anim_gate
