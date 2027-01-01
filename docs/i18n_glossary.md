# Drone Logistics System (`drone_logistics_1`) — i18n Glossary & Style Guide

Authoritative translation reference for adding `de`, `fr`, `ru`, `ja`, and `zh_TW` alongside base `en` and `zh_CN` in `drone_logistics_1/strings.json` (40 keys per language).
Terms marked **`[base.mo]`** were extracted directly from Transport Fever 3's vanilla game catalog (`D:\SteamLibrary\steamapps\common\Transport Fever 3\base\strings\<code>\LC_MESSAGES\base.mo`, buildid `27439096`). Terms marked **`[mod]`** are mod-specific coinages matching vanilla TF3 conventions.

---

## 1. Official TF3 Locale Code Mapping

TF3 ships 13 official language codes identically under `base/strings/<code>/LC_MESSAGES/base.mo` and `base/content/locale.zip` (`locale/<code>.lang.lua`).
Official API rule (`api/tealdef/api/type.d.tl:3088-3095`):

> `LangKey.code`: `"Language code as two characters code or two characters and a two character rvariant code separated by underscore"`

| Language | `strings.json` Key (`LangKey.code`) | `.lang.lua` `name` | `.lang.lua` `locale` | Vanilla Evidence | Font Stack (`locale.zip`) |
|---|---|---|---|---|---|
| Simplified Chinese | `zh_CN` | `简体中文` | `zh_CN` | `base/strings/zh_CN/LC_MESSAGES/base.mo`, `locale/zh_CN.lang.lua` | `NotoSansCJKsc-*.otf` |
| English | `en` | `English` | `en_US` | `base/strings/en/LC_MESSAGES/base.mo`, `locale/en.lang.lua` | `Lato-*.ttf` (v2.015) |
| German | `de` | `Deutsch` | `de_DE` | `base/strings/de/LC_MESSAGES/base.mo`, `locale/de.lang.lua` | `Lato-*.ttf` (v2.015) |
| French | `fr` | `Français` | `fr_FR` | `base/strings/fr/LC_MESSAGES/base.mo`, `locale/fr.lang.lua` | `Lato-*.ttf` (v2.015) |
| Russian | `ru` | `Pусский`\* | `ru_RU` | `base/strings/ru/LC_MESSAGES/base.mo`, `locale/ru.lang.lua` | `Lato-*.ttf` (Latin + Cyrillic) |
| Japanese | `ja` | `日本語` | `ja_JP` | `base/strings/ja/LC_MESSAGES/base.mo`, `locale/ja.lang.lua` | `NotoSansCJKjp-*.otf` |
| Traditional Chinese | `zh_TW` | `繁體中文` | `zh_TW` | `base/strings/zh_TW/LC_MESSAGES/base.mo`, `locale/zh_TW.lang.lua` | `NotoSansCJKtc-*.otf` |

\* Vanilla `locale/ru.lang.lua` uses a Latin `P` in `"Pусский"`; this does not affect `strings.json`.

> **Important (`zh_TW` key rule):** Always use **`zh_TW`** (underscore). Never use `zh_HANT`, `zh-Hant`, or `zh-TW` in `strings.json` (`zh_HANT` does not appear in `TransportFever3.exe`; `zh-Hant`/`zh` appear only in legal document JSON paths inside `gui.zip`).

---

## 2. Locked Non-Translated Tokens & Identifiers

Preserve these tokens **verbatim** (exact casing, spelling, punctuation) across all 7 languages:

