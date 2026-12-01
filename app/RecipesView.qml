// The recipes: every dish the game knows, grouped by how much of it the
// player carries (all ingredients, some, none), and the chosen dish's
// ingredients (need / have) and what it gives. "Hold ingredients" holds the
// ingredients in the player's hands through the game's own Hold, one at a
// time. The logic is in Cooking.js; this file is the look and the touches.
import QtQuick
import Barry.Input
import "Cooking.js" as Cooking

Item {
    id: rv
    required property var theme
    required property var link
    property real s: 1
    // The text for a refusal reason when the game sent no message (main.qml).
    property var reasonText: function (reason) { return "" }
    signal leaveSearch()                // give the keys back to the app

    readonly property var recipes: link.recipes
    readonly property var have: Cooking.carried(link.inventory)
    property string query: ""
    property bool helpOpen: false
    readonly property var dishes: Cooking.list(recipes, link.inventory, query)
    readonly property var model: Cooking.withHeaders(dishes)

    // The chosen dish, by id; the recipe variant (-1: the closest to cookable)
    // and the items the player chose for the slots that take several.
    property string selectedId: ""
    property int variantPick: -1
    property var picks: ({})
    readonly property var dish: Cooking.dishById(recipes, selectedId)
    readonly property var best: dish ? Cooking.bestVariant(dish, recipes, have, picks) : null
    readonly property int variantIndex: !dish ? 0 : variantPick >= 0 && variantPick < dish.variants.length ? variantPick : best.index
    readonly property var variant: dish ? dish.variants[variantIndex] : null
    readonly property var view: dish && variant ? Cooking.variantView(variant, recipes, have, picks) : null
    readonly property var fx: view && variant ? Cooking.effects(variant, view, recipes) : null
    readonly property var plan: view && variant ? Cooking.holdPlan(view, have, recipes) : []
    readonly property bool holdable: link.moduleUp && !link.pending && !running && Cooking.canHold(plan, have)

    // Hold ingredients: the run in progress (or just ended) and the command it waits on.
    property var run: null
    property var runCmd: null
    property bool runWaiting: false      // the game answered; wait for its fresh state before the next one

    readonly property var levelNames: ["None of the ingredients", "Some of the ingredients", "All the ingredients"]
    readonly property var kindNames: ({ attack_up: "Attack up", defense_up: "Defense up", cold_resist: "Cold resistance",
                                        heat_resist: "Heat resistance", shock_resist: "Shock resistance",
                                        fire_resist: "Flame guard", speed: "Speed up", stealth: "Stealth up",
                                        stamina: "Stamina recovery", extra_stamina: "Extra stamina", extra_hearts: "Extra hearts" })
    readonly property var kindGlyphs: ({ attack_up: "weapons", defense_up: "shields", cold_resist: "fx_cold", heat_resist: "fx_heat",
                                         shock_resist: "bolt", fire_resist: "fx_fire", speed: "fx_speed", stealth: "fx_stealth",
                                         stamina: "fx_stamina", extra_stamina: "fx_stamina", extra_hearts: "heart" })

    onModelChanged: if (!dish && dishes.length) select(dishes[0].id)
    onDishChanged: if (!dish && dishes.length) select(dishes[0].id)

    function select(id) {
        if (id === selectedId) return
        selectedId = id
        variantPick = -1
        picks = ({})
        if (!running) run = null
    }
    function moveSel(d) {
        if (!dishes.length) return
        let i = dishes.findIndex(x => x.id === selectedId)
        i = Math.max(0, Math.min(dishes.length - 1, (i < 0 ? 0 : i) + d))
        select(dishes[i].id)
        list.positionViewAtIndex(model.findIndex(x => x.id === dishes[i].id), ListView.Contain)
    }
    // Whether the best recipe of a listed dish gives more than one kind of effect (screenshots and tests).
    function mixedFor(d) {
        const dish = Cooking.dishById(recipes, d.id)
        const v = dish.variants[d.variant]
        return Cooking.effects(v, Cooking.variantView(v, recipes, have, ({})), recipes).mixed
    }
    // The details scrolled to the end (screenshots and tests).
    function scrollEnd() { scroller.contentY = Math.max(0, scroller.contentHeight - scroller.height) }
    // Scroll the list to the start of one group (for screenshots and tests).
    function showLevel(level) {
        const i = model.findIndex(x => x.kind === "head" && x.level === level)
        if (i >= 0) list.positionViewAtIndex(i, ListView.Beginning)
    }
    function pick(rowKey, item) {
        const p = Object.assign({}, picks)
        p[rowKey] = item
        picks = p
    }
    function heartsText(q) {
        const whole = Math.floor(q / 4), part = q % 4
        return (whole ? whole : "") + ["", "¼", "½", "¾"][part] + (q <= 4 ? " heart" : " hearts")
    }

    // ---- Hold ingredients
    function startHold() {
        if (!holdable) return
        run = Cooking.holdStart(plan)
        sendNext()
    }
    function sendNext() {
        const cmd = Cooking.holdNext(run, Cooking.carried(link.inventory))
        if (!cmd) { finishRun(); return }
        runCmd = cmd
        if (!link.command(cmd.action, cmd.args, cmd.label)) {
            runCmd = null
            run = Object.assign({}, run, { stopped: true, message: "The game isn't taking commands right now.", reason: "busy" })
        }
    }
    function finishRun() {
        // Nothing sent for what is left (it can no longer be held), or all done.
        if (run && !run.stopped && run.todo.length)
            run = Object.assign({}, run, { stopped: true, message: "The game doesn't offer Hold for that now.", reason: "unknown" })
    }
    Connections {
        target: rv.link
        function onResultArrived(r) {
            if (rv.runCmd === null || rv.run === null) return
            rv.run = Cooking.holdResult(rv.run, rv.runCmd, r)
            rv.runCmd = null
            rv.runWaiting = true
            rv.advance()
        }
        function onPendingChanged() { rv.advance() }
    }
    function advance() {
        if (!runWaiting || link.pending !== null) return
        runWaiting = false
        if (!Cooking.holdFinished(run)) sendNext()
    }
    readonly property bool running: run !== null && !Cooking.holdFinished(run)
    readonly property string runText: {
        if (run === null) return ""
        if (run.stopped) return (run.done ? "Held " + run.done + " of " + run.total + ". " : "")
                                + "The game said: " + (run.message || rv.reasonText(run.reason) || run.reason)
        if (!run.todo.length) return "Held " + run.done + (run.done === 1 ? " ingredient." : " ingredients.")
        return "Holding " + (run.done + 1) + " of " + run.total + "…"
    }

    // ---- search and help
    Row {
        id: top
        x: 20 * rv.s
        y: 16 * rv.s
        spacing: 12 * rv.s
        Frame {
            id: searchBox
            theme: rv.theme; s: rv.s
            width: 494 * rv.s
            height: 84 * rv.s
            images: ["slot"]
            color: rv.theme.panel
            Glyph {
                id: searchGlyph
                x: 20 * rv.s
                anchors.verticalCenter: parent.verticalCenter
                width: 34 * rv.s; height: width
                kind: "search"
                color: rv.theme.textDim
                line: 2
            }
            TextInput {
                id: search
                anchors.left: searchGlyph.right; anchors.leftMargin: 16 * rv.s
                anchors.right: clearBtn.left; anchors.rightMargin: 8 * rv.s
                anchors.verticalCenter: parent.verticalCenter
                clip: true
                text: rv.query
                color: rv.theme.text
                selectionColor: rv.theme.accent
                font { family: rv.theme.font; pixelSize: 30 * rv.s }
                onTextEdited: rv.query = text
                onAccepted: rv.leaveSearch()
                Text {
                    visible: search.text === "" && !search.activeFocus
                    text: "Search recipes"
                    color: rv.theme.textDim
                    font: search.font
                }
            }
            Item {
                id: clearBtn
                visible: rv.query !== ""
                anchors.right: parent.right; anchors.rightMargin: 10 * rv.s
                anchors.verticalCenter: parent.verticalCenter
                width: 60 * rv.s; height: 60 * rv.s
                Glyph {
                    anchors.centerIn: parent
                    width: 30 * rv.s; height: width
                    kind: "close"
                    color: rv.theme.text
                    line: 2.4
                }
                TapHandler { onTapped: { rv.query = ""; rv.leaveSearch() } }
            }
            TapHandler { onTapped: search.forceActiveFocus() }
        }
        Frame {
            theme: rv.theme; s: rv.s
            width: 84 * rv.s; height: width
            images: helpTap.pressed || rv.helpOpen ? ["buttonPressed", "button"] : ["button"]
            color: helpTap.pressed || rv.helpOpen ? rv.theme.pressed : rv.theme.raised
            Text {
                anchors.centerIn: parent
                text: "?"
                color: rv.theme.text
                font { family: rv.theme.titleFont; pixelSize: 40 * rv.s; weight: Font.Bold }
            }
            TapHandler { id: helpTap; onTapped: rv.helpOpen = !rv.helpOpen }
        }
    }

    // ---- the list
    // Scrolled by Barry.Input's TouchScroll (the Launcher's touch rules, GESTURES.md).
    TouchScroll {
        id: listScroll
        anchors.top: top.bottom
        anchors.topMargin: 14 * rv.s
        anchors.left: parent.left
        anchors.leftMargin: 20 * rv.s
        anchors.bottom: parent.bottom
        width: 590 * rv.s
        ListView {
            id: list
            anchors.fill: parent
            clip: true
            model: rv.model
            boundsBehavior: Flickable.StopAtBounds
            delegate: Item {
                id: row
                required property var modelData
                readonly property bool head: modelData.kind === "head"
                readonly property bool sel: !head && modelData.id === rv.selectedId
                width: list.width
                height: (head ? 60 : 92) * rv.s
                // Section header.
                Text {
                    visible: row.head
                    anchors.left: parent.left; anchors.leftMargin: 6 * rv.s
                    anchors.bottom: parent.bottom; anchors.bottomMargin: 8 * rv.s
                    text: row.head ? rv.levelNames[row.modelData.level] : ""
                    color: rv.theme.textDim
                    font { family: rv.theme.font; pixelSize: 26 * rv.s; weight: Font.DemiBold }
                }
                Rectangle {
                    visible: row.head
                    anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
                    anchors.rightMargin: 6 * rv.s
                    height: 2 * rv.s
                    color: rv.theme.borderQuiet
                }
                // A dish: its marker, icon and name; dimmed when nothing of it is carried.
                Frame {
                    visible: !row.head
                    anchors.fill: parent
                    anchors.topMargin: 5 * rv.s; anchors.bottomMargin: 5 * rv.s
                    anchors.rightMargin: 6 * rv.s
                    theme: rv.theme; s: rv.s
                    images: dishTap.pressed ? ["slotPressed", "slot"] : ["slot"]
                    color: dishTap.pressed ? rv.theme.pressed : row.sel ? rv.theme.raised : rv.theme.panel
                    borderColor: rv.theme.border
                    Item {
                        anchors.fill: parent
                        opacity: !row.head && row.modelData.level === 0 ? 0.45 : 1
                        Marker {
                            x: 18 * rv.s
                            anchors.verticalCenter: parent.verticalCenter
                            width: 40 * rv.s; height: width
                            level: row.head ? 0 : row.modelData.level
                            color: rv.theme.accent
                            line: 3 * rv.s
                        }
                        ThemeIcon {
                            x: 76 * rv.s
                            anchors.verticalCenter: parent.verticalCenter
                            theme: rv.theme
                            width: 64 * rv.s; height: width
                            source: row.head ? "" : rv.theme.itemIcon("item:" + row.modelData.id)
                            kind: "food"
                            color: rv.theme.icon
                        }
                        Text {
                            anchors.left: parent.left; anchors.leftMargin: 156 * rv.s
                            anchors.right: parent.right; anchors.rightMargin: 14 * rv.s
                            anchors.verticalCenter: parent.verticalCenter
                            elide: Text.ElideRight
                            text: row.head ? "" : row.modelData.name
                            color: rv.theme.text
                            font { family: rv.theme.font; pixelSize: 32 * rv.s; weight: Font.DemiBold }
                        }
                    }
                    Selection { theme: rv.theme; s: rv.s; visible: row.sel }
                    TapHandler { id: dishTap; onTapped: rv.select(row.modelData.id) }
                }
            }
        }
    }
    Text {
        visible: rv.recipes !== null && rv.dishes.length === 0
        anchors.centerIn: listScroll
        text: "No recipe by that name"
        color: rv.theme.textDim
        font { family: rv.theme.font; pixelSize: 32 * rv.s }
    }

    // ---- details
    Frame {
        id: details
        anchors.top: parent.top
        anchors.topMargin: 16 * rv.s
        anchors.left: listScroll.right
        anchors.leftMargin: 14 * rv.s
        anchors.right: parent.right
        anchors.rightMargin: 20 * rv.s
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 20 * rv.s
        theme: rv.theme; s: rv.s
        images: ["details", "panel"]
        color: rv.theme.panel

        // Scrolled by Barry.Input's TouchScroll (the Launcher's touch rules, GESTURES.md).
        TouchScroll {
            id: scrollerScroll
            visible: rv.dish !== null
            anchors.left: parent.left; anchors.right: parent.right
            anchors.top: parent.top; anchors.bottom: holdArea.top
            anchors.topMargin: 14 * rv.s
            Flickable {
                id: scroller
                anchors.fill: parent
                contentWidth: width
                contentHeight: body.implicitHeight + 24 * rv.s
                clip: true
                boundsBehavior: Flickable.StopAtBounds

                Column {
                    id: body
                    x: 26 * rv.s
                    width: scroller.width - 52 * rv.s
                    spacing: 12 * rv.s

                    // The dish.
                    Row {
                        spacing: 18 * rv.s
                        Frame {
                            theme: rv.theme; s: rv.s
                            width: 96 * rv.s; height: width
                            images: ["slot"]
                            color: rv.theme.surface
                            ThemeIcon {
                                anchors.centerIn: parent
                                theme: rv.theme
                                width: 84 * rv.s; height: width
                                source: rv.dish ? rv.theme.itemIcon("item:" + rv.dish.id) : ""
                                kind: "food"
                                color: rv.theme.icon
                            }
                        }
                        Column {
                            anchors.verticalCenter: parent.verticalCenter
                            width: body.width - 114 * rv.s
                            Text {
                                width: parent.width
                                wrapMode: Text.Wrap
                                maximumLineCount: 2
                                text: rv.dish ? rv.dish.name : ""
                                color: rv.theme.text
                                font { family: rv.theme.titleFont; pixelSize: 36 * rv.s; weight: Font.Bold }
                            }
                            Text {
                                text: rv.view ? rv.levelNames[rv.view.level] : ""
                                color: rv.theme.textDim
                                font { family: rv.theme.font; pixelSize: 26 * rv.s; weight: Font.DemiBold }
                            }
                        }
                    }

                    // The game has more than one recipe for some dishes.
                    Row {
                        visible: rv.dish !== null && rv.dish.variants.length > 1
                        spacing: 10 * rv.s
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: "Recipe"
                            color: rv.theme.textDim
                            font { family: rv.theme.font; pixelSize: 26 * rv.s }
                        }
                        Repeater {
                            model: rv.dish ? rv.dish.variants.length : 0
                            Frame {
                                id: varChip
                                required property int index
                                readonly property bool on: index === rv.variantIndex
                                theme: rv.theme; s: rv.s
                                width: 70 * rv.s; height: 60 * rv.s
                                images: on ? ["tabActive", "tab"] : varTap.pressed ? ["tabPressed", "tab"] : ["tab"]
                                color: on ? rv.theme.lit : varTap.pressed ? rv.theme.pressed : rv.theme.raised
                                borderColor: on ? rv.theme.accent : rv.theme.border
                                Text {
                                    anchors.centerIn: parent
                                    text: varChip.index + 1
                                    color: varChip.on ? rv.theme.litText : rv.theme.text
                                    font { family: rv.theme.font; pixelSize: 28 * rv.s; weight: Font.DemiBold }
                                }
                                TapHandler { id: varTap; onTapped: { rv.variantPick = varChip.index; rv.picks = ({}) } }
                            }
                        }
                    }

                    Item { width: 1; height: 2 * rv.s }
                    Text {
                        text: "Ingredients"
                        color: rv.theme.textDim
                        font { family: rv.theme.font; pixelSize: 26 * rv.s; weight: Font.DemiBold }
                    }
                    Repeater {
                        model: rv.view ? rv.view.rows : []
                        Column {
                            id: ing
                            required property var modelData
                            property bool expanded: false
                            readonly property int shown: 6      // chips before "more": a long group would push the rest off the screen
                            width: body.width
                            spacing: 8 * rv.s
                            readonly property bool choosable: modelData.items.length > 1 || (modelData.items.length === 1
                                                              && ((modelData.slot.groups || []).length > 0 || (modelData.slot.items || []).length > 1))
                            Item {
                                width: parent.width
                                height: Math.max(40 * rv.s, label.implicitHeight)
                                opacity: ing.modelData.level === 0 ? 0.6 : 1
                                Marker {
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: 32 * rv.s; height: width
                                    level: ing.modelData.level
                                    color: rv.theme.accent
                                    line: 2.6 * rv.s
                                }
                                Text {
                                    id: label
                                    anchors.left: parent.left; anchors.leftMargin: 48 * rv.s
                                    anchors.right: need.left; anchors.rightMargin: 10 * rv.s
                                    anchors.verticalCenter: parent.verticalCenter
                                    wrapMode: Text.Wrap
                                    text: ing.modelData.label
                                    color: rv.theme.text
                                    font { family: rv.theme.font; pixelSize: 28 * rv.s; weight: Font.DemiBold }
                                }
                                Text {
                                    id: need
                                    anchors.right: parent.right
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: ing.modelData.need + " / " + ing.modelData.total
                                    color: ing.modelData.level === 2 ? rv.theme.text : rv.theme.textDim
                                    font { family: rv.theme.font; pixelSize: 28 * rv.s; weight: Font.Bold }
                                }
                            }
                            // What is carried that fits this slot; tap to use another.
                            Flow {
                                visible: ing.choosable && ing.modelData.items.length > 0
                                x: 48 * rv.s
                                width: parent.width - 48 * rv.s
                                spacing: 8 * rv.s
                                Repeater {
                                    model: ing.modelData.items.filter(function (x, i) {
                                        return ing.expanded || i < ing.shown || x.item === ing.modelData.picked
                                    })
                                    Frame {
                                        id: chip
                                        required property var modelData
                                        readonly property bool on: chip.modelData.item === ing.modelData.picked
                                        theme: rv.theme; s: rv.s
                                        width: chipRow.implicitWidth + 24 * rv.s
                                        height: 60 * rv.s
                                        images: chipTap.pressed ? ["slotPressed", "slot"] : on ? ["slotEquipped", "slot"] : ["slot"]
                                        color: chipTap.pressed ? rv.theme.pressed : on ? rv.theme.raised : rv.theme.panel
                                        borderColor: on ? rv.theme.accent : rv.theme.border
                                        Row {
                                            id: chipRow
                                            anchors.centerIn: parent
                                            spacing: 8 * rv.s
                                            ThemeIcon {
                                                anchors.verticalCenter: parent.verticalCenter
                                                theme: rv.theme
                                                width: 42 * rv.s; height: width
                                                source: rv.theme.itemIcon("item:" + chip.modelData.item)
                                                kind: "materials"
                                                color: rv.theme.icon
                                            }
                                            Text {
                                                anchors.verticalCenter: parent.verticalCenter
                                                text: chip.modelData.name + "  ×" + chip.modelData.count
                                                color: rv.theme.text
                                                font { family: rv.theme.font; pixelSize: 24 * rv.s; weight: chip.on ? Font.Bold : Font.Normal }
                                            }
                                        }
                                        TapHandler { id: chipTap; onTapped: rv.pick(ing.modelData.key, chip.modelData.item) }
                                    }
                                }
                                Frame {
                                    visible: ing.modelData.items.length > ing.shown
                                    theme: rv.theme; s: rv.s
                                    width: moreText.implicitWidth + 36 * rv.s
                                    height: 60 * rv.s
                                    images: moreTap.pressed ? ["buttonPressed", "button"] : ["button"]
                                    color: moreTap.pressed ? rv.theme.pressed : rv.theme.raised
                                    Text {
                                        id: moreText
                                        anchors.centerIn: parent
                                        text: ing.expanded ? "Fewer" : "+" + (ing.modelData.items.length - ing.shown) + " more"
                                        color: rv.theme.text
                                        font { family: rv.theme.font; pixelSize: 24 * rv.s; weight: Font.DemiBold }
                                    }
                                    TapHandler { id: moreTap; onTapped: ing.expanded = !ing.expanded }
                                }
                            }
                        }
                    }

                    Item { width: 1; height: 2 * rv.s }
                    Text {
                        text: "Gives"
                        color: rv.theme.textDim
                        font { family: rv.theme.font; pixelSize: 26 * rv.s; weight: Font.DemiBold }
                    }
                    Row {
                        visible: rv.fx !== null && rv.fx.hearts !== null
                        spacing: 12 * rv.s
                        ThemeIcon {
                            anchors.verticalCenter: parent.verticalCenter
                            theme: rv.theme
                            width: 40 * rv.s; height: width
                            images: ["heart"]
                            kind: "heart"
                            color: rv.theme.text
                            fill: rv.theme.heart
                            line: 1.4
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: rv.fx && rv.fx.hearts !== null ? "Restores " + rv.heartsText(rv.fx.hearts) : ""
                            color: rv.theme.text
                            font { family: rv.theme.font; pixelSize: 28 * rv.s; weight: Font.DemiBold }
                        }
                    }
                    Row {
                        visible: rv.fx !== null && rv.fx.kind !== ""
                        spacing: 12 * rv.s
                        ThemeIcon {
                            anchors.verticalCenter: parent.verticalCenter
                            theme: rv.theme
                            width: 40 * rv.s; height: width
                            images: rv.fx && rv.fx.kind ? [rv.fx.kind === "extra_hearts" ? "heart" : "fx_" + rv.fx.kind] : []
                            kind: rv.fx && rv.fx.kind ? rv.kindGlyphs[rv.fx.kind] : "dot"
                            color: rv.theme.icon
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: rv.fx && rv.fx.kind ? rv.kindNames[rv.fx.kind] : ""
                            color: rv.theme.text
                            font { family: rv.theme.font; pixelSize: 28 * rv.s; weight: Font.DemiBold }
                        }
                    }
                    Text {
                        width: body.width
                        wrapMode: Text.Wrap
                        visible: rv.fx !== null
                        text: !rv.fx ? "" : !rv.fx.complete ? "Depends on the ingredients you use."
                            : rv.fx.kind === "" && rv.fx.hearts === null ? "No hearts or effect from these."
                            : rv.fx.mixed ? "Ingredients with different effects: the result can differ. Level and time vary."
                            : rv.fx.kind !== "" ? "Level and time vary." : ""
                        color: rv.theme.textDim
                        font { family: rv.theme.font; pixelSize: 24 * rv.s }
                    }
                }
            }
        }

        // Hold ingredients, and what the game answered.
        Column {
            id: holdArea
            anchors.left: parent.left; anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.margins: 24 * rv.s
            spacing: 12 * rv.s
            Text {
                visible: rv.runText !== ""
                width: parent.width
                wrapMode: Text.Wrap
                text: rv.runText
                color: rv.run && rv.run.stopped ? rv.theme.bad : rv.theme.text
                font { family: rv.theme.font; pixelSize: 25 * rv.s; weight: Font.DemiBold }
            }
            ActionButton {
                visible: rv.holdable || rv.running
                width: parent.width
                theme: rv.theme; s: rv.s
                text: rv.running ? "Holding…" : "Hold ingredients"
                kind: "primary"
                enabled: rv.holdable
                onClicked: rv.startHold()
            }
        }

        Text {
            visible: rv.dish === null
            anchors.centerIn: parent
            width: parent.width - 80 * rv.s
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            text: rv.recipes === null ? "No recipe data yet. Build the game assets (docs/ASSETS.md) and the recipes show up here."
                : "Pick a recipe"
            color: rv.theme.textDim
            font { family: rv.theme.font; pixelSize: 30 * rv.s }
        }
    }

    // ---- help: how to read the list
    Rectangle {
        anchors.fill: parent
        visible: rv.helpOpen
        color: rv.theme.a(rv.theme.scrim, 0.7)
        z: 5
        TapHandler { onTapped: rv.helpOpen = false }
        Frame {
            anchors.centerIn: parent
            theme: rv.theme; s: rv.s
            width: 820 * rv.s
            height: helpCol.implicitHeight + 70 * rv.s
            images: ["dialog", "panel"]
            color: rv.theme.panel
            TapHandler { onTapped: rv.helpOpen = false }
            Column {
                id: helpCol
                anchors.centerIn: parent
                width: parent.width - 80 * rv.s
                spacing: 20 * rv.s
                Text {
                    text: "Reading the list"
                    color: rv.theme.text
                    font { family: rv.theme.titleFont; pixelSize: 40 * rv.s; weight: Font.Bold }
                }
                Repeater {
                    model: [{ l: 2, t: "A filled disc: you carry every ingredient." },
                            { l: 1, t: "A half disc: you carry some of them." },
                            { l: 0, t: "An empty ring, dimmed: you carry none." }]
                    Row {
                        required property var modelData
                        spacing: 22 * rv.s
                        Marker {
                            anchors.verticalCenter: parent.verticalCenter
                            width: 44 * rv.s; height: width
                            level: parent.modelData.l
                            color: rv.theme.accent
                            line: 3 * rv.s
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: parent.modelData.t
                            color: rv.theme.text
                            font { family: rv.theme.font; pixelSize: 29 * rv.s }
                        }
                    }
                }
                Text {
                    width: parent.width
                    wrapMode: Text.Wrap
                    text: "Tap a recipe for what it needs (needed / carried) and what it gives. A slot that takes several "
                          + "ingredients lists what you carry for it; tap one to use it. Hold ingredients puts them in your "
                          + "hands, up to five, using the game's own Hold. Cooking is done at a pot in the game."
                    color: rv.theme.textDim
                    font { family: rv.theme.font; pixelSize: 26 * rv.s }
                }
            }
        }
    }
}
