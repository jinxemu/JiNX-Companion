# Mario Kart 8 Deluxe runtime assets (`mk8dx/1`)

As for the Zelda games (`docs/ASSETS.md`), none of this is in the repo. JiNX builds it on the
player's device from the running game's own files (base, update, and DLC when the game has it)
into `dataDir/mk8dx-1/`, through the bridge's `assets.build`. There is no Python builder for this
game: JiNX's `src/companion_assets/mk8dx/` is the only one, and the checks are its synthetic tests
and a look at the real output.

Every part is optional: the app shows its built-in look
when a file or a name is missing, and never invents game art.

## Layout of `dataDir/mk8dx-1`

```
assets.json                          the builder's manifest (as docs/ASSETS.md)
courses.json                         every course the game has
courses/<course>/map.png             the course's map picture, enlarged 4x from the game's with clean edges
courses/<course>/camera.json         how world positions land on map.png
racers.json                          every driver the game has
racers/<driver>_<variant>.png        a driver's face icon (variant 0 when it has none)
items.json                           every item a racer can hold
items/<item>.png                     an item's icon
cups.json                            every cup
cups/<cup>.png                       a cup's icon
theme/theme.json                     the race view's look, plus the pictures and fonts it names
```

`<course>`, `<driver>`, `<item>` and `<cup>` are the keys of the state's `race.course`, `racers[].driver`
and `racers[].items[].kind`, and of `courses.json`'s `cup` (`docs/PROTOCOL-MK8DX.md`): lower-case ASCII
letters, digits and `_` only, so they are safe as file names. Each is the game's own name for the thing,
lower-cased, with any other character turned into `_`: a course's folder name, a driver's or an item's
icon name without its variant digits. The builder and the module derive them the same way. Cup keys are the
builder's own (the module never sends one): the cup's English name word for the base and DLC cups (`mushroom`,
`egg`, `bell`, ...) and `booster00`..`booster11` for the Booster Course cups.

## `courses.json`

```json
{"v": 1, "courses": {
  "<course>": {"name": "Display name", "cup": "<cup key>", "cupName": "Cup display name",
               "order": 0, "map": "courses/<course>/map.png", "camera": "courses/<course>/camera.json"}
}}
```

- `name`, `cupName`: in the language the builder used (`en` first), from the game's own texts.
- `order`: the game's course order, for lists. A course without a usable map picture has no `map`
  and no `camera`; the app then shows the standings alone for that course.
- `battle`: `true` for a battle arena (left out otherwise). Battle arenas have no cup (`cup` and
  `cupName` are `""`).

## `courses/<course>/camera.json`

```json
{"v": 1, "width": 512, "height": 512,
 "toMap": [[a, b, c, d], [e, f, g, h]],
 "fit": [u0, v0, u1, v1]}
```

- `width`, `height`: `map.png`'s size in pixels.
- `toMap`: the projection the game itself uses for its map, written out by the builder as one affine
  step: `u = a*x + b*y + c*z + d`, `v = e*x + f*y + g*z + h`, in `map.png` pixels (`v` down). The app
  needs no game knowledge to place a racer.
- `fit`: the part of `map.png` that holds the course (its drawn pixels plus a margin, made square),
  in pixels. The app fits this box to the screen.

## `racers.json`

```json
{"v": 1, "drivers": {
  "<driver>": {"name": "Display name", "icons": {"0": "racers/<driver>_0.png"}}
}}
```

`icons` is keyed by variant number as text. A driver whose icons the game does not have has an empty
`icons`; the app draws its own round marker instead. Mii racers have the key `mii` (the builder always writes
it, with its display name and empty `icons`).

## `items.json`, `cups.json`

```json
{"v": 1, "items": {"<item>": {"name": "Display name", "icon": "items/<item>.png"}}}
{"v": 1, "cups": {"<cup>": {"name": "Display name", "icon": "cups/<cup>.png", "order": 0}}}
```

A triple item has its own key (the game draws it with its own icon); `count` in the state says how many are left.
`name` is left out where the game has no text for it.

## `theme/theme.json`

```json
{"v": 1, "colors": {"<name>": "#rrggbb"}, "images": {"<name>": "theme/<file>.png"},
 "fonts": {"race": "theme/fonts/<file>.ttf"}, "problems": []}
```

The names, from what the game's race UI has (every one optional):

| Kind | Name | What |
|---|---|---|
| colors | `player1` .. `player4` | the split-screen player colors (the followed racer's plate and cone use `player1`) |
| images | `coin` | the coin icon of the lap and coin counters |
| fonts | `race` | the digits of the lap and coin counters (the game's race number font) |
| fonts | `title` | the course-name banner |
| fonts | `text` | names and plain text |

The race view uses its built-in look for any name that is missing.
