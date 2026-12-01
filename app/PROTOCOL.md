# Companion protocol, version 1

Status: draft, implemented by the mock server (`mock/mock_companion.py`) and
the app. No game module and no emulator side exist yet.

## Layers

```
game hook module ──(emulator HLE service "companion")──> emulator
emulator ──(Unix socket, one JSON object per line)──> app service (service.py)
app service ──(WebSocket on 127.0.0.1, one JSON object per text frame)──> app (QML)
```

- The **envelope** (this section and "Messages") is game-neutral. The emulator
  only reads the envelope; it never looks inside `payload` or `args`.
- The **payload** is game-specific. Its schema is named in `schema`; this file
  defines `botw/1` (below).
- The app service passes messages through unchanged in both directions,
  with two exceptions in `botw/1` state: map points are merged with the
  static points from the app's data folder (see "Map points: flag-only from
  the module"), and missing item names are filled in (see "Item"). It also adds its own events (`channel`, `assets`,
  `assetsBuild`), and asks JiNX itself for the game's assets (see "Assets from the emulator").

## Envelope

Every message is a JSON object with:

| Field | Type | Meaning |
|---|---|---|
| `v` | int | Protocol version. This document is `1`. A peer that sees a higher major version it does not know closes the connection with an `error`. |
| `type` | string | `hello`, `state`, `command`, `ack`, `result`, `event`, `ping`, `pong`, `error` |

Unknown fields are ignored. Unknown `type` values are ignored (forward
compatible).

## Messages

### `hello` (both directions, first message)

Server to client (the emulator says what is running; the module, once it is
loaded, says which schema it speaks):

```json
{"v": 1, "type": "hello", "server": "JiNX-companion", "serverVersion": "0.1.0",
 "title": {"id": "0100000000000000", "version": "1.9", "build": "..."},
 "schema": "botw/1", "module": {"name": "botw-companion", "version": "0.1.0", "gameVersion": "1.9"}}
```

- `title` comes from the emulator (it knows the running title's id, display
  version and build id: game-neutral facts). `null` when no game runs.