| Token | Usage in `strings.json` | Rule |
|---|---|---|
| `{townName}` | `DRONE_HUB_NAME_PREFIX`, `DRONE_DROPOFF_NAME_PREFIX` | Runtime placeholder — **never** translate, rename, or remove braces. |
| `Mk.I` | `DRONE_VEHICLE*_NAME`, `MOD_DRONE_LOGISTICS_DESCRIPTION` | Model designation — keep verbatim (`Mk.I`, Latin letters, period). |
| `filterTags` | `MOD_DRONE_LOGISTICS_DESCRIPTION`, `DRONE_HUB_DESCRIPTION` | Engine property identifier — keep verbatim in backtick-free plain text. |
| `loadSpeed` | `MOD_DRONE_LOGISTICS_DESCRIPTION` | Engine property identifier — keep verbatim. |
| `PBR` | `MOD_DRONE_LOGISTICS_SUMMARY`, `MOD_DRONE_LOGISTICS_DESCRIPTION` | Rendering standard acronym — keep verbatim. |
| `BC5` | `MOD_DRONE_LOGISTICS_DESCRIPTION` | Texture compression format — keep verbatim. |
| `SoC` | Technical docs / if referenced | Keep verbatim if it appears (not currently in the 40 `strings.json` keys). |
| `1x`, `2x`, `4x` | `MOD_PARAM_CAP_MULT_*` | Keep ASCII `x` with digits (no space, e.g. `1x`, `2x`, `4x`). |
| `m` | `8m x 8m` / `8m × 8m`, `500m` | Keep metric unit `m` verbatim (locale spacing optional, e.g. `8 m × 8 m` in FR/DE/RU is acceptable; `×` or `x` both fine — prefer `×` for readability). |
| `5`, `16`, `36`, `1850`, `1950`, `2000`, `2020`, `1/2/4`, `3.0`, `6`, `12`, `24`, `9`, `2` | Parameters & specs | Keep numeric values identical to `en`/`zh_CN` (note locale decimal separator `,` vs `.` if preferred, e.g. `3,0` in DE/FR/RU — either is clear; keep `3.0` if matching raw engine config). |

### Rule for Cargo Class Tags (`GOODS` / `BULK` / `LIQUID` / `FLATBED`)

**Single consistent rule for all new translations (`de`, `fr`, `ru`, `ja`, `zh_TW`):**
- **Do NOT emit raw uppercase English enum tags** (`GOODS`, `BULK`, `LIQUID`, `FLATBED`) in user-facing descriptions.
- Translate each cargo class using the official TF3 vanilla term from `base.mo` (see Section 3 and Section 4), following the `en` description style (cargo class name + item count, e.g., `16 urban consumer and light goods cargos`).
- Existing `zh_CN` uppercase tags (`（16 种 GOODS）`, etc.) are left untouched for now and flagged in Section 8 for optional user sign-off.

---

## 3. Core Terminology Table (All 7 Languages)

Legend: **`[base.mo]`** = exact match or direct stem from TF3 vanilla `base.mo`; **`[mod]`** = mod-specific term aligned with TF3 style.

