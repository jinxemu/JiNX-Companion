# JiNX Companion runtime assets

JiNX Companion shows the game's own map, item icons, places, fonts and UI look. None of that is in this
repo. It is made **on the player's device, from the player's own game**, into the app's data folder
(`dataDir`, the folder Barry Launcher gives the app; `app.barry.dataDirUrl` in QML; one folder per
game, `dataDir/botw-1`, `dataDir/totk-1`): normally by JiNX itself while the game runs
(below), else by `tools/assets/jinx-companion-assets` from the player's RomFS dump (BotW 1.9.0, TotK 1.4.3), the
reference the two are compared against.

Two games are supported: Breath of the Wild (`--game botw`, the default; everything below unless
a section says otherwise) and Tears of the Kingdom (`--game totk`, see the last section). Code
layout: `tools/assets/jinx_companion_assets/` holds the shared readers (Yaz0, SARC, BYML, MSBT, BNTX,
BCn, ASTC, zstd, fonts, PNG); the parts of a game are in `botw/` and `totk/`, each with a
profile (`__init__.py`) that lists the files it needs, the pack that holds each member and the
parts.

Schema version 1. Every part is optional: the app works (with its built-in look) when a file or
a name is missing.

## Making the assets

### The normal path: automatic, by JiNX

Nothing to do: start the game in JiNX with JiNX Companion open. At every connection the app's service asks
JiNX to build the game's assets into `dataDir/botw-1` or `dataDir/totk-1` (`assets.build`,
`app/PROTOCOL.md`, "Assets from the emulator"). JiNX reads the running game's own files (base, the update in use and any LayeredFS mods; no
dump), skips what is up to date, and writes the same layout as the Python builder below, progressively:
each pyramid's `meta.json`, `regions.json` and `labels.json` first, then the plain tiles over the cells the
player has revealed (the activated towers' regions, or the player's surroundings on the first build) at all
levels, then `tiles_hidden/`, then the rest of `tiles/` and `tiles_cells/`. Each tile is written whole (a
rename), `assets-progress.json` holds the build's `stamp` (it rises whenever new files are there), and
`assets.json` records each part once it is complete. The map fills in while it runs: the app shows "Building
map from your game… 42%" and draws each tile as it appears. The icons, items, points, recipes and theme are
being ported to JiNX and will come first; until then they come from the Python builder. A build stopped with
the game goes on where it was next time. JiNX's side: `docs/ports/companion-service.md` and
`src/companion_assets/README.md` in JiNX; the same build without a running game is
`JiNX --companion-assets --game <file> --out <dir>`.

Tears of the Kingdom the same way, layer by layer: the player's layer first (all its levels), then the other
layers' unlocked cells (the activated regions on the surface and in the sky, the lit Lightroots' circles in
the Depths), then each layer's `tiles_hidden/` and the rest.

### By hand: the Python builder (development and comparison)

The reference implementation; JiNX's output is checked against it. It needs a RomFS dump.

### 1. Dump the RomFS (in JiNX)

In JiNX's game list, right-click (or long-press) the game, then **Dump RomFS > Dump RomFS**, and
choose **Full**. The update must be installed first, so the dump is the 1.9.0 data. JiNX writes
the dump to

```
~/.local/share/JiNX/dump/01007EF00011E000/romfs
```

(`<data dir>/dump/<TITLE ID>/romfs`, from `OnGameListDumpRomFS` in JiNX's
`src/yuzu/main_window.cpp`; the data dir is `$XDG_DATA_HOME/JiNX`, or `./user` for a portable
install, and "Dump Root" in Emulation > Configure > System > Filesystem moves it). The dump needs
about the size of the game's RomFS (about 14 GB for this game), and JiNX refuses to start without
that much plus 1 GB free.

### 2. Build

```
tools/assets/jinx-companion-assets build --out <dataDir>/botw-1 [--romfs <dump>/romfs] [--only tiles,icons,points,items,theme,recipes,reveal]
tools/assets/jinx-companion-assets check --out <dataDir>/botw-1  # or: build --check
```

- Without `--romfs` it looks in the JiNX dump folder above, then in the old names' (`edinx`, `eden`).
- Python 3.9 or newer, standard library only (nothing to install).
- Idempotent: `dataDir/assets.json` records each part with a fingerprint of its inputs (names,
  sizes, times), the options and the tool's code. A second run skips what is up to date;
  `--force` rebuilds. Each part is written to a temp folder and swapped in when complete, so the
  app never sees half a part.
- `--max-zoom 3..7` sets the deepest tile level (default 7, full detail: 3 px per world unit). `--jobs N` limits the processes for
  the icons.
- `--hidden-zoom 3..7` sets the deepest level of `tiles_hidden/` (default 6) and `--cells-zoom 0..3` that of `tiles_cells/` (default 1), see Reveal below.
- `check` validates every output (PNG headers and sizes, JSON shape, slices inside the images,
  font files present, build problems recorded in `theme.json`) and exits 1 on any problem.

Measured on an Apple M-series computer (one core for tiles), full build with the system Python
3.9: **about 2 minutes** (tiles 90-110 s, icons 5-8 s on all cores, points 1 s, items 1 s, theme 2 s, recipes 1 s).
Pure Python is fast enough here; no helper in C is needed.

### 3. Disk use

| Part | Size | Files |
|---|---|---|
| `tiles/` (levels 0-7) | 280 MB | 18,317 PNGs |
| `tiles_hidden/` (levels 0-6, the unrevealed look) | 236 MB | |
| `tiles_cells/` (levels 0-1, the partly revealed cells) | 199 MB | 1,640 PNGs |
| `icons/` | 30 MB | 1559 PNGs |
| `theme/` | 0.4 MB | 62 PNGs, 2 fonts |
| `points.json` | 0.1 MB | |
| `items.json` | 0.03 MB | |
| `recipes.json` | 0.04 MB | |
| `regions.json`, `labels.json` | 0.33 + 0.05 MB | |
| **Total** | **about 730 MB** | |

`--max-zoom 6` cuts the tiles to about 131 MB, `--max-zoom 5` to about 55 MB (the deepest level is
most of them). The RomFS dump itself is not needed after the build and may be
deleted to get its ~14 GB back.

## Layout of `dataDir`

```
dataDir/
  assets.json            build manifest (tool version, source, fingerprints, sizes, problems)
  tiles/meta.json        tile pyramid description (below)
  tiles/<z>/<x>/<y>.png  map tiles, 256 px
  icons/<itemKey>.png    item icons, 128 px, RGBA
  icons/index.json       {"version": 1, "size": 128, "items": ["Weapon_Sword_001", ...]}
  points.json            static map points (below)
  items.json             item display names (below)
  recipes.json           the cooking table: dishes, slots, groups (below)
  tiles_hidden/          the unrevealed map look, same layout as tiles/ (Reveal, below)
  tiles_cells/           the pictures of partly revealed cells, a small pyramid each (Reveal, below)
  regions.json           each tower's region outline (Reveal, below)
  labels.json            the area names (Reveal, below)
  theme/theme.json       the game's UI look (below)
  theme/*.png            theme images
  theme/fonts/*.ttf|otf  converted fonts
```

## `tiles/meta.json`

```json
{"version": 1, "tileSize": 256, "minZoom": 0, "maxZoom": 7,
 "bounds": [-6000, -5000, 6000, 5000],
 "square": [-6000, -5000, 6000, 7000],
 "format": "png", "source": "...", "grid": {"columns": "ZABCDEFGHIJK", "rows": 10, "cell": 1000}}
```

