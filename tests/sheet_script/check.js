// Saving a game's release date, upgrade-owned tick and platform against a sheet laid out like the real one,
// whose later columns took over Type's dropdown. Usage: node check.js [old-connect.gs]  (old: shows the bug)
const assert = require("assert"), fs = require("fs");
const { Sheet, Rule, T, load } = require("./fake_sheets");

function book() {
  const b = {};
  const lists = b.Lists = new Sheet(b, "Lists", 30, 4);
  ["Platform", "Steam", "PS5", "Switch 2"].forEach((v, i) => { lists.cell(i + 1, 1).value = v; });
  const games = b.Games = new Sheet(b, "Games", 6, 5);
  ["Game", "Platform", "Type", "Upgrade owned"].forEach((v, i) => { games.cell(2, i + 1).value = v; });
  const platform = new Rule(T.VALUE_IN_RANGE, [lists.getRange("A2:A30"), true]), type = new Rule(T.VALUE_IN_LIST, [["Live service", "Modded"], true]);
  const box = new Rule(T.CHECKBOX, []);
  ["A Story About My Uncle", "Astro Bot", "The Legend of Zelda: Ocarina of Time", "Pragmata"].forEach((n, i) => {
    const r = 3 + i, old = r < 5;   // rows 3-4 were there when Upgrade owned got a checkbox; rows 5-6 came later
    games.cell(r, 1).value = n; games.cell(r, 2).value = "Steam"; games.cell(r, 2).rule = platform; games.cell(r, 3).rule = type;
    games.cell(r, 4).rule = old ? box : type; games.cell(r, 4).value = old ? false : "";
  });
  const plays = b.Playthroughs = new Sheet(b, "Playthroughs", 4, 2);
  plays.cell(1, 1).value = "Game"; plays.cell(1, 2).value = "Platform";
  for (let r = 2; r <= 4; r++) { plays.cell(r, 1).rule = new Rule(T.VALUE_IN_RANGE, [games.getRange("A3:A6"), true]); plays.cell(r, 2).rule = platform; }
  b.Books = null;
  return b;
}
const tryIt = fn => { try { return { out: fn() }; } catch (e) { return { error: e.message }; } };

const oldSource = process.argv[2] && fs.readFileSync(process.argv[2], "utf8");
const b = book(), gs = load(b, oldSource);
const g = b.Games, rel = 5;
g.insertColumnAfter(4); g.cell(2, rel).value = "Release date";   // how script 8 added it: copying Upgrade owned's rules
g.cell(3, rel).value = false; g.cell(4, rel).value = false;          // the real sheet shows FALSE there
const zelda = tryIt(() => gs.update_({ tab: "games", row: 5, name: "The Legend of Zelda: Ocarina of Time", changes: { "Release date": "2026-05-11" } }));
const uncle = tryIt(() => gs.update_({ tab: "games", row: 3, name: "A Story About My Uncle", changes: { "Release date": "2019-01-13" } }));
const tick = tryIt(() => gs.update_({ tab: "games", row: 6, name: "Pragmata", changes: { "Upgrade owned": true } }));
if (oldSource) {
  // the bug, as you saw it: the date is refused on a newer row, saved as FALSE on an older one, and the tick refused
  assert.match(zelda.error, /cell E5 violates the data validation rules.*Live service, Modded/);
  assert.strictEqual(uncle.error, undefined); assert.strictEqual(g.cell(3, rel).value, false);
  assert.match(tick.error, /violates the data validation/);
  console.log("old script: reproduced (E5 refused, E3 saved as FALSE, Upgrade owned refused)");
  process.exit(0);
}
// script 10+ without a sync yet: no silent FALSE any more, and errors name the column
assert.match(zelda.error, /^Release date: The data you entered in cell E5/);
assert.match(uncle.error, /Release date has a checkbox in row 3/);
assert.strictEqual(g.cell(3, rel).value, false);

// a sync puts the rules right
const data = gs.read_();
assert.strictEqual(data.script, 11);
for (let r = 3; r <= 6; r++) {
  assert.strictEqual(g.cell(r, rel).rule, null, "Release date has no dropdown in row " + r);
  assert.strictEqual(g.cell(r, 4).rule.getCriteriaType(), T.CHECKBOX, "Upgrade owned is a checkbox in row " + r);
}
assert.strictEqual(g.cell(3, rel).value, "", "the FALSE a checkbox left behind is cleared");
assert.strictEqual(g.cell(4, 4).value, false, "existing ticks are kept");
assert.ok(!("Release date" in data.games.options), "Release date offers no dropdown");
assert.strictEqual(data.games.options["Upgrade owned"], "checkbox");

assert.strictEqual(gs.update_({ tab: "games", row: 5, name: "The Legend of Zelda: Ocarina of Time", changes: { "Release date": "2026-05-11", "Type": "" } }).skipped.length, 0);
assert.strictEqual(g.cell(5, rel).value, "2026-05-11");
gs.update_({ tab: "games", row: 3, name: "A Story About My Uncle", changes: { "Release date": "2019-01-13" } });
assert.strictEqual(g.cell(3, rel).value, "2019-01-13");
gs.update_({ tab: "games", row: 6, name: "Pragmata", changes: { "Upgrade owned": true } });
assert.strictEqual(g.cell(6, 4).value, true);

// a platform the Lists tab doesn't have yet: added to the list when Masterlog says it may, refused otherwise
assert.match(tryIt(() => gs.update_({ tab: "games", row: 4, name: "Astro Bot", changes: { Platform: "itch.io" } })).error, /^Platform: .*violates/);
gs.update_({ tab: "games", row: 4, name: "Astro Bot", changes: { Platform: "itch.io" }, grow: ["Platform"] });
assert.strictEqual(g.cell(4, 2).value, "itch.io");
assert.strictEqual(b.Lists.cell(5, 1).value, "itch.io");
gs.update_({ tab: "games", row: 3, name: "A Story About My Uncle", changes: { Platform: "itch.io" }, grow: ["Platform"] });
assert.strictEqual(b.Lists.getRange("A2:A30").getDisplayValues().filter(r => r[0] === "itch.io").length, 1, "listed once");

// a new game below the old last row still fits a replay's Game dropdown
const added = gs.add_({ tab: "games", values: { Game: "Half-Life 3", Platform: "Steam" } });
assert.strictEqual(added.row, 7);
gs.add_({ tab: "plays", values: { Game: "Half-Life 3", Platform: "Steam" } });
assert.strictEqual(b.Playthroughs.cell(2, 1).value, "Half-Life 3");

// a brand-new Release date column starts with no rules
const fresh = book(), gs2 = load(fresh);
gs2.ensureReleaseColumn_();
assert.strictEqual(fresh.Games.cell(2, 5).value, "Release date");
for (let r = 3; r <= 6; r++) assert.strictEqual(fresh.Games.cell(r, 5).rule, null);

// a sheet that's already right is left alone
const snap = () => Object.entries(g.cells).map(([k, x]) => [k, x.value, x.rule]);
const before = snap();
gs.read_();
snap().forEach(([k, v, rule], i) => { assert.strictEqual(v, before[i][1], k); assert.strictEqual(rule, before[i][2], k); });
console.log("script 11: all good");
