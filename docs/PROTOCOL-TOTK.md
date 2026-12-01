# Schema `totk/1`

The state and commands of the Tears of the Kingdom companion module, as its
implementer states them. The app (`app/Profiles.js`, the views) and the stand-in
(`tools/fake_totk.py`) follow this file. **Everything here is not yet confirmed
against the running game**, and the module's actions are not enabled yet
(see "Not enabled yet"). It mirrors `botw/1` in `app/PROTOCOL.md`;
everything not said here is as there (envelope, `hello`, `ack`, `result`,
`event`, limits). Nothing here says how the game works inside.

Target game version: **1.4.3** (the app compares major.minor, so `1.4.3` matches `1.4`).
The service keeps a game's files in `dataDir/totk-1/` (`botw/1`: `dataDir/botw-1/`).

## Hello

```json
{"schema": "totk/1", "module": {"name": "totk-companion", "version": "0.1.0", "gameVersion": "1.4.3"}}
```

## Layers

The map has three layers: `sky`, `surface`, `depths`.

- `player.layer` is the layer the player is on. The app shows that layer
  whenever it changes, and the player may look at another by hand.
- A map point's layer comes from the app's `points.json` (below); a pin has its own `layer`.
  A point or pin with no layer, or an unknown one, is on the profile's first layer (`sky`), so
  the asset tool always writes one.
- Each layer has its own folder under the game's: `totk-1/sky/`,
  `totk-1/surface/`, `totk-1/depths/`, holding `tiles/`, `tiles_hidden/`,
  `tiles_cells/`, `regions.json` and `labels.json` as in `docs/ASSETS.md`. The
  theme, `icons/`, `points.json`, `items.json` and `recipes.json` are the game's, in `totk-1/`.

## Payload sections

```json
{
  "player": {"x": -1033.5, "y": 241.2, "z": 1792.0, "facing": 135, "layer": "surface"},
  "status": {
    "hearts": 44, "heartsMax": 52, "heartsBroken": 0, "extraHearts": 8,
    "stamina": 1.0, "staminaMax": 1.5, "extraStamina": 0.0,
    "rupees": 1230, "inCombat": false
  },
  "map": {
    "points": [{"id": "<place name>", "unlocked": true, "discovered": true, "cleared": false, "travel": true}],
    "pins": [{"id": "pin:1f3c:300:2300", "kind": 3735928559, "icon": "pin", "layer": "surface", "x": 300, "z": 2300}],
    "pinsMax": 5,
    "regions": [{"id": "rg:03", "revealed": true}],
    "lightBuds": []
  },
  "inventory": {
    "categories": [
      {"id": "weapons", "slotsMax": 20, "items": [ <item>, ... ]},
      {"id": "bows"}, {"id": "arrows"}, {"id": "shields"}, {"id": "armor"},
      {"id": "materials"}, {"id": "food"}, {"id": "devices"}, {"id": "key"}
    ],
    "held": [{"item": "<item key>", "count": 2}]
  }
}
```

### Player

- `interior` (bool): the player is inside a shrine. Then `x`, `y`, `z` are the shrine's own (stage-local)
  coordinates and `place` is the id of the shrine's map point (a place name, as in `map.points`): the app draws the
  player at that point on its layer, with `facing`, and names it ("Inside: <name>"). Without a point it knows,
  the map says "Inside: no map here". `interior` may be left out when false.
- `layer`: `sky`, `surface` or `depths`. There is **no `area` and no `region`**: the app treats a
  player with no `area` as always on the map, and shows no place chip (a game that does send
  `area` other than `overworld`, like `botw/1`, gets "No map here").

### Menu