- Source: `UI/MapTex/MainField/MapTex_<col>-<row>.sbmaptex`, the full-color map, a 12 x 10 grid
  of cells (columns Z, A..K west to east, rows 0..9 north to south), each 1000 x 1000 world
  units at 3000 px (BC1). Hence the world rectangle x -6000..6000, z -5000..5000. The `_<n>`
  variants of each cell are the not-yet-revealed looks; the app draws its own fog, so they are
  not used. Levels 6 and 7 read the 3000 px cells (halved for level 6, whole for level 7), lower levels are built
  from the level above; `MapTex1_` (840 px) serves `--max-zoom` 5 and below.
- `bounds` is the world rectangle `[minX, minZ, maxX, maxZ]` the tiles cover (x east, z south),
  the same as `map.bounds` in `botw/1`.
- Level `z` splits the square `[minX, minZ, minX + side, minZ + side]`, `side` = 12000, from its
  top-left corner into `2^z × 2^z` tiles (as `app/MapView.qml` expects). Tiles fully outside
  `bounds` are not written; the app shows its background there.
- World point `(x, z)` is at pixel `((x + 6000) / 12000 * 2^z * 256, (z + 5000) / 12000 * 2^z * 256)`
  of level `z`.
- Checked: all 178 static points (towers, shrines, stables, villages, Divine Beasts) land on
  their places in the map art (for example Dueling Peaks Tower on its island in the marsh, the
  two maze shrines inside the drawn mazes).

## `icons/`

`icons/<itemKey>.png` for every `UI/StockItem/<ItemName>.sbitemico` (1559), where `<ItemName>` is
the game's internal item actor name (`Weapon_Sword_001`, `Item_Fruit_A`, `Armor_001_Head`, ...),
the part of a `botw/1` item key after `item:` and before the first `|`. 128 × 128 RGBA,
downscaled from the game's 144 px with alpha-weighted averaging. `icons/index.json` lists them in
the shape `app/service.py` reads (`items`).

## `points.json`

```json
{"version": 1, "source": "...", "bounds": [-6000, -5000, 6000, 5000], "points": [
  {"id": "Dungeon118", "type": "shrine", "icon": "Dungeon", "name": "To Quomo Shrine",
   "x": -4022.13, "y": 301.09, "z": -3711.7, "travel": true,
   "warpDest": "StartPos_CDungeon118", "warpMap": "MainField/A-1",
   "flags": {"found": "Location_Dungeon118", "open": "Open_Dungeon118",
             "clear": "Clear_Dungeon118", "enter": "Enter_Dungeon118"},
   "flag": "Open_Dungeon118", "flagNote": "inferred: ..."}
]}
```

- Source: `LocationMarker` in `Map/MainField/Static.smubin` (in `Pack/Bootup.pack`). Shops (no
  message id of their own) are left out. 178 points: 120 shrines, 15 towers, 15 stables,
  9 villages, 8 Divine Beast markers (entrance and cleared, 2 per beast), 10 landmarks (the two
  tech labs, the Shrine of Resurrection, Hyrule Castle, checkpoints such as the Gerudo Desert
  oasis), plus the travel medallion.
- `id`: the marker's message id (`DungeonNNN` for shrines, `TowerNN`, `HatenoLabo`, ...); a
  second marker with the same id gets `@<warpDest>` (the Divine Beasts).
- `type`: `shrine`, `tower`, `stable`, `village`, `divine_beast`, `landmark`, `travel_medallion`
  (as in `botw/1`); `icon` keeps the game's own icon name (`Dungeon`, `Hatago`, `Labo`,
  `RemainsWind`, ...).
- `name`: from `StaticMsg/LocationMarker.msbt` in the player's English (US) messages
  (`Pack/Bootup_USen.pack`); `null` when there is none (the travel medallion).
- `travel`: the marker has a warp destination (`WarpDestPosName`) in the data. This is what the
  data says, not a rule of the game: stables and most villages have none; the game decides at
  travel time.
- `flags`: the game-data flags (from `GameData/gamedata.ssarc`) that exist for this place:
  `found` = the marker's own `SaveFlag` (an s32 location state; for towers
  `Location_MapTower<NN>`), `open` / `clear` / `enter` = `Open_<id>`, `Clear_<id>`, `Enter_<id>`
  when they exist, `activated` = `MapTower_<NN>` for tower `Tower<NN>`. `flag` is the unlock
  flag: for towers `MapTower_<NN>` (the activation flag, not the `Location_` one), else
  `Open_<id>` where it exists (**inferred** from the name), else the `SaveFlag` (whose unlocked
  values are not in the static data); `flagNote` says which.
- Ids are exactly what the game module sends: towers `Tower<NN>`, shrines `Dungeon<NNN>`;
  `check` reports any tower or shrine id of another form.
- The travel medallion has no fixed place: `x/y/z` are `null`; `flags.found` =
  `IsGet_Obj_WarpDLC`, `flags.position` = `WarpDLC_DestPos` (a vector in the save).

## Reveal: `tiles_hidden/`, `regions.json`, `labels.json`

The game shows only what the player has revealed: the map is a 12 x 10 grid of 1000-unit cells,
the game keeps a 15-bit mask (bit n-1 = tower n activated), and each cell has a finished picture
per subset of the towers that touch it (`UI/MapTex/MainField`, `MainFieldArea.byaml`): the plain
one when all are on, `_0` when none is (a dark blue grid, no icons or names), `_<subset>`
otherwise. The `reveal` part builds what the app needs to draw the same:

- `tiles_hidden/`: a tile pyramid of the `_0` pictures, same layout and `meta.json` as `tiles/`.
  Like the game's own far views, levels 0-5 come from the 840 px pictures (`MapTex1_`), whose grid
  lines stay bold when small; level 6 (1.4 px per unit, `--hidden-zoom 6`, the default) from the 3000 px
  ones (levels 0-5 are about 75 MB, level 6 adds about 160 MB). The app scales it up past that.