| Concept | Source | `en` | `zh_CN` | `de` | `fr` | `ru` | `ja` | `zh_TW` |
|---|---|---|---|---|---|---|---|---|
| Mod title | `[mod]` | Drone Logistics System | 无人机送货系统 | Drohnen-Logistiksystem | Système de logistique par drones | Система доставки дронами | ドローン物流システム | 無人機送貨系統 |
| Drone Hub | `[mod]` | Drone Logistics Hub | 无人机物流中心 | Drohnen-Logistikzentrum | Hub logistique de drones | Логистический центр дронов | ドローン物流センター | 無人機物流中心 |
| Drone Hub (short prefix) | `[mod]` | `{townName} Drone Hub` | `{townName} 无人机中心` | `{townName} Drohnen-Hub` | `Hub de drones {townName}` | `Центр дронов {townName}` | `{townName} ドローンハブ` | `{townName} 無人機中心` |
| Urban Drop-off | `[mod]` | Urban Drone Drop-off Point | 城市无人机卸货点 | Städtischer Drohnen-Abladepunkt | Point de dépôt urbain pour drones | Городская точка выгрузки дронов | 都市型ドローン荷下ろし地点 | 城市無人機卸貨點 |
| Urban Drop-off (short prefix) | `[mod]` | `{townName} Drone Stop` | `{townName} 无人机卸货点` | `{townName} Drohnen-Stopp` | `Arrêt de drones {townName}` | `Точка дронов {townName}` | `{townName} ドローン停留所` | `{townName} 無人機卸貨點` |
| Drone Landing Pad (expansion) | `[base.mo]` | Drone Landing Pad (`Landing Pad`: `Landeplatz` / `Aire d’atterrissage` / `Посадочная площадка` / `着陸パッド` / `起降平台`) | 扩展无人机起降坪 | Erweiterungs-Drohnenlandeplatz | Aire d'atterrissage pour drones (extension) | Дополнительная посадочная площадка для дронов | 拡張ドローン着陸パッド | 擴充無人機起降平台 |
| Delivery Drone (base) | `[mod]` | Delivery Drone Mk.I | 货运无人机 Mk.I | Lieferdrohne Mk.I | Drone de livraison Mk.I | Грузовой дрон Mk.I | 配送ドローン Mk.I | 貨運無人機 Mk.I |
| Universal / All-Cargo drone | `[base.mo]` (`Universal`, `All Cargo`) | Universal (`All Cargo`: `All Cargo`) | 通用型（全部货物） | Universell (`Alle Güter`) | Universel (`Tout fret`) | Универсальный (`Весь груз`) | 汎用型（全貨物） | 通用型（所有貨物） |
| Goods / Box drone | `[base.mo]` (`Goods`, `BOXCAR`) | Box (Goods) | 厢式（货品） | Koffer / Stückgut | Fourgon / Marchandises | Фургон / Товары | ボックス（商品） | 廂式（一般貨物） |
| Bulk / Hopper drone | `[base.mo]` (`Bulk`) | Hopper (Bulk) | 料斗（散货） | Trichter / Schüttgut | Trémie / Vrac | Бункер / Сыпучий груз | ホッパー（ばら積み） | 料斗（散裝貨物） |
| Liquid / Tank drone | `[base.mo]` (`Liquid`, `TANK_CAR`) | Tank (Liquid) | 液罐（液体） | Tank / Flüssiggut | Citerne / Liquide | Цистерна / Жидкость | タンク（液体） | 液罐（液體貨物） |
| Flatbed / Stake drone | `[base.mo]` (`Flatbed`, `STAKE`) | Flatbed | 平板（平板货物） | Pritsche / Sperrgut | Plateau | Платформа / Негабаритный груз | フラットベッド（平型） | 平板（平板貨物） |
| Cargo / Freight | `[base.mo]` (`Cargo`) | Cargo | 货物 | Güter | Fret | Груз | 貨物 | 貨物 |
| Capacity | `[base.mo]` (`Capacity`, `Total Capacity`) | Capacity | 容量 / 载重 | Kapazität | Capacité | Вместимость (`Вмест.` abbreviated) | 容量 | 容量 |
| Payload / Multiplier | `[mod]` | Capacity Multiplier | 载重倍率 | Kapazitätsmultiplikator | Multiplicateur de capacité | Множитель вместимости | 容量倍率 | 載重倍率 |
| Unit(s) (cargo count) | `[mod]` | units (`6 units`) | 单位（`6 单位`） | Einheiten (`6 Einheiten`) | unités (`6 unités`) | ед. (`6 ед.`) | 単位（`6 単位`） | 單位（`6 單位`） |
| Load speed | `[base.mo]` (`Load Speed`) | Load Speed (`loadSpeed`) | 装载速度（`loadSpeed`） | Ladegeschwindigkeit | Vitesse de chargement | Скорость погрузки/разгрузки | 積載速度 | 裝載速度 |
| Maintenance | `[base.mo]` (`Vehicle Maintenance`) | Maintenance | 维护保养 | Wartung / Fahrzeugwartung | Entretien / Maintenance | Техобслуживание | 整備 | 維修 / 維護保養 |
| Maintenance pool | `[base.mo]` (`Maintenance Pool`) | Maintenance pool | 维护容量 / 维护池 | Wartungspool | Réserve de maintenance | Возможности для техобслуживания (пул) | 整備プール | 維修容量（維修池） |
| Noise / Noise emission | `[base.mo]` (`Noise`, `Noise Emission`) | Noise / Noise Emission | 噪音 / 噪声排放 | Lärm / Lärmemission | Bruit / Émission sonore | Шум / Уровень шума | 騒音 / 騒音排出 | 噪音 / 噪音排放 |
| Emissions / Pollution | `[base.mo]` (`Pollution`, `Pollution Emission`) | Pollution / Emission | 污染 / 污染排放 | Verschmutzung / Emission | Pollution / Émission de pollution | Загрязнение / Уровень загрязнения | 公害 / 汚染排出 | 汙染 / 汙染排放 |
| Available from / Unlock year | `[base.mo]` (`Year of Availability`, `Start Year`) | Availability Year | 解锁年份 / 可用年份 | Erscheinungsjahr / Verfügbar ab | Année de disponibilité | Год появления / Год начала | 利用可能年 / 開始年 | 啟用年份 / 解鎖年份 |
| Drop-off only / Unload only | `[base.mo]` (`(Unload Only)`) | Unload-only / Drop-off only | 只卸不装（仅卸载） | Nur Entladen | Déchargement uniquement | Только для разгрузки | 荷下ろしのみ | 僅供卸貨 |
| Route / Line | `[base.mo]` (`Line`) | Line / Route | 线路 | Linie | Ligne | Маршрут | 路線 | 路線 |
| Pad count | `[mod]` | Landing Pads (`1 Pad` / `2 Pads` / `4 Pads`) | 起降坪数量（`1 个起降坪`） | Landeplätze (`1 Landeplatz` / `2 Landeplätze` / `4 Landeplätze`) | Aires d'atterrissage (`1 aire` / `2 aires` / `4 aires`) | Посадочные площадки (`1 площадка` / `2 площадки` / `4 площадки`) | 着陸パッド数（`1 パッド`） | 起降平台數量（`1 個起降平台`） |
| Sandbox | `[base.mo]` (`MOD_SANDBOX_NAME`) | Sandbox | 沙盒（沙盒全时期） | Sandkasten | Bac à sable | Песочница | サンドボックス | 沙盒 |
| Legacy | `[mod]` | Legacy | 旧版 / 旧存档兼容 | Veraltet (Altspielstand) | Hérité (anciennes sauvegardes) | Устаревшее (совместимость) | レガシー（旧セーブ互換） | 舊版（舊存檔相容） |
| Store / Buy menu | `[base.mo]` (`Vehicle Store`, `Buy Vehicles`, `Shop`) | Vehicle Store / Buy menu | 商店 / 购买菜单 | Fahrzeugladen / Kaufmenü | Magasin de véhicules / Menu d'achat | Магазин транспорта / Меню покупки | 車両ストア / 購入メニュー | 車輛商店 / 購買選單 |
| Depot | `[base.mo]` (`Depot`) | Depot | 机库 / 载具仓库 | Depot | Dépôt | Депо | 車庫 | 機庫 / 倉庫 |
| Default | `[base.mo]` (`Default Playlist`, `Reset to Default`) | Default | 默认 | Standard | Par défaut | По умолчанию | デフォルト | 預設 |
| Modular / Module | `[base.mo]` (`Module Builder Only`) | Modular / Module | 模块化 / 模块 | Modular / Modul | Modulaire / Module | Модульный / Модуль | モジュール式 / モジュール | 模組化 / 模組 |
| Classic / Modern (year presets) | `[mod]` | Classic / Modern | 经典 / 现代 | Klassisch / Modern | Classique / Moderne | Классика / Современность | クラシック / モダン | 經典 / 現代 |

