.pragma library
// What the player can cook from what they carry: the Recipes tab's logic,
// with no Qt in it (tools/selftest.py runs these same functions under node).
//
// `recipes` is recipes.json as the service sends it (docs/ASSETS.md): dishes
// with variants, each variant a list of up to five slots. A slot is filled by
// one carried item that is one of its `items` or a member of one of its
// `groups`. The inventory is the `inventory` section of the game's state
// (PROTOCOL.md). Nothing here guesses: counts are the game's, and what a dish
// gives is read from the ingredients' values in recipes.json.

// The game's internal item name from an item key ("item:<name>|..." or "<kind>:<name>#n").
function itemName(key) {
    return String(key || "").replace(/^[^:]*:/, "").split(/[|#]/)[0]
}

// What is carried: counts by internal name (the pouch plus what the hands
// hold), the pouch entries that can be held, and what is held.
function carried(inv) {
    const counts = {}, keys = {}, held = {}
    for (const cat of (inv && inv.categories) || []) {
        for (const it of cat.items || []) {
            const n = itemName(it.key)
            const c = it.count > 0 ? it.count : 1
            counts[n] = (counts[n] || 0) + c
            ;(keys[n] = keys[n] || []).push({ key: it.key, count: c, hold: (it.actions || []).indexOf("hold") >= 0 })
        }
    }
    for (const h of (inv && inv.held) || []) {
        const n = itemName(h.item)
        held[n] = (held[n] || 0) + (h.count || 1)
        counts[n] = (counts[n] || 0) + (h.count || 1)
    }
    return { counts: counts, keys: keys, held: held }
}

// Every item that can fill a slot: its own items and the members of its groups.
function candidates(slot, recipes) {
    const seen = {}, out = []
    const add = function (n) { if (!seen[n]) { seen[n] = true; out.push(n) } }
    for (const n of slot.items || []) add(n)
    for (const g of slot.groups || []) {
        const grp = recipes.groups[g]
        if (grp) for (const n of grp.items) add(n)
    }
    return out
}

function slotKey(slot) { return (slot.items || []).join(",") + "|" + (slot.groups || []).join(",") }

function joinWords(parts) {
    if (parts.length <= 1) return parts.join("")
    return parts.slice(0, -1).join(", ") + " or " + parts[parts.length - 1]
}

// "Any fruit", "Apple or Palm Fruit": how a slot reads to the player.
function slotLabel(slot, recipes) {
    const names = (slot.items || []).map(n => recipes.names[n] || n)
    const groups = (slot.groups || []).map(g => recipes.groups[g] ? recipes.groups[g].label : g)
    if (!groups.length) {
        if (names.length > 3) return names[0] + ", " + names[1] + " or " + (names.length - 2) + " more"
        return joinWords(names)
    }
    if (!names.length) return "Any " + joinWords(groups)
    return "Any " + joinWords(groups) + " or " + joinWords(names.slice(0, 2)) + (names.length > 2 ? " …" : "")
}

// Fills the slots from what is carried, as many as can be (a slot takes one
// item; an item serves as many slots as there are copies). `prefer[i]` is an
// item to try first for slot i; otherwise the item with the largest stack.
// Returns, per slot, the item chosen or null.
function assign(slotCands, counts, prefer) {
    const n = slotCands.length
    const order = slotCands.map(function (c, i) {
        const have = c.filter(x => counts[x] > 0)
        have.sort(function (a, b) {
            const pa = prefer && prefer[i] === a ? 1 : 0, pb = prefer && prefer[i] === b ? 1 : 0
            if (pa !== pb) return pb - pa
            if (counts[a] !== counts[b]) return counts[b] - counts[a]
            return a < b ? -1 : a > b ? 1 : 0
        })
        return have
    })
    const res = [], owner = {}
    for (let i = 0; i < n; i++) res.push(null)
    function place(i, seen) {
        for (const x of order[i]) {
            if (seen[x]) continue
            seen[x] = true
            const used = owner[x] || []
            if (used.length < counts[x]) {
                owner[x] = used.concat([i]); res[i] = x
                return true
            }
            for (const j of used) {
                if (place(j, seen)) {
                    owner[x] = (owner[x] || []).filter(k => k !== j).concat([i]); res[i] = x
                    return true
                }
            }
        }
        return false
    }
    for (let i = 0; i < n; i++) place(i, {})
    return res
}

// One variant against the inventory (`have` from carried()).
// `picks` maps a row key (slotKey) to the item the player chose for it.
// Rows are the slots that read the same ("any fruit" four times is one row,
// need 4). Returns {rows, assigned, matched, need, level, size} with level
// 2 = every slot filled, 1 = some, 0 = none.
function variantView(variant, recipes, have, picks) {
    const slots = variant.slots
    const cands = slots.map(s => candidates(s, recipes))
    const prefer = slots.map(s => (picks || {})[slotKey(s)] || null)
    const assigned = assign(cands, have.counts, prefer)
    const rows = [], byKey = {}
    slots.forEach(function (s, i) {
        const k = slotKey(s)
        let r = byKey[k]
        if (!r) {
            r = { key: k, slot: s, label: slotLabel(s, recipes), slots: [], need: 0, matched: 0, total: 0, items: [] }
            const cs = cands[i].filter(x => have.counts[x] > 0).sort(function (a, b) {
                return have.counts[b] - have.counts[a] || (a < b ? -1 : 1)
            })
            r.items = cs.map(x => ({ item: x, name: recipes.names[x] || x, count: have.counts[x] }))
            r.total = cs.reduce((t, x) => t + have.counts[x], 0)
            byKey[k] = r
            rows.push(r)
        }
        r.slots.push(i)
        r.need++
        if (assigned[i]) r.matched++
    })
    for (const r of rows) {
        const picked = r.slots.map(i => assigned[i]).filter(x => x)
        r.picked = picked.length ? picked[0] : ""
        r.level = r.matched >= r.need ? 2 : r.matched > 0 ? 1 : 0
    }
    const matched = assigned.filter(x => x).length
    return { rows: rows, assigned: assigned, matched: matched, need: slots.length, size: slots.length,
             level: matched >= slots.length ? 2 : matched > 0 ? 1 : 0 }
}

// The variant that is closest to cookable: all slots, else the most filled
// share, else the fewest slots.
function bestVariant(dish, recipes, have, picks) {
    let best = null
    dish.variants.forEach(function (v, i) {
        const view = variantView(v, recipes, have, picks)
        const share = view.matched / view.need
        if (!best || view.level > best.view.level || (view.level === best.view.level
            && (share > best.share || (share === best.share && view.need < best.view.need)))) {
            best = { index: i, view: view, share: share }
        }
    })
    return best
}

// The list: every dish with how far the inventory gets it, grouped in the
// order all, some, none; by name within a group. `query` filters by name.
function list(recipes, inv, query) {
    if (!recipes) return []
    const have = carried(inv)
    const q = String(query || "").trim().toLowerCase()
    const out = []
    for (const d of recipes.dishes) {
        if (q && d.name.toLowerCase().indexOf(q) < 0) continue
        const b = bestVariant(d, recipes, have, null)
        out.push({ id: d.id, name: d.name, level: b.view.level, matched: b.view.matched, need: b.view.need,
                   variant: b.index })
    }
    out.sort(function (a, b) {
        if (a.level !== b.level) return b.level - a.level
        return a.name < b.name ? -1 : a.name > b.name ? 1 : 0
    })
    return out
}

// The list with a header before each of the three groups that has dishes:
// [{kind: "head", level}, {kind: "dish", ...}, ...].
function withHeaders(rows) {
    const out = []
    let last = -1
    for (const r of rows) {
        if (r.level !== last) { out.push({ kind: "head", level: r.level, id: "head" + r.level }); last = r.level }
        out.push(Object.assign({ kind: "dish" }, r))
    }
    return out
}

function dishById(recipes, id) {
    for (const d of (recipes && recipes.dishes) || []) if (d.id === id) return d
    return null
}

// What a variant gives with the ingredients in its slots. A slot with no
// carried item is known only when a single item can fill it; otherwise the
// result is `complete: false` and nothing is claimed. Hearts: the sum of the
// ingredients' hearts times recipes.heartsMul plus the recipe's bonus, in
// quarter hearts. The effect is the kind with the most points among the
// ingredients (`mixed` when there is more than one kind). Level and time are
// not computed (docs/COOKING.md).
function effects(variant, view, recipes) {
    let complete = true, hp = 0
    const pts = {}
    variant.slots.forEach(function (s, i) {
        let item = view.assigned[i]
        if (!item) {
            const c = candidates(s, recipes)
            item = c.length === 1 ? c[0] : null
        }
        const ing = item ? recipes.ingredients[item] : null
        if (!ing) { complete = false; return }
        hp += ing.hp || 0
        if (ing.fx) pts[ing.fx] = (pts[ing.fx] || 0) + (ing.pts || 1)
    })
    const kinds = Object.keys(pts).sort((a, b) => pts[b] - pts[a] || (a < b ? -1 : 1))
    const kind = complete && kinds.length ? kinds[0] : ""
    let hearts = null
    if (complete && kind !== "extra_hearts") {
        const q = Math.round(hp * recipes.heartsMul + (variant.hb || 0))
        if (q > 0) hearts = q
    }
    return { complete: complete, kind: kind, mixed: complete && kinds.length > 1, hearts: hearts }
}

// ---- Hold ingredients: the slots' items, held one command at a time.

// What to hold for a variant that has every slot filled: [{name, count, label}],
// less what the hands already hold. Empty when nothing is to be held.
function holdPlan(view, have, recipes) {
    if (view.level !== 2) return []
    const need = {}, order = []
    for (const x of view.assigned) {
        if (!(x in need)) { need[x] = 0; order.push(x) }
        need[x]++
    }
    const plan = []
    for (const x of order) {
        const n = need[x] - Math.min(need[x], have.held[x] || 0)
        if (n > 0) plan.push({ name: x, count: n, label: recipes.names[x] || x })
    }
    return plan
}

// The button shows only when there is something to hold and the game's menu
// offers Hold for every one of those items now (each item's `actions`).
function canHold(plan, have) {
    if (!plan.length) return false
    return plan.every(function (p) { return (have.keys[p.name] || []).some(k => k.hold && k.count > 0) })
}

function holdStart(plan) {
    return { todo: plan.map(p => ({ name: p.name, count: p.count, label: p.label })), done: 0, total: plan.reduce((t, p) => t + p.count, 0),
             stopped: false, message: "", reason: "" }
}

// The next command to send, or null when nothing is left or the item cannot be held now:
// {action, args, label} with the item's key taken fresh from the inventory.
function holdNext(run, have) {
    if (run.stopped || !run.todo.length) return null
    const t = run.todo[0]
    const k = (have.keys[t.name] || []).find(e => e.hold && e.count > 0)
    if (!k) return null
    const count = Math.max(1, Math.min(t.count, k.count, 5))
    return { action: "hold", args: { item: k.key, count: count }, label: "Hold " + t.label + (count > 1 ? " ×" + count : ""), name: t.name, n: count }
}

// After the game's answer: `done` moves on; anything else stops the run and keeps the game's words.
function holdResult(run, cmd, result) {
    if (result.status === "done") {
        const todo = run.todo.map(t => Object.assign({}, t))
        todo[0].count -= cmd.n
        if (todo[0].count <= 0) todo.shift()
        return Object.assign({}, run, { todo: todo, done: run.done + cmd.n })
    }
    return Object.assign({}, run, { stopped: true, message: result.message || "", reason: result.reason || result.status || "" })
}

function holdFinished(run) { return run.stopped || !run.todo.length }
