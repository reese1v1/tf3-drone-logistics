# Stage 4 验收、打包发布清单与后续演进路线

## 一、 实机验收检查清单（v1.0 基线）

- [x] **Mod 加载与资源完整性**：`stdout.txt` 显示 `No resources are missing!`，无 Lua 语法/运行错误、无 `ModelData Verif` 断言、无闪退（已连续运行 22+ 分钟验证）。
- [x] **核心闭环（物流中心 → 无人机 → 卸货点）**：无人机可购买出库、装载货物、飞抵卸货点垂直降落卸货并返航。
- [x] **自定义原生 3D 模型接入**：
  - `delivery_drone.mdl`（8,392 tris，6 旋翼原地旋转动画、货箱条码标签、航行/信标/频闪灯）
  - `drone_hub_hangar.mdl` + `drone_hub_station.mdl`（紧凑 `38m × 32m`）
  - `drone_dropoff_pad.mdl` + `drone_dropoff_maint.mdl`（紧凑 `12m × 12m` 贴路）
  - `drone_pad_module.mdl`（`16m × 16m` 可扩展停机坪）
- [x] **城市卸货点功能**：贴路放置、只卸不装（`cargoLoad = false, cargoUnload = true`）、带小型维护池（`maintenancePool = 2`, 半径 `500m`, 不可购车）。
- [ ] **发布前快速回归抽查**（建议在准备对外发布前新开沙盒档顺手过一遍）：
  1. 切换 `mod.json` 3 个启动参数（`GOODS`/`UNIVERSAL`、`1x`/`2x`/`4x`、`1950`/`2000`/`1850`），核对 `stdout.txt` 日志与商店载重显示。
  2. 新建物流中心时依次试选 `1 / 2 / 4` 初始坪，并进入模块编辑模式装卸 6 个扩展插槽（`1000..1005`）。
  3. 近距离检查：无人机起降时 `TF3 CARGO 01` 标签方向是否正立、6 组旋翼是否正反旋转且停机可见、透明雨棚与自发光灯带亮度是否舒适、卸货点是否精确落在 `D` 圈中央。
  4. 确认卸货点面板显示维护能力且不弹出购车按钮。
  5. 检查 `stdout.txt` 无新增本 Mod 相关 `WARNING`/`ERROR`。

## 二、 打包发布清单（mod.io / Steam Workshop）

发布包**仅包含 `drone_logistics_1/` 目录**（不要打入 `blender/`、`deploy.ps1`、`.git/`、`README.md`）：

- [x] `drone_logistics_1/mod.json`（`modId = "drone_logistics_1"`, `revision = 2`, `defaultIndex` 0-based）
- [x] `drone_logistics_1/_content.json`（221 个文件，与 `content/` 严格 1:1）
- [x] `drone_logistics_1/_metadata/modinfo.json`（发布前建议将 `authors[0].name` 改为你的发布署名，并按需填写 `url`）
- [x] `drone_logistics_1/_metadata/0.png`（后续可用实机游戏截图替换升级封面图）
- [x] `drone_logistics_1/strings.json`（`en` / `zh_CN` 各 31 键严格对齐）
- [x] `drone_logistics_1/content/` 无 `.bak` / `.blend1` / 临时诊断脚本（如 `drone_diag.*`）或 `studio_*` 渲染背景残留
- [ ] 可选：在 TF3 游戏内 Mod 发布界面打包上传（或压缩 `drone_logistics_1/` 为 ZIP）。

## 三、 后续优化与扩展建议（按投入产出比排序）

1. **视觉与细节打磨**：
   - **动态货箱显隐（`loadIndicator`）**：给 `cargo_box_01` 绑定载重显隐，实现空载返航时不挂箱、满载出港时挂箱。
   - **烘焙法线/粗糙度与多级 LOD**：在 `blender/export_to_tf3.py` 补充 `lod1`/`lod2` 简模和烘焙贴图，进一步提升远景性能与近景质感。
   - **东侧扩展槽位滑行道优化**：当前 `1004/1005` 插槽直连 `taxiLane` 路径穿过主机库投影（无碰撞影响），可加 1 个绕行航点提升滑行视觉真实感。
   - **更换实机封面与商店图标**：用游戏内高清实机截图更新 `_metadata/0.png` 与 `delivery_drone_store.tga`。
2. **代码结构整理**：
   - `drone_pad.module.lua` 的 `previewIcon` 可选显式改为 `"drone_dropoff_preview@2x.tga"` 与原版 `air.zip` 完全对齐。
   - 将 `drone_hub.script.lua` / `drone_dropoff.script.lua` 重复的 `CFG` 统一改为读取 `drone_config.lua`。
3. **新玩法扩展**：
   - **多机型演进**：轻型快速四旋翼（1985+）、当前中型六旋翼 Mk.I（1950/2000+）、重型八旋翼货运机 Mk.II（2015+，更高载重与速度）。
   - **枢纽充换电视觉与动画**：在机库门前/起降坪边增加充电指示灯状态变化与旋转风向标/雷达动画。
   - **纯卸货点衍生款**：如“屋顶/广场小型无人柜”或“医疗/生鲜冷链专线无人机”。
