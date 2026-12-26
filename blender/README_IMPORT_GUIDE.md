# Blender → Transport Fever 3 (`ModelEditor.exe`) 导出与导入指引

本文档记录本仓库 Blender 5.3.1 程序化资产管线的导出标准，以及基于本机 **Transport Fever 3** `ModelEditor.exe` 与 `FbxImportPlugin.dll` 核验后的转换注意事项。

## 1. 本机工具路径与插件核验事实

- **Blender**：`C:\Program Files\Blender Foundation\Blender 5.3\blender.exe`（5.3.1）
- **TF3 ModelEditor 启动脚本**：`D:\SteamLibrary\steamapps\common\Transport Fever 3\ModelEditor.bat`
  - 实际启动命令：
    ```bat
    set PATH=model_editor\plugins;%PATH%
    model_editor\ModelEditor.exe
    ```
- **已核验插件目录**：`D:\SteamLibrary\steamapps\common\Transport Fever 3\model_editor\plugins\`
  - `FbxImportPlugin.dll`（3,384,600 bytes）— FBX 导入与转换插件
  - `libfbxsdk.dll`（8,000,288 bytes）— Autodesk FBX SDK 运行库
  - `SpeedTreeConvPlugin.dll`（1,688,856 bytes）— 植被转换插件
- **从 `FbxImportPlugin.dll` 核验的关键约束**：
  1. **文件名必须以 `lod0.fbx` 结尾**：插件提示字符串为 `Select a file ending with '...lod0.fbx'`。本仓库导出时生成 `drone_hub.fbx`、`drone_dropoff.fbx`、`drone_pad_module.fbx`、`delivery_drone.fbx` 作为中间标准资产；**导入 ModelEditor 前请复制/重命名为 `*_lod0.fbx`**（如 `drone_hub_lod0.fbx`）。
  2. **内置材质映射**：插件识别 `PHYSICAL`（对应 `rendering/physical_nrml_map_cblend_dirt.mat`）与 `PHYS_TRANSPARENT`（对应 `rendering/phys_transparent_nrml_map_cblend_dirt.mat`）。
  3. **贴图通道与占位资源**：插件引用 `map_metal_gloss_ao`、`map_cblend_dirt_rust`、`default_ao.dds`、`default_metal_gloss_ao.dds`、`default_normal_map.dds`、`default_map_id.dds`、`unknown_albedo_1k.dds`。
  4. **输出格式**：转换后产出 TF3 原生 `.mdl`、`.msh`、`.mtl` 与对应 LOD 层级（若提供多级 LOD，需满足 `visibleTo` 递增顺序）。
  5. **发光后缀参考**：插件内存在 `_emissive_ID_lod1` 等命名约定，用于自发光/灯光材质区分。

## 2. 一键重新生成建筑资产

```powershell
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --background --python "c:\workspace\code\TransportFever3Mod\blender\build_stations.py"
```

产出清单（位于 `blender/exports/`）：
| 资产 | 占地 / 尺寸对齐 | 文件 |
| --- | --- | --- |
| `drone_hub` | 38m × 32m 核心工业分拨基地（`-Y` 为道路侧，底面 `Z=0`） | `.blend`, `.fbx`, `.glb`, `_hero.png`, `_top.png` |
| `drone_dropoff` | 12m × 12m 紧凑城市卸货+维护点（`-Y` 为道路侧，底面 `Z=0`） | `.blend`, `.fbx`, `.glb`, `_hero.png`, `_top.png` |
| `drone_pad_module` | 16m × 16m 可扩展独立起降坪模块（`-Y` 为连接侧，底面 `Z=0`） | `.blend`, `.fbx`, `.glb`, `_hero.png` |
| 汇总图 | 1:1 比例同框风格核验 | `stations_overview.png` |

## 3. 坐标系、缩放与原点规范

- **单位**：Metric，1 Blender Unit = `1.0 m`，FBX 导出使用 `apply_unit_scale=True`、`apply_scale_options='FBX_SCALE_ALL'`、`use_mesh_modifiers=True`。
- **建筑资产朝向（Blender 场景）**：
  - `Z` 轴向上，地坪底部严格对齐 **`Z = 0.000`**（薄混凝土板厚 `0.06m ~ 0.08m`，防止与 TF3 `groundFace` 在 `Z=0` 处发生 Z-fighting 闪烁）。
  - `-Y` 轴朝向道路侧（与 `drone_dropoff.script.lua` 中 `snapPoint = (0, -7.5, 0)` 及 `drone_hub.script.lua` 中 `snapPoint = (0, -60, 0)` 保持一致）。
  - `D` 字停机标线在正顶视（`+Y` 朝上、`-Z` 向下看）时保持正向直立。
- **载具资产朝向**：机头朝 **`+X`**，起落架接地面 `Z = 0.000`。
- **FBX 轴向参数**：
  - 脚本默认导出 `axis_forward='-Z'`, `axis_up='Y'`（标准通用 DCC 交换预设，`.glb` 使用 `export_yup=True`）。
  - **在 `ModelEditor.exe` 导入预览中必须核验朝向**：若导入后出现绕 X 轴翻转 90°（变成侧躺），请在 Blender 重新导出 FBX 时切换为 `axis_forward='-Y'`, `axis_up='Z'`，或在 ModelEditor 导入选项中确认 Up Axis。

## 4. 节点层级与命名注意事项

- 所有节点均为纯 ASCII 小写 `snake_case`，无中文或空格：
  - `drone_hub_root` → `hub_apron`, `hub_landing_pad`, `hub_hangar`, `hub_cargo_staging`, `hub_infrastructure`
  - `drone_dropoff_root` → `dropoff_apron`, `dropoff_landing_pad`, `dropoff_parcel_locker`, `dropoff_maintenance_kiosk`, `dropoff_infrastructure`
  - `drone_pad_module_root` → `pad_mod_apron`, `pad_mod_circle`, `pad_mod_service_pedestal`, `pad_mod_infrastructure`
- 导出时仅包含 `EMPTY` 与 `MESH`，已剔除渲染用灯光、摄像机与 `_render_*` 背景板。
- **多网格与材质数量**：ModelEditor 按材质槽拆分子网格（draw call）。若后续上线追求极限性能，可在保留逻辑分组的前提下合并同材质静态部件，并生成简化版 `lod1`（隐去小螺栓/细栏杆/内部分格）。
- **建筑碰撞与动画节点**：
  - 建筑静态模型无需骨骼与叶子骨骼（`add_leaf_bones=False`）。
  - 无人机载具的独立旋翼节点（`rotor_*`）局部原点应位于电机转轴中心；独立货箱节点（`cargo_box_01`）用于后续 `.mdl` 的 `loadIndicator` 显隐控制。

## 5. 材质与贴图转换（Blender 5.3 Principled BSDF → TF3 `.mtl`）

- **Blender 5.3 API 说明**：`Material.use_nodes` 已标记弃用（将在 6.0 移除），脚本直接访问 `mat.node_tree`。高光/透射/清漆使用 5.x 新插槽名（`Specular IOR Level`、`Transmission Weight`、`Coat Weight`、`Emission Color`、`Emission Strength`）。
- **目前阶段为纯色/程序化 PBR 预览材质**：适合白模审阅、配色定稿与 FBX/GLB 几何检查。正式接入 TF3 游戏前，建议在 Blender 中将表面烘焙为标准贴图集并转换为 **DDS (BC1/BC3/BC7)** 或 TGA：
  1. **`map_albedo` (`*_albedo.dds`)**：sRGB 颜色贴图（不含光照阴影）；半透明雨棚玻璃放 `Alpha` 通道并选用 `PHYS_TRANSPARENT`。
  2. **`map_metal_gloss_ao` (`*_mga.dds`)**：线性空间通道打包：
     - **R** = Metallic（金属度）
     - **G** = Glossiness（光滑度 = `1.0 - Roughness`！**注意与 Blender Roughness 相反**）
     - **B** = Ambient Occlusion（环境光遮蔽，默认白 `1.0`）
  3. **`map_normal` (`*_normal.dds`)**：切线空间法线贴图（注意核验 Y/Green 通道方向是否与 TF3 着色器一致）。
  4. **自发光灯带/导引环**：如 `mat_cyan_emissive`、`mat_amber_emissive`、`mat_lamp_white`，在 TF3 `.mtl` 中配置自发光材质或独立发光子网格（避免整栋建筑一起发光）。

## 6. ModelEditor 导入检查清单

1. 复制 `blender/exports/<asset>.fbx` → `<staging>/<asset>_lod0.fbx`。
2. 双击 `D:\SteamLibrary\steamapps\common\Transport Fever 3\ModelEditor.bat` 启动编辑器。
3. 在导入菜单选择 `FbxImportPlugin`（`Import FBX`），选取 `*_lod0.fbx`。
4. 核验项：
   - 模型底面严格落在编辑器网格 `Z = 0` 上，无漂浮或下陷；
   - 尺寸与游戏坐标匹配（`drone_dropoff` 恰好 12m × 12m；`drone_pad_module` 16m × 16m；`drone_hub` 核心主体 38m × 32m）；
   - `-Y` 侧正确朝向道路（停机坪 `D` 字母正向无镜像）；
   - 法线朝外无黑面/破面，玻璃雨棚无背面消失；
   - 材质已关联到 `.mtl`，且无缺失贴图报错（粉色/棋盘格占位）。
5. 导出/保存到 Mod 目录（如 `drone_logistics_1/content/models/...`）后，在对应 `.script.lua` 中将占位模型 `id` 替换为新 `.mdl`，并在 `drone_logistics_1/_content.json` 中登记新增文件。

## 7. 与现有 Lua 脚本坐标的对接说明

- **`drone_dropoff`**：当前 `drone_dropoff.script.lua` 占地即为 `[-6, 6] × [-6, 6]`（12m × 12m），`snapPoint` 位于 `(0, -7.5, 0)`，与本资产**1:1 直接匹配**。若替换原占位模型，请把 `padLane` / `vehicleNode` Y 偏移从 `0.0` 微调到 `+1.05` 以精准对齐圆型起降坪中心。
- **`drone_hub`**：当前 `drone_hub.script.lua` 仍沿用原版 `heliport` 的 `100m × 107m` 地坪（`[-50, 49] × [-54, 53]`）。本资产 `drone_hub` 为紧凑核心分拨建筑（`38m × 32m`），正式替换时需同步收缩或调整 `groundFaces`、`laneLists`、机库出入节点以及扩展模块槽位（`drone_pad_module` 为 16m × 16m，适合排布在主机库周边扩建区）。