- `tiles_cells/`: for every cell with more than one tower, the picture for each proper subset of its
  towers (328 pictures), each a pyramid of its own, `<cell>_<s>/<z>/<x>/<y>.png` (`s` = the subset's
  mask, e.g. `H-4_5`), tiles of 375 px, level z splits the cell into 2^z x 2^z tiles; levels -1 and -2
  are the whole cell in one 187 / 93 px tile, for whole-map views. `--cells-zoom`
  sets the deepest level: 1 (default, 750 px per cell = 0.75 px per unit, 199 MB), 2 (1.5 px per unit,
  about 650 MB), 3 (3 px per unit, about 1.4 GB; level 0 alone is 52 MB, level 1 adds 152 MB).
  `meta.json`: `{"tileSize", "minZoom", "maxZoom", "cell", "masks": {"<cell>": mask for all 120 cells}, "variants":
  ["<cell>_<s>", ...]}`. The pictures hold the game's own edge and glow; a cell shows `s = R & mask`
  (R = the activated towers' bits) as the plain tiles when `s` is the whole mask, `tiles_hidden/` when 0,
  else this picture. Past its deepest level a partly revealed cell is scaled up, so it is softer than
  the plain tiles (3 px per unit) at the closest zoom.
- `regions.json`: `{"version": 1, "regions": [{"id": "rg:01", "tower": 1, "cells": "<120 chars>",
  "polygons": [[x0, z0, x1, z1, ...], ...]}, ...]}` for the 15 towers (`rg:01`..`rg:15`, the
  module's region ids). Outlines are in world units, traced from where the picture for a tower
  alone differs from `_0` (at 2.4 units per pixel, grown by a pixel so neighbors overlap, simplified
  to about 2 units); fill them even-odd (rings include holes). `cells` says per cell (row by row
  from the north-west) whether the region does not touch it (0), covers it (1) or part of it (2).
  The outer strip of the map has real edges in the pictures, which is why they, and not the
  game's tower-area table, are the source. The three cells with extra looks (H-2, I-3, J-3) are left out.
- `labels.json`: `{"version": 1, "labels": [{"id", "name", "x", "z", "showLevel", "type", "region"}]}`,
  the 491 area names of `Map/MainField/Location.smubin` (names from `StaticMsg/LocationMarker.msbt`).
  `region` (1..15) is the tower region the label lies in; `showLevel` bit k = shown at zoom step k
  (0 whole map .. 3 closest; the game shows a 4 as 4 | 8). `type` is a style class, only 6 (a big
  region name) is known.

The app (`MapView.qml`, `MapReveal.js`) draws each cell's own picture by that rule, with plain images
only (no mask, blur or shader effect); only points the game has discovered; only the labels of
revealed regions. "Show everything" in the app's settings draws the whole map. `regions.json`'s
outlines are no longer drawn; the labels use the region numbers.

## `items.json`

```json
{"version": 1, "source": "...", "names": {"Item_Fruit_A": "Apple", "Weapon_Sword_001": "Traveler's Sword", ...}}
```

- The display names of the inventory items, keyed by the internal item name (the part of a
  `botw/1` item key after `item:` and before the first `|`, as in `icons/`).
- Source: the `<ItemName>_Name` labels of `ActorType/*.msbt` in the player's English (US) messages
  (`Message/Msg_USen.product.ssarc` in `Pack/Bootup_USen.pack`), kept for the actors that have an
  inventory icon in `UI/StockItem` (a dyed `<ItemName>.NN` icon counts for `<ItemName>`). 1.9.0:
  728 of the 777 item names behind the 1559 icons have a display name; the other 49 are internal
  or unused (`NoImage`, `dyecolor_00`, unused cook results, test weapons, ...).
- `dishNames` and `elixirs` (cooked dishes): the game shows a dish as its effect's adjective plus the dish's own
  name, and the elixir `Item_Cook_C_17` as the adjective plus its base name, with a picture per effect.
  Both come from `StaticMsg/CookEffect.msbt` (`<Effect>_Name`, USen; the genders and plural are identical in
  English) and `ActorType/CookResult.msbt` (`Item_Cook_C_17_BaseName` = "Elixir"), and the pictures are the
  game's `UI/StockItem/Item_Cook_C_17_<Effect>` icons (11 coloured bottles, already in `icons/`):

  ```json
  "dishNames": {"extra_hearts": "Hearty", "heat_resist": "Chilly", "cold_resist": "Spicy", "shock_resist": "Electro",
                "fire_resist": "Fireproof", "attack_up": "Mighty", "defense_up": "Tough", "stealth": "Sneaky",
                "speed": "Hasty", "stamina": "Energizing", "extra_stamina": "Enduring"},
  "elixirs": {"speed": {"name": "Hasty Elixir", "icon": "icons/Item_Cook_C_17_AllSpeed.png"},
              "fire_resist": {"name": "Fireproof Elixir", "icon": "icons/Item_Cook_C_17_Fireproof.png"}, ...}
  ```

  Keys are the module's effect kinds; `hearts` (a dish that only restores hearts) has no adjective and no
  entry. A dish's shown name is `dishNames[kind] + " " + names[<ItemName>]` ("Mighty Mushroom Skewer"); an
  elixir's is `elixirs[kind].name`, drawn with `elixirs[kind].icon` (`names["Item_Cook_C_17"]` is the plain "Elixir",
  its own icon the generic bottle). The game's encyclopedia (`StaticMsg/Reference.msbt`) calls two of them
  "Cooling" and "Warming Elixir"; the item names above follow the adjective rule.
- `power`, `stack`, `shots` (what the pause menu's tile shows besides the picture), from `Actor/ActorInfo.product.sbyml`
  (1.9.0: 308 powers, 241 of 765 items stackable, 6 bows with a burst):

  ```json
  "power": {"Weapon_Sword_001": 5, "Weapon_Bow_001": 5, "Weapon_Shield_001": 2, "Armor_001_Head": 3, ...},
  "stack": {"Item_Roast_03": true, "NormalArrow": true, "Item_Cook_A_01": false, "Weapon_Sword_001": false, ...},
  "shots": {"Weapon_Bow_013": 3, "Weapon_Bow_040": 2, ...}
  ```

  `power` is the base power the tile code reads by the item's kind (profile): weapons and bows `attackPower`, shields
  `weaponCommonGuardPower`, armor `armorDefenceAddLevel` (each armor upgrade tier is its own item with its own value);
  arrows, materials, food and key items have none. The tile shows base plus the modifier's bonus as one number. The Master
  Sword (`Weapon_Sword_070`) is a special case in the game (its value also depends on the trials and on its true form,
  `masterSwordTrueFormAttackPower` 60); the file has the base 30. `stack` is true for an actor with the tag `CanStack`
  (hash 0x9b44906f): the tile writes "xN" for it whatever N is (also "x1"), and never for the others (cooked dishes,
  weapons, bows, shields, armor). `shots` is a bow's burst (`bowLeadShotNum` when `bowIsLeadShot`, else `bowRapidFireNum`
  when `bowIsRapidFire`), kept for 2, 3 and 5 shots, the sizes the tile has an icon for. The app's service adds `power`,
  `stack` and `shots` to an inventory item that came without them (a value the module sends wins).
- `desc`, `effectDesc`, `elixirDesc` (the item description): the game's own English text, line breaks included.
  `desc` is `{ItemName: text}` from the `<ItemName>_Desc` labels (694 items; a cooked dish's text is its own,
  "This simple mushroom-packed skewer has its colorful presentation to thank for its appeal."). The game shows a
  **cooked dish** as its effect sentence and then its own text, and an **elixir** as the elixir text for its effect
  (the elixir `Item_Cook_C_17` has no `desc` of its own). The effect texts, by the module's effect kinds and the level
  (`"1"` low, `"2"` mid, `"3"` high; a kind lists the levels the game has a text for, the others have only `"1"`):

  ```json
  "effectDesc": {"shock_resist": {"1": "Grants low-level electricity resistance.\n", "2": "Grants mid-level electricity resistance.\n",
                                  "3": "Grants high-level electricity resistance.\n"},
                 "stamina": {"1": "Instantly refills some of your Stamina Wheel.\n"}, ...},
  "elixirDesc": {"fire_resist": {"1": "Grants a fireproof effect, which prevents your\nbody from catching fire.\nBe sure to pack this when venturing out\nto explore Death Mountain.", "2": "..."}, ...}
  ```

  The sentence ends with a line break, so the dish text is `effectDesc[kind][level] + desc[ItemName]`, exactly the
  game's panel ("Grants high-level electricity resistance." then the dish's text). `extra_hearts`, `stamina` and
  `extra_stamina` have one text each; `heat_resist` and `cold_resist` levels 1 and 2; `fire_resist` 1 and 2
  (2 = "high-level"). A level the game has no text for uses the highest one below it.
- The game module may send items without a `name`; `app/service.py` fills it in from here
  (`app/PROTOCOL.md`, "Item names").

## `recipes.json`

```json
{"version": 1, "source": "...", "heartsMul": 2.0,
 "groups": {"CookFruit": {"label": "fruit", "items": ["Item_Example_A", ...]}, ...},
 "ingredients": {"Item_Example_A": {"hp": 2}, "Item_Example_B": {"hp": 3, "fx": "cold_resist", "pts": 1}, ...},
 "names": {"Item_Example_A": "Example Fruit", "Item_Cook_Example": "Example Pie", ...},
 "dishes": [{"id": "Item_Cook_Example", "name": "Example Pie", "variants": [
   {"slots": [{"items": ["Item_Example_A"]}, {"groups": ["CookMushroom"]}], "hb": 4}]}]}
```