> **Quick note on Russian gender:** In vanilla `base.mo`, `Universal` is `Универсальная` (feminine, likely agreeing with a UI label). For `Грузовой дрон` (masculine), always inflect **`Универсальный`**.
> **Quick note on Russian `Flatbed`:** Vanilla `base.mo` translates `Flatbed` cargo class as `Негабаритный груз` (oversized cargo). For the drone *variant name*, **`Платформа`** (flatbed rack) sounds natural, while descriptions should refer to `негабаритные/бортовые грузы` (`доски, сталь, бревна, оборудование, инструменты и т. д.`).

---

## 4. Vanilla TF3 Commodity Names (`base.mo`)

Use these exact official names when listing cargo examples inside `DRONE_VEHICLE_{BULK,LIQUID,FLATBED}_DESCRIPTION`:

| English (`en`) | `zh_CN` | `de` | `fr` | `ru` | `ja` | `zh_TW` |
|---|---|---|---|---|---|---|
| Grain | 谷物 | Getreide | Céréales | Зерно | 穀物 | 穀物 |
| Coal | 煤 | Kohle | Charbon | Уголь | 石炭 | 煤 |
| Sand | 沙 | Sand | Sable | Песок | 砂 | 沙子 |
| Stone | 石材 | Stein | Pierre | Камень | 石 | 石材 |
| Cement | 水泥 | Zement | Ciment | Цемент | セメント | 水泥 |
| Fuel | 燃料 | Treibstoff | Carburant | Топливо | 燃料 | 燃料 |
| Crude Oil | 原油 | Rohöl | Pétrole brut | Сырая нефть | 原油 | 原油 |
| Chemicals | 化学品 | Chemikalien | Produits chimiques | Химические вещества | 化学物質 | 化學品 |
| Dyes | 染料 | Farbstoffe | Colorants | Красители | 染料 | 染料 |
| Rubber | 橡胶 | Gummi | Caoutchouc | Резина | ゴム | 橡膠 |
| Planks | 木板 | Bretter | Planches | Доски | 板 | 木板 |
| Steel | 钢材 | Stahl | Acier | Сталь | 鋼鉄 | 鋼 |
| Logs | 木材 | Holz | Bois | Бревна | 木材 | 原木 |
| Machines | 机械 | Maschinen | Machines | Оборудование | 機械 | 機械 |
| Tools | 工具 | Werkzeuge | Outils | Инструменты | 道具 | 工具 |