- `schema` / `module` come from the game module. `module.gameVersion` is the
  game version the module was made for (BotW: `1.9`, see below). `null` until a module has
  connected (a game without a module: the app shows "This game has no
  companion module").
- A new `hello` is sent whenever the title or module changes (game quit,
  game started). The client then drops all state and waits for a full `state`.

Client to server:

```json
{"v": 1, "type": "hello", "client": "wayfarer", "clientVersion": "0.1.0",
 "schemas": ["botw/1"]}
```

`"client": "wayfarer"` is the app's earlier name, kept as it is: the game modules receive it.

### `state` (server to client)

```json
{"v": 1, "type": "state", "schema": "botw/1", "seq": 412, "full": true,
 "payload": { ... }}
```

- `seq` increases by one with every `state` message, per game session.
- `full: true` carries every section. `full: false` carries only the sections
  that changed; **a section present replaces the client's copy of that section
  whole** (no deep merge). Sections are the top-level keys of `payload`.
- Send policy (module side): the player section at about 10 Hz while it
  moves; other sections only when their content hash changes; a full state
  after every action result and after every reconnect.

### `command` (client to server)

```json
{"v": 1, "type": "command", "id": "c-17", "basedOn": 412,
 "action": "eat", "args": {"item": "<item key>"}}
```

- `id`: chosen by the client, unique per connection. The result carries it back.
- `basedOn`: the `seq` of the newest state the client had when the player
  chose the action. The module refuses with `stale` if a target it names has
  changed since then (for example, the item key no longer exists or its
  count dropped to 0).
- Targets are named by **stable keys** (`item`, `point`, `pin`), never by a
  list position.
- Only one command runs at a time. A second one while the first is running
  gets `busy` at once.

### `ack` (server to client, optional)

```json
{"v": 1, "type": "ack", "id": "c-17"}
```

The module has picked the command up (at the next frame boundary). The app may
show "Working…".

### `result` (server to client, exactly one per command)

```json
{"v": 1, "type": "result", "id": "c-17", "status": "refused",
 "reason": "in_combat", "message": "You can't warp while enemies are near."}
```

| `status` | Meaning |
|---|---|
| `done` | The game carried the action out. A state update follows (`full: true`). |
| `refused` | The game said no. `reason` (below) says why; `message` is a short text for the player, in the game's words when the module can read them. |
| `busy` | Another command is running, or the game cannot take input now (a cutscene, a dialog; the pause menu is no reason). Try again later. |
| `stale` | A target changed since `basedOn`. The app refreshes and the player chooses again. |
| `timeout` | The game did not finish within the module's limit (15 s for travel, 5 s for the rest). The game's state is whatever the next state message says. |
| `error` | Malformed command, unknown action, unknown key, or a module fault. |

After `done`, `refused` and `timeout` the server sends a fresh state. The app
never changes its view on its own guess: it shows the action as pending until
both the result and the new state have arrived.

Common reasons (`botw/1`): `in_combat`, `cannot_warp_here` (trial, shrine,
Divine Beast, a quest area), `not_unlocked`, `in_cutscene`, `in_menu`,
`falling`, `in_water`, `riding`, `hands_full` (hold: already 5),
`not_edible`, `cannot_drop`, `cannot_equip`, `already_equipped`,
`not_equipped`, `pin_limit`, `unknown`. The app shows `message` and falls back
to a built-in text per reason.

### `event` (server to client)

Short notices the app may show: `{"type": "event", "kind": "loading",
"active": true}` (a loading screen started/ended), `{"kind": "module",
"connected": false}`.

Events come from the app's service, not the emulator:
`{"kind": "channel", "connected": bool}` (the service reached or lost the
emulator's socket) and `{"kind": "assets", "game": "botw/1", "theme": {"colors", "fonts",
"images"} | null, "icons": [names], "tiles": {...} | null, "layers": {"<layer id>": {"tiles", "hidden", "cells"}},
"stamp": n, "tilesStamp": n}` (the game assets in the app's data folder for the game, checked, at connect and
whenever the asset builder writes them or the game changes, at most about once a second; `tiles`, `hidden` and
`cells` repeat the first layer's; `stamp` moves when a part is rebuilt, `tilesStamp` (the stamp of
`assets-progress.json`) while JiNX adds tiles; see `GameTheme.qml` and `docs/ASSETS.md`),
`{"kind": "assetsBuild", "game": "botw/1", "state": "building" | "done" | "failed" | "idle", "percent": 0..100,
"part", "reason", "message"}` (JiNX building the assets, below), `{"kind": "reveal", "layer": id,
"reveal": {...} | null}` (a layer's `regions.json` + `labels.json`, checked) and
`{"kind": "recipes", "recipes": {...} | null}` (the cooking table, `recipes.json` in
the data folder, checked, at connect and whenever it is rebuilt; `null` when there is none;
see `RecipesView.qml`, `Cooking.js` and `docs/ASSETS.md`). The emulator never sends these.

### Assets from the emulator

JiNX builds a game's assets itself, on the device, from the running game (no RomFS dump; `docs/ASSETS.md`,
"Making the assets"; JiNX's side is `docs/ports/companion-service.md` in JiNX). These messages are between
the service and JiNX only; JiNX handles them itself, with or without a game module.

- At every connection to the channel, when the `hello` names a game JiNX can build for (`botw/1`, `totk/1`:
  by its `schema`, or while no module has said one by its title id, `01007EF00011E000`, `0100F2C0115B6000`),
  the service sends `{"v": 1, "type": "assets.build", "id": "wf-assets-<n>", "schema": "botw/1", "out":
  "<dataDir>/botw-1", "priority": {"cells": ["D-6", ...]}}`. JiNX skips what is up to date, so it is sent
  every time.
- `priority.cells`: the map cells (`<column Z, A..K>-<row 0..9>`) whose tiles come first, most important
  first: every cell an activated tower's region touches (`regions.json`: `regions[n-1].cells[r * 12 + c]`
  is 1 or 2 for an activated tower n; without it, every cell whose `tiles_cells/meta.json` mask has a bit of
  R), the player's cell and the nearest first. With no tower on or no region data yet (the first build), the
  player's cell and its 8 neighbors (`c = floor((x + 6000) / 1000)`, `r = floor((z + 5000) / 1000)`; inside a
  shrine the place is not used). The towers are the state's `map.regions` (`rg:NN` revealed = tower NN).
  Sent again (JiNX then only changes the priority) when the player's place is first known, when the regions
  arrive (`assets.progress` for `regions`, or the file appearing) and when a tower is activated.
- `totk/1` (three layers): `"out": "<dataDir>/totk-1"` (the game's folder, never a layer's) and `"priority":
  {"layer": "surface", "layers": {"surface": [...], "sky": [...], "depths": [...]}}`: `layer` is the player's
  (`player.layer`; left out until the game has said one), each list most important first, a layer with no
  cells left out. `surface` and `sky`: every cell an activated region touches, as above, from that layer's own
  `<layer>/regions.json` (else its `tiles_cells/meta.json` masks); the regions are the same on both. `depths`:
  every cell a lit Lightroot's circle touches (more than its edge): the circles of `depths/reveal.json` whose
  id is a point that is `unlocked` or `discovered`, of the file's `radius`, else the app's 450 units. Nearest
  the player first on every layer. While nothing is unlocked on the player's layer, its list is the player's
  cell and its 8 neighbors there. Sent again also when the player's layer changes and when a Lightroot is lit
  (the regions and the circles arrive with `assets.progress` for `regions` and `labels`). Progress `part`
  names carry the layer (`surface/tiles`, `sky/tiles_hidden`, `depths/tiles`, ...; `regions` and `labels`
  as they are).
- JiNX's answer (`ack` with `"status": "ok"`, or `result` with `"status": "error"` and `reason`
  `bad_schema`, `wrong_game`, `bad_out`, `bad_priority`, `unsupported`) and its events `assets.progress`
  (`part`, `done`, `total`, `stamp`), `assets.done` and `assets.failed` (`reason` `build` or `stopped`,
  `message`) are not passed to the window. The window gets `assetsBuild` instead: `building` with `percent`
  (the parts being made weighted by their size, all layers in one, never going back, at most about one event
  a second), `done`, `failed` with `reason` and `message` (an error answer, or `assets.failed` other than `stopped`),
  `idle` (the game stopped; JiNX goes on where it was next time).
- Each `assets.progress` also makes the service look at the data folder within a second, so files that
  appear mid-build (`meta.json` first, `regions.json`, `labels.json`, later the icons, items, points,
  recipes and theme) reach the window as `assets`, `reveal` and `recipes` events, and `tilesStamp` moves.
  The map tries again, with `?v=<stamp>`, only the tiles it could not load (on every layer, and inside the
  Depths' lit circles); until a tile is there it shows
  the coarser level under it, or the map's background.
- The window shows one quiet line while JiNX builds ("Building map from your game… 42%"), one line when the
  build failed, and "Start the game in JiNX to build the map." while the emulator is not reachable and
  there are no tiles. `tools/fake_botw.py --assets` and `tools/fake_totk.py --assets` play JiNX's part.

### `mock` (stand-in only)

`tools/fake_botw.py` also takes `{"type": "mock", "set": {"inCombat": true,
"area": "shrine", "busy": true}}` (a value `null` removes it; `"towers": [4, 7]` sets the activated
towers) for demos and tests. It is not part of the protocol; the emulator ignores it.

### `ping` / `pong`

Either side may send `{"v": 1, "type": "ping", "t": 123}`; the other answers
`pong` with the same `t`. The app pings every 5 s and reconnects after 3 missed
pongs.

### `error`

`{"v": 1, "type": "error", "code": "bad_json", "message": "..."}`. Codes:
`bad_json`, `bad_version`, `no_module`, `unknown_schema`, `too_large`.
Messages are limited to 1 MiB each.

## Games and data folders

The `hello` names the game's schema. The app has a profile per schema (`app/Profiles.js`:
`botw/1`, `totk/1`: `docs/PROTOCOL-TOTK.md`, not yet confirmed against the running game) and offers all of them in its own
`hello` (`schemas`). The service keeps one data folder per game, `dataDir/<schema with "/" as "-">/`
(`botw-1`, `totk-1`), follows the schema of the emulator's `hello`, and remembers the last in
`dataDir/active-game`. Files an older version left in `dataDir/` itself (`theme/`, `icons/`, `tiles/`,
`tiles_hidden/`, `tiles_cells/`, `points.json`, `items.json`, `recipes.json`, `regions.json`,
`labels.json`) are moved into `botw-1/` once, when the service starts.

## Schema `botw/1`

Target game version: **1.9**. The module checks the running build id and stays off on any other
build. `hello.title.version` shows the version actually running; the app warns
when it is not the target.

### Coordinates

World units, as the game uses them: `x` grows to the east, `z` grows to the
south, `y` is height (the axes are to be confirmed by the research; the app
only relies on `bounds` and on "z grows downward on the map"). The map's world rectangle is sent in `map.bounds`
(`[minX, minZ, maxX, maxZ]`), so the app never hard-codes it. `facing` is in
degrees, 0 = north, growing clockwise.

### Payload sections

```json
{
  "player": {
    "x": -1033.5, "y": 241.2, "z": 1792.0, "facing": 135,
    "region": "Region name", "area": "overworld"
  },
  "status": {
    "hearts": 44, "heartsMax": 52,
    "stamina": 1.0, "staminaMax": 1.6,
    "rupees": 1230,
    "inCombat": false, "canWarp": true, "busy": false
  },
  "map": {
    "bounds": [-6000, -5000, 6000, 5000],
    "points": [
      {"id": "pt:tower-03", "type": "tower", "name": "...",
       "x": -1200, "y": 300, "z": 1500, "unlocked": true, "travel": true}
    ],
    "pins": [
      {"id": "pin:7", "icon": "pin", "x": 100, "z": -200},
      {"id": "death", "icon": "death", "x": 10, "z": 20, "fixed": true}
    ],
    "pinsMax": 100,
    "regions": [
      {"id": "rg:03", "name": "...", "revealed": true,
       "polygon": [[-1800, 900], [-500, 900], [-500, 2200], [-1800, 2200]]}
    ]
  },
  "inventory": {
    "categories": [
      {"id": "weapons", "slotsMax": 12, "items": [ <item>, ... ]},
      {"id": "bows", ...}, {"id": "arrows", ...}, {"id": "shields", ...},
      {"id": "armor", ...}, {"id": "materials", ...}, {"id": "food", ...},
      {"id": "key", ...}
    ],
    "held": [{"item": "<item key>", "name": "Display name", "count": 2}]
  }
}
```

- `player.interior` (bool, optional) and `player.place` (a map point id): inside a shrine the game's coordinates
  are the shrine's own; with `interior: true` the app draws the player at the point `place` names (its x, z and
  layer), or says "Inside: no map here" when it has no such point. The game's own coordinates are never drawn.
- `menu` (a section; `null` when no pause menu is open): `{"page": "<category id>", "visibleTabs": ["<category id>", ...]}`.
  While it is open the inventory shows only the listed tabs and follows `page` when it changes (the app only reads: it
  never turns the game's pages). `inventory.categories[].visible: false` is a tab the game does not show yet; the app
  hides it (missing = shown).
- `player.area`: `overworld`, `shrine`, `divine_beast`, `trial` (a closed area
  with its own map; the app shows "No map here" over the world map).
- `status.hearts` / `heartsMax` are in **quarter hearts** (44 = 11 hearts).
  `stamina` / `staminaMax` are in wheels (1.0 = one full wheel). Both are
  optional: the app hides what is missing.
- `status.canWarp` and `status.busy` are the module's own reading, for hints
  only (a dimmed Travel button with the reason). The game still decides: the
  app sends the command anyway when the player insists.
- Point `type` `temple` (totk/1): like `divine_beast`. `pin_place` args also carry `layer` for a game with several
  layers. A pin may be `fixed` (death marker, quest markers `guide` and `challenge`): no Remove.
- Point `type`: `tower`, `shrine`, `stable`, `village`, `divine_beast`,
  `travel_medallion`, `landmark`. `travel: true` = a fast-travel target once
  `unlocked`. Points that are never targets (`landmark`) have `travel: false`.
- Point `id` and region `id` are stable strings made by the module from the
  game's own placement names (the static data), not indexes.
- Point `discovered` (bool, optional): the game's `Location_<key>` flag is above 0 (the in-game map shows the icon); omitted when the module cannot read it. It is also sent for points the module sends nothing else about (stables, towns, landmarks, Divine Beasts).
- Pin `icon`: `pin`, `star`, `heart`, `skull`, `leaf`, `gem`, `chest`, `eye`
  (the game's stamp set). Pin `id` is stable for the life of the pin. The game modules send their own icons
  (`red`, `blue`, `yellow`, `green`, `purple`, `lightblue`, stamps, `death`, `guide`, `challenge`, `medallion`; see
  docs/DESIGN.md, "Game theme names"). `fixed: true` marks what the game keeps on its map itself: the app offers no Remove for it.
- `regions`: the map's reveal areas (in this game: one per tower, `rg:01` to
  `rg:15`), each `{id, revealed}`. The shapes are not sent: the app has them
  from `regions.json` in its data folder (`docs/ASSETS.md`), and draws the
  game's own unrevealed look (`tiles_hidden/`) outside the revealed ones. A
  region with a `polygon` of its own (world units) is drawn as fog instead,
  when the data folder has no shapes (the stand-in's invented world).
- The map shows what the game's map shows: a point only when `discovered` is
  not `false` (a missing `discovered` counts as discovered: older modules),
  an area label only in a revealed region. The app's "Show everything" option
  draws all of it, the undiscovered dimmed.

### Map points: flag-only from the module

The module may send each map point with **live flags only**:

```json
{"id": "Dungeon118", "unlocked": true, "travel": true}
```

The names and places are static game data. The asset builder writes them on
the device from the player's game files to `points.json` in the app's data
folder (`docs/ASSETS.md`), with the same `id`s the module uses. The app's
service (`service.py`) merges the two in every `state` whose payload has a
`map` section, so the window always gets full points (`id`, `type`, `name`,
`x`, `y`, `z`, `unlocked`, `travel`):

- Every point in `points.json`, in its order: its static fields, plus
  `unlocked` and `travel` from the module's point with the same `id`, and
  `discovered` when the module sent one. A point the module sends only as
  `{id, discovered}` arrives with `unlocked: false`.
  `travel` falls back to the static value when the module leaves it out.
- A point in `points.json` that the module did not send: `unlocked: false`,
  `travel: false`.
- A static point without a place (the travel medallion: its place is in the
  save) takes `x`/`y`/`z` from the module's point; with none it is left out
  (nothing to draw). A `null` name becomes `""` unless the module sends one.
- A point the module sends that `points.json` lacks: kept as sent if it has
  `x` and `z`, else dropped (the service logs it once).
- `map.bounds` from `points.json` fills in when the module sends none.
- Without a usable `points.json` (missing, broken, not `version: 1`) the
  state passes unchanged, so full points from the module still work (the
  stand-in sends full points by default; `--flag-only` sends flag-only ones,
  with ids from `points.json`).

The service reads `points.json` again whenever it changes, and checks it as
it checks the other assets: entries with a malformed `id`, an unknown `type`,
a non-numeric place or a bad name are left out; a repeated `id` keeps the
first.

### Item

```json
{
  "key": "item:<internal name>|m:atk+10|d:23|n:1",
  "name": "Display name",
  "category": "weapons",
  "count": 1,
  "durability": {"value": 23, "max": 40},
  "power": 24,
  "modifier": {"kind": "attack_up", "value": 10},
  "effect": {"kind": "hearts", "hearts": 12, "level": 1, "duration": 0, "typeId": 0, "value": 12},
  "equipped": false,
  "actions": ["equip", "drop"]
}
```

- `key` is opaque to the app. The module builds it from the game's own item
  name plus what makes two copies differ (modifier, durability bucket, a
  serial among exact twins), so it stays the same while the item stays the
  same, whatever the inventory order.
- `name` may be missing (the module sends items by their internal name).
  The app's service then fills it in from `items.json` in the app's data
  folder (`docs/ASSETS.md`), looked up by the internal name in `key` (after
  `item:`, before the first `|`); the same for `held` entries by `item`. A
  name the module sends is kept. With no name either way the app shows the
  item without one.
- Cooked dishes: when the service fills a name in and `items.json` has `dishNames`, a food (category `food`,
  or an `Item_Cook_*` key) whose `effect.kind` has an adjective is shown as that adjective plus its name
  ("Mighty Mushroom Skewer"); `Item_Cook_C_17` (the elixir) with an effect takes `elixirs[kind].name` and the
  service adds `icon` (the effect's bottle, an icon name in `icons/`) to the item. A `hearts` dish and a name the
  module sends are left as they are. The module sends neither field.
- `count` for stackables (materials, food, arrows); 1 otherwise.
- `power` is the item's own base power (weapons and bows attack, shields guard, armor defense); the tile shows it plus
  the modifier's value for `attack_up` (weapons, bows) and `guard_up` (shields), as the game does. When the module sends
  none, the service adds it from `items.json` (`power`). The service also adds `stack` (true: the game shows "xN" for
  this item, even "x1"; false: never) and, for a bow with a burst, `shots` (2, 3 or 5) from `items.json`; a module may send them
  too (a value the module sends wins). With no `stack` anywhere the tile shows the count for more than one only.
- `durability`, `power`, `modifier`, `effect` are optional. `effect` is
  `{kind, hearts, level, duration, typeId, value}` for food and edible raw
  materials: `hearts` is the quarter hearts the item restores (4 = one heart;
  always present, a buff dish restores hearts too; 0 when none), `level` an
  integer (1, 2, 3 = low, mid, high level; heat, cold and fire resistance have
  1 and 2 only; for `stamina` it is the stamina in thousandths, 800 = 0.8
  wheel), `duration` in seconds (0 for `hearts` and `stamina`), `typeId` the
  game's effect id, `value` = `hearts` (kept for older apps). Per kind:
  `hearts`; `extra_hearts` (Hearty: also `extraHearts`, whole yellow hearts;
  the dish fully heals); `stamina` (Energizing: also `wheels`, steps of 0.2);
  `extra_stamina` (Enduring: also `extraWheels`, at most 2.0; fully restores
  stamina); `attack_up`, `defense_up`, `cold_resist`, `heat_resist`,
  `fire_resist`, `shock_resist`, `stealth`, `speed`. A module that sends the
  older shape (no `hearts`) is still shown: `value` counts as hearts for the
  `hearts` kind only. The app words it in `app/Food.js`.
- `confirm: true` (optional, food and edible materials): the game itself would
  ask before eating this now (a hearts-only item at full hearts, or an
  Energizing dish at full stamina with no hearts to give). The game never
  refuses; if the player goes on, the item is wasted. The app asks first,
  with `confirmText` (the game's words: "You cannot recover any more hearts." /
  "... stamina."; without it "Your hearts are already full." / "Your stamina is
  already full."), the item's eat word ("Eat", "Drink", "Use": the game's window
  says just that) and Cancel, and sends `eat` only on the eat word. Without
  `confirm` it sends `eat` at once.
- `greyed` (optional): the game shows the item greyed. `true`: the tile is dimmed and every action button is
  off; a list of actions (`["eat"]`): only those buttons are off. The app still lets the game have the last word
  on the commands it is not stopped from sending.
- `labels` (optional): `{action: the game's word}` for the item: `eat` is "Eat",
  "Drink" or "Use", `equip` "Equip", `unequip` "Remove", `drop` "Drop", `hold`
  "Hold". The buttons, the result banner ("Drink Hasty Elixir: done") and the
  confirm prompt use it; without it the app's own words, "Drink" for an elixir
  (`Item_Cook_C_17`, or `drink: true`).
- `actions` differ per item as the game's menu does (no Hold on dishes, no Drop
  on armor or arrows); the app shows what is listed and assumes none. Commands
  work while the game's pause menu is open.
