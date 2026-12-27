# Transport Fever 3 — Drone Logistics System Mod (`drone_logistics_1`)

A short-range, high-frequency electric cargo drone last-mile delivery Mod for **Transport Fever 3** (`Build 40464`, Steam AppID `3493540`).

## Current Status: `v1.0.0` Released (Verified In-Game)
All custom **Blender 5.3.1** 3D assets are exported directly to native TF3 format (`.mdl` / `.msh` / `.msh.blob` / `.mtl` / `DXT1`/`DXT5` `.dds` / `.ani`) and verified in-game (`stdout.txt`: `No resources are missing!`, zero本 Mod errors, `374` synced files in `_content.json`).

### Key Features (`v1.0.0`)
- **Drone Logistics Hub** (`drone_hub.con.lua` / `drone_hub.script.lua`): Custom `38m × 32m` industrial hub (`models/drone_hub_hangar.mdl` + `models/drone_hub_station.mdl`), combining an isolated drone depot (`filterTags = { "drone" }`) and cargo landing pads (`1 / 2 / 4` initial pads, vanilla `heliport` 2-`laneList` topology, `loadSpeedModifier = 1.5`).
  - **16 Flush Modular Expansion Pads** (`drone_pad.module.lua` / `drone_pad_modules.script.lua`): Zero-gap `8m × 8m` expansion slots (`1000..1015`, max 17 pads total) with dedicated `PERSON/CARGO` transfer lanes, east-row detour taxiway, and `asphalt_01.gtex` `groundFaces` suppressing grass clipping.
- **Urban Drone Drop-off Point** (`drone_dropoff.con.lua` / `drone_dropoff.script.lua`): Ultra-compact `8m × 8m` roadside vertical landing pad (`models/drone_dropoff_pad.mdl` + `models/drone_dropoff_maint.mdl`, `snapPoint = STREET`), unload-only (`cargoLoad = false, cargoUnload = true`), with a small drone-only maintenance pool (`maintenancePool = 2`, radius `500m`, purchasing disabled).
  - Cargo-only `pool.capacity = 0` / `terminal.capacity = 0` so TF3's build menu cleanly hides `"Passenger Capacity"`.
- **5 Grouped Cargo-Pod Drone Variants** (`vehicle/drone/delivery_drone*.mdl`): Grouped natively in TF3's vehicle store via `transportVehicle.groupFileName` (dynamically matched in `mod.script.lua`), `0.50×` visual scale, `tx = -1.60` centered on `D` pads, `6` spinning rotors, `25` Blender-rendered 32-bit `.tga` icons:

| Variant | Cargo Class | Pod Design | `loadSpeed` | Dynamic Cargo Display |
| :--- | :--- | :--- | :---: | :--- |
| `delivery_drone.mdl` (parent, save-compatible) | `UNIVERSAL` (36) | Open modular sling frame (cyan) | **4** | `DISCRETE` / `SMALL` |
| `delivery_drone_goods.mdl` | `GOODS` (16) | Enclosed aero parcel pod (orange) | **8** | `DISCRETE` / `SMALL` |
| `delivery_drone_bulk.mdl` | `BULK` (9) | Open trapezoidal hopper bin (amber) | **8** | `LEVEL` / `RECT_6x2_2` |
| `delivery_drone_liquid.mdl` | `LIQUID` (5) | Pressurized cylindrical tank (teal) | **8** | None (vanilla tanker style) |
| `delivery_drone_flatbed.mdl` | `FLATBED` (6) | Low utility rack with stakes (green) | **8** | `DISCRETE` / `SMALL` |