---

## 5. Traditional Chinese (`zh_TW`) Localization Notes

Write idiomatic **Taiwan Traditional Chinese** matching TF3's official `zh_TW/LC_MESSAGES/base.mo` (never raw mechanical SC→TC conversion):

| Concept | Avoid (SC / Mainland) | Preferred `zh_TW` | Notes / `base.mo` Reference |
|---|---|---|---|
| Vehicle | 载具 / 載具 | **車輛** (vanilla `base.mo`) | `base.mo` uses `購買車輛`, `車輛商店`, `車輛維修`. Use `載具` only if referring broadly to non-road craft, or standardize on `車輛`/`機型` for drones (`無人機機型`). |
| Cargo / Freight | 货运 | **貨運** | `貨運站`, `貨運無人機`. |
| Optimize | 优化 | **最佳化** | Never `優化`. |
| Module | 模组 / 模块 | **模組** | `base.mo`: `模組中心`, `僅限模組建造器`, `模組化`. |
| Default | 默认 | **預設** | `base.mo`: `預設播放清單`, `建議預設連接`. |
| Maintenance | 维护 | **維修** (vanilla pool/vehicle) / **維護保養** (facility ops) | `base.mo` uses `維修容量` (`Maintenance Pool`) and `車輛維修` (`Vehicle Maintenance`). |
| Noise | 噪声 | **噪音** | `base.mo`: `噪音`, `噪音排放`, `噪音程度`. |
| Pollution / Emissions | 污染 | **汙染** / **排放** | `base.mo` specifically uses **`汙`** (`汙染`, `汙染排放`), not `污`. |
| Drop-off point | 卸货点 | **卸貨點** | Natural TW term; `Unload Only` in `base.mo` is **`（僅供卸貨）`**. |
| Landing pad | 停机坪 / 起降坪 | **起降平台** (vanilla) or **起降坪** | `base.mo` uses `起降平台` for `Landing Pad` and `直升機起降場` for `Helipad`. See Section 8 for sign-off. |
| Liquid / Tank | 液体 / 液罐 | **液體貨物** / **液罐** | `base.mo` uses `液體貨物` (`Liquid`), `儲槽車` (`Tank Car`). For drone pod, `液罐` or `儲液罐` is concise and clear. |
| Bulk | 散货 | **散裝貨物** | `base.mo`: `散裝貨物`, `散裝貨物倉庫`. |
| Goods | 货品 / 杂货 | **一般貨物** (class) / **商品** | `base.mo`: `一般貨物` (`Goods`), `一般貨物倉庫`. |
| Flatbed | 平板货物 | **平板** / **平板貨物** | `base.mo`: `平板貨物`, `平板貨物倉庫`. |
| Buy menu / Store | 购买菜单 / 商店 | **購買選單** / **車輛商店** | `base.mo`: `商店`, `車輛商店`. Use `選單` (never `菜單`). |
| Sandbox | 沙盒全时期 | **沙盒** / **沙盒模式** | `base.mo`: `沙盒模式`. |
| Compatibility / Save | 兼容 / 存档 | **相容** / **存檔** | Never `兼容`. |
| Expandable / Expansion | 扩展 | **擴充** | `擴充無人機起降平台` / `可擴充至 16 個`. |
| Availability year | 解锁年份 | **啟用年份** (`base.mo`) or **解鎖年份** | `base.mo`: `啟用年份` (`Year of Availability`), `起始年份` (`Start Year`). |
| Unit | 单位 | **單位** | `6 單位`. |
| Punctuation | Halfwidth parens mixed | Consistent **fullwidth** `（` `）`, `，`, `、`, `。` | Use `「」` for quoted UI items (e.g. `「貨運無人機 Mk.I（通用型）(5)」`). Space between CJK and Latin/digits (e.g. `8m × 8m`, `500m`, `1x`). |
| Unmistakable SC chars | — | **ZERO allowed** | Never leak `货`, `车`, `机`, `无`, `设`, `载`, `运`, `输`, `护`, `线`, `动`, `发`, `实`, `标`, `专`, `开`, `买`, `卖`, `简`, `语`, `调`, `节`, `扩`, `展`, `选`, `项`, `默`, `认`, `舱`, `卧`, `杂`, `钢`, `离`, `闭`, `停`, `启`, `这`, `为`, `个`, `们`, `对`, `与`, `时`, `将`, `从`, `当`, `处`, `该`, `请`, `让`, `进`, `过`, `还`, `里`, `门`, `间`, `云`, `电`, `长`, `风`, `飞`, `点`, `压`, `厂`, `历`, `双` etc. |