- Source: `Cooking/CookData.sbyml` (in `Pack/Bootup.pack`) for the recipes and `Actor/ActorInfo.product.sbyml`
  (a plain file in the RomFS) for the groups and the ingredients' values. CookData names every dish,
  ingredient and group by the CRC32 of its name: the actors are found by hashing the names in ActorInfo,
  the group tags by hashing the eight tag names the builder knows (`CookFruit`, `CookMeat`, `CookFish`,
  `CookPlant`, `CookMushroom`, `CookInsect`, `CookEnemy`, `CookOre`); one more tag in CookData (a plant
  twin) is carried by no actor and left out.
- `groups`: a tag and the inventory items that carry it (in ActorInfo each actor lists its tags). `label`
  is our word for it.
- `dishes`: one entry per dish, sorted by name, with one or more `variants` (the game has several recipes for
  some dishes), fewest slots first. A variant is a list of up to 5 `slots`; each slot is filled by one
  carried item that is one of its `items` or a member of one of its `groups`. `hb` is the recipe's heart bonus
  (quarter hearts, may be negative). `single`: the recipe for one ingredient cooked alone (CookData
  `SingleRecipes`, where every name listed is one way to fill the one slot); a single recipe that a normal
  one already spells out is dropped.
- `ingredients`: every item a slot or group names. `hp` = `cureItemHitPointRecover` (quarter hearts),
  `fx` = `cureItemEffectType` as a `botw/1` effect kind and `pts` = `cureItemEffectLevel`, both only where the
  ingredient has an effect. `heartsMul` = CookData `System.LRMR`.
- Only what the inventory can hold: a dish or ingredient without a display name or an inventory icon is left
  out, and a variant with a slot nothing fills is dropped.
- What the effects show, and what is left out, is in [`COOKING.md`](COOKING.md).

## `theme/theme.json`

```json
{"version": 1, "source": "...",
 "colors": {"text": "#fffcc6", "panel": "#c8000000", ...},
 "fonts": {"body": {"file": "fonts/WayfarerGameFont.ttf", "family": "Wayfarer Game Font", "source": "..."}, ...},
 "images": {"slot": {"file": "slot.png", "size": [20, 20], "slice": [6, 6, 6, 6]}, ...},
 "colorSources": {"text": "PaIconBtn_00:T_ItemNum_00", ...},
 "imageSources": {"slot": "PaIconBtn_00 W_Base_01 + W_BaseLine_00", ...},
 "problems": ["..."]}
```

- All from `Layout/Common.sblarc` in `Pack/Bootup.pack`: the UI layouts (BFLYT), their
  animations (BFLAN) and every UI texture (`timg/__Combined.bntx`, 927 textures: BC4/BC5 alpha
  masks, some BC1/BC3/RGBA8).
- `colors`: `#rrggbb` or `#aarrggbb`. **No color is guessed**: each is a material color of a
  named pane in a named layout, or a frame of that layout's color animation (`colorSources`).
- `images`: `file` is relative to `theme/`. `slice` is the 9-slice border (left, top, right,
  bottom) for a QML `BorderImage`; images without `slice` are icons. Frames are built the way the
  game draws its one-frame windows: the window's corner texture tinted with its material
  (`out = black + (white - black) × texel`), mirrored to the four corners, its inner edge
  stretched along the sides, and the content material's color in the middle; the corner
  texture's empty outer margin is trimmed so the frame starts at the image edge. Drawn at one
  source pixel per app pixel times the app's scale, they matched the game's proportions in the
  renders, so no per-image `scale` is set.
- `fonts`: converted from the player's files (see "Fonts").
- `problems` (only when something could not be built): the names left out and why.

## Theme names

The names `docs/DESIGN.md` ("Game theme names") lists, and where each comes from. Names the app
does not know are extras; names the app knows but the build does not make fall back in the app.

### Colors

| Name | Value | From (layout:material) |
|---|---|---|
| `background` | `#000208` | AppSystemWindow_00:P_BG_03 |
| `surface` | `#00050e` | Pa_AppMapOpenEf_00:P_DummyMapOpenBg_00 |
| `panel` | `#c8000000` | PaIconBtn_00:W_Base_01C (inventory slot base) |
| `raised` | `#0a0a0a` | PaCommonBtnThin_00:W_Base_00C |
| `pressed` | `#141414` | PaCommonBtnThin_00:W_BaseLine_02C |
| `border` | `#dcfffcc6` | PaIconBtn_00:W_BaseLine_00LT at PaIconBtn_00_Select frame 1 |
| `borderQuiet` | `#141414` | PaCommonBtnThin_00:W_BaseLine_02LT |
| `text` | `#fffcc6` | PaIconBtn_00:T_ItemNum_00 |
| `textDim` | `#586f73` | AppMap_00:T_Text_00 |
| `accent` | `#007fff` | PaAppMapCursor_00:T_Name_00 |
| `select` | `#fffcc6` | PaIconBtn_00:Window_00LT (the cursor) |
| `lit` | `#fffcc6` | PaCommonBtnThin_00:W_Decide_00C (alpha 255; the layout fades it in) |
| `litText` | `#0a0a0a` | PaCommonBtnThin_00:W_Base_00C |
| `icon` | `#fffcc6` | PaCategoryBtnS_00:P_Icon_00 |
| `danger` | `#ff1414` | AppCamera_00:T_Full_00 |
| `heart` | `#ff0c0c` | PaHeartTraceGaugeSlim_00:P_Full_01 |
| `stamina` | `#00ff4c` | PaGanbariGauge_01:P_FullL_00 |
| `good` | `#21da4f` | MessageGet_00:T_Text_00 |
| `bad` | `#ff0c0c` | PaHeartTraceGaugeSlim_00:P_Full_01 |
| `scrim` | `#c8000000` | PaIconBtn_00:W_Base_01C |
| extras: `equipped` `#0048ff`, `newMark` `#ffb200`, `mapPointOff` `#ff9600`, `mapPointOpen` `#0096ff`, `mapTown` `#967828`, `mapPlayer` `#f5f506`, `mapStamp` `#ecec1d`, `mapName` `#967828` | | see `colorSources` |

Not made: `dangerText` (the app falls back).

### Frames (9-slice)

