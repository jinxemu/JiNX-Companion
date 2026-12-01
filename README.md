# JiNX Companion

> [!IMPORTANT]
> **This repo was built with a coding agent: [Claude Code](https://www.anthropic.com/claude-code),
> running Anthropic's Claude Opus 5.5 (`claude-opus-5-5`).** Claude wrote the code and the commit
> messages. People set the goals and make the decisions. Review the code before you rely on it.

**JiNX Companion** puts a game's map, inventory and race view on the second screen of a
dual-screen handheld while the game runs in [JiNX](https://github.com/jinxemu/JiNX) on the main
screen. It runs as an app in Barry Launcher, the launcher that hosts it on the second screen (its
tile is called **JiNX**), next to JiNX, which talks to it through its companion channel and
builds its art.

## What it does

- **The Legend of Zelda: Breath of the Wild** (1.9) and **Tears of the Kingdom** (1.4.3): the
  game's own map with the regions you have revealed, your position and your pins; your
  inventory; and the recipes you can cook from what you carry. You can act from the second
  screen: fast travel, eat, equip and unequip, hold and drop items, hold a dish's ingredients,
  and place or remove pins. The game's own menus carry out every action, and the app shows what
  the game answered.
- **Mario Kart 8 Deluxe** (4.0): the course map with every racer (tap to switch between a close
  view that follows your racer and the whole course), the standings with each racer's item, laps
  and coins. It only reads and never changes the race.
- Touch first: tabs, pinch to zoom and drag to pan on the Zelda maps.

The app shows only what the game reports and never acts on its own guess. A game or version it
was not made for gets a clear message instead of wrong screens.

## No game content

JiNX Companion ships no game content. Maps, item pictures, fonts and the game's look are built
on the player's device by JiNX, from the player's own game files, while the game runs with the
app open (later runs only build what changed). Until then the app uses its own plain look. Every
name and place in the stand-in games in `tools/` is invented, and the app's own icons are simple
shapes drawn for it.

## Install

1. Install [JiNX](https://github.com/jinxemu/JiNX).
2. Download `JiNX-Companion-<version>.zip` from [Releases](../../releases).
3. Install it in Barry Launcher: `barry-app install JiNX-Companion-<version>.zip`. The **JiNX**
   tile appears on the home screen.
4. Open the app on the second screen, then start the game in JiNX.

## How it works

```
game module ──(JiNX "companion" service)──> JiNX ──(Unix socket, JSON lines)──>
  app service (app/service.py) ──(WebSocket, 127.0.0.1)──> app (QML, in Barry Launcher)
```

- `app/`: the app (`barry-app.json`, QML, `service.py`, the icon).
  - [`app/PROTOCOL.md`](app/PROTOCOL.md): the protocol, version 1: a game-neutral envelope and
    the `botw/1` payload; [`docs/PROTOCOL-TOTK.md`](docs/PROTOCOL-TOTK.md) and
    [`docs/PROTOCOL-MK8DX.md`](docs/PROTOCOL-MK8DX.md) for the other games.
  - [`docs/ASSETS.md`](docs/ASSETS.md) and [`docs/ASSETS-MK8DX.md`](docs/ASSETS-MK8DX.md): the
    asset layout JiNX writes into the app's data folder.
  - [`docs/DESIGN.md`](docs/DESIGN.md): the rules the app keeps, input, the map's tiles and
    reveal, and the theme names it reads.
- `tools/assets/`: the reference asset builder in Python (`jinx-companion-assets`), the spec
  that JiNX's own builder follows and is compared against.
- `tools/fake_botw.py`, `tools/fake_totk.py`, `tools/fake_mk8dx.py`: stand-in games. Each plays
  JiNX and the game module, pushes made-up state and answers commands, refusals included.
- `tools/selftest.py`: an end-to-end check (stand-in, service, WebSocket) with no display. The
  Recipes tab's logic (`app/Cooking.js`) runs in it under node (`tools/cooking_harness.js`).
- `tools/render/`: screenshots of the app inside Barry Launcher's real `AppHost.qml`, offscreen.
- `docs/screenshots/`: renders, named `<look>-<scene>.png`: `none` = no game assets (the
  built-in look), `mock` = a self-drawn placeholder theme that tests every theme name. Renders
  with real game assets are never committed.

## Contributing

- **Try it without a game:** in the Barry Simulator, add this repo's folder. Its **Start** button
  runs a stand-in game next to the app, and the app's service starts with the window. Unix
  sockets are needed, so it runs on Mac and Linux, not Windows.
- **Tests (no display):** `python3 tools/selftest.py` (needs node for the Recipes checks), and
  `python3 -m unittest discover -s tools/assets/tests` for the asset builder.
- **QML load check on a handheld:** `tools/qml-load-check.sh <user@handheld>` compiles every QML
  file with the device's own Qt.
- **Renders:** in a Linux VM or machine with bwrap and a Linux rootfs with Qt 6 and
  Barry Launcher's shell:
  `tools/render/run-vm.sh <rootfs> <barry_launcher share dir> <out> <assets dir|none> map inventory ...`
- **Package:** `barry-app pack app` (Barry Launcher's tool).

The protocol files are shared with JiNX: the app, the game modules and the asset builder change
together.

## No Nintendo content

This repository never contains Nintendo's copyrighted material: no games or game files (code,
art, models, audio, text or fonts taken from a game), no keys and no firmware. The maps, icons and
fonts the app shows are built on the player's own device from the player's own game files and
never leave it. Pull requests that add any of it are closed. Every release is checked for it
before it is published.

Nintendo, The Legend of Zelda and Mario Kart are trademarks of Nintendo. JiNX Companion is not
affiliated with or endorsed by Nintendo.

## License

JiNX Companion is free software under the GNU General Public License, version 3 or (at your option) any later
version. See [LICENSE](LICENSE).
