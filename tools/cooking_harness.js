// Runs one function of app/Cooking.js (the Recipes tab's logic) or, with "lib",
// of another QML library such as app/Status.js, under node, for tools/selftest.py.
// stdin: {"fn": "list", "args": [...], "lib": "Status.js"}; stdout: the result as JSON.
// These are QML libraries (they start with ".pragma library"), so the pragma
// line is dropped and the top-level functions are collected by name.
const fs = require("fs")
const path = require("path")

function load(file) {
    const src = fs.readFileSync(path.join(__dirname, "..", "app", file), "utf8").replace(/^\.pragma.*$/m, "")
    const names = [...src.matchAll(/^function (\w+)/gm)].map(m => m[1])
    return new Function(src + "\nreturn {" + names.join(",") + "}")()
}

let input = ""
process.stdin.on("data", d => { input += d })
process.stdin.on("end", () => {
    const req = JSON.parse(input)
    const lib = load(req.lib || "Cooking.js")
    if (!lib[req.fn]) { console.error("no such function: " + req.fn); process.exit(2) }
    console.log(JSON.stringify(lib[req.fn](...req.args)))
})