| Name | From |
|---|---|
| `slot`, `slotPressed`, `slotEquipped` | PaIconBtn_00 (the inventory slot): W_Base_01 + W_BaseLine_00; pressed = the slot's `_Select` animation frame 1; equipped = W_Equip_02 (blue) |
| `select` | PaIconBtn_00 Window_00LT: the cursor (Nt_CursorS_00 with its glow), no fill |
| `button`, `buttonPressed`, `buttonPrimary` | PaCommonBtnThin_00: W_Base_01 + W_BaseLine_02; W_Base_00 + W_BaseLine_01; W_Decide_00 (lit) |
| `tab`, `tabActive`, `tabPressed` | PaCommonBtnThin_00: W_Base_01; W_Decide_00 (lit, because the app draws the chosen tab's label in `litText`); W_Base_00 |
| `categoryTab`, `categoryTabActive` | no frame; lit color at 40 % alpha (our choice, so the `icon`-colored icon and the `litText` label both read) under the game's chosen-category corner lines (PaCategoryBtnS_00 P_Line_00, Nt_PauseCorner_00 at half size) |
| `mapButton`, `mapButtonPressed`, `mapButtonActive` | PaAppMapStampListBtn_00: W_Base_01 + W_BaseLine_03 (blue line); W_Base_00 + W_BaseLine_00; W_Decide_00 (light blue) |
| `panel` | PaIconBtn_00 W_Base_01 |
| `dialog` | PaAppMapStampListBtn_00 W_Base_01 + W_BaseLine_00 |
| extra `categoryTabCorners` | the game's own chosen-category look alone (corner lines, no fill) |

Not made (the app falls back to `panel` / the button ones): `topBar`, `bottomBar`, `card`, `details`, `toast`,
`toastBad`, `chip`, `chipDanger`, `buttonDanger`, `categoryTabPressed`.

### Icons

| Name | From |
|---|---|
| `icon_weapons` … `icon_key` | Nt_PauseIconL_00..06 (sword, bow, shield, armor, apple, pot, star) in PaCategoryBtnS_00 P_Icon_00's color; `icon_arrows` = Nt_PauseIcon_08 |
| `map_shrine`, `map_tower`, `map_lab`, `map_start`, `map_divine_beast` (+ `_water`, `_fire`, `_electric`) | the map icon layouts (PaMapIconDungeon_00, …) with shadow and icon layers, at their `_Color` animation's last frame (blue, `#0096ff`); `_off` = frame 0 (orange, `#ff9600`) |
| `map_stable`, `map_village`, `map_castle`, `map_landmark`, `map_travel_medallion` | PaMapIconHatago_00, PaMapIconVillage_00, PaMapIconCastle_00, PaMapIconEtc_00, PaMapIconWarpDLC_00 (one look; `_off` is the same image) |
| `pin_red`, `pin_blue`, `pin_yellow`, `pin_green`, `pin_purple` | PaMapIconBtn_00 N_MapPin_00..04: the picture pane (P_Icon_09, 10, 24, 25, 26: Nt_MapPinNewFL_00 and Nt_MapPinNew2..5FL_00, the rune of each color, in the pane's white) over its shadow pane (P_Sh_06, 08, 09, 10, 11), each at the layout's own size, shadow at most 1.5 times the rune wide. The group order is the enum order Red, Blue, Yellow, Green, Purple: their glow colors are red, blue, orange-yellow, green and violet, and the stamp list's color animation (PaAppMapStampListBtn_00_TexPattern frames 6..10) steps through the same five. The layout draws the "yellow" pin in (255, 112, 83), close to the red one's (255, 110, 90); the runes differ |
| `pin_stamp_0` .. `pin_stamp_8` (BotW kinds 27..35) | PaMapIconBtn_00 P_Stamp_00 over P_StampSh_00 (black, pane alpha 150) at the frame of PaMapIconBtn_00_TexPattern that picks their texture: sword, bow, shield, pot, star, chest (frames 15..20: Nt_PauseIconL_00, 01, 02, 05, 06, Nt_StampIconTBoxL_00), skull, leaf, gem (frames 34..36). The frames follow the stamp menu's slot order (slots 0..5, 11..13), which the module's kinds follow. `pin_stamp_9` (kind 36, no menu button, not placeable by hand) is frame 37, past the last key, so it repeats the gem |
| `pin_death` | PaMapIconBtn_00 P_IconDead_00 (Nt_MapDeadIconL_00, red (200, 0, 0)) |
| `pin_challenge`, `pin_guide` | the yellow ring: PaMapIconBtn_00 N_IconChallenge_00 (P_Icon_08 over P_Sh_07, pane alpha 200); and the PaMapIconChallenge_00 ring (P_Icon_00 over P_Sh_00) that PaMapIcon_00's part Pa_MapIconPointGuide_00 instantiates (the part overrides nothing, so the game's quest marker and challenge marker share one picture) |
| `pin_medallion` | the same image as `map_travel_medallion` |
| `pin_pin` | PaMapIconBtn_00 P_Icon_09 (Nt_MapPinNewFL_00) |
| `pin_star`, `pin_skull`, `pin_leaf`, `pin_gem`, `pin_chest` | the stamp textures in PaMapIconBtn_00 P_Stamp_00's color (the app's own pin picker; the game's stamps are `pin_stamp_N`) |

The markers the game draws (`pin_red` .. `pin_medallion`, `pin_stamp_*`) have `"anchor": [0.5, 0.5]` in `theme.json`: the map point is the image's center (the runes, stamps and rings are centered on their point). The older pin images have no anchor and keep the pin's tip as the point.
| `player` | PaMapIconPlayer_00 shadow + icon (points up) |
| `heart` | Nt_HeartNew_00 in PaHeartTraceGaugeSlim_00 P_Full_01's color |
| `fx_<kind>` for the food effects `attack_up`, `defense_up`, `cold_resist`, `heat_resist`, `shock_resist`, `fire_resist`, `speed`, `stealth`, `stamina`, `extra_stamina` | the pause menu's own effect textures (`Nt_PauseIconAttack_00`, `ShieldUp`, `Cool`, `Hot`, `Elect`, `Fire`, `GoGo`, `Noise`, `Ganbari_04`, `GanbariRe`), picked by their shape in a render, in PaCategoryBtnS_00 P_Icon_00's color |
| `heartQuarter1` .. `heartQuarter4`, `heartMissing` | the `heart` image without its empty margin, cut into its four quadrants (each reaching 2 pixels past the middle lines, so no seam shows), clockwise from the top right (the game's gauge sweeps from the top, right half first: PaHeartTraceGaugeSlim_00_GaugeRatio), and the same shape in a neutral grey (112, 112, 112 at 70%; our choice) for a quarter that is missing. The status bar draws a heart as `heartMissing` with the filled quarters over it |
| extras: `heartEmpty`, `stamina` (the stamina wheel), `rupee` | PaHeartTraceGaugeSlim_00, PaGanbariGauge_01, PauseMenuInfo_00 |
| `tileFx_<kind>` (11), `descFx_<kind>` | the effect mark of an inventory tile (top left) and the same icon of the description row (once per effect level) (the part `PaIconBtnSpIcon_00`: its picture and color come from the animation `PaIconBtnSpIcon_00_TexPattern`, frame per effect (`extra_hearts` yellow heart, `cold_resist` blue snowflake with an arrow, `heat_resist` orange sun with an arrow, `shock_resist` yellow bolt, `speed` blue shoe/arrow, `attack_up` white sword, `defense_up` white shirt, `stealth` purple waves, `extra_stamina` yellow ring, `stamina` green ring, `fire_resist` red flame). 48 x 48; drawn at 32 x 32) |
| `tileHeart` | the small heart at the top right of a tile (the item restores hearts) (`PaIconParamLB_00` P_HeartMark_00's picture (Nt_HeartNewS_00), 24 x 24, drawn 22 x 22, in the red of `descHeart` (the layout's own color for it is a dark red, (64, 3, 3), which does not match the reference recording)) |
| `descHeart`, `descHeartQuarter1..4`, `descHeartNone`, `descHeartExtra` | the heart row of the description: a red heart, its quarters (as `heartQuarter1..4`, clockwise from the top right), a black heart for an item that restores none (an elixir), a yellow heart (`PaPauseInfoParam_04` P_Icon_00 / P_IconInv_00 and `PaPauseInfoParamCook_00` P_ExHeart_00 (Nt_HeartNew_00), 48 x 48, drawn 32 x 32) |
| `tilePowerPill` | the pill behind the power number at the bottom right of a tile (`PaIconParamLB_00` W_SubBase_00: black, corner texture CornerR3_00, with the faint outline W_BaseLine_00 (pane alpha 8) over it). 9-slice, 20 x 20, slice 6 |
| `tileBurst_2`, `tileBurst_3`, `tileBurst_5` | the burst icon of a bow with 2, 3 or 5 shots (`PaIconParamLB_00` P_NumberIcon_00: the textures `Nt_Numberx2_00`, `x3`, `x5` its animation `PaIconParamLB_00_Number` picks, in the part's color). 26 x 22, drawn 19.5 x 16.5 |
| `descTimer` | the hourglass in front of the effect duration (`PaPauseInfoParamCook_00` P_ClockIcon_00 (Nt_ClockIcon_00), green, 24 x 24, drawn 18 x 18) |

`theme.json` also has `tileLayout` and `descLayout`: where the game puts these in a tile and in the row, from its
pane positions (`bflyt.panes`). A tile is 90 x 90 (`PaIconBtn_00`); every box is `{center, size, topLeft}`, the
center in px from the tile's center with y up, `topLeft` from its top-left corner with y down:

```json
"tileLayout": {"size": [90, 90],
  "icon":   {"center": [0, 0],     "size": [76.8, 82],  "topLeft": [6.6, 4]},
  "effect": {"center": [-28, 29],  "size": [32, 32],    "topLeft": [1, 0]},
  "heart":  {"center": [30, 30],   "size": [22, 22],    "topLeft": [64, 4]},
  "count":  {"times":  {"center": [-10, -29], "size": [50, 23], "topLeft": [10, 62.5]},
             "number": {"center": [0, -28],   "size": [50, 23], "topLeft": [20, 61.5]}, "align": "left"},
  "power":  {"pill":   {"center": [27, -33], "size": [40, 28], "topLeft": [52, 64]},
             "number": {"center": [27, -33], "size": [30, 22], "topLeft": [57, 67]},
             "burst":  {"center": [39, -23], "size": [19.5, 16.5], "topLeft": [74.2, 59.8]},
             "fontSize": [15.6, 19.5], "color": "#fffcc6", "align": "center", "italic": false}},
"descLayout": {"heart": {"size": [32, 32], "step": 20}, "effect": {"size": [32, 32], "step": 20},
  "extraHeart": {"size": [32, 32]}, "timer": {"icon": [18, 18], "textOffset": 7, "format": "m:ss"}}
```

The count is the text "x3" (the "x" and the number are two text panes of the game's UI font, left-aligned in 50 x 23 panes, drawn
for every stackable item, also for one: `items.json` `stack`); there is no texture for it. The power badge (the tile's part
`Pa_Param_00` = `PaIconParamLB_00`) is the pill `tilePowerPill` with the number (the text pane `T_Num_00`, 15.6 x 19.5 font, upright,
centered in its 30 x 22 pane, the text material's cream color) for weapons, bows, shields and armor, and the bow's burst icon
(`tileBurst_N`) over its right end; the game draws no attack or defense icon there. The number is base plus the modifier's bonus
in one text of one color: the tile code adds the value of an attack-up (weapons and bows) or guard-up (shields) modifier and does not
tint it (the layout and its animations have no second color for the text); the modification itself shows in the effect mark top left. The description row is hearts 20 px apart, then one effect icon per level
20 px apart (the later over the earlier), then the hourglass and the duration as `m:ss` in the timer's green.
The game's tile fills with `PaIconBtn_00`'s window pieces (the existing `slot` frames).

Not made: `icon_map`, `icon_inventory`, `pin_heart`, `pin_eye`, `equipped` (no matching game
texture found; the app falls back).

### Fonts

| Name | File | From |
|---|---|---|
| `body`, `title` | `fonts/WayfarerGameFont.ttf` | `Font/Font_US.sbfarc` → `Normal_00.bffnt`: the US UI font is a bitmap font (anti-aliased glyphs on two 1024 px BC4 sheets). Each glyph's coverage is traced at 50 % with marching squares and written as an outline TrueType font (964 glyphs: Latin, Latin-1, Greek, Cyrillic, symbols, kana and the kanji the game uses). The sheet layout is found by matching the glyph widths to the font's own width table. |
| `glyphs` (extra) | `fonts/ZeldaGlyphs-v2-Deco.otf` | `Font/ZeldaGlyphs-v2-Deco.sbfotf`, decoded (the game's `.bfotf`/`.bfttf` files are plain fonts XORed with a key after an 8-byte header) |

The family name is ours ("Wayfarer Game Font", the app's earlier name, kept because JiNX's builder writes the same) and the files carry no game name.

## Tears of the Kingdom (`--game totk`)

Same idea as BotW, for TotK 1.4.3: a build from the player's own RomFS dump into the game's data
folder (`dataDir/totk-1/`, see `PROTOCOL-TOTK.md`). Python 3.9 or newer; the standard library plus
one zstd decoder (below). The files are mostly zstd compressed with the game's dictionaries, so the
RomFS needs `Pack/ZsDic.pack.zs`.

```
tools/assets/jinx-companion-assets build --game totk --out <dataDir>/totk-1 [--romfs <dump>/romfs] [--only points,items,icons,recipes,tiles,reveal,theme] [--jobs N]
tools/assets/jinx-companion-assets check --game totk --out <dataDir>/totk-1
tools/assets/jinx-companion-assets scan  --game totk --romfs <dump>/romfs [--deep] [--out files.tsv]
```

`--out` is the game's folder itself. Dump the RomFS in JiNX as for BotW (title id `0100F2C0115B6000`,
version 1.4.3, **Full**): `~/.local/share/JiNX/dump/0100F2C0115B6000/romfs`. `scan` lists every file of a
dump with the kind found inside it (after zstd or Yaz0), its unpacked size and, with `--deep`, the
members of each pack; it is how the files below were found. The decoding uses all cores for pictures
(`--jobs`).

Measured on an Apple M-series computer (12 cores, system Python 3.9, libzstd through ctypes): points, items and
recipes about a second each, icons 73 s, tiles 14 min, reveal 25 min, theme 1 s. Size: **about 2.1 GB**.

### Layout

```
totk-1/
  assets.json   points.json   items.json   recipes.json
  icons/<ItemName>.png  icons/index.json          6891 icons, 128 px, 114 MB
  theme/theme.json  theme/*.png  theme/fonts/     99 images, 29 colors, 3 fonts, 3.7 MB
  sky/  surface/  depths/                         one folder per layer:
    tiles/ tiles_hidden/                            the map and its unrevealed look, levels 0 to 7 / 0 to 6
    tiles_cells/ regions.json                       surface and sky only
    labels.json                                     the area names
    reveal.json                                     depths only
```

Sizes: `tiles/` 484 MB (surface), 385 MB (sky), 423 MB (depths); `tiles_hidden/` 128, 195 and 120 MB; `tiles_cells/` 150 MB (surface) and 168 MB (sky); 79,580 files in all.

### The map (`<layer>/tiles/`, the same pyramid as BotW)

`UI/Map/MainField/<G|S|U>_<col>-<row>_<lod>[_<letters>][_<state>].bntx.zs`: **G** is the surface, **S** the
sky, **U** the depths; 12 x 10 cells of 1000 units, `col` 00..11 and `row` 00..09 (x -6000..6000, z
-5000..5000, as BotW, checked with the points below); `lod` 00..04 is 3000, 840, 300, 135 and 27 px (ASTC
12x12 / 8x8 / 4x4). Levels 0 to 7 as in `tiles/meta.json` of BotW (level 7 = 3 px per unit); the plain tile
is the cell's picture with every region revealed. A few cells have two looks of the terrain (`_A`, `_B`:
for example the Lightning Temple's pyramid is in A); `A` is used (`B` and the nested `_A_A` ... of two
sky cells, whose short names are overlays on black, are not made). The depths have one picture per cell.

### The reveal (`tiles_hidden/`, `tiles_cells/`, `regions.json`, `labels.json`)

**Surface and sky.** The game keeps one flag per Skyview Tower region (15, the ids `rg:01` .. `rg:15`
are the numbers of `UI/Map/MainFieldOpenMask/G_OpenMask_NN`). A cell has a finished picture for every
state of the regions it touches: the letters of the file name, one T (revealed) or F (not) per region in
the order of the region numbers. So, exactly as for BotW and with the same file layout:

- `tiles_hidden/`: all letters F, the game's own unrevealed look (a dark grid with the coast and the region
  borders in blue). Levels 0-5 from the 840 px pictures, 6 from the 3000 px ones.
- `tiles_cells/<cell>_<s>/`: the picture for each proper nonempty subset `s` of a cell's regions (a bit mask,
  bit n-1 = region n), 750 px per cell. `meta.json`: `masks` (every cell's mask, cell names `Z-0` .. `K-9` as in
  `app/MapReveal.js`) and `variants` (268 per layer). A cell shows `s = R & mask` of the revealed regions R:
  `tiles/` when `s` is the mask, `tiles_hidden/` when 0, else `tiles_cells/<cell>_<s>/`.
