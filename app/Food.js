.pragma library
// What a food's (or raw material's) effect says, with no Qt in it (tools/selftest.py runs these
// same functions under node). The effect is the item's `effect` object (PROTOCOL.md): `hearts` is
// the quarter hearts it restores (a buff dish restores some too), `level` 1 to 3, `duration` in
// seconds. The old module sent no `hearts`: for the hearts kind `value` is that, for the rest it
// is not shown (it was never stamina or extra hearts).

var LEVELS = ["", "low-level", "mid-level", "high-level"]
var BUFFS = { attack_up: "Attack up", defense_up: "Defense up", cold_resist: "Cold resistance",
              heat_resist: "Heat resistance", fire_resist: "Flame guard", shock_resist: "Shock resistance",
              stealth: "Stealth up", speed: "Speed up" }

// Quarter hearts as the game words them: "½ heart", "1½ hearts", "3 hearts".
function quarterHearts(q) {
    const whole = Math.floor(q / 4), part = q % 4
    return (whole ? whole : "") + ["", "¼", "½", "¾"][part] + (q <= 4 ? " heart" : " hearts")
}

// 0.8 -> "0.8", 1 -> "1" (the game's steps are fifths of a wheel).
function number(n) { return String(Math.round(n * 10) / 10) }

function duration(s) { return Math.floor(s / 60) + ":" + ("0" + (s % 60)).slice(-2) }

function hearts(e) {
    if (typeof e.hearts === "number") return e.hearts
    return e.kind === "hearts" && typeof e.value === "number" ? e.value : 0
}

// The lines of an effect, in order: ["Restores 1½ hearts", ].
function effectLines(e) {
    if (!e) return []
    const out = []
    const h = hearts(e)
    const dur = e.duration > 0 ? "Lasts " + duration(e.duration) : ""
    const lvl = LEVELS[e.level] ? ", " + LEVELS[e.level] : ""
    if (e.kind === "extra_hearts") {
        out.push("Full recovery" + (e.extraHearts > 0 ? " + " + e.extraHearts + " extra heart" + (e.extraHearts === 1 ? "" : "s") : " + extra hearts"))
        return out
    }
    if (h > 0) out.push("Restores " + quarterHearts(h))
    if (e.kind === "stamina") {
        const w = typeof e.wheels === "number" ? e.wheels : e.level > 0 ? e.level / 1000 : 0
        if (w > 0) out.push("Restores " + number(w) + " stamina wheel" + (number(w) === "1" ? "" : "s"))
    } else if (e.kind === "extra_stamina") {
        const x = typeof e.extraWheels === "number" ? e.extraWheels : e.level > 0 ? Math.min(e.level * 0.2, 2) : 0
        out.push("Full stamina recovery" + (x > 0 ? " + " + number(x) + " extra wheel" + (number(x) === "1" ? "" : "s") : " + extra wheels"))
    } else if (BUFFS[e.kind]) {
        out.push(BUFFS[e.kind] + lvl)
    } else if (e.kind !== "hearts") {
        out.push((e.typeName || e.kind) + lvl)
    }
    if (dur && e.kind !== "hearts" && e.kind !== "stamina") out.push(dur)
    return out
}

function effectText(e) { return effectLines(e).join("\n") }

// ---- the pause menu's look of an item (InventoryView.qml)

var ELIXIR = "Item_Cook_C_17"
var VERBS = { eat: "Eat", equip: "Equip", unequip: "Unequip", hold: "Hold", drop: "Drop" }
var LEVELLED = { attack_up: true, defense_up: true, cold_resist: true, heat_resist: true, shock_resist: true,
                 fire_resist: true, speed: true, stealth: true }

function baseName(it) {
    const k = it && typeof it.key === "string" ? it.key : ""
    return k.indexOf("item:") === 0 ? k.slice(5).split("|")[0] : ""
}

// An elixir is drunk, not eaten (the module may also flag it, `drink`).
function isElixir(it) { return !!it && (it.drink === true || baseName(it) === ELIXIR) }

// The word of a button or the banner: the module's own for this item (`labels`), else "Drink" for an elixir's eat,
// else the app's.
function verb(it, action) {
    const l = it && it.labels && typeof it.labels === "object" ? it.labels[action] : null
    if (typeof l === "string" && l && l.length <= 24) return l
    if (action === "eat" && isElixir(it)) return "Drink"
    return VERBS[action] || String(action)
}

// What a confirm item says: the module's own text, else by what is full.
function confirmText(it) {
    if (it && typeof it.confirmText === "string" && it.confirmText) return it.confirmText
    return it && it.effect && it.effect.kind === "stamina" ? "Your stamina is already full." : "Your hearts are already full."
}

// The hearts of the description row: {full, quarter (0 to 3 quarters of one more), extra (yellow hearts), none}.
// An item that restores no hearts shows one black heart (`none`); an extra-hearts dish its yellow hearts.
function heartRow(it) {
    const e = it && it.effect ? it.effect : null
    const q = Math.max(0, Math.floor(e ? hearts(e) : 0) || (it && it.recover > 0 ? it.recover : 0))
    const extra = e && e.kind === "extra_hearts" ? Math.max(0, e.extraHearts | 0) : 0
    return { full: Math.floor(q / 4), quarter: q % 4, extra: extra, none: q === 0 && extra === 0 }
}

// How many times the effect's icon is drawn: once per level (1 to 3) for the levelled effects, else once.
function effectIcons(e) {
    if (!e || !e.kind || e.kind === "hearts") return 0
    return LEVELLED[e.kind] ? Math.max(1, Math.min(3, e.level | 0)) : 1
}

// Does the item get the game's description row (hearts, effect, timer)? Food and edible things do.
function hasRow(it) { return !!it && !!it.effect && (it.category === "food" || it.category === "materials") }

// The game's text has its line breaks for its own panel. A break after a sentence stays; one inside a sentence
// becomes a space, so the text fills the app's panel at its own width.
function reflow(text) {
    if (typeof text !== "string") return ""
    return text.replace(/\n+$/, "").replace(/([^.!?])\n(?!\n)/g, "$1 ")
}

// Does the game show this item greyed for this action? `greyed: true` greys the item (every action; action "" asks about
// the item itself); `greyed: ["eat", ...]` greys just those actions.
function isGreyed(it, action) {
    const g = it ? it.greyed : undefined
    if (g === true) return true
    return Array.isArray(g) && action !== "" && g.indexOf(action) >= 0
}

// The upgrade stars of a piece of armor: its level (the game's most is four), 0 for none.
function stars(it) {
    return it && it.category === "armor" && typeof it.level === "number" ? Math.max(0, Math.min(4, Math.floor(it.level))) : 0
}
