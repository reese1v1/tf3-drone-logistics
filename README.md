# Transport Fever 3 — Drone Logistics System Mod (`drone_logistics_1`)

A short-range, high-frequency electric cargo drone last-mile delivery Mod for **Transport Fever 3** (`Build 40464`, Steam AppID `3493540`).

## Current Status: `v1.2.0` Ready for Release (Verified In-Game)
All custom **Blender 5.3.1** 3D assets are exported directly to native TF3 format (`.mdl` / `.msh` / `.msh.blob` / `.mtl` / `DXT1`/`DXT5`/`BC5` `.dds` / `.ani`) and verified in-game (`stdout.txt`: `No resources are missing!`, `7 languages` loaded, zero mod errors, `408` synced files in `_content.json`).

### Key Features (`v1.2.0`)
- **Drone Logistics Hub** (`drone_hub.con.lua` / `drone_hub.script.lua`): Custom `38m × 32m` industrial hub (`models/drone_hub_hangar.mdl` + `models/drone_hub_station.mdl`), combining an isolated drone depot (`filterTags = { "drone" }`) and cargo landing pads (`1 / 2 / 4` initial pads, unified single continuous `padLane` topology, `loadSpeedModifier = 3.0`).
  - **16 Flush Modular Expansion Pads** (`drone_pad.module.lua` / `drone_pad_modules.script.lua`): Zero-gap `8m × 8m` expansion slots (`1000..1015`, max 17 pads total) with dedicated `PERSON/CARGO` transfer lanes, east-row detour taxiway, unified `padLane` (`loadSpeedModifier = 3.0`), and `asphalt_01.gtex` `groundFaces` suppressing grass clipping.
- **Urban Drone Drop-off Point** (`drone_dropoff.con.lua` / `drone_dropoff.script.lua`): Ultra-compact `8m × 8m` roadside vertical landing pad (`models/drone_dropoff_pad.mdl` + `models/drone_dropoff_maint.mdl`, `snapPoint = STREET`), unload-only (`cargoLoad = false, cargoUnload = true`), with a small drone-only maintenance pool (`maintenancePool = 2`, radius `500m`, purchasing disabled, `loadSpeedModifier = 3.0`).
  - Cargo-only `pool.capacity = 0` / `terminal.capacity = 0` so TF3's build menu cleanly hides `"Passenger Capacity"`.
- **5 Grouped Cargo-Pod Drone Variants** (`vehicle/drone/delivery_drone*.mdl`): Grouped natively in TF3's vehicle store via `transportVehicle.groupFileName` (dynamically matched in `mod.script.lua`), `0.50×` visual scale, `tx = -1.50` centered on `D` pads (compensating TF3 parking `RootNode` at `padLane` end `cy + 1.50m`), `6` spinning rotors, `25` Blender-rendered 32-bit `.tga` icons:

| Variant | Cargo Class | Pod Design | `loadSpeed` | Dynamic Cargo Display |
| :--- | :--- | :--- | :---: | :--- |
| `delivery_drone.mdl` (parent, save-compatible) | `UNIVERSAL` (36) | Open modular sling frame (cyan) | **2** | `DISCRETE` / `SMALL` |
| `delivery_drone_goods.mdl` | `GOODS` (16) | Enclosed aero parcel pod (orange) | **4** | `DISCRETE` / `SMALL` |
| `delivery_drone_bulk.mdl` | `BULK` (9) | Open trapezoidal hopper bin (amber) | **4** | `LEVEL` / `RECT_6x2_2` |
| `delivery_drone_liquid.mdl` | `LIQUID` (5) | Pressurized cylindrical tank (teal) | **4** | None (vanilla tanker style) |
| `delivery_drone_flatbed.mdl` | `FLATBED` (6) | Low utility rack with stakes (green) | **4** | `DISCRETE` / `SMALL` |