---

## 6. Base `en` vs `zh_CN` Nuance Differences & Canonical Meaning

Do **not** modify base `en` or `zh_CN` in this pass. For all 5 new languages (`de`, `fr`, `ru`, `ja`, `zh_TW`), preserve the **canonical combined meaning** below:

| Key | `en` vs `zh_CN` Difference | Canonical Meaning for New Translations |
|---|---|---|
| `MOD_DRONE_LOGISTICS_SUMMARY` | `zh_CN` adds 高频 / 末端 (high-frequency / last-mile); `en` omits. | Short-range, high-frequency electric cargo drone last-mile delivery system with 5 cargo-pod variants and weathered PBR stations. |
| `MOD_PARAM_CARGO_MODE_TOOLTIP` | `en` says `"and has no effect"`; `zh_CN` omits. | Explicitly include **"and has no effect"** (retained only for legacy save-game compatibility). |
| `MOD_PARAM_CARGO_MODE_UNIVERSAL` | `en`: `"All Cargo (36, Legacy)"`; `zh_CN`: `"全部货物 (36)"` (omits legacy marker). | Include both count and legacy marker: e.g., **All Cargo (36, Legacy)**. |
| `MOD_PARAM_YEAR_FROM_1850` | `en`: `"1850 (Sandbox)"`; `zh_CN`: `"1850（沙盒全时期）"`. | Convey sandbox / all-eras concisely (e.g., `1850 (Sandbox)` / `1850（沙盒全時期）`). |
| `DRONE_HUB_DESCRIPTION` | `en` mentions `filterTags` and omits buy/sell/maintenance; `zh_CN` omits `filterTags` and mentions 买卖 / 维护保养. | Include **both**: depot functions (buy/sell & maintenance), 1/2/4 initial pads expandable to 16 flush `8m × 8m` modular pads, and drone-only isolation via `filterTags`. |
| `DRONE_PAD_MODULE_NAME` | `en`: `"Drone Landing Pad"`; `zh_CN`: `"扩展无人机起降坪"` (includes "expansion"). | Concise name; optional "Expansion" qualifier is fine if short (fits UI budget; see Section 3). |
| `DRONE_VEHICLE_LIQUID_DESCRIPTION` | `en`: `(fuel, oil, chemicals, dyes, rubber)`; `zh_CN`: adds 卧式 (horizontal), lists `燃油、原油、化工品等` (omits dyes/rubber). | Horizontal pressurized cylindrical tank pod; list **all 5** (fuel, crude oil, chemicals, dyes, rubber) using vanilla `base.mo` names from Section 4! Note: TF3's `oil` is **`Crude Oil`** (`原油`). |
| `DRONE_VEHICLE_FLATBED_DESCRIPTION` | `en`: `(planks, steel, machines, tools, etc.)`; `zh_CN`: lists `木板、钢材、原木、机械等` (logs instead of tools). | Include the combined representative list: **planks, steel, logs, machines, tools, etc.** (using Section 4 vanilla `base.mo` terms). |
| `MOD_DRONE_LOGISTICS_DESCRIPTION` vs `DRONE_VEHICLE_DESCRIPTION` | `en` uses `buy menu` vs `store`; `zh_CN` uses `购买菜单` vs `商店`. | Follow the exact wording in each key (`buy menu` in the mod description, `vehicle store` / `store` in the vehicle description) consistently per locale. |

---

## 7. Formatting, Encoding & Escaping Rules

