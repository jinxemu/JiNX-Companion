// The inventory, by the game's categories: a grid of items, and the chosen
// item's details with the actions the game's own menu offers for it now
// (the item's "actions"; the app adds none of its own).
import QtQuick
import Barry.Input
import "Profiles.js" as Profiles
import "Food.js" as Food

Item {
    id: inv
    required property var theme
    required property var link
    property real s: 1
    signal actionAsked(string action, var item, int count)

    readonly property var categoryNames: link.profile.categories
    // The tabs the game shows: not the ones it marks hidden (`visible: false`), and with its pause menu open only the ones
    // the menu lists (`menu.visibleTabs`). The row keeps the width of all of them.
    readonly property var allCategories: link.inventory ? link.inventory.categories : []
    readonly property var categories: Profiles.shownCategories(allCategories, link.menu)
    property int catIndex: 0
    property string catId: ""            // the tab stays chosen when the others come and go
    readonly property int slots: Profiles.categorySlots(allCategories.length)   // the category row: eight, or more
    // Straight from the list: `category` may not have caught up with catIndex yet in this handler (it would keep the previous tab).
    onCatIndexChanged: catId = categories.length ? categories[Math.min(catIndex, categories.length - 1)].id : ""
    onCategoriesChanged: {
        const i = categories.findIndex(c => c.id === catId)
        if (i >= 0 && i !== catIndex) catIndex = i
        else if (catIndex >= categories.length) catIndex = Math.max(0, categories.length - 1)
    }
    // With the game's pause menu open the app shows the page the game shows (read only: the app never turns the game's pages).
    readonly property string menuPage: link.menu && typeof link.menu.page === "string" ? link.menu.page : ""
    onMenuPageChanged: {
        const i = menuPage ? categories.findIndex(c => c.id === menuPage) : -1
        if (i >= 0) { catIndex = i; selectedKey = items.length ? items[0].key : "" }
    }
    readonly property var category: categories.length ? categories[Math.min(catIndex, categories.length - 1)] : null
    readonly property var items: category ? category.items : []
    // The chosen item, by key: it stays chosen as the list changes, and
    // goes when the item is gone.
    property string selectedKey: ""
    readonly property var item: {
        for (const it of items) if (it.key === selectedKey) return it
        return null
    }
    property int holdCount: 1
    property int actionFocus: -1        // controller: a button in the details
    readonly property var actions: item && item.actions ? item.actions : []
    readonly property bool canAct: link.moduleUp && !link.pending

    onCategoryChanged: if (!item && items && items.length) selectedKey = items[0].key
    onItemsChanged: if (!item && items) selectedKey = items.length ? items[0].key : ""
    // Eat on an item the game would ask about ("confirm": true: the vital is already full): the question shows
    // in the details first; the command goes only on "Eat anyway".
    property bool eatAsk: false
    readonly property string fullText: Food.confirmText(item)
    // The game shows the item greyed (`greyed: true`, or the actions it greys: `greyed: ["eat"]`): its tile dims and the
    // button is off; the game still has the last word.
    function greyed(it, action) { return Food.isGreyed(it, action) }
    onItemChanged: { holdCount = 1; actionFocus = -1; eatAsk = false }
    onActionsChanged: eatAsk = false
    function ask(a) {
        if (a === "eat" && item && item.confirm === true) { eatAsk = true; actionFocus = 0; return }
        actionAsked(a, item, a === "hold" ? holdCount : 1)
    }

    function category_(d) { catIndex = (catIndex + d + categories.length) % Math.max(1, categories.length); selectedKey = items.length ? items[0].key : "" }
    function moveSel(d) {
        if (!items.length) return
        let i = items.findIndex(x => x.key === selectedKey)
        i = Math.max(0, Math.min(items.length - 1, (i < 0 ? 0 : i) + d))
        selectedKey = items[i].key
        grid.positionViewAtIndex(i, GridView.Contain)
    }
    function columns() { return Math.max(1, Math.floor(grid.width / grid.cellWidth)) }
    // Controller A: first to the actions, then the focused action.
    function activate() {
        if (eatAsk) {
            if (actionFocus === 0 && canAct) actionAsked("eat", item, 1)
            eatAsk = false; actionFocus = -1
            return
        }
        if (!actions.length) return
        if (actionFocus < 0) { actionFocus = 0; return }
        const a = actions[actionFocus]
        if (a) ask(a)
    }
    function back() { if (eatAsk) { eatAsk = false; actionFocus = -1; return true }
        if (actionFocus >= 0) { actionFocus = -1; return true } return false }
    function quarterHearts(q) { return Food.quarterHearts(q) }
    function effectText(e) { return Food.effectText(e) }
    function modifierText(m) {
        if (!m) return ""
        const n = { attack_up: "Attack up", durability_up: "Durability up", critical_hit: "Critical hit",
                    long_throw: "Long throw", five_shot: "5-shot burst", three_shot: "3-shot burst",
                    quick_shot: "Quick shot", shield_surf_up: "Surf up", guard_up: "Guard up" }[m.kind] || m.kind
        return n + (m.value ? " +" + m.value : "")
    }

    // What a tile shows besides its picture (the game's rules, from its pause menu):
    // the power number of weapons and bows (attack), shields (guard) and armor (defense): the item's own power, plus the
    // modifier's value where it adds to it (attack up on a weapon or bow, guard up on a shield); the game writes the one
    // total, in the same look. -1 when the item has no power (the module sends none, items.json has none).
    readonly property var powered: ({ weapons: "attack_up", bows: "attack_up", shields: "guard_up", armor: "" })
    function tilePower(it) {
        if (!it || typeof it.power !== "number" || powered[it.category] === undefined) return -1
        const m = it.modifier
        return it.power + (m && m.kind === powered[it.category] && m.value > 0 ? m.value : 0)
    }
    // A bow's burst, drawn as the small x2, x3 or x5 icon: the modifier's, else the bow's own (items.json `shots`); 0 for none.
    function tileShots(it) {
        if (!it || it.category !== "bows") return 0
        const m = it.modifier
        const n = m && m.kind === "three_shot" ? 3 : m && m.kind === "five_shot" ? 5 : it.shots
        return n === 2 || n === 3 || n === 5 ? n : 0
    }
    // The count "xN": for every stackable item, even for one (the game's CanStack, items.json `stack`), never for the
    // others. With no word on it either way, the old rule: more than one.
    function showsCount(it) { return it.stack === true || (it.stack === undefined && it.count > 1) }

    // ---- categories
    Row {
        id: tabs
        x: 20 * inv.s
        y: 16 * inv.s
        spacing: 10 * inv.s
        Repeater {
            model: inv.categories
            Frame {
                id: catTab
                required property var modelData
                required property int index
                readonly property bool on: index === inv.catIndex
                theme: inv.theme; s: inv.s
                width: (inv.width - 40 * inv.s - (slots - 1) * 10 * inv.s) / slots
                height: 104 * inv.s
                images: on ? ["categoryTabActive", "tabActive", "categoryTab", "tab"]
                      : tabTap.pressed ? ["categoryTabPressed", "tabPressed", "categoryTab", "tab"]
                      : ["categoryTab", "tab"]
                color: on ? inv.theme.lit : tabTap.pressed ? inv.theme.pressed : inv.theme.panel
                borderColor: on ? inv.theme.accent : inv.theme.border
                // The game's category icon when the theme has one.
                ThemeIcon {
                    anchors.horizontalCenter: parent.horizontalCenter
                    y: 10 * inv.s
                    theme: inv.theme
                    width: 50 * inv.s; height: width
                    images: ["icon_" + catTab.modelData.id]
                    opacity: catTab.on || !showsArt ? 1 : 0.6
                    kind: catTab.modelData.id
                    color: catTab.on ? inv.theme.litText : inv.theme.icon
                }
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: 10 * inv.s
                    text: inv.categoryNames[catTab.modelData.id] || catTab.modelData.id
                    color: catTab.on ? inv.theme.litText : inv.theme.text
                    font { family: inv.theme.font; pixelSize: 21 * inv.s; weight: Font.DemiBold }
                }
                TapHandler { id: tabTap; onTapped: { inv.catIndex = catTab.index; inv.selectedKey = inv.items.length ? inv.items[0].key : "" } }
            }
        }
    }

    // ---- the grid
    // Scrolled by Barry.Input's TouchScroll (the Launcher's touch rules, GESTURES.md).
    TouchScroll {
        id: gridScroll
        anchors.top: tabs.bottom
        anchors.topMargin: 16 * inv.s
        anchors.left: parent.left
        anchors.leftMargin: 20 * inv.s
        anchors.bottom: parent.bottom
        width: 5 * grid.cellWidth
        GridView {
            id: grid
            anchors.fill: parent
            cellWidth: 150 * inv.s
            cellHeight: 150 * inv.s
            clip: true
            model: inv.items
            currentIndex: inv.items.findIndex(x => x.key === inv.selectedKey)
            boundsBehavior: Flickable.StopAtBounds
            delegate: Item {
                id: cell
                required property var modelData
                required property int index
                readonly property bool sel: modelData.key === inv.selectedKey
                width: grid.cellWidth
                height: grid.cellHeight
                Frame {
                    anchors.fill: parent
                    anchors.margins: 6 * inv.s
                    theme: inv.theme; s: inv.s
                    images: cellTap.pressed ? ["slotPressed", "slot"] : cell.modelData.equipped ? ["slotEquipped", "slot"] : ["slot"]
                    color: cellTap.pressed ? inv.theme.pressed : cell.sel ? inv.theme.raised : inv.theme.panel
                    borderColor: cell.modelData.equipped ? inv.theme.a(inv.theme.accent, 0.7) : inv.theme.border
                    borderWidth: (cell.modelData.equipped ? 3 : 2) * inv.s
                    // The tile as the game lays it out (theme tileLayout, 90 x 90 at 1:1): the item's icon, the effect mark
                    // top left, a small heart top right when it restores hearts, the count bottom left, the power badge bottom right.
                    readonly property real k: width / inv.theme.tileLayout.size[0]
                    opacity: Food.isGreyed(cell.modelData, "") ? 0.5 : 1
                    readonly property var lay: inv.theme.tileLayout
                    ThemeIcon {
                        id: tileIcon
                        theme: inv.theme
                        width: showsArt ? parent.lay.icon.size[0] * parent.k : 70 * inv.s
                        height: showsArt ? parent.lay.icon.size[1] * parent.k : width
                        x: showsArt ? parent.lay.icon.topLeft[0] * parent.k : (parent.width - width) / 2
                        y: showsArt ? parent.lay.icon.topLeft[1] * parent.k : (parent.height - height) / 2 - 6 * inv.s
                        source: inv.theme.iconOf(cell.modelData)
                        kind: cell.modelData.category
                        color: inv.theme.icon
                        fill: cell.modelData.equipped ? inv.theme.a(inv.theme.accent, 0.3) : "transparent"
                    }
                    ThemeIcon {
                        visible: showsArt && Food.effectIcons(cell.modelData.effect) > 0
                        x: parent.lay.effect.topLeft[0] * parent.k; y: parent.lay.effect.topLeft[1] * parent.k
                        width: parent.lay.effect.size[0] * parent.k; height: width
                        theme: inv.theme
                        images: cell.modelData.effect ? ["tileFx_" + cell.modelData.effect.kind] : []
                        kind: "dot"
                    }
                    ThemeIcon {
                        visible: Food.heartRow(cell.modelData).full + Food.heartRow(cell.modelData).quarter > 0
                        x: parent.lay.heart.topLeft[0] * parent.k; y: parent.lay.heart.topLeft[1] * parent.k
                        width: parent.lay.heart.size[0] * parent.k; height: width
                        theme: inv.theme
                        images: ["tileHeart"]
                        kind: "heart"
                        color: inv.theme.heart
                        fill: inv.theme.heart
                        line: 1.4
                    }
                    // Equipped.
                    ThemeIcon {
                        visible: cell.modelData.equipped && showsArt
                        x: 8 * inv.s; y: 8 * inv.s
                        width: 36 * inv.s; height: width
                        theme: inv.theme
                        images: ["equipped"]
                    }
                    Rectangle {
                        visible: cell.modelData.equipped && !inv.theme.has("equipped")
                        x: 10 * inv.s; y: 10 * inv.s
                        width: 34 * inv.s; height: width; radius: width / 2
                        color: inv.theme.accent
                        Text {
                            anchors.centerIn: parent
                            text: "E"
                            color: inv.theme.background
                            font { family: inv.theme.font; pixelSize: 20 * inv.s; weight: Font.Bold }
                        }
                    }
                    // A bonus.
                    Glyph {
                        visible: !!cell.modelData.modifier
                        anchors.right: parent.right; anchors.top: parent.top
                        anchors.margins: 10 * inv.s
                        width: 30 * inv.s; height: width
                        kind: "star"
                        color: inv.theme.select
                        fill: inv.theme.select
                    }
                    // The power badge bottom right, as the game lays it out (theme tileLayout.power): a black pill with the number
                    // centered in it, upright, and a bow's burst icon over its right end. Hidden when the layout has no such part.
                    Frame {
                        readonly property var pw: parent.lay.power
                        readonly property real power: inv.tilePower(cell.modelData)
                        visible: !!pw && power >= 0
                        x: pw ? pw.pill.topLeft[0] * parent.k : 0
                        y: pw ? pw.pill.topLeft[1] * parent.k : 0
                        width: pw ? pw.pill.size[0] * parent.k : 0
                        height: pw ? pw.pill.size[1] * parent.k : 0
                        theme: inv.theme; s: parent.k
                        images: ["tilePowerPill"]
                        color: "black"
                        borderWidth: 0
                        radius: 6 * parent.k
                        Text {
                            // the pane is in tile coordinates; the pill's own origin is its top left
                            x: parent.pw ? (parent.pw.number.topLeft[0] - parent.pw.pill.topLeft[0]) * parent.s : 0
                            y: parent.pw ? (parent.pw.number.topLeft[1] - parent.pw.pill.topLeft[1]) * parent.s : 0
                            width: parent.pw ? parent.pw.number.size[0] * parent.s : 0
                            height: parent.pw ? parent.pw.number.size[1] * parent.s : 0
                            horizontalAlignment: parent.pw && parent.pw.align === "left" ? Text.AlignLeft
                                               : parent.pw && parent.pw.align === "right" ? Text.AlignRight : Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                            text: String(parent.power)
                            color: parent.pw ? parent.pw.color : inv.theme.text
                            // the game's font size is 5/6 of the pixel size here, as for the count
                            font { family: inv.theme.font; italic: parent.pw ? parent.pw.italic : false
                                   pixelSize: (parent.pw ? parent.pw.fontSize[1] : 20) * 5 / 6 * parent.s }
                        }
                    }
                    ThemeIcon {
                        readonly property var pw: parent.lay.power
                        readonly property int shots: inv.tileShots(cell.modelData)
                        visible: !!pw && shots > 0 && showsArt
                        x: pw ? pw.burst.topLeft[0] * parent.k : 0
                        y: pw ? pw.burst.topLeft[1] * parent.k : 0
                        width: pw ? pw.burst.size[0] * parent.k : 0
                        height: pw ? pw.burst.size[1] * parent.k : 0
                        theme: inv.theme
                        images: ["tileBurst_" + shots]
                        kind: "dot"
                    }
                    // The count, "x3", italic and left aligned at the bottom, for every stackable item (also "x1", as the game).
                    Text {
                        visible: inv.showsCount(cell.modelData)
                        x: parent.lay.count.times.topLeft[0] * parent.k
                        y: parent.lay.count.times.topLeft[1] * parent.k
                        height: parent.lay.count.times.size[1] * parent.k
                        verticalAlignment: Text.AlignVCenter
                        text: "x" + cell.modelData.count
                        color: inv.theme.text
                        style: Text.Outline
                        styleColor: inv.theme.a(inv.theme.scrim, 0.8)
                        font { family: inv.theme.font; italic: true; pixelSize: 20 * parent.k; weight: Font.DemiBold }
                    }
                    // No durability bar: the game's tile has none; durability is in the details.
                    // The cursor: the game's selection frame.
                    Selection { theme: inv.theme; s: inv.s; visible: cell.sel }
                    TapHandler { id: cellTap; onTapped: { inv.selectedKey = cell.modelData.key; inv.actionFocus = -1 } }
                }
            }
        }
    }
    Text {
        visible: inv.items.length === 0 && inv.category !== null
        anchors.centerIn: gridScroll
        text: "Nothing here"
        color: inv.theme.textDim
        font { family: inv.theme.font; pixelSize: 34 * inv.s }
    }

    // ---- details
    Frame {
        id: details
        anchors.top: tabs.bottom
        anchors.topMargin: 22 * inv.s
        anchors.left: gridScroll.right
        anchors.leftMargin: 14 * inv.s
        anchors.right: parent.right
        anchors.rightMargin: 20 * inv.s
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 20 * inv.s
        theme: inv.theme; s: inv.s
        images: ["details", "panel"]
        color: inv.theme.panel

        Column {
            visible: inv.item !== null
            x: 28 * inv.s
            y: 26 * inv.s
            width: parent.width - 56 * inv.s
            spacing: 10 * inv.s
            Row {
                spacing: 18 * inv.s
                Frame {
                    theme: inv.theme; s: inv.s
                    width: 96 * inv.s; height: width
                    images: ["slot"]
                    color: inv.theme.surface
                    ThemeIcon {
                        anchors.centerIn: parent
                        theme: inv.theme
                        width: (showsArt ? 84 : 62) * inv.s; height: width
                        source: inv.theme.iconOf(inv.item)
                        kind: inv.item ? inv.item.category : "dot"
                        color: inv.theme.icon
                    }
                }
                Column {
                    anchors.verticalCenter: parent.verticalCenter
                    width: details.width - 56 * inv.s - 114 * inv.s
                    Text {
                        width: parent.width
                        wrapMode: Text.Wrap
                        maximumLineCount: 3
                        text: inv.item ? inv.item.name : ""
                        color: inv.theme.text
                        font { family: inv.theme.titleFont; pixelSize: 36 * inv.s; weight: Font.Bold }
                    }
                    Text {
                        visible: !Food.hasRow(inv.item)      // the game's description of an edible item has no category line
                        text: inv.item ? (inv.item.equipped ? "Equipped" : inv.categoryNames[inv.item.category]) : ""
                        color: inv.item && inv.item.equipped ? inv.theme.select : inv.theme.textDim
                        font { family: inv.theme.font; pixelSize: 26 * inv.s; weight: Font.DemiBold }
                    }
                }
            }
            Item { width: 1; height: 6 * inv.s }
            // An edible item: the game's description row, then its text.
            DescRow {
                visible: Food.hasRow(inv.item)
                width: parent.width
                theme: inv.theme; item: inv.item; s: inv.s
            }
            Text {
                visible: !!(inv.item && inv.item.desc)
                width: parent.width
                wrapMode: Text.Wrap
                text: inv.item ? Food.reflow(inv.item.desc) : ""
                color: inv.theme.text
                font { family: inv.theme.font; italic: true; pixelSize: 25 * inv.s }
            }
            Repeater {
                model: {
                    const it = inv.item
                    if (!it) return []
                    const out = []
                    if (it.power !== undefined)
                        out.push([it.category === "armor" || it.category === "shields" ? "Defense" : "Attack", String(it.power)])
                    if (it.durability) out.push(["Durability", it.durability.max > 0 ? it.durability.value + " / " + it.durability.max
                                                                                     : it.durability.value + (it.durability.extra > 0 ? " (+" + it.durability.extra + ")" : "")])
                    if (it.modifier) out.push(["Bonus", inv.modifierText(it.modifier)])
                    if (it.fused && it.fused.name) out.push(["Fused", it.fused.name])
                    // The description row above shows hearts and effect; the words only when the game's text is missing.
                    if (it.recover > 0 && !Food.hasRow(it)) out.push(["Restores", inv.quarterHearts(it.recover)])
                    if (it.effect && !it.desc && it.effect.kind !== "hearts" && inv.effectText(it.effect)) out.push(["Effect", inv.effectText(it.effect)])
                    if (it.level !== undefined && !(it.level > 0)) out.push(["Upgrade", "Not upgraded"])
                    if (it.dye) out.push(["Dye", String(it.dye)])
                    if (it.slot) out.push(["Worn on", { head: "Head", body: "Body", legs: "Legs" }[it.slot] || it.slot])
                    return out
                }
                Row {
                    required property var modelData
                    spacing: 12 * inv.s
                    Text {
                        width: 170 * inv.s
                        text: parent.modelData[0]
                        color: inv.theme.textDim
                        font { family: inv.theme.font; pixelSize: 27 * inv.s }
                    }
                    Text {
                        width: details.width - 56 * inv.s - 182 * inv.s
                        wrapMode: Text.Wrap
                        text: parent.modelData[1]
                        color: inv.theme.text
                        font { family: inv.theme.font; pixelSize: 27 * inv.s; weight: Font.DemiBold }
                    }
                }
            }
            // Armor upgrade: one star per level, the game's (theme descStar) or the app's own.
            Row {
                visible: Food.stars(inv.item) > 0
                spacing: 12 * inv.s
                Text {
                    width: 170 * inv.s
                    anchors.verticalCenter: parent.verticalCenter
                    text: "Upgrade"
                    color: inv.theme.textDim
                    font { family: inv.theme.font; pixelSize: 27 * inv.s }
                }
                Row {
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 4 * inv.s
                    Repeater {
                        model: Food.stars(inv.item)
                        ThemeIcon {
                            width: 34 * inv.s; height: width
                            theme: inv.theme
                            images: ["descStar"]
                            kind: "star"
                            color: inv.theme.select
                            fill: inv.theme.select
                        }
                    }
                }
            }
        }

        // Hands: what the player holds up now.
        Text {
            visible: !!(inv.link.inventory && inv.link.inventory.held && inv.link.inventory.held.length)
            anchors.left: parent.left; anchors.right: parent.right
            anchors.bottom: actionsCol.top
            anchors.margins: 28 * inv.s
            wrapMode: Text.Wrap
            text: visible ? "Holding: " + inv.link.inventory.held.map(h => (h.name || "item") + " ×" + h.count).join(", ") : ""
            color: inv.theme.textDim
            font { family: inv.theme.font; pixelSize: 24 * inv.s }
        }

        Column {
            id: actionsCol
            anchors.left: parent.left; anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.margins: 24 * inv.s
            spacing: 14 * inv.s
            Text {
                visible: inv.eatAsk
                width: parent.width
                wrapMode: Text.Wrap
                text: inv.fullText
                color: inv.theme.text
                font { family: inv.theme.font; pixelSize: 26 * inv.s }
            }
            Row {
                visible: inv.eatAsk
                width: parent.width
                spacing: 14 * inv.s
                ActionButton {
                    width: (parent.width - 14 * inv.s) * 0.6; height: 92 * inv.s
                    theme: inv.theme; s: inv.s
                    text: Food.verb(inv.item, "eat")
                    kind: "primary"
                    focused: inv.actionFocus === 0
                    enabled: inv.canAct && !inv.greyed(inv.item, "eat")
                    onClicked: { inv.eatAsk = false; inv.actionAsked("eat", inv.item, 1) }
                }
                ActionButton {
                    width: (parent.width - 14 * inv.s) * 0.4; height: 92 * inv.s
                    theme: inv.theme; s: inv.s
                    text: "Cancel"
                    focused: inv.actionFocus === 1
                    onClicked: { inv.eatAsk = false; inv.actionFocus = -1 }
                }
            }
            Text {
                visible: !inv.eatAsk && inv.item !== null && inv.actions.length === 0
                width: parent.width
                wrapMode: Text.Wrap
                text: inv.item && inv.item.category === "arrows" && inv.item.equipped ? "These arrows are in use." : "Nothing to do with this here."
                color: inv.theme.textDim
                font { family: inv.theme.font; pixelSize: 26 * inv.s }
            }
            Repeater {
                model: inv.eatAsk ? [] : inv.actions
                Item {
                    id: act
                    required property string modelData
                    required property int index
                    width: actionsCol.width
                    height: 92 * inv.s
                    // Hold: how many (1-5).
                    Row {
                        id: stepper
                        visible: act.modelData === "hold"
                        anchors.left: parent.left
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 8 * inv.s
                        ActionButton {
                            theme: inv.theme; s: inv.s
                            implicitWidth: 80 * inv.s
                            glyph: "minus"
                            enabled: inv.holdCount > 1
                            onClicked: inv.holdCount--
                        }
                        Text {
                            width: 50 * inv.s
                            anchors.verticalCenter: parent.verticalCenter
                            horizontalAlignment: Text.AlignHCenter
                            text: inv.holdCount
                            color: inv.theme.text
                            font { family: inv.theme.font; pixelSize: 36 * inv.s; weight: Font.Bold }
                        }
                        ActionButton {
                            theme: inv.theme; s: inv.s
                            implicitWidth: 80 * inv.s
                            glyph: "plus"
                            enabled: inv.item !== null && inv.holdCount < Math.min(5, inv.item.count)
                            onClicked: inv.holdCount++
                        }
                    }
                    ActionButton {
                        anchors.right: parent.right
                        anchors.left: act.modelData === "hold" ? stepper.right : parent.left
                        anchors.leftMargin: act.modelData === "hold" ? 14 * inv.s : 0
                        theme: inv.theme; s: inv.s
                        text: Food.verb(inv.item, act.modelData)
                        kind: act.modelData === "drop" ? "danger" : act.index === 0 ? "primary" : "normal"
                        focused: inv.actionFocus === act.index
                        enabled: inv.canAct && !inv.greyed(inv.item, act.modelData)
                        onClicked: inv.ask(act.modelData)
                    }
                }
            }
        }

        Text {
            visible: inv.item === null
            anchors.centerIn: parent
            text: inv.category ? "Pick an item" : ""
            color: inv.theme.textDim
            font { family: inv.theme.font; pixelSize: 30 * inv.s }
        }
    }
}
