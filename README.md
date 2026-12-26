# Transport Fever 3 — Drone Logistics System Mod (`drone_logistics_1`)

A short-range, high-frequency electric cargo drone last-mile delivery Mod for **Transport Fever 3** (`Build 40464`, Steam AppID `3493540`).

## Current Status: Stage 2.5 / Stage 3 Assets Ready (Awaiting In-Game Check & ModelEditor Import)
- **Drone Logistics Hub** (`drone_hub.con.lua` / `drone_hub.script.lua`): Dual `subconstructions` combining a drone depot (`filterTags = { "drone" }`) and cargo landing pads (`1 / 2 / 4` initial pad options, isolated lanes per pad, aligned pad markers).
  - **Modular Expansion Pads** (`drone_pad.module.lua` / `drone_pad_modules.script.lua`): 6 non-overlapping expansion slots (`1000..1005`, `16m × 16m`, category `modules_landing`), each adding a dedicated `PERSON/CARGO` transfer lane, `HELICOPTER` taxiway, continuous single-`laneList` landing/takeoff runway, and pad/cargo placeholder models (`45,000` cost, `6,000`/yr maintenance).
- **Urban Drone Drop-off Point** (`drone_dropoff.con.lua` / `drone_dropoff.script.lua`): Compact `12m × 12m` roadside vertical landing pad (`snapPoint = STREET`), single continuous landing/takeoff `laneList`, verified unload-only (`cargoLoad = false, cargoUnload = true`).
  - **Drone Maintenance Pool**: Dual `subconstructions` adding a maintenance-only depot (`transportModes = { "HELICOPTER" }`, `filterTags = { "drone" }`, `maintenancePool = 2`, `catchmentArea.radius = 500m`, no `capacity`/`inNodes`/`outNodes` so drone purchasing stays disabled; `4,000`/yr maintenance).
- **Delivery Drone Mk.I** (`delivery_drone.mdl`): `0.38x` scaled placeholder electric cargo drone referencing vanilla `kaman_k_max` meshes/animations with zero binary duplication, `filterTags = { "drone" }`, fixed low purchase/maintenance costs (`180,000` / `15,000`), low noise (`8`), zero pollution (`0`).
- **Mod Startup Parameters** (`mod.json` + `content/mod.script.lua`):
  - **Cargo Filter Mode**: `GOODS` only (16 urban/light cargos, default) / `UNIVERSAL` (all 36 cargos)
  - **Capacity Multiplier**: `1x` (`3` units) / `2x` (`6` units) / `4x` (`12` units)
  - **Availability Year**: `1950` (default) / `2000` / `1850`
- **Custom Icons & Localization**: Procedural cyan/slate `.tga` icons & previews, upgraded cover `_metadata/0.png`, root-level `strings.json` (`en` + `zh_CN`, 31 aligned keys).
- **Blender 5.3.1 Procedural 3D Pipeline** (`blender/`):
  - `blender/build_drone.py`: **Delivery Drone Mk.I** hexacopter (`3.502 × 4.069 × 1.096 m`, `8,356 tris`, `Z=0` skids, conformal trim strips, detached `rotor_1..6` with axle-centered origins, detachable `cargo_box_01`, 4 nav/strobe light nodes, procedural carbon weave & cargo label textures).
  - `blender/build_stations.py`: **Hub** (`38 × 32 × 11.84 m`, `15,280 tris`), **Drop-off** (`12 × 12 × 4.73 m`, `6,372 tris`), and **Pad Module** (`16 × 16 × 6.75 m`, `5,096 tris`), all grounded at `Z=0` with `-Y` street side and unified slate/concrete/cyan/amber styling.
  - `blender/exports/`: `.blend`, `.fbx`, `.glb`, textures, and rendered preview PNGs for review.
  - `blender/README_IMPORT_GUIDE.md`: Verified `ModelEditor.exe` / `FbxImportPlugin.dll` conversion guide (`*_lod0.fbx` naming, `PHYSICAL` materials, `map_metal_gloss_ao` channel mapping, and script coordinate alignment).

## Key TF3 Engine Findings
- Mod manifest uses `mod.json` + `_content.json` + `_metadata/modinfo.json` + root `strings.json` + `content/` (not TF2's `mod.lua` / `res/` / `strings.lua`).
- Construction `.con.lua` `params.defaultIndex` and `mod.json` `allModParams` runtime values are **1-based** (`mod.json` `defaultIndex` itself is **0-based**); cross-archive `require` requires the `::/` prefix.
- Keep vanilla helicopter physics envelope (`timeToFullThrust = 3`, `weightEmpty = 2300`, `maxThrust = 80000`, unscaled `boundingInfo`/`collider`/`wheels`) to avoid `LANDING` runway deadlock (`state=1, loadState=0, resLD=true, pathIdx=2`).
- Internal cargo capacity `12` displays as `3` units in TF3 UI (`4:1` ratio).

## Deployment (Windows)
```powershell
.\deploy.ps1
```
Automatically locates Steam userdata `3493540\local\staging_area\drone_logistics_1` via the Windows registry, validates all JSON manifests, and mirrors the mod folder.

## Roadmap
- **Stage 1** ✅ Minimal working closed loop (verified in-game, including compact `12m × 12m` unload-only drop-off)
- **Stage 2** ✅ Mod startup parameters, economic balance, hub pad alignment, custom `.tga` icons, modular hub expansion pads (6 slots), and drop-off maintenance pool (`maintenancePool = 2`)
- **Stage 3** 🔄 Procedural Blender 5.3.1 (`bpy`) 3D models, `.fbx`/`.glb` exports, preview renders & import guide complete; awaiting TF3 `ModelEditor` FBX import & in-game asset swap
- **Stage 4** ⏳ Integration test checklist & packaging