1. **Encoding:** Strict UTF-8 **without BOM** (no `EF BB BF`).
2. **Line endings:** **LF** (`\n`) only, with a single trailing newline at EOF. No CRLF.
3. **Indentation:** **4 spaces** per level (keys at 4 spaces, string values at 8 spaces). No tabs.
4. **Raw Unicode:** Store UTF-8 characters directly (`é`, `ä`, `ß`, `Кириллица`, `日本語`, `繁體中文`, `×`, `«»`, `「」`). Do **not** use `\uXXXX` escapes.
5. **JSON escaping:**
   - Escape straight double quotes inside JSON string values as `\"`.
   - Straight apostrophes `'` do **not** need escaping in JSON (never write `\'` — invalid JSON!).
   - Never leave orphan or double-escaped sequences (`\\n`, `\\"`).
   - Preferred locale quotation marks for UI references (e.g., `'Delivery Drone Mk.I (Universal) (5)'`):
     - `de`: `„…“` (or `'…'` if keeping compact)
     - `fr`: `« … »` (prefer regular space or keep consistent; avoid unescaped straight `"`)
     - `ru`: `«…»`
     - `ja`: `「…」`
     - `zh_TW`: `「…」`
     - Avoid mixing curly quotes haphazardly within the same locale.
6. **Placeholders:** Preserve `{townName}` verbatim in `DRONE_HUB_NAME_PREFIX` and `DRONE_DROPOFF_NAME_PREFIX`. No `%s`/`%d`/`\n`/HTML tags exist in this mod.
7. **Font safety (critical):** **NEVER mix stray CJK characters (Han/Kanji/Kana) into `de`, `en`, `fr`, or `ru` strings.** TF3's `Lato` font lacks CJK glyphs unless a widget explicitly enables Unicode compatibility fallback.
8. **Length budget:** For short UI strings (`len(en) <= 60`), keep translations concise — ideally `<= 1.4x` the length of `en` so buttons, dropdown options, and vehicle names do not truncate or wrap awkwardly.
9. **JSON structure:** All 7 locales must contain the exact same 40 keys with no duplicates, no empty/whitespace-only values, and no extra keys.

---

## 8. Items Flagged for Optional Human Sign-off

1. **`zh_CN` cleanup (out of scope for this pass):** Consider eventually harmonizing `zh_CN` with Section 6 (add `"仅兼容旧存档、无实际效果"` to `MOD_PARAM_CARGO_MODE_TOOLTIP`, `"（旧版）"` to `MOD_PARAM_CARGO_MODE_UNIVERSAL`, `filterTags` in `DRONE_HUB_DESCRIPTION`, consistent cargo examples, and decide whether to remove raw uppercase `GOODS`/`BULK`/`LIQUID`/`FLATBED` tags).
2. **`zh_TW` terminology preferences:**
   - `起降平台` (vanilla `base.mo` `Landing Pad`) vs `起降坪` (closer to `zh_CN` & aviation phrasing). Defaulted to `起降平台` in the table to match vanilla TF3.
   - `車輛` (`base.mo` `Vehicle Store` / `Buy Vehicles` / `Vehicle Maintenance`) vs `載具`. Defaulted to `車輛` where matching vanilla UI, `無人機`/`機型` for drones.
   - `維修` (`base.mo` `維修容量`/`車輛維修`) vs `維護保養`. Defaulted to `維修容量` for the pool stat and `維護保養` for general upkeep.
3. **German `ß` vs Swiss `ss`:** Vanilla `base.mo` mixes Swiss `ss` in `MOD_SANDBOX_DESCRIPTION` (`Grösse`, `abzureissen`). Since `locale/de.lang.lua` targets `de_DE`, use standard German **`ß`** (e.g., `Straße`, `größer`) unless you prefer Swiss spelling.
4. **French apostrophe style:** Vanilla `base.mo` uses typographic `’` (`U+2019`, e.g. `Aire d’atterrissage`) in some strings. Standard straight ASCII `'` (`d'atterrissage`) is safe, valid in JSON without escaping, and easier to maintain; pick one consistently across all 40 `fr` keys.
5. **Russian `Flatbed` drone name:** Vanilla `base.mo` uses `Негабаритный груз` for `Flatbed` cargo, whereas **`Платформа`** describes the physical drone rack better. Verify preference (`Бортовой` vs `Платформа` in `DRONE_VEHICLE_FLATBED_NAME`).
6. **`_metadata/modinfo.json` (separate from `strings.json`):** Per audit, `_metadata/modinfo.json` stores hardcoded bilingual text (no per-language subfields) and `staging_area\_metadata\modinfo.json` currently has newer manual `tags` (`["Helicopter", "Airport/Heliport"]`) plus a newer `0.png`. Keep it untouched during `strings.json` localization and reconcile via `deploy.ps1` only with explicit approval.