- **Balance (`v1.1.0`)**: Payload **`6`** UI units (internal `capacity = 24`, scaled by `1x / 2x / 4x`), top speed **`150 km/h`** (`41.6667`), `maxThrust = 300,000`, `timeToFullThrust = 0.25s`, pad/hangar/taxi lane speeds `100 / 80 / 60`, station `loadSpeedModifier = 3.0`, price `60,000`, running costs `12,000`/yr, noise `6`, pollution `0`, lifespan `50` yrs (`18,250` days).
- **Weathered PBR & Battery Charging / Hot-Swap Visuals**:
  - **Stations (`v1.1.0`)**: Pure-numpy procedural tiled PBR textures (`PHYSICAL_NRML_MAP` with 32 `BC5` `_nrm.dds` normal maps, full mip chains, vertex `tangent` `numComp = 4`, varied gloss/AO, `7` `polygon_offset` decals, and eliminated coplanar z-fighting overlaps). Empty landing pads use isotropic satin warm copper coils, muted brushed brass contacts, and unified smooth dark slate-cyan inlays (`0 EMISSIVE`, zero moiré); perimeter glazed swap kiosks (3–4 spare packs with SoC LEDs), rotating beacons, gently moving robotic swap arms (`forever` ANIs), and hub hangar flanking fast-charge battery banks remain subtly lit in standby.
  - **Drones**: Matte carbon top-spine quick-swap Li-ion battery pack with orange grab handle, aluminum latches, **4-segment emerald-cyan SoC LED bar** (`props_on` steady / `props_off` chasing fast-charge), side GPU UV-scrolling charge strips, flush copper inductive skid pads, and a **landed-only double concentric charging halo (`charge_ring_pad`)** triggered by TF3 cargo-stop door events (`open_all_doors`/`open_doors_cargo` ON, `close_all_doors`/`close_doors_cargo` OFF).
- **Mod Startup Parameters** (`mod.json` + `content/mod.script.lua`, `revision: 4`):
  - **Cargo Filter Mode**: Retained for legacy save-game compatibility (dedicated variant classes preserved)
  - **Capacity Multiplier**: `1x` (`6`) / `2x` (`12`) / `4x` (`24`)
  - **Availability Year**: `2020` (default) / `2000` / `1950` / `1850` (including `loadModule` override for `drone_pad.module`)
- **Vanilla-Style 3D Station Icons & Previews (`v1.2.0`)**: Blender-rendered `240×150` 32-bit transparent isometric menu icons and `720×405` daylight meadow previews matching TF3's native air station style (`air/heliport@2x.tga` / `air/helipad@2x.tga` / `air/heliport/landing.tga`), including a dedicated `drone_pad_module.tga` icon for the expansion landing pad.
- **7-Language Localization (`v1.2.0`)**: Root `strings.json` (`en`, `zh_CN`, `de`, `fr`, `ru`, `ja`, `zh_TW` — 40 aligned keys each, terminology aligned with vanilla TF3 `base.mo`). See [docs/i18n_glossary.md](docs/i18n_glossary.md) and run `python scripts/validate_i18n.py` to validate.

## Asset Pipeline (`blender/`)
```powershell
# 1. Regenerate procedural base .blend / .fbx / .glb assets
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --background --python "blender/build_drone.py"
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --background --python "blender/build_stations.py"

# 2. Export all 5 drone variants (with battery packs, charging halo & 25 TGA icons)
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --background --python "blender/build_drone_variants.py"

# 3. Export station charging & hot-swap models (unlit standby pads + animated kiosks/hangar banks)
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --background --python "blender/build_charging_stations.py"

# 4. Render 3D isometric station menu icons (240x150 RGBA) and previews (720x405 RGB)
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --background --python "blender/render_station_icons.py"
```

## Key TF3 Engine Findings
- Mod manifest uses `mod.json` + `_content.json` + `_metadata/modinfo.json` + root `strings.json` + `content/`.
- `mod.json` `defaultIndex` is **0-based**; `.con.lua` `defaultIndex` and `allModParams` runtime values are **1-based**; cross-archive `require` needs `::/`.
- Native vehicle store grouping uses `metadata.transportVehicle.groupFileName` matching the parent model's exact virtual path (e.g. `drone_logistics_1::/vehicle/drone/delivery_drone.mdl`).
- Cargo-only terminals must declare `cargoTransferSpeeds` to prevent TF3's `line_manager_panel.tl:251` crash, and set `pool.capacity = 0` / `terminal.capacity = 0` to hide bogus `"Passenger Capacity"` in the build menu.
- TF3 `EMISSIVE` materials require `fromTime = 0, toTime = 24` for daytime visibility; GPU UV scrolling uses `tex_animation.uvSpeed.x != 0` with `REPEAT`.
- Static buildings support `forever` loop animations; TF3 `.ani` transforms multiply `node.transf * anim_transf`; helicopters keep `props_on` active during stop loading/unloading and trigger `open_all_doors` / `open_doors_cargo` / `close_all_doors` / `close_doors_cargo`.

## Installation / Deployment (Windows)
- **End Users**: Download `drone_logistics_1_v1.2.0.zip` from [GitHub Releases](https://github.com/reese1v1/tf3-drone-logistics/releases) and extract the `drone_logistics_1/` folder into:
  `%ProgramFiles(x86)%\Steam\userdata\<steam_id>\3493540\local\staging_area\`
- **Developers**: Run `.\deploy.ps1` to validate all JSON manifests and mirror `drone_logistics_1/` to `staging_area`.

See [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md) for QA and future roadmap details.