- **Balance (`v1.0.0`)**: Payload **`6`** UI units (internal `capacity = 24`, scaled by `1x / 2x / 4x`), top speed **`150 km/h`** (`41.6667`), `maxThrust = 300,000`, `timeToFullThrust = 0.25s`, pad/hangar/taxi lane speeds `100 / 80 / 60`, price `60,000`, running costs `12,000`/yr, noise `6`, pollution `0`, lifespan `50` yrs (`18,250` days).
- **Battery Charging & Hot-Swap Visuals**:
  - **Drones**: Matte carbon top-spine quick-swap Li-ion battery pack with orange grab handle, aluminum latches, **4-segment emerald-cyan SoC LED bar** (`props_on` steady / `props_off` chasing fast-charge), side GPU UV-scrolling charge strips, flush copper inductive skid pads, and a **landed-only double concentric charging halo (`charge_ring_pad`)** triggered by TF3 cargo-stop door events (`open_all_doors`/`open_doors_cargo` ON, `close_all_doors`/`close_doors_cargo` OFF).
  - **Stations**: Empty landing pads render unlit (`0 EMISSIVE`) matte steel-cyan outer rings with recessed copper inductive coils and gold contact pads; perimeter glazed swap kiosks (3–4 spare packs with SoC LEDs), rotating beacons, gently moving robotic swap arms (`forever` ANIs), and hub hangar flanking fast-charge battery banks remain subtly lit in standby.
- **Mod Startup Parameters** (`mod.json` + `content/mod.script.lua`, `revision: 2`):
  - **Cargo Filter Mode**: Retained for save-game compatibility (dedicated variant classes preserved)
  - **Capacity Multiplier**: `1x` (`6`) / `2x` (`12`) / `4x` (`24`)
  - **Availability Year**: `1950` (default) / `2000` / `1850`
- **Localization**: Root `strings.json` (`en` + `zh_CN`, 39 aligned keys).

## Asset Pipeline (`blender/`)
```powershell
# 1. Regenerate procedural base .blend / .fbx / .glb assets
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --background --python "blender/build_drone.py"
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --background --python "blender/build_stations.py"

# 2. Export all 5 drone variants (with battery packs, charging halo & 25 TGA icons)
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --background --python "blender/build_drone_variants.py"

# 3. Export station charging & hot-swap models (unlit standby pads + animated kiosks/hangar banks)
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" --background --python "blender/build_charging_stations.py"
```

## Key TF3 Engine Findings
- Mod manifest uses `mod.json` + `_content.json` + `_metadata/modinfo.json` + root `strings.json` + `content/`.
- `mod.json` `defaultIndex` is **0-based**; `.con.lua` `defaultIndex` and `allModParams` runtime values are **1-based**; cross-archive `require` needs `::/`.
- Native vehicle store grouping uses `metadata.transportVehicle.groupFileName` matching the parent model's exact virtual path (e.g. `drone_logistics_1::/vehicle/drone/delivery_drone.mdl`).
- Cargo-only terminals must declare `cargoTransferSpeeds` to prevent TF3's `line_manager_panel.tl:251` crash, and set `pool.capacity = 0` / `terminal.capacity = 0` to hide bogus `"Passenger Capacity"` in the build menu.
- TF3 `EMISSIVE` materials require `fromTime = 0, toTime = 24` for daytime visibility; GPU UV scrolling uses `tex_animation.uvSpeed.x != 0` with `REPEAT`.
- Static buildings support `forever` loop animations; TF3 `.ani` transforms multiply `node.transf * anim_transf`; helicopters keep `props_on` active during stop loading/unloading and trigger `open_all_doors` / `open_doors_cargo` / `close_all_doors` / `close_doors_cargo`.

## Installation / Deployment (Windows)
- **End Users**: Download `drone_logistics_1_v1.0.0.zip` from [GitHub Releases](https://github.com/reese1v1/tf3-drone-logistics/releases) and extract the `drone_logistics_1/` folder into:
  `%ProgramFiles(x86)%\Steam\userdata\<steam_id>\3493540\local\staging_area\`
- **Developers**: Run `.\deploy.ps1` to validate all JSON manifests and mirror `drone_logistics_1/` to `staging_area`.

See [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md) for QA and future roadmap details.
