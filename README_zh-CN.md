# BYORig — Build Your Own Rig

<p align="center">
  <strong>模块化 2D 多视图 → 游戏级 3D 几何与绑定管线（原生支持人形角色、四足猛兽、武器与静态道具）</strong>
</p>

<p align="center">
  <img src="assets/byorig-hero.svg" alt="BYORig — Build Your Own Rig：2D 多视图到游戏级 3D 几何与绑定管线" width="100%" />
</p>

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/aigengame/BYORig)](https://github.com/aigengame/BYORig/releases)
[![CI](https://github.com/aigengame/BYORig/actions/workflows/ci.yml/badge.svg)](https://github.com/aigengame/BYORig/actions/workflows/ci.yml)
[![Multi-Asset 3D](https://img.shields.io/badge/Assets-Humanoids%20%7C%20Creatures%20%7C%20Props-F59E0B.svg)](#showcase人形角色四足猛兽与道具示例)
[![Blender 5.2 LTS](https://img.shields.io/badge/Blender-5.2%20LTS-orange.svg)](https://www.blender.org/)
[![Python 3.10–3.12](https://img.shields.io/badge/Python-3.10%E2%80%933.12-blue.svg)](https://www.python.org/)
[![Colab G4 / L4 Ready](https://img.shields.io/badge/Colab-G4%20BF16%20%2F%20L4%20INT8-yellow.svg)](docs/MODEL_DOWNLOADS.md)

[English](README.md) | **简体中文**

---

> **拒绝无法绑骨、乱面糊贴图的 AI 白模——用 *BYORig*（Build Your Own Rig）把 2D 多视图设定图转化为干净四边面拓扑、无阴影 PBR 贴图、Pure-LBS 双层骨架与解耦 `glTF 2.0` 游戏资产。**

**BYORig**（**B**uild **Y**our **O**wn **Rig**）是 **[BYOMocap](https://github.com/aigengame/BYOMocap)**（**B**uild **Y**our **O**wn **Mocap**）的几何与绑定姐妹管线。不同于把“一键生成的高面三角汤”直接塞进游戏引擎，**BYORig** 通过三级量化门禁（**Gate 1 → Gate 2 → Gate 3**），统一服务**人形与非人形资产**（角色、四足生物、分件服装、武器与道具），并自动输出下游 **BYOMocap** 与游戏引擎（Godot 4 / Unity / Unreal）直接消费的 **`rig_profile.json`** 契约。

---

## Showcase：人形角色、四足猛兽与道具示例

### 1. 人形角色 + 独立武器道具（`人形武者` & `长棍武器`）
*从 2D 四视图 A-Pose 设定图（头顶对齐误差 `0.29%`）→ `Pixal3D + TRELLIS.2` 多视角 3D 生成、参数化四边面重拓扑与 Cycles `EMIT` 无阴影 PBR 烘焙 → 64 骨 Pure-LBS 双层骨架（纯 `DEF-*` 变形树 + `CTRL/MCH` 武器驱动 IK，120 帧全关节 `ROM_Test`）+ 独立 `2.14 m` 长棍道具：*

| Stage 1–2 · 2D 四视图 A-Pose 输入（`ImageGen` + Gate-1） | Stage 3–4 · 3D 生成、四边面重拓扑与 PBR 烘焙 | Stage 5 · 64 骨 Pure-LBS 骨架（`ROM_Test` 动图） |
| :---: | :---: | :---: |
| ![人形角色四视图 A-Pose 设定图](showcase/humanoid/warrior_4view_input.png) | ![人形角色重拓扑与 PBR 烘焙](showcase/humanoid/warrior_retopo_pbr.png) | ![人形角色 ROM_Test 全关节测试动图](showcase/humanoid/warrior_rom.gif) |

**解耦独立武器道具（`weapon_staff.glb` · `1,008` 三角面 · `2.14 m × Ø 3.8 cm` 标准化握持区）：**

| 全尺寸独立武器模型（`weapon_staff.glb`） | 金属棍头与握持区 PBR 细节特写 |
| :---: | :---: |
| ![独立长棍武器全视图](showcase/humanoid/weapon_prop_full.png) | ![独立长棍武器局部特写](showcase/humanoid/weapon_prop_detail.png) |

### 2. 非人形四足猛兽（`四足猛虎 / Tiger`）
***BYORig* 并非仅限人形。** Stage 1–4、统一 Pure-LBS 导出契约（`rig_contract.py`）与 Gate-3 二进制 `.glb` 校验器（`verify_glbs.py`）均保持完全的**资产无关设计**，同样适用于四足生物、独立下颌/铁尾骨骼与各类非人形武器/道具：

| Stage 1–2 · 2D 四视图猛兽设定图 | Stage 3–4 · 模块化 3D PBR 装配 | Stage 5 · 52 骨四足骨架（`一扑 / Pounce` 动图） |
| :---: | :---: | :---: |
| ![老虎四视图设定图](showcase/tiger/tiger_4view_input.png) | ![老虎 3D PBR 装配](showcase/tiger/tiger_3d_pbr.png) | ![老虎 52 骨一扑动画](showcase/tiger/tiger_pounce.gif) |

> **骨架与原型边界说明**：Stage 1–3（`docs/IMAGEGEN_GUIDE.md`、`prepare_views.py`、`run_multiview_3d.py`、`audit_raw_glbs.py`）、Stage 4 资产无关工具（`retopo_bake_core.py`、`unwrap_uv.py`、`fit_garment.py`、`audit_topology.py`、`pack_pbr_orm.py`、`splice_parts.py`）、`rig_contract.py` 与 `verify_glbs.py` 开箱即支持全部资产类型（`humanoid` / `quadruped` / `creature` / `garment` / `prop`）。专用参数化纯四边面基础笼、地标关节拓扑审计（`docs/TOPOLOGY_CONTRACT.md`、`audit_topology.py --landmarks`）与 Stage 5 程序化绑骨生成器 + 120 帧 Gate-3A `ROM_Test` 套件现已同时支持 **人形（Biped）**（`build_biped_cage.py`、`build_hand_cage.py`、`rig_biped_core.py`）与 **四足生物（Quadruped）**（`build_quadruped_cage.py`、`rig_quadruped_core.py` — 原生支持数据驱动的 `digitigrade` 趾行与 `plantigrade` 跖行站姿、可配置 `tail_segments` 尾节数及可选下颌/耳骨链；有蹄类 `unguligrade` 与独立多趾爪骨不在 `v0.2` 范围内）。

---

## BYORig 管线架构

<p>
  <img src="assets/byorig-pipeline.svg" alt="BYORig 模块化五阶段管线架构：ImageGen 多视图、视图切分、多视角 3D、重拓扑烘焙、双层绑定与 Gate-3 契约" width="100%" />
</p>

每个阶段间仅通过显式文件契约（`.png` / `.json` / `.glb` / `.blend`）解耦，由**独立模块化 CLI**（`uv run --no-sync python ...` 或无头 **Blender 5.2 LTS+**）与可复用 Blender Python 核心库（`retopo_bake_core.py`、`rig_contract.py`）组合构成。其中 Gate-1 / Gate-2 提供定量诊断指标与多视角视觉 QC，Gate-3A / Gate-3B、`build_biped_cage.py`、`build_hand_cage.py`、`build_quadruped_cage.py`、`unwrap_uv.py` 与 `audit_topology.py` 执行 fail-closed 硬性门禁：

1. **Stage 1 — 多视图转面图 / 拆解图生成（[`docs/IMAGEGEN_GUIDE.md`](docs/IMAGEGEN_GUIDE.md)）**：
   - 使用任意 ImageGen 工具生成**去光照正交四视图转面图**（针对人形与四足生物）或**分件正交拆解图**（针对服装、武器与道具）：强制无阴影平坦漫反射棚拍光、纯中性灰背景、严格对称与跨视角等比、人形采用 35°–45° A-Pose（确保腋下留白）且素体与宽松服装分件生成。
2. **Stage 2 — 多视图切分与 Gate-1 审计（[`scripts/local/prepare_views.py`](scripts/local/prepare_views.py)）**：
   - 纯 Python（`Pillow + NumPy`，无需启动 Blender）。自动切分 2/3/4 视图设定图为严格等比的 `1024×1024` 正交视图；支持角色/生物底部对齐（`bottom`）与道具居中对齐（`center`）；仅当 `--asset-type humanoid` 时执行腋下 3 段空隙与 A-Pose 臂展角检测。
3. **Stage 3 — Manifest 驱动的多视角 3D 与 PBR 纹理生成 + Gate-2 审计（[`scripts/colab/run_multiview_3d.py`](scripts/colab/run_multiview_3d.py)、[`scripts/local/audit_raw_glbs.py`](scripts/local/audit_raw_glbs.py)）**：
   - **默认模型栈**：基于声明式 JSON 清单（[`configs/manifests/`](configs/manifests/)）调用 ComfyUI 原生 **Pixal3D Multi-View + TRELLIS.2 + BiRefNet**；`run_multiview_3d.py` 提交等效无头 API Prompt（交互式 ComfyUI GUI 参考模板见 [`workflows/3d_pixal3d_multi_views_official.json`](workflows/3d_pixal3d_multi_views_official.json)），一步同时合成高模 3D 几何与内嵌 `2048×2048` 全套 PBR 贴图（`Base Color`、`Metallic`、`Roughness`、`Normal`、`AO`）。按显存自动选择 **BF16**（`>= 36 GB`，G4）或 **INT8 ConvRot**（`24 GB`，L4），节点缺失严格 fail-closed。
   - **模型可自由替换**：Stage 3 仅通过 `raw/<part>.glb` 文件契约与下游解耦——用户可按需替换为 **Hunyuan3D-2/2.1**、**TripoSG / Tripo3D**、**Meshy / Rodin** 或手工雕刻高模，无缝接入 Stage 4–5（详见 [`docs/MODEL_DOWNLOADS.md`](docs/MODEL_DOWNLOADS.md)）。本地 Blender 5.2 Gate-2 审计自动按 Z 轴高度（人形）或最大维度（非人形道具/生物）归一化并渲染多视图 QC。
4. **Stage 4 — 重拓扑、关节拓扑契约、UV 展平、着装 Shrinkwrap、水密与关节审计、PBR 烘焙/ORM 聚合与可选精细部位拼接（[`docs/TOPOLOGY_CONTRACT.md`](docs/TOPOLOGY_CONTRACT.md)、[`scripts/local/build_biped_cage.py`](scripts/local/build_biped_cage.py)、[`scripts/local/build_hand_cage.py`](scripts/local/build_hand_cage.py)、[`scripts/local/build_quadruped_cage.py`](scripts/local/build_quadruped_cage.py)、[`scripts/local/retopo_bake_core.py`](scripts/local/retopo_bake_core.py)、[`scripts/local/unwrap_uv.py`](scripts/local/unwrap_uv.py)、[`scripts/local/fit_garment.py`](scripts/local/fit_garment.py)、[`scripts/local/audit_topology.py`](scripts/local/audit_topology.py)、[`scripts/local/pack_pbr_orm.py`](scripts/local/pack_pbr_orm.py)、[`scripts/local/splice_parts.py`](scripts/local/splice_parts.py)）**：
   - **参数化纯四边面人形、精细关节手部与四足基础笼（[`build_biped_cage.py`](scripts/local/build_biped_cage.py)、[`build_hand_cage.py`](scripts/local/build_hand_cage.py)、[`build_quadruped_cage.py`](scripts/local/build_quadruped_cage.py)、[`docs/TOPOLOGY_CONTRACT.md`](docs/TOPOLOGY_CONTRACT.md)）**：零二进制 `.blend` 模板，直接消费地标 JSON 的纯 Python 四边面网格生成器，确定性产出 100% 纯四边面、左右镜像对称的基础笼，并支持 `--high-poly` 一键 Shrinkwrap 贴合 Stage 3 高模：
     - **人形（8 大形变区契约）**：肩部背带式肩顶 + 3 圈同心腋下缓冲环、**真·肘/膝外三内一菱形四边面**、前臂 6 圈均匀扭转环、小腿与颈部各 4 圈均匀轴向环、斜向骨盆/胯部环流及腕/踝环线（传入 `--open-wrist` 可输出精确 16 顶点开放腕口供手部焊接）。
     - **模块化精细关节手部（`build_hand_cage.py`，Section 7）与面部同心环线规范（Section 8）**：5 指纯四边面关节手笼，精确对齐 Stage 5 的 30 根程序化手指骨（15 骨/手），内置掌桡侧拇指 CMC 放射缓冲环、每根手指 MCP/PIP/DIP（及拇指 MCP/IP）外三内一菱形铰链，并支持精确 16 顶点开放腕口（`--wrist-mode open`，配合 `splice_parts.py --mode weld` 无缝水密焊接）或水密收窄前臂套筒端（`--wrist-mode closed-stub`，配合 `--mode tuck-stub` 收入护腕）；Section 8 提供面部同心环线（眼眶/口轮匝肌/鼻唇沟/眉弓）纯文档制作规范。
     - **四足（9 大形变区契约，支持 `digitigrade` 趾行与 `plantigrade` 跖行）**：水平腰胸筒体配地标对齐四肢窝口、前肘/后膝与（趾行）飞节**外三内一菱形四边面**、前臂/小腿各 4 圈 + 跖部 3 圈（`digitigrade` 趾行）、4 圈颈部与颅吻封盖，以及可配置 `tail_segments`（`0` 为无尾封盖，或 `2..10` 每骨节 2 圈均匀环）。
   - **重拓扑与 Cycles `EMIT` PBR 重烘焙（`retopo_bake_core.py`）**：资产无关的 Blender 5.2 函数库与单件重烘焙 CLI，提供原始 GLB 归一化、无扭转管状四边面生成（`build_tube_rings_bmesh`，适用于四肢、尾巴、长棍及柱状道具）、开放边界平滑、双遍 Shrinkwrap，以及**无阴影 Cycles `EMIT` Albedo + Normal + Roughness + AO + 可选 Metallic 烘焙**，并默认自动聚合 glTF 2.0 **ORM** 贴图（`R=AO, G=Roughness, B=Metallic`）。UV 展平统一复用 `unwrap_uv.py`，并支持 `reunwrap=False`（`--no-reunwrap`）以在重烘焙时保留手工精调 UV。
   - **独立 UV 展平与 UV 质量审计（`unwrap_uv.py`）**：可复用 Blender 5.2 CLI 与函数库，支持 `--method smart`（硬表面/道具自动 Smart UV Project）与 `--method seam`（按已有 Seam 或面向有机体/服装网格的 `--auto-seam-angle` 锐边标缝执行 Angle-Based ABF++ 展开）、纹素密度归一（`average_islands_scale`）、轮廓装箱（`pack_islands`），以及 fail-closed `--audit-only` UV 门禁审计（UV 岛数量、`[0, 1]^2` 越界检查、零面积退化 UV 面、累计 UV 面积覆盖率 %）。
   - **可选着装 Shrinkwrap 与防穿模贴合工具（`fit_garment.py`）**：独立 CLI，同时支持向高模扫描贴合（`--mode surface`）与相对内层素体的外表面防穿模净空贴合（`--mode outside-clearance --offset-m 0.005`，仅把穿入素体的衣片推回外部并保留自然褶皱），并支持一键同步素体→服装 Pure-LBS 权重（`--sync-weights`）。
   - **水密性、流形与地标关节拓扑审计（`audit_topology.py`）**：零外部依赖的 Blender `bmesh` CLI，可审计任意 `.blend` / `.glb`：对闭合素体/武器/焊接体启用 `--expect-watertight` 硬检水密性；对合法的开放式服装壳（如短袖短打/护腕）支持精确统计开放边界环数（`--max-boundary-loops`）并硬检 `0` 非流形边/点、孤立顶点、退化面、碎面孤岛与四边面占比；传入 `--landmarks <json>` / `--strict-joints` 自动按 `archetype` 分发校验 **人形** 与 **四足** 定量关节拓扑门禁，并支持显式 `--audit-hands` 模式审计 **精细 5 指手部与 16 顶点腕口契约**。
   - **独立 PBR ORM 通道聚合工具（`pack_pbr_orm.py`）**：纯 Python（`Pillow + NumPy`）独立 CLI，将分散的 AO / Roughness / Metallic 贴图聚合为标准 `*_orm.png`（直接适配 glTF 2.0 / Godot 4 / Unity / Unreal，GPU 贴图采样开销降至 1/3）。
   - **可选精细部位拼接工具（`splice_parts.py`）**：沉淀了跨人形/四足实战验证的两类接缝策略，用于将独立生成的精细头部、手部、爪部或护甲拼合到素体：**策略 A · 自然接缝隐蔽**（`tuck_cylindrical_stub` 将腕/踝/颈端自然收入护腕/衣领内部、`tuck_interior_core` 将未裁剪素体核收入精细头颅/护甲腔体，零锯齿破洞）、**策略 B · 物理边界焊接**（`weld_boundary_parts` 用于裸露皮肤无缝水密焊接），以及配套的 **KDTree Pure-LBS 接缝权重同步**（`sync_seam_weights_kdtree`），确保动画变形时接缝 100% 同步零穿模。
5. **Stage 5 — 双层骨架绑定、统一契约与双重 Gate-3 门禁（[`scripts/local/rig_contract.py`](scripts/local/rig_contract.py)、[`scripts/local/rig_biped_core.py`](scripts/local/rig_biped_core.py)、[`scripts/local/rig_quadruped_core.py`](scripts/local/rig_quadruped_core.py)、[`scripts/local/verify_glbs.py`](scripts/local/verify_glbs.py)）**：
   - 强制纯 `DEF-*` 变形骨树（零 `CTRL/MCH/ORG` 污染）、与控制/机制层解耦；强制 **Pure-LBS** 蒙皮（`Preserve Volume = False`、单顶点 `<= 4` 骨骼权重，1:1 匹配 Godot / Unity / Unreal）；内置机械防塌陷辅助骨；支持绑骨模型与静态道具解耦导出并**自动吐出 `rig_profile.json`**；并执行**双重 Gate-3 自动化门禁**：
     - **人形原型（`rig_biped_core.py`）与 Gate-3A `ROM_Test`**：64 骨纯 `DEF-*` + `CTRL/MCH` 武器驱动 IK 骨架（内置 4 大防塌陷机制），自动审计 120 帧极限关节测试（`150°` 举臂 → T-Pose → 水平抱胸 → `135°` 屈肘 → `±90°` 前臂扭转），硬性校验 `Preserve Volume = False`、`<= 4` 变形骨权重、左右锁骨对称误差 `< 0.25°`、左右肘部约束后轴向扭转 `0.0°`、上臂反向扭转隔离、左右前臂精确 `45% / 85%` 扭转分配及左右肩肘辅助骨推顶生效。
     - **四足原型（`rig_quadruped_core.py`）与 Gate-3A `ROM_Test`**：**Hybrid Rigify + BYORig 游戏级后处理**——直接调用 Blender 5.2 LTS 内置 `addons_core/rigify`（`spines.basic_spine`、`spines.super_head`、可选 `spines.basic_tail`、`basic.super_copy` 肩胛/骨盆/下颌/双耳、`limbs.front_paw`、`limbs.rear_paw`），随后自动插入 `DEF-root` 并将全部 `DEF-*` 骨重挂为 100% 纯 `DEF-*` 层次（零 `ORG/MCH/root` 泄漏）、关闭四肢 `IK_Stretch = 0.0`、锁定 `bbone_segments = 1`，并注入基于 `ROTATION_DIFF` 驱动的 Pure-LBS 防塌陷推顶骨（`DEF-elbow_helper.L/R`、`DEF-stifle_helper.L/R` 及趾行 `DEF-hock_helper.L/R`）；通过 120 帧四足 `ROM_Test` 硬检扑跃拱背、疾跑深蹲与辅助骨推顶、侧弯甩尾、可选张嘴/耳动、左右对称及 Pure-DEF/Pure-LBS 门禁，支持 `--bundle-animations` 合包动画导出。
     - **Gate-3B（`verify_glbs.py` 二进制 glTF 2.0 门禁 · 全资产通用）**：零外部依赖的二进制 `.glb` 校验器，硬检纯 `DEF-*` 骨骼树、挂点父子关系（`DEF-weapon_root -> DEF-spine.001`）、动画轨道、带内置动画生物包（`--allow-animations`）与独立道具包围盒尺寸范围（`--min-max-extent` / `--max-max-extent`）。

---

## Why BYORig？核心亮点

| 对比维度 | 传统手工 DCC 外包管线 | 一键式 AI 3D 生成器 | **BYORig 方案** |
|---|---|---|---|
| **资产覆盖面** | 人形、猛兽、道具均需大量手工重复建模 | 往往输出黏连成一整块的融合模型（腋下粘连、武器与手融为一体） | **多资产分件模块化**：通过声明式 Manifest 独立生成身体、服装、猛兽部件与武器道具，原生兼顾人形与非人形 |
| **拓扑与 PBR 质量** | 手工重拓扑与烘焙耗时数天 | 杂乱三角面汤 + Albedo 混入强烈假阴影 | **四边面原语 + 无阴影 Cycles `EMIT` 烘焙**：干净关节循环线、标准切线法线、受控粗糙度区间 |
| **变形与引擎一致性** | 易误导控制骨进引擎，或因双四元数导致 Blender/Godot 变形不一致 | 无骨架或权重粗糙，抬臂 `>90°` 即肩部塌陷 | **契约级 Pure-LBS + 双层骨架**：0 `CTRL/MCH` 污染、`<= 4` 权重、`Preserve Volume = False` + 4 大防塌陷机制 |
| **上下游协作契约** | 不同美术命名各异，动作重定向反复返工 | 骨骼杂乱，无法对接自动化动捕管线 | **直连 `BYOMocap` 契约**：自动输出 `rig_profile.json` + 解耦 `model.glb` / `weapon.glb`，配零依赖 Gate-3 二进制校验 |
| **环境与资产复用** | 每个游戏项目各自囤积数 GB 模型与杂乱虚拟环境 | 云端 SaaS 锁定或单体 Notebook | **`uv` + Blender 5.2 LTS + 运行时 HF Xet 高速直下**：公开模型默认运行时直接高速拉取至本地 NVMe（Colab 约 15–45 秒），可选配 `gdrive:byorig/` 灾备镜像；具体项目资产独立隔离在 `gdrive:projects/<project>/` |

### 核心工程亮点：4 大 Pure-LBS 防塌陷变形机制

实时游戏引擎（Godot 4 / Unity / Unreal）默认采用**纯线性混合蒙皮（Pure-LBS）**（`Preserve Volume = False`、单顶点最多 4 根骨骼权重）。许多在 Blender 里开启双四元数（`Preserve Volume = True`）看似正常的模型，导入引擎后一做 `>90°` 举臂或翻腕就会发生剧烈体积塌陷与“糖果纸拧麻花”。`BYORig` 的人形双层骨架（`scripts/local/rig_biped_core.py`）通过 **4 大纯骨骼机械防塌陷机制**彻底根治该问题，且在导出 glTF 2.0 时全部无损烘焙进纯 `DEF-*` 骨树：

| # | 防塌陷机制 | 解决的经典痛点 | `rig_biped_core.py` 中的工程实现 |
|---|---|---|---|
| **1** | **轴对齐锁骨自动联动**（`MCH-clavicle_auto` → `DEF-clavicle.L/R`） | 手臂高举过头（`>90°`）时锁骨纹丝不动，导致肩峰/斜方肌严重挤压凹陷 | 在世界空间无环读取 `MCH-arm_dir`，按人体肩肱节律自动跟随抬升 `36%`，并在局部空间施加解剖学限位（`0°` 轴向滚转、`-6°..+42°` 上抬、抱胸前伸），同时保留 `CTRL-clavicle` 供动画师随时微调 |
| **2** | **上臂反向扭转隔离**（`DEF-upper_arm_twist.01.L/R`） | 肱骨轴向旋转时，肩部三角肌与短袖袖口随手臂一起拧成“糖果纸” | 直接挂在 `DEF-clavicle` 下（彻底绕开 `DEF-upper_arm` 自身滚转），通过 `COPY_LOCATION`（跟随上臂根部）+ `DAMPED_TRACK (+Y)` 指向 `DEF-forearm`，实现 **100% 跟随摆动、0% 肩部扭转** |
| **3** | **前臂双段 `Swing & Y Twist` 驱动**（`DEF-forearm_twist.01 / .02`） | 手腕旋前/旋后（`±90°`）时在 Pure-LBS 下手腕瞬间塌瘪，或遭遇欧拉角万向节锁跳变 | 严格锁定 `DEF-forearm` 为 **1-DOF 纯铰链肘关节（`0.0°` 轴向扭转）**；通过四元数免疫万向节锁的 `SWING_TWIST_Y` 驱动器读取 `DEF-hand` 局部 Y 轴旋转，将扭转平滑分摊给 `.01`（`45%`）与 `.02`（`85%`）（`±90°` 翻腕时精确分摊 `±40.5° / ±76.5°`） |
| **4** | **局部体积维持辅助骨**（`DEF-shoulder_helper` & `DEF-elbow_helper`） | `150°` 举臂时三角肌中段塌坑；`135°` 极限屈肘时鹰嘴（肘尖）在 LBS 下变扁平 | **4A（肩部中点平分骨）**：以 `50%` 权重平分 `DEF-clavicle` 与 `DEF-upper_arm_twist.01` 的夹角（把相邻骨骼最大 LBS 折角从 `~70°` 减半至 `~34°`），并在高于 T-Pose 举臂时条件触发 `+1.2 cm` 径向饱满顶出。<br>**4B（肘尖辅助推骨）**：随屈肘进入 `60°..135°` 沿肘尖后外侧法线平滑顶出最高 `+1.5 cm`，保持肌肉与硬朗关节轮廓 |

---

## 定量门禁数据（实测验证）

基于真实生产资产（`人形武者` + `长棍道具`、`四足猛虎`）的实测门禁指标：

| 资产与门禁 | 指标项 | 实测数据 | 工程意义 |
|---|---|---:|---|
| **人形武者 · Gate-1** | 四视图头顶 / 脚底高度离散度 | **`0.29%` / `0.14%`** | `< 1.0%` 跨视角严格等比锁尺 |
| **人形武者 · Gate-1** | 正面 A-Pose 双臂外展角（左 / 右） | **`32.6°` / `32.4°`**（`14/19` 清晰 3 段切片） | 左右高度对称，彻底杜绝腋下粘连 |
| **人形武者 · Gate-2** | 原始 3D 身体网格（`Pixal3D + TRELLIS.2`） | **`119,994` 三角面 · `1.04 × 0.33 × 1.80 m`** | `z = 1.12 m` 处实测 3D 腋下间隙 `10.78 / 10.64 cm` |
| **人形武者 · Gate-2** | 模块化服装高模（短打 / 腰带 / 护腕） | **`80.0K / 40.0K / 40.0K` 三角面** | 独立高模烘焙源，无相互穿模污染 |
| **人形武者 · Gate-3A（ROM）** | `150°` 举臂对称性与肩部辅助推顶（`f029`） | **`37.38° / 37.38°` 锁骨 · `0.00 cm` 高度差 · `+1.05 cm` 推顶** | 左右 `0.00°` 绝对对称，Pure-LBS 下零肩坑 |
| **人形武者 · Gate-3A（ROM）** | `135°` 屈肘与 `±90°` 前臂扭转（`f090/f105/f120`） | **`0.00°` 肘扭转 · `+1.38 cm` 肘推顶 · `±40.5° / ±76.5°`** | 精确 `45% / 85%` `SWING_TWIST_Y` 分配，`Preserve Volume = False`，`<= 4` 权重 |
| **人形武者 · Gate-3B（glTF）** | 导出 `character_model.glb` 契约校验 | **`64` 纯 `DEF-*` 骨 · `10` 网格 · `0` 动画** | `DEF-weapon_root -> DEF-spine.001`，Godot Pure-LBS 1:1 |
| **长棍（道具）· Gate-3B** | 导出 `weapon_staff.glb` 契约校验 | **`2.144 × 0.050 m`（Blender 统计 `1,008` 面）** | 标准化 Ø `3.8 cm` 握持区，独立 `BoneAttachment3D` 武器 |
| **四足猛虎 · Gate-3B** | 导出 `quadruped_model.glb`（`--allow-animations`） | **`52` 骨骼 · `3` 网格 · `7` 动画** | 完整四足脊柱、四肢、独立下颌与多节尾骨 |

---

## Quick Start（快速开始）

> **重要说明 — 仓库不含任何模型权重**：本仓库**不提交**任何 AI 模型权重或私有角色 `.blend` 资产。请参考 **[docs/MODEL_DOWNLOADS.md](docs/MODEL_DOWNLOADS.md)** 完成环境配置——默认的 `Pixal3D + TRELLIS.2 + BiRefNet` 权重支持运行时直接经 HuggingFace Xet 高速下载到本地 NVMe（可选配 `gdrive:byorig/01_models/` 作为灾备镜像），也可替换为 **Hunyuan3D** / **Tripo** 等其他 3D 生成器。第三方模型与工具协议详见 **[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md)**。

### 0. 安装环境（`uv` + Blender 5.2 LTS）

若尚未安装 [`uv`](https://docs.astral.sh/uv/)，先安装 `uv`，再克隆并同步环境（本地与 Colab 命令一致，Colab 默认无需挂载 Google Drive）：

```bash
git clone https://github.com/aigengame/BYORig.git
cd BYORig

# 核心 CPU 环境（Stage 2 视图切分 + Stage 5 Gate-3B 二进制校验）
uv sync

# 若需执行 Stage 3（ComfyUI 多视角 3D 生成与 Drive 模型缓存），追加 GPU 依赖
uv sync --extra gpu

# 可选：运行代码检查、仓库卫生门禁与单元测试
uv sync --extra dev
uv run --no-sync ruff check .
uv run --no-sync python scripts/ci/check_repo_hygiene.py
uv run --no-sync pytest -v
```

本地或 Colab 执行 Stage 3 审计、Stage 4 重拓扑烘焙与 Stage 5 绑骨时，需准备 **Blender 5.2 LTS+**（已实测 `5.2.1 LTS`）。

### 1. Stage 1 — 使用 ImageGen 生成转面图 / 拆解图

在进入 3D 重建前，先用 ImageGen 生成规范的 2D 正交设定图（完整中英 Prompt 模板与验收清单见 [`docs/IMAGEGEN_GUIDE.md`](docs/IMAGEGEN_GUIDE.md)）：

- **去光照 / 无阴影平坦漫反射（必须）**：显式要求 *“无投影、无强高光、无轮廓逆光、均匀平坦棚拍漫反射光、纯中性灰背景”*，防止暗部阴影永久烘焙进 PBR Albedo。
- **人形角色（四视图转面图）**：严格左右对称、跨视角头顶与脚底严格水平对齐（目标误差 `< 1%`）；采用 **35°–45° 自然 A-Pose** 并确保腋下有清晰背景留白（杜绝 3D 生成时手臂与躯干粘连）；手肘向后微屈 `5°–10°`、前臂中立大拇指朝前、手指自然分开；**紧身素体与宽松服装（短打/腰带/护甲/护腕）分图生成**。
- **四足猛兽与非人形生物（四视图转面图）**：自然四足站姿，确保四肢间有明显空隙不互相遮挡；**尾巴水平向后伸直**（切勿贴紧后腿或蜷曲在身侧导致网格粘连）；若需张嘴/咬合动画，可额外生成一张头部/下颌特写参考图。
- **武器、服装与道具（正交拆解图）**：沿主轴笔直摆放、**无手部握持**、标注文字切勿压在轮廓上；双手长柄武器预留标准化圆柱握持区（如 `Ø 3.8 cm`），以便无缝对齐下游 `BYOMocap` 握持手势库。

### 2. Stage 2 — 多视图切分与 Gate-1 审计
```bash
# 人形角色四视图（输出 body_apose_*.png，直接匹配 biped_character.example.json）
uv run --no-sync python scripts/local/prepare_views.py \
  --sheet showcase/humanoid/warrior_4view_input.png \
  --out-dir outputs/views \
  --prefix body_apose \
  --views front,left,back,right \
  --asset-type humanoid

# 非人形四足生物或道具拆解图
uv run --no-sync python scripts/local/prepare_views.py \
  --sheet path/to/creature_or_prop_sheet.png \
  --out-dir outputs/views \
  --prefix tiger \
  --views front,left,back,right \
  --asset-type quadruped   # 或 prop
```

### 3. Stage 3 — 多视角 3D 生成与 Gate-2 审计
```bash
# 默认最快路径（Colab GPU 推荐）：运行时直接经 HuggingFace Xet 高速下载至本地 NVMe，无需预先挂载 Drive
uv run --no-sync python scripts/colab/run_multiview_3d.py \
  --manifest configs/manifests/biped_character.example.json \
  --job-filter raw_hero_body_apose \
  --input-dir outputs/views \
  --out-dir outputs/stage3 \
  --comfy-dir /path/to/ComfyUI \
  --comfy-python /path/to/comfyui-venv/bin/python

# （可选）一次性将权重镜像备份到 Google Drive（gdrive:byorig/01_models/），供离线/灾备或存放私有权重
uv run --no-sync python scripts/colab/cache_models_to_drive.py \
  --drive-remote gdrive:byorig --rclone-conf /content/.rclone.conf --precision both

# 本地 Blender 5.2 执行 Gate-2 几何指标与多视图 EEVEE 渲染审计
blender -b --python scripts/local/audit_raw_glbs.py -- \
  --manifest configs/manifests/biped_character.example.json \
  --job-filter raw_hero_body_apose \
  --raw-dir outputs/stage3/raw \
  --out-dir outputs/stage3/qc
```

### 4. Stage 4 & 5 — 基础笼/重拓扑/UV/烘焙/ORM/贴合/拓扑/拼接、双层绑骨与 Gate-3A/3B 门禁
> 说明：重拓扑与 Cycles 烘焙（`scripts/local/retopo_bake_core.py`）以及蒙皮归一化/glTF 导出（`scripts/local/rig_contract.py`）作为可复用 Blender Python 核心库，由具体项目的资产组装脚本调用，将 `outputs/stage3/raw/*.glb` 组装为 `outputs/assembled.blend` 并导出 `outputs/character_model.glb` / `outputs/weapon_staff.glb`。以下为可直接独立执行的 Stage 4–5 CLI：

```bash
# Stage 4A（参数化 100% 纯四边面人形、精细关节手部或四足基础笼 + 可选高模 Shrinkwrap）
blender -b --python-exit-code 1 --python scripts/local/build_biped_cage.py -- \
  --landmarks configs/landmarks/biped_humanoid.example.json \
  --high-poly outputs/stage3/raw/raw_hero_body_apose.glb \
  --out outputs/retopo_body.blend

# 可选模块化 5 指精细手笼（精确 16 顶点开放腕口，匹配 build_biped_cage --open-wrist 一键焊接）
blender -b --python-exit-code 1 --python scripts/local/build_hand_cage.py -- \
  --landmarks configs/landmarks/biped_humanoid.example.json \
  --side both --wrist-mode open --out outputs/retopo_hands.blend

blender -b --python-exit-code 1 --python scripts/local/build_quadruped_cage.py -- \
  --landmarks configs/landmarks/quadruped_feline.example.json \
  --out outputs/retopo_quadruped.blend

# Stage 4B（独立 UV 展平、UV 质量审计与单件 Cycles PBR 重烘焙）
blender -b --python-exit-code 1 --python scripts/local/unwrap_uv.py -- \
  --in outputs/assembled.blend --out outputs/unwrapped.blend \
  --method smart --margin 0.008 --json-out outputs/uv_audit.json

# 或只审计已有手工 UV 不改写（配合烘焙时传 --no-reunwrap / reunwrap=False 保留手工 UV）
blender -b --python-exit-code 1 --python scripts/local/unwrap_uv.py -- \
  --in outputs/unwrapped.blend --audit-only --min-coverage-pct 30 --max-coverage-pct 100.5

# 单件高模→低模 Cycles EMIT PBR + ORM 重烘焙（通过 --no-reunwrap 保留已有手工/独立展平 UV）
blender -b --python-exit-code 1 --python scripts/local/retopo_bake_core.py -- \
  --blend-in outputs/unwrapped.blend --high Raw_High --low Retopo_Low \
  --tex-prefix asset_part --tex-dir outputs/textures --res 2048 --no-reunwrap \
  --blend-out outputs/baked.blend

# Stage 4C（独立 PBR ORM 通道聚合 — 纯 Python，glTF 2.0 标准 R=AO / G=Roughness / B=Metallic）
uv run --no-sync python scripts/local/pack_pbr_orm.py \
  --ao textures/asset_ao.png \
  --roughness textures/asset_roughness.png \
  --metallic textures/asset_metallic.png \
  --out textures/asset_orm.png

# Stage 4D（可选着装 Shrinkwrap 与防穿模外表面净空贴合）
blender -b --python scripts/local/fit_garment.py -- \
  --blend-in outputs/assembled.blend --blend-out outputs/fitted.blend \
  --garment Character_Tunic --target Character_Body \
  --mode outside-clearance --offset-m 0.005 --sync-weights

# Stage 4E（水密性、流形与可选地标关节拓扑门禁审计 — 闭合素体传 --landmarks --strict-joints，开放服装用 --max-boundary-loops）
blender -b --python-exit-code 1 --python scripts/local/audit_topology.py -- \
  --in outputs/retopo_body.blend --expect-watertight \
  --landmarks configs/landmarks/biped_humanoid.example.json --strict-joints

# Stage 4F（可选精细部位拼接 — 支持 tuck-core / tuck-stub / weld / sync-weights，传 --detail-blend 可直接跨文件追加）
blender -b --python scripts/local/splice_parts.py -- \
  --blend-in outputs/assembled.blend --blend-out outputs/spliced.blend \
  --mode tuck-core --base Character_Body --detail Character_Head --cavity-center 0,0,1.65

# Stage 5 — 在组装好的 .blend 上由地标 JSON 生成 64 骨纯 DEF-* + CTRL/MCH 双层人形骨架，
# 自动执行 120 帧 Gate-3A ROM 门禁并输出 BYOMocap rig_profile.json
blender -b --python scripts/local/rig_biped_core.py -- \
  --blend-in outputs/assembled.blend \
  --landmarks configs/landmarks/biped_humanoid.example.json \
  --blend-out outputs/hero_rigged.blend \
  --profile-out outputs/hero_rig_profile.json \
  --rom-test \
  --rom-metrics-out outputs/gate3a_rom_metrics.json

# 或直接对已有蒙皮人形 .blend 独立执行 Gate-3A ROM 门禁审计
blender -b --python scripts/local/rig_biped_core.py -- \
  --blend-in outputs/hero_rigged.blend \
  --audit-rom-only \
  --rom-metrics-out outputs/gate3a_rom_metrics.json

# Stage 5（四足原型）— 生成 Hybrid Rigify + 纯 DEF-* 四足骨架、自动 Pure-LBS 蒙皮、
# 执行 120 帧四足 Gate-3A ROM 门禁、输出 rig_profile.json 并导出游戏级 .glb（传 --bundle-animations 可合包导出生物动画）
blender -b --python-exit-code 1 --python scripts/local/rig_quadruped_core.py -- \
  --blend-in outputs/retopo_quadruped.blend \
  --landmarks configs/landmarks/quadruped_feline.example.json \
  --blend-out outputs/quadruped_rigged.blend \
  --glb-out outputs/quadruped_model.glb \
  --bundle-animations \
  --profile-out outputs/quadruped_rig_profile.json \
  --rom-test \
  --rom-metrics-out outputs/gate3a_quadruped_rom.json

# Gate-3B 零依赖二进制 glTF 2.0 契约校验（可单测模型、动画包或独立道具）
uv run --no-sync python scripts/local/verify_glbs.py \
  --model outputs/character_model.glb \
  --prop outputs/weapon_staff.glb \
  --min-max-extent 1.5 --max-max-extent 2.5 \
  --attach-bone DEF-weapon_root \
  --attach-parent DEF-spine.001
```

### 5. 无缝对接 `BYOMocap` 与下游引擎（Godot 4）
将角色网格绑定至 `outputs/hero_rigged.blend` 中的骨架、执行 `rig_contract.enforce_pure_lbs_modifiers()` 并通过 `rig_contract.py` 导出角色/武器 `.glb`（Stage 4 示例使用 `character_model.glb` / `weapon_staff.glb` 单资产路径；多资产项目可直接向 `rig_contract.py` 与 `verify_glbs.py` 传入下方 `snake_case` 命名）。随后将 `outputs/hero_rigged.blend` 与自动生成的 `outputs/hero_rig_profile.json` 送入 **[BYOMocap](https://github.com/aigengame/BYOMocap)** 的耦合 IK 重定向器：

```bash
# 纯动作库导出：
blender -b --python /path/to/BYOMocap/scripts/local/retarget_coupled_ik.py -- \
  --blend-in outputs/hero_rigged.blend \
  --rig-profile outputs/hero_rig_profile.json \
  --config path/to/action_recipe.json \
  --anims-out outputs/anim_hero_combat.glb
```

#### 推荐下游资产分类、命名规范（`snake_case`）与引擎契约
多资产游戏项目推荐按 **资产域**（`characters/`、`creatures/`、`weapons/`、`props/`；`anim_*.glb` 动作库随所属角色目录放置或归入 `animations/`）组织，并采用 `<prefix>_<subject>[_<variant_or_idx>][_<role_or_channel>].<ext>`：

| 资产域 | 前缀 | 推荐示例 | 下游引擎契约（Godot 4） |
|---|---|---|---|
| **人形角色** | `chr_` | `chr_hero_base.glb` | `Import As: Scene` — 仅含蒙皮网格 + PBR + 纯 `DEF-*` 骨架（`0` 动画）+ 抽象武器挂载骨 `DEF-weapon_root -> DEF-spine.001`（武装人形） |
| **非人形生物** | `crt_` | `crt_tiger_iron_tail.glb` | `Import As: Scene` — 自定义 Pure-LBS 非人形骨架（合包动作时 Gate-3B 传入 `--allow-animations`） |
| **武器装备** | `wpn_` | `wpn_staff_polearm.glb` | `Import As: Scene` — 调用 `export_static_prop_glb()` 前先将原点 `(0,0,0)` 对齐右手握持中心且 `scale=1.0`，运行时挂入 `BoneAttachment3D("DEF-weapon_root")` |
| **场景道具** | `prop_` | `prop_crate_wood_001.glb` | `Import As: Scene` — 水密静态/交互道具 |
| **动作库**（`BYOMocap`） | `anim_` | `anim_hero_combat.glb` | `Import As: Animation Library`（独立产出 `.res`、60fps；迭代招式无需重导角色模型；**关闭 Humanoid Retarget** 以保 64 骨武装人形扭转/辅助骨与 6-DOF `DEF-weapon_root` 零失真；仅外接第三方动作时按需使用 `BoneMap`） |

---

## 开源协议与第三方许可

- `BYORig` 源码、配置模板与文档采用 **[MIT License](LICENSE)** 开源。
- 上游 AI 模型、ComfyUI 与 Blender 遵循各自原项目的许可协议，详见 **[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md)**。
