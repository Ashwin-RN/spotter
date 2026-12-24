// node drive.js import.js names.json cases.json out.json
// Runs the import page's own script (app/static/import.js) on made-up files, with the few parts of a browser it uses
// written here: no browser, no network. A case is {id, name, text or b64, set: [[control id, value], ...], zone, saved};
// its answer holds what the page said, each control as it stands and what it would send.
"use strict";
const fs = require("fs");
const [, , scriptPath, namesPath, casesPath, outPath] = process.argv;
const code = fs.readFileSync(scriptPath, "utf8"), names = fs.readFileSync(namesPath, "utf8");

class El {
  constructor(tag) { this.tag = tag; this.kids = []; this.attrs = {}; this.heard = {}; this.hidden = false; this.disabled = false; this.checked = false; this.selected = false; this.own = ""; this.classList = { add() {}, remove() {} }; }
  set textContent(v) { this.own = String(v); this.kids = []; }
  get textContent() { return this.own + this.kids.map((k) => k.textContent).join(""); }
  appendChild(kid) { this.kids.push(kid); return kid; }
  setAttribute(k, v) { this.attrs[k] = String(v); if (k === "id") this.id = String(v); }
  addEventListener(name, f) { (this.heard[name] = this.heard[name] || []).push(f); }
  fire(name) { (this.heard[name] || []).forEach((f) => f({ preventDefault() {} })); }
  all() { return this.kids.flatMap((k) => [k, ...k.all()]); }
  get options() { return this.all().filter((x) => x.tag === "option"); }
  get value() {
    if (this.set !== undefined) return this.set;
    if (this.tag !== "select") return this.attrs.value || "";
    const picked = this.options.filter((o) => o.selected).pop() || this.options[0];
    return picked ? picked.attrs.value : "";
  }
  set value(v) { this.set = v; }
  querySelectorAll(s) { return this.all().filter((x) => "#" + x.id === s); }
  contains() { return false; }
  focus() {}
  scrollIntoView() {}
  submit() { this.sent = true; }
}

async function run(c) {
  const top = {};
  ["import-file", "import-map", "import-send", "import-paste", "import-pick", "import-drop", "import-status", "import-problem",
    "import-saved", "import-names", "import-rows", "pasted"].forEach((id) => { top[id] = new El("div"); top[id].id = id; });
  top["import-saved"].own = JSON.stringify(c.saved || []);
  top["import-names"].own = c.zone ? JSON.stringify({ ...JSON.parse(names), zone: c.zone }) : names;
  const map = top["import-map"], byId = (id) => top[id] || map.all().find((x) => x.id === id) || null;
  const document = { getElementById: byId, createElement: (t) => new El(t), activeElement: null,
    createTextNode: (t) => { const e = new El("#"); e.own = t; return e; } };
  const window = { TextDecoder, JSON, addEventListener() {}, scrollTo() {}, scrollY: 0, matchMedia: () => ({ matches: false }) };
  new Function("window", "document", code)(window, document);
  const bytes = c.b64 ? Buffer.from(c.b64, "base64") : Buffer.from(c.text, "utf8");
  top["import-pick"].files = [new File([bytes], c.name || "log.csv")];
  top["import-pick"].fire("change");
  const missing = [];
  const refused = () => top["import-problem"].textContent;
  for (let i = 0; i < 2000 && !refused() && (map.hidden !== false || !map.kids.length); i++) await new Promise((r) => setTimeout(r, 5));
  for (const [id, v] of c.set || []) {
    const control = byId(id);
    if (!control) { missing.push("no control " + id); continue; }
    if (typeof v === "boolean") control.checked = v;
    else if (!control.options.some((o) => o.attrs.value === v)) { missing.push(id + " has no option " + v); continue; }
    else control.value = v;
    control.fire("change");
  }
  const said = map.all().filter((x) => x.tag === "p" && x.textContent).map((x) => x.textContent);
  const controls = Object.fromEntries(map.all().filter((x) => x.tag === "select").map((x) => [x.id, x.value]));
  const go = byId("import-go");
  if (go) go.fire("click");
  const problem = byId("import-map-problem");
  return { id: c.id, missing, said, controls, problem: top["import-problem"].textContent || (problem ? problem.textContent : ""),
    sent: top["import-send"].sent ? JSON.parse(top["import-rows"].value) : null };
}

(async () => {
  const out = [];
  for (const c of JSON.parse(fs.readFileSync(casesPath, "utf8"))) out.push(await run(c));
  fs.writeFileSync(outPath, JSON.stringify(out));
  process.exit(0);
})();