- `regions.json` (`rg:01`..`rg:15`, `polygons` in world units, `cells` the 120-character table): the
  outlines are traced from the OpenMask pictures (7.4 units per pixel, simplified to 7 units); the sky has
  the same regions and the same file.
- `labels.json`: the `District` and `Spot*` markers of `Banc/MainField/LocationArea` with their English
  names (`Mals/USen.Product.*.sarc.zs`, `LocationMsg/Location.msbt`), 568 on the surface, 25 in the sky.
  `showLevel` is the marker's `TargetZoomLevel` (Farthest = bit 0 ... Nearest = bit 3); a marker without one
  gets 3 (districts), 6 (cities, big spots), 12 (middle) or 8 (small): **our choice**, the files give none.
  `region` is the tower region the label lies in; `type` 6 for a district, else 0.

How the regions are found: the OpenMask pictures are cropped to a whole number of cells (135 px per cell)
but their place in the grid is not stored. Each is laid where "region NN revealed" differs from "none
revealed" (the pictures at 27 px per cell, the best of 12 x 10 places by overlap; mean overlap 0.80 to 0.94 for
the 15), which also says which letter of each cell is which region. In every one of the 120 cells the
letters come out in ascending region order. The cells K-6 and K-7 have one more letter than a region
reaches them with, which is not one of the 15 and stays "revealed" in all the pictures (their mask has one
bit); the sky's cell letters are the surface's (checked: same number of letters in all but two sky cells,
which get mask 0 there).

