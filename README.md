# Transport Fever 3 — Drone Logistics System Mod (`drone_logistics_1`)

A short-range, high-frequency electric cargo drone last-mile delivery Mod for **Transport Fever 3** (`Build 40464`, Steam AppID `3493540`).

## Current Status: Stage 3 Verified In-Game / Stage 4 Release-Ready
All four custom **Blender 5.3.1** 3D assets have been converted directly to native TF3 format (`.mdl` / `.msh` / `.msh.blob` / `.mtl` / `DXT1`/`DXT5` `.dds` / `.ani`) and **verified in-game with zero errors** (`stdout.txt`: `No resources are missing!`, 22+ min clean session).

### Included Components
- **Drone Logistics Hub** (`drone_hub.con.lua` / `drone_hub.script.lua`): Compact custom `38m × 32m` industrial hub (`models/drone_hub_hangar.mdl` + `models/drone_hub_station.mdl`), dual `subconstructions` combining an isolated drone depot (`filterTags = { "drone" }`) and cargo landing pads (`1 / 2 / 4` initial pad options, vanilla `heliport` 2-`laneList` topology).
  - **Modular Expansion Pads** (`drone_pad.module.lua` / `drone_pad_modules.script.lua`): 6 non-overlapping `16m × 16m` expansion slots (`1000..1005`, category `modules_landing`), each placing `models/drone_pad_module.mdl` with dedicated `PERSON/CARGO` transfer lane, `HELICOPTER` taxiway, and 2-`laneList` runway (`45,000` cost, `6,000`/yr maintenance).
- **Urban Drone Drop-off Point** (`drone_dropoff.con.lua` / `drone_dropoff.script.lua`): Compact `12m × 12m` roadside vertical landing pad (`models/drone_dropoff_pad.mdl` + `models/drone_dropoff_maint.mdl`, `snapPoint = STREET`, `padLane` centered at `y = +1.05`), verified unload-only (`cargoLoad = false, cargoUnload = true`).
  - **Drone Maintenance Pool**: Dual `subconstructions` adding a maintenance-only depot (`transportModes = { "HELICOPTER" }`, `filterTags = { "drone" }`, `maintenancePool = 2`, `catchmentArea.radius = 500m`, no `capacity`/`inNodes`/`outNodes` so drone purchasing stays disabled; `4,000`/yr maintenance).
- **Delivery Drone Mk.I** (`delivery_drone.mdl`): Custom `8,392 tris` hexacopter (`1.25×` visual scale, `19` materials, procedural carbon weave & `TF3 CARGO 01` label textures), 6 independently spinning rotors (`rotor_spin_cw.ani` / `rotor_spin_ccw.ani`, static `rotor_idle.ani` when parked), 4 nav/beacon/strobe lights, hidden skid wheel micro-meshes (`w1`/`w2_rgt`/`w2_lft`), `filterTags = { "drone" }`, purchase `180,000`, maintenance `15,000`, noise `8`, pollution `0`.
- **Mod Startup Parameters** (`mod.json` + `content/mod.script.lua`, `revision: 2`):
  - **Cargo Filter Mode**: `GOODS` only (16 urban/light cargos, default) / `UNIVERSAL` (all 36 cargos)
  - **Capacity Multiplier**: `1x` (`3` units) / `2x` (`6` units) / `4x` (`12` units)
  - **Availability Year**: `1950` (default) / `2000` / `1850`
- **Custom Icons & Localization**: Procedural cyan/slate `.tga` icons & previews, cover `_metadata/0.png`, root-level `strings.json` (`en` + `zh_CN`, 31 aligned keys).

## Asset Pipeline (`blender/`)
```powershell
# 1. Regenerate procedural .blend / .fbx / .glb / preview PNGs
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --background --python "blender/build_drone.py"
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --background --python "blender/build_stations.py"

# 2. Export native TF3 assets (.mdl / .msh / .msh.blob / .mtl / .dds / .ani) into drone_logistics_1/content/
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --background --python "blender/export_to_tf3.py"
# (Or pass --drone-only to re-export only the delivery drone.)
```

## Key TF3 Engine Findings
- Mod manifest uses `mod.json` + `_content.json` + `_metadata/modinfo.json` + root `strings.json` + `content/` (not TF2's `mod.lua` / `res/` / `strings.lua`).
- Construction `.con.lua` `params.defaultIndex` and `mod.json` `allModParams` runtime values are **1-based** (`mod.json` `defaultIndex` itself is **0-based**); cross-archive `require` requires the `::/` prefix.
- Every entry in `result.subconstructions` must contain non-empty geometry (`models`), otherwise TF3 rejects placement with `"Empty subconstruction"`.
- Cross-mode `PERSON/CARGO` and `HELICOPTER` lane endpoints must stay well separated (otherwise `TransportNetworkSystem` asserts `person0 == person1`).
- Custom `.mdl` files must use `version = 2` with `metadata` (`carrier = "AIR"`, `compartments`, `soundConfig`, `transformatorConfig`, `seatProvider` for aircraft; `metadata = {}` for static buildings).
- Helicopter `.mdl` `lods[1].node.name` must be `"RootNode"`, `config.fakeBogies` count must match `#lods`, and non-empty `config.axles`/`wheels` nodes must carry real `.msh` geometry (`vehicle_util::GetAircraftInfo` asserts `mi.bogies.size() == 2`).
- Keep vanilla `kaman_k_max` physics envelope (`timeToFullThrust = 3`, `weightEmpty = 2300`, `maxThrust = 80000`, unscaled `boundingInfo`/`collider`/`wheels`) to avoid `LANDING` runway deadlock.
- Depot taxiways must connect directly to pad `LANDING` node `0` using the vanilla `heliport` 2-`laneList` pattern (`l1` + `l2`) to avoid `AppendUntilEndOfStation` assertion (`0 < 1`).
- Internal cargo capacity `12` displays as `3` units in TF3 UI (`4:1` ratio).

## Deployment (Windows)
```powershell
.\deploy.ps1
```
Dynamically locates Steam userdata `3493540\local\staging_area\drone_logistics_1` via the Windows registry, validates all JSON manifests, and mirrors `drone_logistics_1/`.

See [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md) for the Stage 4 QA, packaging, and future roadmap checklist.

## Roadmap
- **Stage 1** ✅ Minimal working closed loop (verified in-game)
- **Stage 2** ✅ Mod startup params, economic balance, custom `.tga` icons, hub expansion slots (6), drop-off maintenance pool (`maintenancePool = 2`)
- **Stage 3** ✅ Blender 5.3.1 procedural 3D assets converted natively to TF3 `.mdl`/`.msh`/`.mtl`/`.dds`/`.ani` & verified in-game
- **Stage 4** ✅ Release & packaging checklist ready ([RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md))