- The service adds `desc` (the game's text of the item, from `items.json`) to
  items; see "Cooked dishes" above and `docs/ASSETS.md`.
- Cooked dishes, elixirs and fairies are eaten like raw items: the module lists
  `eat` in their `actions`, and the app shows what `actions` lists.
- `held`: the materials the player holds up in their hands (at most 5 in
  all), as the game's "Hold" makes them. Empty list when none.
- `actions` lists exactly what the game's own menu offers for this item now.
  The app shows a button for each and nothing else, so the game's rules live in
  one place (the module reading the game's menu).

### Commands (`botw/1`)

| `action` | `args` | Game menu used |
|---|---|---|
| `travel` | `{"point": id}` | Map: select the point, "Travel here?", Yes |
| `eat` | `{"item": key}` | Inventory: the item, "Eat" |
| `equip` | `{"item": key}` | Inventory: the item, "Equip" |
| `unequip` | `{"item": key}` | Inventory: the item, "Unequip" |
| `hold` | `{"item": key, "count": 1..5}` | Inventory: the item, "Hold" (repeated `count` times) |
| `drop` | `{"item": key}` | Inventory: the item, "Drop" |
| `pin_place` | `{"x": n, "z": n, "icon": "pin"}` | Map: cursor to the place, "Place pin" (or a stamp) |
| `pin_remove` | `{"pin": id}` | Map: select the pin, "Remove" |

## Size and rate limits

- One message ≤ 1 MiB. A full BotW state with a full inventory is about 60 KB.
- State at most 30 messages per second (one per game frame); the app
  coalesces and redraws at most once per frame.
