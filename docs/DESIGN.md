# JiNX Companion: design

How the app behaves and what it reads, for contributors. The protocol is in `app/PROTOCOL.md`
(and `docs/PROTOCOL-TOTK.md`, `docs/PROTOCOL-MK8DX.md`), the asset layout in `docs/ASSETS.md`.

## Rules this app keeps

- No game assets or game data in this repo. Every name and place in the stand-in games is
  invented. The icons are simple shapes drawn for this app.
- The app never acts on its own guess. Every action goes to the game. The app shows the result
  (done, refused with the reason, busy, stale, timeout), and the view changes only when the next
  state arrives.
- Items are named by their stable key, never by a list position.
- The app takes its look from the game assets in its data folder, never from files in this repo,
  and works without them.

## Touch, controller and keys

The app is touch only on a handheld: in Game Mode the controller drives the game, and
Barry Launcher routes no controller input to the app. The app still handles keys (Tab, F1 to F3,
PageUp / PageDown, arrows, Return / Space, Escape; listed at the top of `app/main.qml`) for the
Barry Simulator and the tests; Escape only goes back. The app has no close button or key: the
launcher's own menu closes it.

## Map tiles

The app reads `<layer folder>/tiles/<z>/<x>/<y>.png` in the game's data folder, plus
`tiles/meta.json` (`{"tileSize": 256, "maxZoom": N}`). Level `z` splits the square of side
`max(width, height)` of `map.bounds`, from its top-left corner, into 2^z × 2^z tiles. Until
`meta.json` exists, the map shows a plain grid. JiNX makes the tiles on the player's device from
the player's own game files (`docs/ASSETS.md`); none are shipped. `tools/make_test_tiles.py`
writes synthetic tiles (plain gradients) to test the tile code.

## The map's reveal (MapView.qml, MapReveal.js, TileLayer.qml)

- Default: what the game's map shows, drawn like the game does: per map cell the finished picture
  for the activated towers. R = the revealed towers' bits; a cell's mask M (tiles_cells/meta.json);
  s = R & M: the plain tiles when s = M, `tiles_hidden/` when s = 0, else `tiles_cells/<cell>_<s>/`.
  Those pictures hold the game's own edge and glow. Points with `discovered` not false, labels of
  revealed regions at their zoom step. Without regions.json, `tiles_hidden/` or `tiles_cells/` the
  whole map is drawn plain (a region that carries its own `polygon` is fogged), and points still
  follow `discovered`.
- Everything is a plain `Image` (`MapReveal.layerTiles`, `TileLayer.qml`); a whole-map tile over
  cells with different looks is drawn once per look, clipped to the cells (`Item.clip`). No layer,
  mask, blur or shader effect: those render differently between GPU drivers (Qt on OpenGL over
  zink did not match lavapipe), so nothing here depends on the driver.
- "Show everything" (the app's settings, saved in `settings.ini` as `mapAll`) draws plain tiles,
  all points (the undiscovered dimmed) and all labels.
- Tiles: `MapReveal.tileStack` keeps a backdrop two levels up and the last fully loaded level
  under the wanted one, so a level change shows no empty squares. `MapView.restack()` sets the
  layer's tiles directly (binding them loops with the loading).
- The zoom steps the labels' ShowLevel maps to are an estimate (`STEP_AT` in MapReveal.js); the
  game's own are not known.

## Game theme names

What the app looks for in `theme.json` (all optional; unknown names are ignored). Images are
9-slices (`slice`) unless marked icon. Lists are tried in order. `docs/ASSETS.md` ("Theme names")
lists where the builder takes each one from.

- **colors:** `background`, `surface` (map), `panel`, `raised` (buttons), `pressed`, `border`,
  `borderQuiet`, `text`, `textDim`, `accent` (lines, durability, open map points), `select`
  (cursor), `lit` / `litText` (active tab, primary button), `icon`, `danger` / `dangerText`,
  `heart`, `stamina`, `good`, `bad`, `scrim` (behind dialogs), `mapGlow` (the light blue glow
  along a revealed region's edge; built-in only, the builder does not write it).
- **fonts:** `body`, `title` (headings; falls back to `body`).
- **frames:** `topBar`, `bottomBar` (the hearts and gear bar); `tab`, `tabActive`, `tabPressed`
  (Map / Inventory / Recipes); `categoryTab`, `categoryTabActive`, `categoryTabPressed` (else the
  `tab` ones); `button`, `buttonPressed`, `buttonPrimary`, `buttonDanger`; `mapButton`,
  `mapButtonPressed`, `mapButtonActive` (else the button ones); `panel`; `card` (map card),
  `dialog`, `details` (item details), `toast`, `toastBad`, `chip`, `chipDanger` (else `panel`);
  `slot`, `slotEquipped`, `slotPressed`; `select` (the cursor, drawn a little outside what is
  chosen).
- **icons:** `icon_map`, `icon_inventory`, `icon_recipes` (else `icon_food`), `icon_<category>`
  (`weapons`, `bows`, `arrows`, `shields`, `armor`, `materials`, `food`, `key`); `fx_<kind>` for
  the food effects (`attack_up`, `defense_up`, `cold_resist`, `heat_resist`, `shock_resist`,
  `fire_resist`, `speed`, `stealth`, `stamina`, `extra_stamina`); `map_<type>` and
  `map_<type>_off` (not activated); `pin_<icon>` (the pin picker's `pin`, `star`, `heart`,
  `skull`, `leaf`, `gem`, `chest`, `eye`, and the icons the modules send: `red`, `blue`,
  `yellow`, `green`, `purple`, `lightblue`, `stamp_<n>` / `stamp_<name>`, `death`, `guide`,
  `challenge`, `medallion`; an image may carry `anchor` [x, y], the fraction of it where its map
  point is: without one the pin's tip); `player` (pointing up at facing 0); `heart`;
  `heartQuarter1`..`heartQuarter4` (the status bar's filled quarters, clockwise from the top
  right) and `heartMissing` (grey, under them); `equipped`.
- **item icons:** `dataDir/icons/<name>.png`, listed in `icons/index.json` (else every PNG
  there); `<name>` is the key's part after `item:` and before `|`.

Frames are drawn at one source pixel per app pixel (times the app's scale). To check a theme
without the game files, render with a self-made folder of placeholder PNGs
(`tools/render/run-vm.sh ... <assets dir> ...`); the `mock-*` screenshots are such renders.
