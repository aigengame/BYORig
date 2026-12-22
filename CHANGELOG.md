# Changelog

## [0.5.1](https://github.com/aigengame/BYORig/compare/v0.5.0...v0.5.1) (2026-12-22)


### Documentation

* **domain:** align downstream BYOMocap Gate-4 references to Motion Quality Gate ([#41](https://github.com/aigengame/BYORig/issues/41)) ([#42](https://github.com/aigengame/BYORig/issues/42)) ([d08df97](https://github.com/aigengame/BYORig/commit/d08df9778ec3425b9f524f650f9a9a81348009dd))
* link English/Chinese READMEs and published GitHub Releases to /byorig/ ([#47](https://github.com/aigengame/BYORig/issues/47)) ([7316897](https://github.com/aigengame/BYORig/commit/7316897d304046425d09a71351877f46036b5c66))

## [0.5.0](https://github.com/aigengame/BYORig/compare/v0.4.0...v0.5.0) (2026-12-14)


### ⚠ BREAKING CHANGES

* **contracts:** enforce numeric boundaries and pure-stdlib dataclass contracts (#38 Slice 2) ([#40](https://github.com/aigengame/BYORig/issues/40))
* **contracts:** remove hardcoded weapon_spec magic numbers and make rail_bounds_y data-driven (#38 Slice 1) ([#39](https://github.com/aigengame/BYORig/issues/39))

### Bug Fixes

* **rig:** compensate MCH-grip.L LOCAL LIMIT_LOCATION bounds for grip_l_rest_offset_y ([#35](https://github.com/aigengame/BYORig/issues/35)) ([#36](https://github.com/aigengame/BYORig/issues/36)) ([4f3fbc9](https://github.com/aigengame/BYORig/commit/4f3fbc9fc9c7fd4eee32245ce219f7c1677f7af4))


### Code Refactoring

* **contracts:** enforce numeric boundaries and pure-stdlib dataclass contracts ([#38](https://github.com/aigengame/BYORig/issues/38) Slice 2) ([#40](https://github.com/aigengame/BYORig/issues/40)) ([68fe45d](https://github.com/aigengame/BYORig/commit/68fe45d8fb6c541e0c39448b989dbe277e3c6e5e))
* **contracts:** remove hardcoded weapon_spec magic numbers and make rail_bounds_y data-driven ([#38](https://github.com/aigengame/BYORig/issues/38) Slice 1) ([#39](https://github.com/aigengame/BYORig/issues/39)) ([cb736e9](https://github.com/aigengame/BYORig/commit/cb736e9e6a1578a5b8dd260c3e83ce28f7381379))

## [0.4.0](https://github.com/aigengame/BYORig/compare/v0.3.1...v0.4.0) (2026-12-14)


### ⚠ BREAKING CHANGES

* **contracts:** upgrade biped RigProfile to 22-bone canonical ctrl_bones and clavicle_auto_bones ([#32](https://github.com/aigengame/BYORig/issues/32)) (#33)

### Features

* **contracts:** upgrade biped RigProfile to 22-bone canonical ctrl_bones and clavicle_auto_bones ([#32](https://github.com/aigengame/BYORig/issues/32)) ([#33](https://github.com/aigengame/BYORig/issues/33)) ([4e3081e](https://github.com/aigengame/BYORig/commit/4e3081e42360cff2246169aa4a6146c5966738ea))

## [0.3.1](https://github.com/aigengame/BYORig/compare/v0.3.0...v0.3.1) (2026-12-10)


### Bug Fixes

* **ci:** Windows compatibility, Python 3.12 matrix & headless Blender 5.2 CI ([#30](https://github.com/aigengame/BYORig/issues/30)) ([7e2eb77](https://github.com/aigengame/BYORig/commit/7e2eb77df0b5e8cb1b06b6af03949722d3fbf738))

## [0.3.0](https://github.com/aigengame/BYORig/compare/v0.2.2...v0.3.0) (2026-12-08)


### ⚠ BREAKING CHANGES

* **contracts:** switch WeaponSocket/RigSpec contracts, standalone RigProfile refresh & richer Gate-3B ([#27](https://github.com/aigengame/BYORig/issues/27))

### Features

* **contracts:** switch WeaponSocket/RigSpec contracts, standalone RigProfile refresh & richer Gate-3B ([#27](https://github.com/aigengame/BYORig/issues/27)) ([d08e975](https://github.com/aigengame/BYORig/commit/d08e9756ed3a7ee98edce9eb1552496be1662c65))

## [0.2.2](https://github.com/aigengame/BYORig/compare/v0.2.1...v0.2.2) (2026-12-08)


### Documentation

* **readme:** polish Chinese README terminology and prose ([#16](https://github.com/aigengame/BYORig/issues/16)) ([f9c723e](https://github.com/aigengame/BYORig/commit/f9c723e2d8872312bcef9f1fe0e01340fef0d146))
* **readme:** tighten over-expanded term glosses in Chinese README ([#18](https://github.com/aigengame/BYORig/issues/18)) ([4f62aaf](https://github.com/aigengame/BYORig/commit/4f62aaf0179bf7cf21fb0baeaa2f3d6cee4b3f12))

## [0.2.1](https://github.com/aigengame/BYORig/compare/v0.2.0...v0.2.1) (2026-12-07)


### Features

* **topology:** modular articulated hand cage, wrist weld & facial loop spec ([#14](https://github.com/aigengame/BYORig/issues/14)) ([5a4b981](https://github.com/aigengame/BYORig/commit/5a4b981c35ed3acc60973be5d2e2d0f1a7b0e1a0))

## [0.2.0](https://github.com/aigengame/BYORig/compare/v0.1.3...v0.2.0) (2026-12-07)


### Features

* **quadruped:** v0.2 quadruped topology contract, pure-quad cage & Hybrid Rigify rig CLI ([#11](https://github.com/aigengame/BYORig/issues/11)) ([83864bf](https://github.com/aigengame/BYORig/commit/83864bf914b5cb766d8c57c844ca8cedaae1281d))


### Miscellaneous Chores

* **release:** prepare v0.2.0 quadruped archetype milestone ([#13](https://github.com/aigengame/BYORig/issues/13)) ([c30967d](https://github.com/aigengame/BYORig/commit/c30967d6d1ef74b1bcedae35455e383196db5727))

## [0.1.3](https://github.com/aigengame/BYORig/compare/v0.1.2...v0.1.3) (2026-12-07)


### Features

* **topology:** add Biped 8-zone topology contract, pure-quad cage CLI & joint audit ([#9](https://github.com/aigengame/BYORig/issues/9)) ([4135417](https://github.com/aigengame/BYORig/commit/4135417cfd7679469306cbfb718b94f7624c8f94))

## [0.1.2](https://github.com/aigengame/BYORig/compare/v0.1.1...v0.1.2) (2026-12-06)


### Features

* **uv:** add standalone Stage 4 unwrap_uv.py CLI and wire retopo_bake_core ([#4](https://github.com/aigengame/BYORig/issues/4)) ([a801fb6](https://github.com/aigengame/BYORig/commit/a801fb6626fbf888de018c5321ff0279a355f70f))

## [0.1.1](https://github.com/aigengame/BYORig/compare/v0.1.0...v0.1.1) (2026-12-06)


### Features

* **contract:** add engine_contract metadata and 4-domain asset taxonomy docs ([#2](https://github.com/aigengame/BYORig/issues/2)) ([e5bc9bb](https://github.com/aigengame/BYORig/commit/e5bc9bbdd920e60c0125a28b3488b70dfb887c74))

## 0.1.0 (2026-12-05)


### Features

* initialize BYORig v0.1.0 modular 5-stage 3D asset and rigging pipeline ([b56cebf](https://github.com/aigengame/BYORig/commit/b56cebf61f6c2e9365996e164c8e10cc20056528))


### Bug Fixes

* resolve adversarial review findings across rigging, baking, gates, docs, and licenses ([c4636f6](https://github.com/aigengame/BYORig/commit/c4636f6d63e54153a28bfaa26f4bc1967889a895))
