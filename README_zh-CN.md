# BYORig — Build Your Own Rig

<p align="center">
  <strong>模块化 2D 多视图 → 游戏级 3D 模型与绑定管线（支持人形角色、四足生物、武器与静态道具）</strong>
</p>

<p align="center">
  <a href="https://aigengame.xyz/zh/byorig/">
    <img src="assets/byorig-hero.svg" alt="BYORig — Build Your Own Rig：2D 多视图到游戏级 3D 模型与绑定管线" width="100%" />
  </a>
</p>

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/aigengame/BYORig)](https://github.com/aigengame/BYORig/releases)
[![CI](https://github.com/aigengame/BYORig/actions/workflows/ci.yml/badge.svg)](https://github.com/aigengame/BYORig/actions/workflows/ci.yml)
[![Multi-Asset 3D](https://img.shields.io/badge/Assets-Humanoids%20%7C%20Creatures%20%7C%20Props-F59E0B.svg)](#效果展示人形角色四足猛兽与道具示例)
[![Blender 5.2 LTS](https://img.shields.io/badge/Blender-5.2%20LTS-orange.svg)](https://www.blender.org/)
[![Python 3.10–3.12](https://img.shields.io/badge/Python-3.10%E2%80%933.12-blue.svg)](https://www.python.org/)
[![Colab G4 / L4 Ready](https://img.shields.io/badge/Colab-G4%20BF16%20%2F%20L4%20INT8-yellow.svg)](docs/MODEL_DOWNLOADS.md)

[English](README.md) | **简体中文** | **[官网与 3D 展示](https://aigengame.xyz/zh/byorig/)**

---

> **告别无法绑骨、乱面糊贴图的 AI 直出模型——用 *BYORig*（Build Your Own Rig）把 2D 多视图设定图转化为拓扑规整的四边面低模、无阴影 PBR 贴图、Pure-LBS 双层骨架，以及可直接导入引擎的解耦 `glTF 2.0` 资产。**

**BYORig**（**B**uild **Y**our **O**wn **Rig**）是 **[BYOMocap](https://github.com/aigengame/BYOMocap)**（**B**uild **Y**our **O**wn **Mocap**）的配套建模与绑定管线。不同于把一键生成、未经重拓扑的乱面高模直接塞进游戏引擎，**BYORig** 通过全链路量化门禁（**Gate-1 → Gate-2 → Gate-2B → Gate-3A → Gate-3B**，下游衔接 BYOMocap **动作质量评估门禁（Motion Quality Gate）**），同时支持**人形角色与非人形资产**（四足生物、分件服装、武器与道具），并自动生成可供 **BYOMocap** 及游戏引擎（Godot 4 / Unity / Unreal）直接读取的 **`rig_profile.json`** 契约。

---

## 效果展示：人形角色、四足猛兽与道具示例

### 1. 人形角色 + 独立武器道具（`人形武者` & `长棍武器`）
*从 2D 四视图 A-Pose 设定图（头顶对齐误差 `0.29%`）→ `Pixal3D + TRELLIS.2` 多视角 3D 生成、参数化四边面重拓扑与 Cycles `EMIT` 无阴影 PBR 烘焙 → 64 骨 Pure-LBS 双层骨架（纯 `DEF-*` 变形骨树 + `CTRL/MCH` 武器驱动 IK，120 帧全关节 `ROM_Test`）+ 独立 `2.14 m` 长棍道具：*

| Stage 1–2 · 2D 四视图 A-Pose 输入（`ImageGen` + Gate-1） | Stage 3–4 · 3D 生成、四边面重拓扑与 PBR 烘焙 | Stage 5 · 64 骨 Pure-LBS 骨架（`ROM_Test` 动图） |
| :---: | :---: | :---: |
| ![人形角色四视图 A-Pose 设定图](showcase/humanoid/warrior_4view_input.png) | ![人形角色重拓扑与 PBR 烘焙](showcase/humanoid/warrior_retopo_pbr.png) | ![人形角色 ROM_Test 全关节测试动图](showcase/humanoid/warrior_rom.gif) |

**解耦独立武器道具（`weapon_staff.glb` · `1,008` 三角面 · `2.14 m × Ø 3.8 cm` 标准化握持区）：**

| 全尺寸独立武器模型（`weapon_staff.glb`） | 金属棍头与握持区 PBR 细节特写 |
| :---: | :---: |
| ![独立长棍武器全视图](showcase/humanoid/weapon_prop_full.png) | ![独立长棍武器局部特写](showcase/humanoid/weapon_prop_detail.png) |

### 2. 非人形四足猛兽（`四足猛虎 / Tiger`）
***BYORig* 并非仅限人形。** Stage 1–4、统一的 Pure-LBS 导出契约（`rig_contract.py`）与 Gate-3B 二进制 `.glb` 校验工具（`verify_glbs.py`）均为通用设计（asset-agnostic），同样适用于四足生物、独立下颌/尾部骨骼及各类非人形武器和道具：

| Stage 1–2 · 2D 四视图猛兽设定图 | Stage 3–4 · 模块化 3D PBR 装配 | Stage 5 · 52 骨四足骨架（`一扑 / Pounce` 动图） |
| :---: | :---: | :---: |
| ![老虎四视图设定图](showcase/tiger/tiger_4view_input.png) | ![老虎 3D PBR 装配](showcase/tiger/tiger_3d_pbr.png) | ![老虎 52 骨一扑动画](showcase/tiger/tiger_pounce.gif) |

> **当前版本支持范围**：
> - **全资产通用**：Stage 1–3（`docs/IMAGEGEN_GUIDE.md`、`prepare_views.py`、`run_multiview_3d.py`、`audit_raw_glbs.py`）、Stage 4 通用工具（`retopo_bake_core.py`、`unwrap_uv.py`、`fit_garment.py`、`audit_topology.py`、`pack_pbr_orm.py`、`splice_parts.py`）、`rig_contract.py` 与 `verify_glbs.py` 均直接支持全部 `AssetRole` 角色分类（`body` / `garment` / `prop` / `creature`）。
> - **内置体型模板（Archetypes）**：参数化纯四边面基础低模（`BaseCage`）、按 `RigSpec` 关节点位运行的关节拓扑检查（`docs/TOPOLOGY_CONTRACT.md`、`audit_topology.py --rig-spec`）以及 Stage 5 程序化绑骨 + 120 帧 Gate-3A `ROM_Test` 套件，现已同时覆盖**人形**（`biped_weapon` / `biped_unarmed`：`build_biped_cage.py`、`build_hand_cage.py`、`rig_biped_core.py`）与**四足生物**（`quadruped`：`build_quadruped_cage.py`、`rig_quadruped_core.py`，数据驱动支持趾行 `digitigrade` 与跖行 `plantigrade` 两种站姿、可配 `tail_segments` 尾节数及可选下颌/耳骨链）。
> - **暂未涵盖**：有蹄类（`unguligrade`）四肢与独立多趾爪骨模板暂未纳入 `v0.2`。

---

## BYORig 管线架构

<p>
  <img src="assets/byorig-pipeline.svg" alt="BYORig 模块化五阶段管线架构：ImageGen 多视图、视图切分与 Gate-1、多视角 3D 与 Gate-2、重拓扑与 Gate-2B、双层绑定与 Gate-3A/3B 契约" width="100%" />
</p>

五个阶段之间仅通过显式文件契约（`.png` / `.json` / `.glb` / `.blend`）解耦，由**独立 CLI**（`uv run --no-sync python ...` 或 headless **Blender 5.2 LTS+**）与可复用的 Blender Python 核心库（`retopo_bake_core.py`、`rig_contract.py`）组成。其中 Gate-1 / Gate-2 输出量化质检指标与多视角预览图，Gate-2B（`unwrap_uv.py`、`audit_topology.py`）、Gate-3A / Gate-3B 与参数化基础低模生成器（`build_biped_cage.py`、`build_hand_cage.py`、`build_quadruped_cage.py`）执行 fail-closed 硬性门禁（不通过即报错终止）：

1. **Stage 1 — 多视图转面图 / 拆解图生成（[`docs/IMAGEGEN_GUIDE.md`](docs/IMAGEGEN_GUIDE.md)）**：
   - 使用任意生图工具生成**去光照（de-lit）正交四视图转面图**（人形与四足生物）或**分件正交拆解图**（服装、武器与道具）：采用无阴影平坦漫反射棚拍光、纯中性灰背景、左右对称且跨视角等比；人形使用 35°–45° A-Pose（保证腋下留白），素体与宽松服装分图生成。
2. **Stage 2 — 多视图切分与 Gate-1 质检（[`scripts/local/prepare_views.py`](scripts/local/prepare_views.py)）**：
   - 纯 Python 实现（`Pillow + NumPy`，无需启动 Blender）。自动把 2/3/4 视图设定图切分为等比 `1024×1024` 正交单视图；按 `--asset-role` 自动对 `body`/`creature` 底部对齐（`bottom`）、对 `garment`/`prop` 居中对齐（`center`）；选择 `--asset-role body` 时自动检测腋下 3 段空隙与 A-Pose 臂展角。
3. **Stage 3 — 清单驱动的多视角 3D 生成 + Gate-2 质检（[`scripts/colab/run_multiview_3d.py`](scripts/colab/run_multiview_3d.py)、[`scripts/local/audit_raw_glbs.py`](scripts/local/audit_raw_glbs.py)）**：
   - **默认模型栈**：基于声明式 JSON `AssetManifest`（见 [`configs/manifests/`](configs/manifests/)）调用 ComfyUI 原生 **Pixal3D Multi-View + TRELLIS.2 + BiRefNet**；`run_multiview_3d.py` 仅隔离拷贝当前任务引用的视图并防前缀碰撞地提取产物（交互式 ComfyUI 界面工作流见 [`workflows/3d_pixal3d_multi_views_official.json`](workflows/3d_pixal3d_multi_views_official.json)），单次同时生成高模 3D 几何与内嵌 `2048×2048` 全套 PBR 贴图（`Base Color`、`Metallic`、`Roughness`、`Normal`、`AO`）。脚本按显存自动选择 **BF16**（`>= 36 GB`，G4）或 **INT8 ConvRot**（`24 GB`，L4），检测到节点缺失时 fail-closed 立即终止。
   - **模型可自由替换**：Stage 3 仅通过 `raw/<part>.glb` 文件契约与下游解耦，可按需替换为 **Hunyuan3D-2/2.1**、**TripoSG / Tripo3D**、**Meshy / Rodin** 或手工雕刻高模，无缝接入 Stage 4–5（详见 [`docs/MODEL_DOWNLOADS.md`](docs/MODEL_DOWNLOADS.md)）。本地 Blender 5.2 的 Gate-2 质检脚本按 Z 轴高度（`body`/`garment`）或最大尺寸（`prop`/`creature`）归一化，并渲染多视角检查图。
4. **Stage 4 — 重拓扑、关节拓扑契约、UV 展平、PBR 烘焙/ORM 打包、着装贴合、部位拼接与拓扑门禁**：
   - **参数化纯四边面基础低模（[`build_biped_cage.py`](scripts/local/build_biped_cage.py)、[`build_hand_cage.py`](scripts/local/build_hand_cage.py)、[`build_quadruped_cage.py`](scripts/local/build_quadruped_cage.py)、[`docs/TOPOLOGY_CONTRACT.md`](docs/TOPOLOGY_CONTRACT.md)）**：不依赖二进制 `.blend` 模板，直接读取声明式 `RigSpec` JSON（`configs/landmarks/*.json`）的纯 Python 四边面生成器，按参数稳定生成 100% 纯四边面、左右对称的基础低模，并支持 `--high-poly` 一键 Shrinkwrap 贴合 Stage 3 高模：
     - **人形（8 大形变区契约）**：跨肩带状肩顶布线 + 3 圈同心腋下缓冲环、肘/膝外三内一菱形四边面布线、前臂 6 圈均匀扭转环、小腿与颈部各 4 圈均匀轴向环、斜向骨盆/胯部环线及腕/踝环线（传入 `--open-wrist` 可输出精确 16 顶点开放腕口，用于手部无缝焊接）。
     - **模块化精细关节手部（`build_hand_cage.py`，Section 7）与面部同心环线规范（Section 8）**：5 指纯四边面手部基础网格，精确对齐 Stage 5 的 30 根程序化手指骨（15 骨/手），内置掌桡侧拇指 CMC 放射缓冲环、每根手指 MCP/PIP/DIP（及拇指 MCP/IP）外三内一菱形铰链；支持精确 16 顶点开放腕口（`--wrist-mode open`，配合 `splice_parts.py --mode weld` 水密焊接）或水密收窄前臂套筒端（`--wrist-mode closed-stub`，配合 `--mode tuck-stub` 收入护腕）。Section 8 另提供面部同心环线（眼眶/口轮匝肌/鼻唇沟/眉弓）的纯文档制作参考。
     - **四足（9 大形变区契约，支持趾行 `digitigrade` 与跖行 `plantigrade`）**：水平腰胸筒体配对齐关节点位的四肢窝口、前肘/后膝与（趾行）飞节外三内一菱形四边面、前臂/小腿各 4 圈 + 跖部 3 圈（趾行）、4 圈颈部与颅吻封盖，以及可配置的 `tail_segments` 尾节（`0` 为无尾封盖，或 `2..10` 每骨节 2 圈均匀环）。
   - **重拓扑与 Cycles `EMIT` PBR 重烘焙（[`retopo_bake_core.py`](scripts/local/retopo_bake_core.py)）**：支持声明式 `--bake-profile <json>`（`BakeProfile` 配置色彩增益/伽马、粗糙度区间、采样数与多材质保留），提供原始 GLB 归一化、无扭转管状四边面生成（`build_tube_rings_bmesh`）、开放边界平滑、双遍 Shrinkwrap 与无阴影 Cycles `EMIT` 烘焙，统一委托 `pack_pbr_orm.py` 打包 glTF 2.0 **ORM** 贴图（`R=AO, G=Roughness, B=Metallic`），并支持 `--no-reunwrap` 保留手工 UV。
   - **独立 UV 展平与 Gate-2B UV 门禁（[`unwrap_uv.py`](scripts/local/unwrap_uv.py)）**：支持 `--method smart` 与 `--method seam`、纹素密度归一、UV 岛排布、`--mesh` 局部 `.glb` 导出，以及 fail-closed 的 `--audit-only` UV 门禁检查。
   - **可选着装贴合与防穿模工具（[`fit_garment.py`](scripts/local/fit_garment.py)）**：独立 CLI，支持贴合高模表面（`--mode surface`）以及相对素体的外表面防穿模净空贴合（`--mode outside-clearance --offset-m 0.005`），支持一键同步素体→服装的 Pure-LBS 蒙皮权重（`--sync-weights`）。
   - **Gate-2B 水密性、流形与关节拓扑门禁（[`audit_topology.py`](scripts/local/audit_topology.py)）**：无外部依赖的 Blender `bmesh` CLI，检查水密性（`--expect-watertight`）、开放服装边界环数（`--max-boundary-loops`）、`0` 非流形/孤立点/退化面与四边面占比；传入 `--rig-spec <json>` / `--strict-joints` 后按 `archetype` 自动分发校验**人形**与**四足**关节拓扑门禁，并支持 `--audit-hands` 校验**精细 5 指手部与 16 顶点腕口契约**。
   - **独立 PBR ORM 通道打包工具（[`pack_pbr_orm.py`](scripts/local/pack_pbr_orm.py)）**：纯 Python（`Pillow + NumPy`）CLI，将分散的 AO / Roughness / Metallic 贴图合并为标准 `*_orm.png`。
   - **可选精细部位拼接工具（[`splice_parts.py`](scripts/local/splice_parts.py)）**：支持自然遮挡接缝（`tuck-stub`、`tuck-core`）、物理边界焊接（`weld`，支持 `--weld-vgroup` 顶点组限定边界防误焊）与 KDTree Pure-LBS 接缝权重同步（`sync-weights`）。
5. **Stage 5 — 双层骨架绑定、可插拔蒙皮策略与 Gate-3A/3B 门禁（[`scripts/local/rig_contract.py`](scripts/local/rig_contract.py)、[`scripts/local/rig_biped_core.py`](scripts/local/rig_biped_core.py)、[`scripts/local/rig_quadruped_core.py`](scripts/local/rig_quadruped_core.py)、[`scripts/local/verify_glbs.py`](scripts/local/verify_glbs.py)）**：
   - 统一强制 **Pure-DEF** 纯 `DEF-*` 变形骨树与 **Pure-LBS** 蒙皮契约（`Preserve Volume = False`、`<= 4` 权重），内置 `SkinningStrategy`（`auto_heat`、`surface_transfer`、`rigid_bone`）并支持 `--plugin` 注入自定义蒙皮策略与 `Gate3AContract`，自动动态提取完整 **`RigProfile` SSOT 契约**（覆盖人形与四足）并支持 `--glb-out` 导出：
     - **人形（`rig_biped_core.py`）与四足（`rig_quadruped_core.py`）Gate-3A `ROM_Test`**：共享 Pure-LBS 审计器、`RigRegistry`（`--plugin`）、按骨架尺度自适应的门禁阈值、统一 Gate-3A JSON 报告格式与 RAII 场景复原。
     - **Gate-3B（`verify_glbs.py` 二进制 glTF 2.0 门禁）**：无外部依赖，支持直接传入 `--rig-profile` 自动派生纯 `DEF-*`、`WeaponSocket`、`Pure-LBS` `<= 4` 权重（严禁 `JOINTS_1`）、`TANGENT`、`ORG-*`/`root` 动画节点防泄漏与带节点变换的道具包围盒校验。

---

## 为什么用 BYORig？

| 对比维度 | 传统手工 DCC 流程 | 一键式 AI 3D 生成器 | **BYORig 方案** |
|---|---|---|---|
| **资产覆盖面** | 人形、猛兽、道具均需大量手工重复建模 | 往往输出黏连成一整块的融合模型（腋下粘连、武器与手融为一体） | **多资产分件模块化**：通过声明式 Manifest 独立生成身体、服装、猛兽部件与武器道具，同时覆盖人形与非人形资产 |
| **拓扑与 PBR 质量** | 手工重拓扑与烘焙耗时数天 | 无序高密度三角网（乱面）+ Albedo 混入强烈假阴影 | **四边面基础低模 + 无阴影 Cycles `EMIT` 烘焙**：干净的关节循环线、标准切线法线、受控粗糙度区间 |
| **变形与引擎一致性** | 容易把控制骨误导出到引擎，或因双四元数导致 Blender/Godot 变形不一致 | 无骨架或权重粗糙，抬臂 `>90°` 即肩部塌陷 | **契约级 Pure-LBS + 双层骨架**：0 `CTRL/MCH` 泄漏、`<= 4` 权重、`Preserve Volume = False` + 4 项防塌陷设计 |
| **上下游协作契约** | 不同美术命名各异，动作重定向反复返工 | 骨骼杂乱，无法对接自动化动捕管线 | **直连 `BYOMocap` 契约**：自动生成 `rig_profile.json` + 解耦 `model.glb` / `weapon.glb`，配无外部依赖的 Gate-3B 二进制门禁校验 |
| **环境与资产复用** | 每个项目各自囤积数 GB 模型与杂乱虚拟环境 | 云端 SaaS 锁定或单体 Notebook | **`uv` + Blender 5.2 LTS + 运行时 HF Xet 高速直下**：公开模型默认运行时直接拉取至本地 NVMe（Colab 约 15–45 秒），可选配 `gdrive:byorig/` 备用镜像；各项目资产独立隔离在 `gdrive:projects/<project>/` |

### 4 项 Pure-LBS 防塌陷变形设计

实时游戏引擎（Godot 4 / Unity / Unreal）默认采用**纯线性混合蒙皮（Pure-LBS，`Preserve Volume = False`、单顶点最多 4 根骨骼权重）**。许多在 Blender 里开启双四元数（`Preserve Volume = True`）看似正常的模型，导入引擎后一做 `>90°` 举臂或翻腕就会发生明显体积塌陷与扭转塌陷（俗称“拧麻花”）。`BYORig` 的人形双层骨架（`scripts/local/rig_biped_core.py`）通过 **4 项纯骨骼机械防塌陷设计**有效解决该问题，且在导出 glTF 2.0 时全部无损烘焙进纯 `DEF-*` 骨树：

| # | 防塌陷设计 | 解决的常见变形问题 | `rig_biped_core.py` 中的实现方式 |
|---|---|---|---|
| **1** | **轴对齐锁骨自动联动**（`MCH-clavicle_auto` → `DEF-clavicle.L/R`） | 手臂高举过头（`>90°`）时锁骨静止不动，导致肩峰/斜方肌严重挤压凹陷 | 在世界空间无环读取 `MCH-arm_dir`，按人体肩肱节律自动跟随抬升 `36%`，并在局部空间施加解剖学限位（`0°` 轴向滚转、`-6°..+42°` 上抬、抱胸前伸），同时保留 `CTRL-clavicle` 供动画师随时微调 |
| **2** | **上臂反向扭转隔离**（`DEF-upper_arm_twist.01.L/R`） | 肱骨轴向旋转时，肩部三角肌与袖口随手臂一起拧成麻花 | 直接挂在 `DEF-clavicle` 下（彻底绕开 `DEF-upper_arm` 自身滚转），通过 `COPY_LOCATION`（跟随上臂根部）+ `DAMPED_TRACK (+Y)` 指向 `DEF-forearm`，实现 **100% 跟随摆动、0% 肩部扭转** |
| **3** | **前臂双段 `Swing & Y Twist` 驱动**（`DEF-forearm_twist.01 / .02`） | 手腕旋前/旋后（`±90°`）时在 Pure-LBS 下手腕塌瘪，或出现欧拉角万向节锁（Gimbal Lock）跳变 | 将 `DEF-forearm` 锁定为 **1-DOF 纯铰链肘关节（`0.0°` 轴向扭转）**；通过免万向节锁的四元数 `SWING_TWIST_Y` 驱动器读取 `DEF-hand` 局部 Y 轴旋转，将扭转平滑分摊给 `.01`（`45%`）与 `.02`（`85%`），在 `±90°` 翻腕时精确分摊 `±40.5° / ±76.5°` |
| **4** | **局部体积维持辅助骨**（`DEF-shoulder_helper` & `DEF-elbow_helper`） | `150°` 举臂时三角肌中段塌陷；`135°` 极限屈肘时鹰嘴（肘尖）在 LBS 下变扁平 | **4A（肩部中点平分骨）**：以 `50%` 权重平分 `DEF-clavicle` 与 `DEF-upper_arm_twist.01` 的夹角（将相邻骨骼最大 LBS 折角从 `~70°` 减半至 `~34°`），并在高于 T-Pose 举臂时按需触发 `+1.2 cm` 径向体积补偿。<br>**4B（肘尖辅助推骨）**：随屈肘进入 `60°..135°` 沿肘尖后外侧法线平滑外推最高 `+1.5 cm`，维持关节轮廓不塌陷 |

---

## 定量门禁数据（实测结果）

基于真实生产资产（`人形武者` + `长棍道具`、`四足猛虎`）的实测门禁指标：

| 资产与门禁 | 指标项 | 实测数据 | 工程意义 |
|---|---|---:|---|
| **人形武者 · Gate-1** | 四视图头顶 / 脚底高度离散度 | **`0.29%` / `0.14%`** | `< 1.0%`，多视角比例严格一致 |
| **人形武者 · Gate-1** | 正面 A-Pose 双臂外展角（左 / 右） | **`32.6°` / `32.4°`**（`14/19` 清晰 3 段切片） | 左右高度对称，避免腋下粘连 |
| **人形武者 · Gate-2** | 原始 3D 身体网格（`Pixal3D + TRELLIS.2`） | **`119,994` 三角面 · `1.04 × 0.33 × 1.80 m`** | `z = 1.12 m` 处实测 3D 腋下间隙 `10.78 / 10.64 cm` |
| **人形武者 · Gate-2** | 模块化服装高模（上衣 / 腰带 / 护腕） | **`80.0K / 40.0K / 40.0K` 三角面** | 独立高模烘焙源，无相互穿模干扰 |
| **人形武者 · Gate-3A（ROM）** | `150°` 举臂对称性与肩部辅助外推（`f029`） | **`37.38° / 37.38°` 锁骨 · `0.00 cm` 高度差 · `+1.05 cm` 外推** | 左右严格对称（`0.00°` 偏差），Pure-LBS 下肩部不塌陷 |
| **人形武者 · Gate-3A（ROM）** | `135°` 屈肘与 `±90°` 前臂扭转（`f090/f105/f120`） | **`0.00°` 肘扭转 · `+1.38 cm` 肘外推 · `±40.5° / ±76.5°`** | 精确 `45% / 85%` `SWING_TWIST_Y` 分配，`Preserve Volume = False`，`<= 4` 权重 |
| **人形武者 · Gate-3B（glTF）** | 导出 `character_model.glb` 契约校验 | **`64` 纯 `DEF-*` 骨 · `10` 网格 · `0` 动画** | `DEF-weapon_root -> DEF-spine.001`，Godot Pure-LBS 1:1 还原 |
| **长棍（道具）· Gate-3B** | 导出 `weapon_staff.glb` 契约校验 | **`2.144 × 0.050 m`（Blender 统计 `1,008` 面）** | 标准化 Ø `3.8 cm` 握持区，独立 `BoneAttachment3D` 武器 |
| **四足猛虎 · Gate-3B** | 导出 `quadruped_model.glb`（`--allow-animations`） | **`52` 骨骼 · `3` 网格 · `7` 动画** | 完整四足脊柱、四肢、独立下颌与多节尾骨 |

---

## 快速开始

> **关于模型权重与第三方许可**：本仓库不含任何 AI 模型权重或私有角色 `.blend` 文件。环境与权重配置请参考 **[docs/MODEL_DOWNLOADS.md](docs/MODEL_DOWNLOADS.md)**——默认的 `Pixal3D + TRELLIS.2 + BiRefNet` 权重在运行时直接经 HuggingFace Xet 拉取到本地 NVMe（也可按需在 `gdrive:byorig/01_models/` 放一份备用镜像），或切换为 **Hunyuan3D** / **Tripo** 等其他 3D 生成器。第三方模型与工具的开源协议汇总见 **[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md)**。

### 0. 安装环境（`uv` + Blender 5.2 LTS）

若尚未安装 [`uv`](https://docs.astral.sh/uv/)，先安装 `uv`，再克隆仓库并同步依赖（本地与 Colab 命令一致，Colab 默认无需挂载 Google Drive）：

```bash
git clone https://github.com/aigengame/BYORig.git
cd BYORig

# 核心 CPU 环境（Stage 2 视图切分 + Stage 5 Gate-3B 二进制校验）
uv sync

# 若需执行 Stage 3（ComfyUI 多视角 3D 生成与 Drive 模型缓存），追加 GPU 依赖
uv sync --extra gpu

# 可选：运行代码检查、仓库规范检查与单元测试（支持 Linux / macOS / Windows）
uv sync --extra dev
uv run --no-sync ruff check .
uv run --no-sync python scripts/ci/check_repo_hygiene.py
uv run --no-sync pytest -v

# 可选：运行无头 Blender 5.2 LTS 端到端集成测试（需将 Blender 5.2+ 加入 PATH 或设置 BLENDER_BIN）
BYORIG_RUN_BLENDER_TESTS=1 uv run --no-sync pytest -v tests/test_blender_integration.py
# Windows PowerShell:
# $env:BYORIG_RUN_BLENDER_TESTS="1"; uv run --no-sync pytest -v tests/test_blender_integration.py
```

本地或 Colab 执行 Stage 3 质检、Stage 4 重拓扑烘焙与 Stage 5 绑骨时，需准备 **Blender 5.2 LTS+**（已实测 `5.2.1 LTS`）。

### 1. Stage 1 — 使用 ImageGen 生成转面图 / 拆解图

在进入 3D 重建前，先用生图工具生成规范的 2D 正交设定图（完整中英 Prompt 模板与验收清单见 [`docs/IMAGEGEN_GUIDE.md`](docs/IMAGEGEN_GUIDE.md)）：

- **去光照 / 无阴影平坦漫反射（必须）**：显式要求 *“无投影、无强高光、无轮廓逆光、均匀平坦棚拍漫反射光、纯中性灰背景”*，防止暗部阴影永久烘焙进 PBR Albedo。
- **人形角色（四视图转面图）**：左右对称、跨视角头顶与脚底水平对齐（目标误差 `< 1%`）；采用 **35°–45° 自然 A-Pose** 并确保腋下有清晰背景留白（避免 3D 生成时手臂与躯干粘连）；手肘向后微屈 `5°–10°`、前臂中立大拇指朝前、手指自然分开；**紧身素体与宽松服装（上衣/腰带/护甲/护腕）分图生成**。
- **四足猛兽与非人形生物（四视图转面图）**：自然四足站姿，确保四肢间有明显空隙不互相遮挡；**尾巴水平向后伸直**（切勿贴紧后腿或蜷曲在身侧导致网格粘连）；若需张嘴/咬合动画，可额外生成一张头部/下颌特写参考图。
- **武器、服装与道具（正交拆解图）**：沿主轴笔直摆放、**无手部握持**、标注文字切勿压在轮廓上；双手长柄武器预留标准化圆柱握持区（如 `Ø 3.8 cm`），以便对齐下游 `BYOMocap` 握持手势库。

### 2. Stage 2 — 多视图切分与 Gate-1 质检
```bash
# 人形角色四视图（输出 body_apose_*.png，直接匹配 biped_character.example.json）
uv run --no-sync python scripts/local/prepare_views.py \
  --sheet showcase/humanoid/warrior_4view_input.png \
  --out-dir outputs/views \
  --prefix body_apose \
  --views front,left,back,right \
  --asset-role body

# 非人形四足生物或道具拆解图
uv run --no-sync python scripts/local/prepare_views.py \
  --sheet path/to/creature_or_prop_sheet.png \
  --out-dir outputs/views \
  --prefix tiger \
  --views front,left,back,right \
  --asset-role creature   # 或 prop | garment
```

### 3. Stage 3 — 多视角 3D 生成与 Gate-2 质检
```bash
# 默认最快路径（Colab GPU 推荐）：运行时经 HuggingFace Xet 直接拉取权重到本地 NVMe，无需预先挂载 Drive
uv run --no-sync python scripts/colab/run_multiview_3d.py \
  --manifest configs/manifests/biped_character.example.json \
  --job-filter raw_hero_body_apose \
  --input-dir outputs/views \
  --out-dir outputs/stage3 \
  --comfy-dir /path/to/ComfyUI \
  --comfy-python /path/to/comfyui-venv/bin/python

# （可选）一次性将权重同步备份到 Google Drive（gdrive:byorig/01_models/），供离线备用或存放私有权重
uv run --no-sync python scripts/colab/cache_models_to_drive.py \
  --drive-remote gdrive:byorig --rclone-conf /content/.rclone.conf --precision both

# 本地 Blender 5.2 执行 Gate-2 几何指标与多视图 EEVEE 渲染质检（清单模式按每个任务必填的 `target_height_m` 归一化）
blender -b --factory-startup --python-exit-code 1 --python scripts/local/audit_raw_glbs.py -- \
  --manifest configs/manifests/biped_character.example.json \
  --job-filter raw_hero_body_apose \
  --raw-dir outputs/stage3/raw \
  --out-dir outputs/stage3/qc

# 或对单个原始 .glb 独立质检（`--glb` 模式下必须显式传入 `--target-height`，且与 `--manifest` 互斥）
blender -b --factory-startup --python-exit-code 1 --python scripts/local/audit_raw_glbs.py -- \
  --glb outputs/stage3/raw/raw_prop.glb --asset-role prop --target-height 0.50 \
  --out-dir outputs/stage3/qc
```

### 4. Stage 4 & 5 — 基础低模、重拓扑/UV/烘焙/ORM、着装贴合、部位拼接、Gate-2B 拓扑门禁、双层绑骨与 Gate-3A/3B 门禁
> 说明：重拓扑与 Cycles 烘焙（`scripts/local/retopo_bake_core.py`）以及蒙皮归一化/glTF 导出（`scripts/local/rig_contract.py`）作为可复用的 Blender Python 核心库，由具体项目的资产组装脚本调用，将 `outputs/stage3/raw/*.glb` 组装为 `outputs/assembled.blend` 并导出 `outputs/character_model.glb` / `outputs/weapon_staff.glb`。以下为可直接运行的 Stage 4–5 CLI 示例：

```bash
# Stage 4A（参数化 100% 纯四边面人形、精细关节手部或四足基础低模 + 可选高模 Shrinkwrap）
blender -b --factory-startup --python-exit-code 1 --python scripts/local/build_biped_cage.py -- \
  --rig-spec configs/landmarks/biped_humanoid.example.json \
  --high-poly outputs/stage3/raw/raw_hero_body_apose.glb \
  --out outputs/retopo_body.blend

# 可选模块化 5 指精细手部基础网格（精确 16 顶点开放腕口，匹配 build_biped_cage --open-wrist 一键焊接）
blender -b --factory-startup --python-exit-code 1 --python scripts/local/build_hand_cage.py -- \
  --rig-spec configs/landmarks/biped_humanoid.example.json \
  --side both --wrist-mode open --out outputs/retopo_hands.blend

blender -b --factory-startup --python-exit-code 1 --python scripts/local/build_quadruped_cage.py -- \
  --rig-spec configs/landmarks/quadruped_feline.example.json \
  --out outputs/retopo_quadruped.blend

# Stage 4B（独立 UV 展平、UV 质量检查与单件 Cycles PBR 重烘焙）
blender -b --factory-startup --python-exit-code 1 --python scripts/local/unwrap_uv.py -- \
  --in outputs/assembled.blend --out outputs/unwrapped.blend \
  --method smart --margin 0.008 --json-out outputs/uv_audit.json

# 或只检查已有手工 UV 不改写（配合烘焙时传 --no-reunwrap / reunwrap=False 保留手工 UV）
blender -b --factory-startup --python-exit-code 1 --python scripts/local/unwrap_uv.py -- \
  --in outputs/unwrapped.blend --audit-only --min-coverage-pct 30 --max-coverage-pct 100.5

# 单件高模→低模 Cycles EMIT PBR + ORM 重烘焙（通过 --no-reunwrap 保留已有手工/独立展平 UV；
# 可选传 --bake-profile configs/bake_profiles/default.example.json 配置 color_gain / roughness_range / samples / keep_materials）
blender -b --factory-startup --python-exit-code 1 --python scripts/local/retopo_bake_core.py -- \
  --blend-in outputs/unwrapped.blend --high Raw_High --low Retopo_Low \
  --tex-prefix asset_part --tex-dir outputs/textures --res 2048 --no-reunwrap \
  --bake-profile configs/bake_profiles/default.example.json \
  --blend-out outputs/baked.blend

# Stage 4C（独立 PBR ORM 通道打包 — 纯 Python，glTF 2.0 标准 R=AO / G=Roughness / B=Metallic）
uv run --no-sync python scripts/local/pack_pbr_orm.py \
  --ao textures/asset_ao.png \
  --roughness textures/asset_roughness.png \
  --metallic textures/asset_metallic.png \
  --out textures/asset_orm.png

# Stage 4D（可选着装 Shrinkwrap 与防穿模外表面净空贴合）
blender -b --factory-startup --python-exit-code 1 --python scripts/local/fit_garment.py -- \
  --blend-in outputs/assembled.blend --blend-out outputs/fitted.blend \
  --garment Character_Tunic --target Character_Body \
  --mode outside-clearance --offset-m 0.005 --sync-weights

# Stage 4E（水密性、流形与关节拓扑门禁 — 闭合素体传 --rig-spec --strict-joints，开口服装用 --max-boundary-loops）
blender -b --factory-startup --python-exit-code 1 --python scripts/local/audit_topology.py -- \
  --in outputs/retopo_body.blend --expect-watertight \
  --rig-spec configs/landmarks/biped_humanoid.example.json --strict-joints

# Stage 4F（可选精细部位拼接 — 支持 tuck-core / tuck-stub / weld / sync-weights，传 --detail-blend 可跨 .blend 导入合并）
blender -b --factory-startup --python-exit-code 1 --python scripts/local/splice_parts.py -- \
  --blend-in outputs/assembled.blend --blend-out outputs/spliced.blend \
  --mode tuck-core --base Character_Body --detail Character_Head --cavity-center 0,0,1.65

# Stage 5 — 在组装好的 .blend 上按 RigSpec 生成 64 骨纯 DEF-* + CTRL/MCH 双层人形骨架，
# 按 SkinningStrategy（auto_heat / surface_transfer / rigid_bone 或 --plugin）蒙皮、执行 Gate-3A ROM、
# 动态发射完整 RigProfile 并导出解耦 character_model.glb
blender -b --factory-startup --python-exit-code 1 --python scripts/local/rig_biped_core.py -- \
  --blend-in outputs/assembled.blend \
  --rig-spec configs/landmarks/biped_humanoid.example.json \
  --skinning auto_heat \
  --blend-out outputs/hero_rigged.blend \
  --glb-out outputs/character_model.glb \
  --profile-out outputs/hero_rig_profile.json \
  --rom-test \
  --rom-metrics-out outputs/gate3a_rom_metrics.json

# 或直接对已有蒙皮人形 .blend 独立执行 Gate-3A ROM 门禁校验（可选无损刷新 RigProfile）
blender -b --factory-startup --python-exit-code 1 --python scripts/local/rig_biped_core.py -- \
  --blend-in outputs/hero_rigged.blend \
  --rig-profile outputs/hero_rig_profile.json \
  --audit-rom-only \
  --profile-out outputs/hero_rig_profile.json \
  --rom-metrics-out outputs/gate3a_rom_metrics.json

# Stage 5（四足模板）— 生成 Hybrid Rigify + 纯 DEF-* 四足骨架、自动 Pure-LBS 蒙皮、
# 执行 120 帧四足 Gate-3A ROM 门禁、动态发射 RigProfile 并导出游戏级 .glb
blender -b --factory-startup --python-exit-code 1 --python scripts/local/rig_quadruped_core.py -- \
  --blend-in outputs/retopo_quadruped.blend \
  --rig-spec configs/landmarks/quadruped_feline.example.json \
  --blend-out outputs/quadruped_rigged.blend \
  --glb-out outputs/quadruped_model.glb \
  --bundle-animations \
  --profile-out outputs/quadruped_rig_profile.json \
  --rom-test \
  --rom-metrics-out outputs/gate3a_quadruped_rom.json

# Gate-3B 无外部依赖二进制 glTF 2.0 门禁校验（直接读取 RigProfile 派生 Pure-DEF/WeaponSocket/轨道/±10% 道具尺寸/Pure-LBS 契约）
uv run --no-sync python scripts/local/verify_glbs.py \
  --rig-profile outputs/hero_rig_profile.json \
  --model outputs/character_model.glb \
  --prop outputs/weapon_staff.glb \
  --require-tangents
```

### 5. 下游复用契约、通用语言词表（`CONTEXT.md`）与对接 `BYOMocap` / Godot 4

**BYORig** 是无状态、项目无关的上游资产管线，全部领域术语与门禁定义均以根目录 **[`CONTEXT.md`](CONTEXT.md)** 为唯一事实来源（SSOT）。下游游戏仓库通过与 **[BYOMocap](https://github.com/aigengame/BYOMocap)** 对称的**三层复用模型**接入：

1. **Tier 1 — 声明式 CLI 与契约文件（默认推荐）**：下游项目仅维护纯 JSON 数据，并将 BYORig CLI 作为无状态构建步骤调用（零硬编码资产实例尺寸）。输入契约覆盖 `AssetManifest`（每条任务显式声明 `target_height_m`）、`BakeProfile` 与 `RigSpec`（持械角色显式声明 `weapon_spec` 几何/`rail_bounds_y`，可选覆盖 `rig_mechanics` 形变策略）。所有契约均由零外部依赖的纯标准库冻结 `@dataclass` 模块 [`scripts/local/contract_schemas.py`](scripts/local/contract_schemas.py) 统一作为唯一事实来源，并在 `configs/{manifests,bake_profiles,landmarks}/*.example.json` 中显式给出全部默认值。Stage 5 自动发射完整 `RigProfile`（含 `root_ctrl`、`def_bones`〔17 键人形或动态四足〕、`ctrl_bones`〔22 键规范人形或动态四足〕、仅人形发射的 `ctrl_prefixes` 与可选 `clavicle_auto_bones`、含已解析 `rail_bounds_y` 的 `weapon_spec`、`engine_contract`，以及 `RigSpec` 声明时的可选 `export_names`）。`verify_glbs.py --rig-profile` 与 BYOMocap 均直接消费该文件，无需手工维护副本。
2. **Tier 2 — Stage 5 策略插件（`--plugin <module.py>`）**：无需修改 BYORig 源码，导出 `register(registry)` 即可注入自定义 `SkinningStrategy` 或 `Gate3AContract`：
   ```python
   import rig_contract as rc

   def my_plate_armor_skinning(arm, meshes, spec, ctx):
       return rc.skin_rigid_bone(arm, meshes, spec, {"bone": "DEF-spine.002", **ctx})

   def register(registry: rc.RigRegistry) -> None:
       registry.register_skinning_strategy("mygame:plate_armor", my_plate_armor_skinning)
       registry.register_gate3a_contract("mygame:giant_biped", {"preset": "biped", "max_clavicle_asym_deg": 0.5})
   ```
   通过 CLI 参数 `--plugin path/to/my_rig_plugin.py --skinning mygame:plate_armor --gate3a-contract mygame:giant_biped` 直接启用。
3. **Tier 3 — Blender 原语 SDK**：遇到复杂多层服装装配或非标异形拓扑时，下游脚本直接 `import` BYORig 具 RAII 场景复原能力的 Blender 原语库（`retopo_bake_core.py`、`splice_parts.py`、`unwrap_uv.py`、`rig_contract.py`），将项目装配编排留在下游仓库内。

随后将 `outputs/hero_rigged.blend` 与自动发射的 `outputs/hero_rig_profile.json` 直接送入 **[BYOMocap](https://github.com/aigengame/BYOMocap)**：

```bash
# 纯动作库导出：
blender -b --factory-startup --python-exit-code 1 --python /path/to/BYOMocap/scripts/local/retarget_coupled_ik.py -- \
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
