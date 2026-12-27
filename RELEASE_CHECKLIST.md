# `v1.0.0` 发布验收清单与后续演进路线

## 一、 实机验收（`v1.0.0` 全部通过）

- [x] **Mod 加载与资源完整性**：`stdout.txt` 显示 `No resources are missing!`，零 Lua 错误、零断言、无闪退。
- [x] **核心闭环（物流中心 → 无人机 → 卸货点）**：无人机可购买出库、装载货物、飞抵卸货点垂直降落卸货并返航。
- [x] **超紧凑布局与防穿模**：`8m × 8m` 城市卸货点、`8m × 8m` 扩展坪（最多 16 个紧贴零缝插槽，合计最高 17 坪）、`asphalt_01.gtex` 抑制草丛穿模、`snapPoint` 避开 14m 道路路缘。
- [x] **5 款专属货仓派生机型与原生分组**：`通用型`（`loadSpeed = 4`）+ `厢式` / `料斗` / `液罐` / `平板`（`loadSpeed = 8`），商店折叠成单组展示，25 张 Blender 渲染 32-bit TGA 图标。
- [x] **平衡性与操控体验**：默认载货量 **`6`**（内部 `24`，1x/2x/4x = 6/12/24），极速 **`150 km/h`**，`maxThrust = 300,000`，`timeToFullThrust = 0.25s`，起降/机库/滑行限速 `100 / 80 / 60`，购置价 `60,000`，年维护费 `12,000`，噪音 `6`，污染 `0`，寿命 `50 年`，`tx = -1.60` 居中对齐 `D` 圆心。
- [x] **建筑菜单修正**：纯货运站 `pool.capacity = 0` / `terminal.capacity = 0`，不再误显示「乘客容量」。
- [x] **电池充换电视觉与原生动画**：空坪外圈与铜线圈均暗态待机（`0 EMISSIVE`），无人机机背 4 段 SoC 电池包 + 滑橇铜触点 + 舱门装卸事件触发的双层翠青色充电光环（`charge_ring_pad`），换电柜玻璃仓、机械臂、信标与机库快充电池墙均正常运作。
- [x] **自动化资产校验**：4 个 JSON 合法、`strings.json` 中英文 39 键对齐、`_content.json` `374/374` 精确 1:1、10 个 `.mdl` / 56 个 `.msh` / 72 个 `.mtl` / 16 个 `.ani` 全量通过（0 错误 / 0 警告）。

## 二、 打包发布项（`v1.0.0`）

发布包**仅包含 `drone_logistics_1/` 目录**（不含 `blender/`、`deploy.ps1`、`.git/`、`README.md`）：

- [x] `drone_logistics_1/mod.json`（`modId = "drone_logistics_1"`, `revision = 2`）
- [x] `drone_logistics_1/_content.json`（`374` 个文件与 `content/` 严格 1:1）
- [x] `drone_logistics_1/_metadata/modinfo.json`（署名 `reese1v1`，附 GitHub 仓库 URL）
- [x] `drone_logistics_1/_metadata/0.png`（封面图）
- [x] `drone_logistics_1/strings.json`（`en` / `zh_CN` 各 39 键）
- [x] 无 `.bak` / `.blend1` / 临时诊断脚本 / `studio_*` 残留
- [x] 打包生成 `drone_logistics_1_v1.0.0.zip` 并发布 GitHub Release `v1.0.0`

## 三、 后续演进建议（`v1.1+`）

1. **多机型演进**：轻型高速四旋翼（1985+）、当前中型六旋翼 Mk.I（1950/2000+）、重型八旋翼 Mk.II（2015+，更高载重与速度）。
2. **多级 LOD 与实机封面图**：补充 `lod1`/`lod2` 简模进一步优化远景性能；用高清实机夜景/昼景截图升级 `_metadata/0.png`。
3. **代码去重**：将 `drone_hub.script.lua` / `drone_dropoff.script.lua` 的 `CFG` 统一改为读取 `drone_config.lua`。
4. **重载存档时的单机悬浮观察**：若旧档热更新模型后个别在途载具出现异常悬浮，直接出售/删除该载具并重买即可恢复（记录于 Release 说明的已知事项）。