**Depths.** There are no regions: the game reveals the Depths with circles around the Lightroots and has no
picture per state. `tiles_hidden/` is the unrevealed look of the surface (cell Z-0's picture, a dark blue grid
with nothing on it), used on every cell; `reveal.json` is `{"version": 1, "kind": "circles", "radius": null,
"circles": [{"id", "x", "z"} ...]}` with the 120 Lightroots (`CheckPoint000` ... the same ids as `points.json`). The
radius is **not in these files**; the app draws its own until the module reports the real reveal. The
depths' `labels.json` (114 names) has no regions.

**What the app does with it** (`app/service.py`, `app/MapReveal.js`, `app/MapView.qml`): a layer with no `regions.json`
but a `reveal.json` of circles gets a reveal `{"kind": "circles", "radius", "circles": [{id, x, z}], "labels": [...]}`
(the depths' `labels.json` is read as it is). The Depths draw `tiles_hidden/` everywhere and, around each circle whose
Lightroot the module reports activated (a map point with the circle's `id` that is `unlocked` or `discovered`), the real
`tiles/` inside the circle: a stack of horizontal strips, each an Item that clips to its rectangle (no mask or shader;
a rounded Rectangle does not clip its corners in Qt Quick). With `radius: null` the app uses
`DEFAULT_LIGHT_RADIUS` (450 units, `MapReveal.js`), a stand-in until the module reports the game's own. The depths' area
names show inside a lit circle; "Show everything" draws the whole map. `cave` and `well` points get their own glyphs
(`map_cave` and `map_well` from the theme when it has them) and show close up like landmarks.

### Points (`points.json`)

`Banc/MainField/LocationArea/MainField.locationarea.byml` and `Banc/MinusField/LocationArea/MinusField.locationarea.byml`
(BYML, zstd) list the map's markers by category with the game's Location name and a position; the English
names are `Mals/USen.Product.*.sarc.zs` `LocationMsg/Location.msbt`. `id` is the Location place name
(`Dungeon081`, `Tower01`, `CheckPoint000`, `Cave_Akkala_0000` ...), as the module sends it; the shape of
`points.json` is BotW's plus `layer`. 595 points:

| Category | type | count |
|---|---|---|
| Shrine | shrine | 152 (126 surface, 26 sky) |
| Tower | tower | 15 (surface) |
| CheckPoint (in MinusField) | lightroot | 120 (depths) |
| SkyArchipelago | sky_island | 25 (sky) |
| CaveEntranceSpecial | chasm | 36 |
| CaveEntranceNormal / CaveEntranceWell | cave / well | 147 / 58 |
| Stable / City | stable / village | 14 / 10 |
| Dungeon, DragonTears | landmark | the 4 temples (+ 2 more in the depths' file), 12 geoglyphs |

Layers: the MinusField is `depths`; in the MainField a `SkyArchipelago` marker, or any marker at y >= 1000, is
`sky` (the sky islands start at 1000; the surface stays below), else `surface` (**our rule**). `travel` is
true for shrines, towers and Lightroots (our choice; the module's own `travel` flag overrides). The
Spot*/District markers are labels, not points. Checked on the renders (`renders/points_*.png`): the temples,
towers and shrines land on their places in the map art. `cave` and `well` are not in the service's
`POINT_TYPES` today (so it drops them); the app theme has `map_cave`. The 12 geoglyph points have no name.

### Items, icons, recipes

- `items.json`: `names` {ItemName: English} from `ActorMsg/PouchContent.msbt` (`<ItemName>_Name`), kept for
  the actors in `RSDB/PouchActorInfo` or with an icon (1365 of the 1762 pouch rows have a name; the others
  are unused or internal), and `baseNames` for the fused-weapon names ("Sword"; 147).
  The rest has BotW's shape, so the app reads it unchanged: `desc` {ItemName: text} (`<ItemName>_Caption`, the game's line
  breaks; the game's text tags carry no inline pictures here), `dishNames` {effect kind: adjective} and `elixirs`
  {kind: {name, icon}} (`StaticMsg/CookEffect.msbt` `<Effect>_Name`, "Mighty " + the dish's name; the elixir
  `Item_Cook_C_17` the same way with its `Item_Cook_C_17_<Effect>` bottle; the messages call `LifeRepair` HeartRepair),
  `effectDesc` / `elixirDesc` {kind: {level: text}} (`<Effect>_Desc`, `_Desc_02`, `_Desc_03`; `<Effect>_MedicineDesc`
  likewise; an effect with two levels has 1 and 2), `power` {ItemName: n} (`RSDB/PouchActorInfo` `EquipmentPerformance` of
  the weapons, bows, shields and armor: BaseAttack, GuardPower, BaseDefense; every armor upgrade rank is its own actor, so
  the level is in the number; the part fused to a weapon is added by the app from the module's modifier), `stack`
  {ItemName: bool} (`PouchStockable`; TotK has no CanStack tag; cooked dishes and elixirs are left out, the table says
  they are not stockable but the game stacks identical meals, so the app keeps its count > 1 rule for them) and `shots`
  {bow: 2|3|5} (`BowShotNum`).
- `icons/<ItemName>.png`: `UI/Tex/Icon/<ItemName>.bntx.zs` (256 px ASTC 4x4), 6891 including every dye of
  the armors (`Armor_001_Head_Yellow`).
- `recipes.json`: BotW's shape (docs above) from `Cooking/CookingTable.game__cooking__Table.bgyml` (plain names,
  no hashes: each recipe's `MaterialList` entry is a slot, its `TargetList` the actors and tags that may fill it;
  `SingleRecipeList` the single-ingredient recipes), the tag bit table of `RSDB/Tag.Product.*.rstbl.byml`
  (which actors carry `CookFruit` ...: one row per actor, one bit per tag, lowest bit first; checked on the
  known tags of Item_Fruit_A and Item_Meat_01), `RSDB/PouchActorInfo` (`HitPointRecover`, `CureEffectType`
  and `CureEffectLevel`) and `heartsMul` = `SystemData.LifeRecoverRate`. 148 dishes, 163 variants, 15 groups,
  252 ingredients. Extra `book`: the dishes in the order of the in-game recipe book
  (`Cooking/RecipeCardTable`, 147). `hb` is the recipe's `Bonus.Heart` (not checked against the game).
  Effect kinds: `attack_up`, `defense_up`, `cold_resist`, `heat_resist`, `shock_resist`, `fire_resist`, `speed`,
  `stealth`, `stamina`, `extra_stamina`, `extra_hearts`, `life_repair`, `glow`, `grip`, `swim_speed`,
  `gloom_guard`, `attack_up_hot`, `attack_up_cold`, `attack_up_thunderstorm` (names ours).

### Theme (`theme/theme.json`, same format as BotW)

`UI/LayoutArchive/Common.Product.*.blarc.zs`: the same archive kind (BFLYT, BFLAN and one
`timg/__Combined.bntx`, 1236 textures in BC4, BC5, R8 and ASTC) with different layout names. The 29 colors,
15 frames and the icons are each a named material of a named layout (`colorSources`, `imageSources`); where
BotW's layout does not exist the analog is named in the source (for example `PaIconBtn_01` for the slot,
`PaHeartGaugeChildGauge_00` for the hearts, `PaStaminaGauge_00` for the wheel). New for TotK: `heartExtra`
and `heartExtraQuarter1..4` (the yellow hearts), `layer_sky`, `layer_surface`, `layer_depths` (the map's layer
tab icons), 19 food effect icons, 10 pins, the game's markers (below), `map_lightroot`, `map_cave`, `map_dragon_tears`, `map_warp`,
`map_korok`, `map_sage`. TotK markers (all with the center anchor): `pin_red`, `pin_blue`, `pin_yellow`, `pin_green`, `pin_purple`, `pin_lightblue` = PaAppMapPinBtn_00's IsCurrent pin (P_IconMain_00 over P_IconSh_00) at the frames 0..5 of PaAppMapPinBtn_00_Pattern, which switch its textures (Nt_MapPinNewFL_00, Nt_MapPinNew2FL_00 .. Nt_MapPinNew6FL_00) and its colors (salmon, blue, coral, green, pink-violet, light blue; the enum order Red, Blue, Yellow, Green, Purple, LightBlue); `pin_stamp_sword`, `_pot`, `_human`, `_rhombus`, `_heart`, `_star`, `_treasurebox`, `_skull`, `_leaf`, `_ore` = PaMapIconStamp_00 P_Stamp_00 at the frames 0..9 of PaMapIconStamp_00_Pattern (MapIconWeapon_72x72, Cuisine, Human, Square, Heart, Star, TreasureBox, Skull, Leaf, Ore); `pin_medallion` = `map_warp`. Tile and description art (the same keys as BotW's, from TotK's own layouts): `tileLayout` and `descLayout`, `tilePowerPill`, `tileBurst_2|3|5`, `tileFx_<kind>` and `descFx_<kind>` for all 19 effect kinds (PaBonusIcon_00 P_Icon_00 at the frame of its `_Pattern` animation that shows the effect's texture, in that frame's color), `tileHeart`, `descHeart`, `descHeartQuarter1..4`, `descHeartNone`, `descHeartExtra`, `descStar` (the armor upgrade star), `descTimer`, `heartBroken` and `heartBrokenQuarter1..4` (the gloom-broken heart, PaHeartGaugeChildBreak_00 P_BreakHeart_00), `pin_death` (PaMapIconDead_00) and `pin_challenge` / `pin_guide` (the yellow ring of PaMapIconChallenge_00). TotK's tile (`PaIconBtn_01`, 148 px) holds its parts as panes, not as separate part layouts, so the positions come from `totk/layout.py`, a pane tree that follows the file's pas1 / pae1 nesting (the shared reader names the wrong parents here: a pane can own several blocks, and `ali1` is an alignment pane). The numbers of `tileLayout` are scaled by 90/148 to the app's 90 px tile (`gameSize` has the real one), which keeps the app's fixed-size count text and the pill art in proportion. The count and the power pill are the layout's own static positions (the pill sits right above the count row); the layout's alignment panes (`A_Shop_00`, `A_Align_00`) are not evaluated, and the wide pill with the weapon-type picture (`W_ParamBase_01`) is not made. The game draws the fused weapon as one captured picture, so there is no fuse overlay. `descTimer` is ours in part: the description writes the time as text only, so the clock is the game's texture in that text's color and the gap in `descLayout.timer` is a fixed 7. Not made: the category icon of the Zonai devices (no texture says it), `icon_map`,
`icon_inventory`, the chasm and sky island map icons, `toast`/`card` frames (the app falls back). Fonts: the
game's own OpenType fonts, decoded from `Font/Font.Nin_NX_NVN.bfarc.zs`: `body` Rodin NTLG M, `title` Rodin
NTLG B, `glyphs` the decorative glyph font (family names read from the fonts).

### Readers added for it

| Reader | What | Notes |
|---|---|---|
| `zstd.py` | zstd frames with a dictionary | Uses the `zstandard` module, or Python 3.14's `compression.zstd`, or the system libzstd through `ctypes` (`libzstd.so.1` is on SteamOS). Python 3.9 on macOS uses the last. `JINX_COMPANION_ZSTD=libzstd` (or another name) forces one. libzstd is BSD-3-Clause (dual GPLv2); nothing is bundled. |
| `zstd.ZsDic` | the game's dictionary pack | `Pack/ZsDic.pack.zs` is a SARC (plain zstd) holding `zs.zsdic`, `pack.zsdic` and `bcett.byml.zsdic`. `*.bcett.byml.zs` uses the bcett one, `*.pack.zs` the pack one, every other `.zs` file the common one. Confirmed on the real dump. |
| `romfs.RomFS` | `.zs` aware | `read("RSDB/X.rstbl.byml")` finds `X.rstbl.byml.zs` and decompresses it with the right dictionary; `pack()` does the same for `.pack.zs`. |
| `formats.Byml` | BYML v1 to v7 | TotK's files are v7. Adds the aligned binary node (0xA2); 64-bit integers and plain binary were there. The hash-array nodes of later versions are not read (clear error). |
| `astc.py` | ASTC 2D LDR, all 14 block sizes | Pure Python, checked block for block against the Arm astc-encoder reference (198 encoded images of 11 block sizes, both profiles, three quality presets: identical bytes). HDR endpoint modes decode to magenta. Its value tables (`astc_tables.py`) come from that decoder (Apache-2.0). |
| `bntx.py` | ASTC textures | Format codes 0x2D to 0x3A (4x4 up to 12x12, UNORM and sRGB), block-linear like BCn; confirmed on the real dump (the map cells are 12x12, the icons 4x4). |

ASTC speed (pure Python, Python 3.9 on an Apple M-series computer): a 3000 x 3000 map cell (12x12 blocks) decodes in 6 s,
a 256 px icon in about 10 ms. The parts decode in a process pool.

The tests (`tools/assets/tests/test_newer_formats.py`, `test_totk_parts.py`) use made-up fixtures only: ASTC
blocks that were encoded from synthetic gradients, zstd data compressed on the spot, a synthetic RomFS with
`.zs` files, tables, pictures and masks.

### What is not done or not known

- The two terrain looks `_A`/`_B` of some cells: only A is built; the module could say which the player sees.
- Cells K-6 and K-7 have one region the 15 masks do not cover (see above).
- The depths' reveal radius, and the `travel` and `showLevel` rules marked "our choice".
- The recipe `hb` units and the effect names are unconfirmed against the game's behavior.
