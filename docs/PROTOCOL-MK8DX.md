# Schema `mk8dx/1`

The state the Mario Kart 8 Deluxe companion module sends, as the app, the module and the
stand-in (`tools/fake_mk8dx.py`) agree on it. It mirrors `botw/1` in `app/PROTOCOL.md`;
everything not said here is as there (envelope, `hello`, `event`, limits). Nothing here says how
the game works inside. Confirmed in the running game (Grand Prix races): the race phases, positions (`y` is up), laps, ranks, coins and items, and that mirror mode only flips the picture. The other game modes are not confirmed yet.

The app, the module and the asset builder change together when this file changes.

Target game version: **4.0.1** (the app compares major.minor, so `4.0.1` matches `4.0`). Any other
version gets the app's wrong-version screen; the module itself stays off on any build it was not
made for. The service keeps the game's files in `dataDir/mk8dx-1/` (`docs/ASSETS-MK8DX.md`).

The module only reads. It sends no `result`s and takes no commands: a `command` from the app is
answered with `ack` `{"ok": false, "reason": "unsupported"}`.

## Hello

```json
{"schema": "mk8dx/1", "module": {"name": "mk8dx-companion", "version": "0.1.0", "gameVersion": "4.0.1"}}
```

## Payload sections

```json
{
  "race": {
    "scene": "race", "phase": "racing", "mode": "grand_prix",
    "course": "<course key>", "cc": 150, "mirror": false, "laps": 3, "timeMs": 61234
  },
  "racers": [
    {"slot": 0, "driver": "<driver key>", "variant": 0, "rank": 1, "lap": 2,
     "x": -1520.5, "y": 310.0, "z": 842.25, "fwd": [0.0, 0.0, 1.0],
     "local": true, "screen": 0, "finished": false, "coins": 7,
     "items": [{"state": "held", "kind": "<item key>", "count": 3}, {"state": "none"}]}
  ]
}
```

A section present replaces the app's copy whole (`app/PROTOCOL.md`). `race` is sent when it changes,
`racers` while racers move (rate below); a full state after every `hello`.

### `race`

| Field | Type | Meaning |
|---|---|---|
| `scene` | string | `menu`, `race` or `other` (award, replay, anything else). Outside `race` the other fields may be left out and `racers` is `[]` |
| `phase` | string | `loading`, `intro` (course fly-by and the grid), `countdown`, `racing`, `finished` (every local racer has finished). A module that cannot tell `intro` from `countdown` sends `countdown` for both |
| `mode` | string | `grand_prix`, `time_trial`, `vs`, `battle`, `online`, `wireless`, `other` |
| `course` | string | The course's key: the same text the asset builder uses for `courses/<course>/` and as the key in `courses.json` |
| `cc` | int | 50, 100, 150, 200; 0 when the game says none (Battle) |
| `mirror` | bool | Mirror mode |
| `laps` | int | Laps in this race (0 in modes without laps) |
| `timeMs` | int | Race time in milliseconds, or left out before the start |

### `racers`

Up to 12 entries, one per racer the game has, in `slot` order.

| Field | Type | Meaning |
|---|---|---|
| `slot` | int | The game's racer index, 0-11, stable for the race |
| `driver` | string | The driver's key: the key in `racers.json` |
| `variant` | int | The driver's color or outfit variant (0 when the driver has none) |
| `rank` | int | 1-12 |
| `lap` | int | The lap the racer is on, 1..`laps` (stays at `laps` after finishing; 1 before the start) |
| `x`, `y`, `z` | number | World position, as the game has it. Left out while the racer has no known position: the app then hides its icon but keeps it in the standings |
| `fwd` | [number, number, number] | The racer's forward direction in world space (any length). Left out with the position |
| `local` | bool | Driven on this console. Several in split screen; none while only watching |
| `ghost` | bool | A Time Trial ghost (left out otherwise). The app draws it like a racer but leaves it out of the standings |
| `screen` | int | For a local racer, its split-screen view (0-3); left out otherwise |
| `finished` | bool | Crossed the line for the last time. Stays true for the rest of the race once set; racers the game ends the race for (when the local racers have finished) are not finished |
| `coins` | int | The racer's coins (0-10 in races) |
| `items` | array | The racer's items, the one it uses next first (up to 2; a second entry only when the racer holds two). Each: `state` `none`, `roulette` (spinning) or `held`; with `held`, `kind` (the key in `items.json`) and `count` (uses left: 1 for a single item, up to 3 for a triple, up to 8 for the Crazy 8) |

## The bottom screen (app behavior, after Mario Kart 7)

This section is for the app and the stand-in; the module does not depend on it.

- **Two map views**, switched by a tap anywhere on the map (touch-down, no buttons, no pinch or pan):
  - **zoom** (the view a race starts in): the course's map picture at a fixed close scale, centered
    on the followed racer and turned so that racer's forward direction points up;
  - **overview**: the whole course (`camera.json` `fit`), fixed orientation. The followed racer gets a
    facing cone, and the start line a marker.
  The view resets to zoom at each new race. The followed racer is the local racer with `screen` 0, else
  the first local racer, else rank 1.
- **Racer icons**: every racer with a position, as its face (`racers.json`), the followed racer last
  (on top). Height is ignored.
- **Standings strip** on the left: one plate per racer in rank order (face and first held item). The
  followed racer's plate has the player color; plates slide when ranks swap. Hidden until `phase` is `racing`.
- **Lap and coins** top right for the followed racer. During `intro`: a banner with the cup's icon and
  name, the cc and the course name.

## Map and mirror

The app turns `x`, `y`, `z` into a point on the course's map picture with the course's
`camera.json` (`docs/ASSETS-MK8DX.md`), and a forward direction into a screen direction by projecting
`position + fwd` the same way. Mirror mode does not mirror the world: the game keeps the normal course coordinates and only flips what it
draws (seen on Mario Circuit, normal and mirror). So the app flips the map picture horizontally and the
projected points with it (the profile's `mirrorFlipsMap: true`); with that, every racer sits on the road and the
picture matches the game's own mirrored minimap.

## Rate

`racers` comes from the game's own frame, not a timer of the module's: the module sends it every
Nth frame while `phase` is `countdown` or `racing`, and once when anything in it changes otherwise.
N starts at a 15 Hz rate (every 4th frame at 60 fps, every 2nd at 30). The app moves and turns the
icons and the zoom view smoothly between updates (`games/mk8dx/RaceMap.js`). The rate may still be
tuned against the frame cost.

## Not in `mk8dx/1` yet

Items lying on or flying over the course (planned next, as `courseItems`), the horn and every action.
