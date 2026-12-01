# Cooking in the Recipes tab: what is shown and why

The Recipes tab (`app/RecipesView.qml`, `app/Cooking.js`) lists the game's dishes with what the player
carries, and shows what a dish gives. All of it comes from the game's data files through the asset builder
(`recipes.json`, [`ASSETS.md`](ASSETS.md)). Nothing here comes from the game's code.

## What the tab shows for a dish

- **Hearts** the dish restores: `heartsMul` times the sum of the ingredients' `hp`, plus the recipe's `hb`
  (all in quarter hearts). Shown only when every ingredient is known (a group slot with nothing carried
  is not), and not for a dish whose strongest effect is extra hearts, which the game treats on its own.
- **Effect kind** with its game icon: of the ingredients' effects (`fx`, with potency `pts`), the one with
  the highest total potency. With two or more different effects the tab says the result can differ.
- **Level and time**: not shown. The tab says "level and time vary".

The ingredients are the ones in the pot slots, as chosen in the detail (the carried item with the largest
stack by default, tap another to use it instead).

## The check against real dishes

The inventory of a real game (the module's `BOTWCMP inv` lines) lists six cooked dishes the player carries:
dish name, hearts (quarter hearts), duration in seconds, effect type, effect level and sell price. Their
ingredients are not recorded, so a formula can only be checked for *consistency*: is there a set of
ingredients from the dish's recipe that gives all the values at once?

What the data files say (the formula tried):

- hearts = `heartsMul` x sum(`hp`) + `hb`
- sell price = sum(item sell prices) x the table `NMMR[n - 1]` (n ingredients), rounded up to 10
- effect = the type with the most `pts`; level = floor(`pts` x `MR`) kept within `Mi`..`Ma` (CookData `System.CEI`)
- duration = 30 s per ingredient + `BT` per ingredient that has the effect (`BT` from `CEI`)
- a stamina effect is the level times 1/5 wheel

Result:

| Dish in the log | Matches |
|---|---|
| one ingredient cooked alone (4 hearts) | hearts and price: yes (two different fruits fit) |
| a mushroom dish, 8 hearts, 0.2 wheel | hearts, price, level: yes (two mushrooms, one with stamina) |
| the same dish, 12 hearts, 0.8 wheel | hearts, price, level: yes, one set only (three of the stamina mushroom) |
| a single fruit cooked five times, 20 hearts, 750 s | **everything**, one set only: five of the one fruit (the only one the recipe names); this also fixes the effect type number 5 as cold resistance |
| a fruit and mushroom dish, 16 hearts, no effect | hearts and price: yes (several sets) |
| a fruit and mushroom dish, 16 hearts, 360 s, effect 5 | hearts, price and level fit sets that take 330 s or 480 s; **360 s only with a fourth, unrelated ingredient** |

So the hearts rule, the price rule and the level rule hold wherever they can be checked, and the duration rule
holds for one dish and **fails for another** (no ingredient set of that dish's own recipe gives 360 s). The
rule for duration is not known well enough, so the tab does not show exact level or time for any dish.

Worth fixing in the module (`specs/botw-1.9.0-companion.md`, the "food effect type" table, marked unconfirmed
there): the dish above fixes type 5 as **cold resistance**, where the table has 5 as shock resistance. The
stamina type 14 agrees with the table.

## To show exact level and time later

Log more dishes together with what went into the pot (the module can record the pot's ingredients at the
moment of cooking), then check the duration rule again. The values the tab needs are already in
`recipes.json`; the constants (`NMMR`, `CEI`) would be added there by the builder.
