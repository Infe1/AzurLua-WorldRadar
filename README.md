# AzurLua-WorldRadar (`world.radar.beta`)

> [!WARNING]
> **重要免责声明 / IMPORTANT DISCLAIMER**
>
> **本项目仅用于学习、研究与技术交流，为非官方第三方开源模组及配套工具。使用风险由使用者自行承担。**
>
> 风险包括但不限于：**账号警告、限制或封禁；游戏崩溃、卡顿或无法启动；配置或文件损坏与丢失；模组冲突、游戏版本更新后失效，以及由此产生的其他损失。**
>
> 作者及维护者不保证项目的安全性、稳定性、兼容性或持续可用性；在适用法律允许的最大范围内，**不对上述后果及相关损失承担责任**。使用前请自行了解并遵守适用法律、游戏用户协议及平台规则，备份重要数据。
>
> **Educational and research purposes only. Unofficial project; use at your own risk. No warranty or liability to the fullest extent permitted by applicable law.** 完整条款见 [DISCLAIMER.md](DISCLAIMER.md)。

> [!NOTE]
> **当前版本：`v1.3.3`** — 完全独立运行，前置仅依赖 **AzurLua Mod Loader (`api=azlua1`)**。如需日服 / 多服双代理兼容加载器，见配套仓库 [AzurLua-JP-Pack](https://github.com/Infe1/AzurLua-JP-Pack)。

## 核心特性

- **完全独立运行**：单模组 ZIP 导入即用，无需外部地图工具；冷启动分帧初始化，不触发 AzurLuaHost 100ms 帧预算限制。
- **全图点位直读与精细筛选**：
  - **会刷新点位（默认开启）**：日常真宝箱（每日 04:00 刷新）、日常宝箱怪、随机珍贵(R4)/稀有/普通奇波蛋（支持 9 元素独立勾选）。
  - **一次性 / 固定点位（默认关闭）**：神圣/暗黑、金质、铁质/银质、木质永久宝箱，以及固定稀有/固定普通蛋独立分组，不混入默认日常路线。
- **内置大地图 + 小地图自动路线规划**：
  - 4 种路线目标模式，大地图与小地图双端连线，自动计算最近传送点与 3D HUD 引导。
- **可选配套工具 · ChestRunner（零改内存自动开箱 & 自动捡奇波蛋）**：
  - `world.radar.beta v1.3.3` 内置按需只读遥测 `telemetry.lua`（未启动 `ChestRunner` 时零开销），搭配 `ChestRunner.exe` 实现全自动跨图连跑：
    - **自动开日常真宝箱**：一键三图连跑（**新芽山谷 / 弗利斯城邦 / 夏露露村**），严格跳过宝箱怪、夏露露村每箱重传与楼梯精准步行、雷达二次确认防漏开，并**默认开启单轮自动补漏**。
    - **自动捡奇波蛋**：一键双图连跑（**新芽山谷 / 弗利斯城邦**），默认**跟随游戏内雷达勾选（所见即所捡）**，支持空中 2D 精确定位直按 `T` 快速落巢、自动关闭“获得！”弹窗、同窝多蛋智能续捡与默认单轮自动补漏。
    - **全地形洞窟、手工节点与防卡死导航**：内置三引擎洞口寻路、步行悬崖/桥面防坠保护、空中盘旋熔断（`ANTI-ORBIT`）、脱困平行绕墙（`SIDE-PASS`）、大地图防抢点与残留 UI 自动清理、热加载手工必经节点（`custom_waypoints.json`）与三层级坐骑自适应。
  - 全程零内存写入、不修改游戏数据、支持自动切换大地图、长距离自动就近传送、全局 `F8` 急停与防坐骑自动前进刹车。
  - 详细用法见 [chest_runner/使用说明.md](chest_runner/使用说明.md)（巡航坐骑建议把 **森彩灵蝶** 或 **怯影之翼** 放在轮盘 1 号位）。

## 下载与安装

前往本仓库 **Releases** 下载 `v1.3.3` 资产（建议核对 `SHA256SUMS.txt`）：

| 资产 | 说明 |
| --- | --- |
| `world.radar.beta-v1.3.3.zip` | 仅雷达模组本体（在 AzurLua Mod Manager 中直接导入启用） |
| `world.radar.beta_v1.3.3_ChestRunner.zip` | 完整整合包（含 `world.radar.beta-v1.3.3.zip` + `ChestRunner.exe` + `custom_waypoints.json` + `使用说明.md`） |
| `SHA256SUMS.txt` | 发布文件 SHA-256 校验值 |

1. 确保本地已安装可用的 **AzurLua Mod Loader**（支持 `api=azlua1`）。
2. 打开 **AzurLua Mod Manager**，点击 **导入 Lua 模组** 并选择 `world.radar.beta-v1.3.3.zip`，勾选启用。
3. 进入游戏大世界即生效，默认按 **`F6`** 显隐雷达（可在配置界面重绑）。
4. 如需使用自动开箱或自动捡奇波蛋，以管理员权限双击运行 `ChestRunner.exe` 按提示选择模式与区域即可。

## 自行打包（开发者）

- 打包雷达模组：`python scripts/package_release.py`
- 打包 `ChestRunner.exe`：在 `chest_runner/` 目录下运行 `pyinstaller ChestRunner.spec`

## 变更日志

见 [CHANGELOG.md](CHANGELOG.md)。