`menu`: `{page, visibleTabs}` while the game's pause menu is open, `null` (or the section left out)
otherwise. `page` is the category id of the page the menu shows, `visibleTabs` the category ids it lists. While
it is open the app shows only those tabs and follows `page` when it changes (it never turns the game's pages).

### Status

- `hearts` / `heartsMax` are quarter hearts, as in `botw/1`.
- `extraHearts` (quarter hearts, unconfirmed): the yellow hearts. The status bar draws them as
  extra containers after the normal ones (the 30-container cap covers both), in yellow. The
  game's own art is used when the theme has `heartExtraQuarter1..4`, else the app's heart in yellow.
- `heartsBroken` (the game's BreakLife; **quarter hearts, like `hearts`, taken to be inside `heartsMax`**): the
  gloom's damage. The bar draws those quarters as broken hearts after the last containers' filled ones: the
  theme's `heartBroken` (a whole container) and `heartBrokenQuarter1..4`, else violet quarters. The filled hearts
  stop short of them (`hearts` is capped at `heartsMax - heartsBroken`).
- `stamina` / `staminaMax` / `extraStamina` are wheels. **The app shows no stamina bar** and **no
  combat chip**: the status bar is the hearts and the settings gear, as for BotW. `inCombat` is
  always false.
- `rupees`: kept, not shown.

### Map

- **No `map.bounds`.** The service takes the bounds from `points.json` (`bounds`), else the
  profile's own (`app/Profiles.js`, a placeholder until the asset tool has written them).
- `map.points` are **flag-only**: `{id, unlocked, discovered, cleared, travel}`. The `id` is
  the game's Location place name (not `pt:...`). `points.json`, built by the asset tool, must
  **key by the same place name**; the service merges the flags into its static points by that id
  (name, type, layer and position come from the file). The id has to pass the service's rule
  (`A-Z a-z 0-9 _ @ : . # / + -`, 1 to 128 characters). `cleared` is carried through for the app
  to use later.
- **`travel` command**: `args.point` is that place name.
- Point `type` (from `points.json`): `tower` (Skyview Tower), `shrine`, `lightroot`, `chasm`,
  `sky_island`, `stable`, `village` (a settlement), `landmark`. A kind the app does not know
  shows with its own name, small. `travel: true` = a fast-travel target once `unlocked`.
- `map.pins[]`: pins and stamps together. `id` is `stamp:<name>:x:z` for a stamp and
  `pin:<hex>:x:z` for a pin; `kind` is the game's raw type hash (kept); `icon` is the pin icon
  (the art `pin_<icon>` is used when the theme has it); `layer`; `x`, `z`. The map draws the pins
  of the layer it shows. `pinsMax` is the array's length (the game sets no limit the app can use).
- **Pin editing** (`pinEdit: true`). Hold an empty spot: the card offers the profile's `pinIcons`, six
  colors (`red`, `blue`, `yellow`, `green`, `purple`, `lightblue`) and ten stamps (`stamp_sword`, `stamp_pot`,
  `stamp_human`, `stamp_rhombus`, `stamp_heart`, `stamp_star`, `stamp_treasurebox`, `stamp_skull`, `stamp_leaf`,
  `stamp_ore`; the theme's art is `pin_<icon>`, else a line icon). `pin_place` args: `{x, z, icon, layer}`: a stamp
  is kept per layer, so the app names the layer the map shows. `pin_remove` args: `{pin: id}`. The module's
  limits (six pins) answer `pin_limit`.
- **Markers the game keeps** are pins with `fixed: true` (no Remove): the death marker (`icon: "death"`) and the
  quest markers (`guide`, `challenge`), each with a `layer`.
- **Temples** are points of type `temple`, like BotW's Divine Beasts (always shown, `unlocked`/`travel`/`cleared`).
  **Caves** and **wells** are points of types `cave` and `well` with `discovered` and `cleared`.
- `map.regions[]`: `{id: "rg:NN", revealed}`. A region names no layer, so the app counts it on
  every layer and matches it to each layer's reveal files by id (`regions.json`, as in
  `docs/ASSETS.md`).
- `map.lightBuds[]`: the Depths light sources. The app keeps the data and draws nothing yet. The
  fields of an entry are not stated; the stand-in guesses `{id, x, z, lit}`.

## Item

As `botw/1`, except:

```json
{"key": "item:Weapon_Sword_001|n:1", "category": "weapons", "count": 1, "equipped": true, "power": 14,
 "actions": ["unequip", "drop"],
 "durability": {"value": 18, "extra": 4},
 "modifier": {"kind": "attack_up", "value": 10, "typeHash": 3406005043},
 "fused": {"name": "Material_Wing_001"}}
```

- **No `name`.** The service fills the display name in from `items.json` by the key's internal
  name (the part after `item:`, before the first `|`), as for BotW. Held entries are filled the same way.
- `durability` is `{value, extra}` with **no `max`**: the app shows no durability bar, and the
  details show `value` (and `(+extra)` when there is some).
- `modifier`: `{kind, value, typeHash}`. A `kind` the app has no text for shows as is.
- Food: `effect` is `{kind, value, duration, level, typeHash, typeName}` (the details show the
  effect by `kind`, else by `typeName`), and `recover` is the hearts it restores, in quarter
  hearts (the details show it as "Restores"). A raw material with a `recover` can be eaten.
- Armor: `level` (upgrade) and `dye`; the details show `level` as that many stars (theme `descStar`, else the
  app's star), at most four, and the dye.
- `labels` (`{action: word}`), `confirm` (+ `confirmText`) and `greyed` are as in `botw/1`. `greyed` is `true`
  (the game greys the item: the tile dims, every button is off) or a list of actions (`["eat"]`: just those).
- A category may carry `visible: false`: the game does not show that tab yet (no bows before the first one). The
  app hides it; a missing `visible` means shown.
- `fused`: `{name}`, the part fused to a weapon, bow or shield, by its **internal name**. The
  service turns it into the display name through `items.json`; with none, **the part is hidden**
  (an internal name is never shown).
- `held`: `{item, count}`. The hold limit is 5, as in `botw/1`.
- **Zonai devices** (`devices`): no actions at all, so the app offers neither hold nor drop.

## Commands (`totk/1`)

Menu-free, like `botw/1`'s. Every command carries `basedOn`; one without gets an `error` (the
app always sends it).

| `action` | `args` |
|---|---|
| `travel` | `{"point": "<place name>"}` (the point's layer is where the player lands) |
| `eat` | `{"item": key}` |
| `equip` | `{"item": key}` |
| `unequip` | `{"item": key}` |
| `hold` | `{"item": key, "count": 1..5}` |
| `drop` | `{"item": key}` |
| `pin_place` | `{"x": n, "z": n, "icon": "<pin icon>", "layer": "sky"\|"surface"\|"depths"}` |
| `pin_remove` | `{"pin": id}` |

`result` reasons are those of `botw/1`.

## Not enabled yet

The module's actions are not enabled yet: **every action may answer `refused` with the message "This
action is not enabled yet."** The app shows it as it shows any refusal: the banner says "the game
said no" and gives the message (the message is what counts; no `reason` is relied on).


## Stand-in

`python3 tools/fake_totk.py` speaks exactly this shape, with 17 invented points on the three
layers (ids like `Tower_Ash`), a Zonai devices category and weapons with fused parts.

- Flag-only points, no item names, no bounds. `--write-assets DIR` writes the `points.json` and
  `items.json` the asset tool will (the service then merges them); `--full-points` sends the
  invented points whole instead, for a demo with no `points.json`.
- `--not-enabled`, or `{"type": "mock", "set": {"notEnabled": true}}`: every action answers
  "This action is not enabled yet."
- `{"type": "mock", "set": {"interior": "Shrine_Dune"}}`, `{"menu": "food"}` and `{"hide": ["bows"]}` show the
  interior, menu and `visible` fields; the stand-in also has `heartsBroken`, a death marker, quest markers,
  temples, caves, wells, greyed items, and working `pin_place` / `pin_remove`.
- `{"type": "mock", "set": {"layer": "sky"}}` puts the player on another layer; travel to a
  point puts the player on that point's layer.
- The hello names `totk-companion` 0.1.0 and game version 1.4.3.
