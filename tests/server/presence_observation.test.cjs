// Run with: node --test tests/server/presence_observation.test.cjs
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname,
  "../../src/machine_presence/server/static/app.js"), "utf8");

function harness(script) {
  const pending = [];
  const rendered = [];
  const state = script.slice(script.indexOf("  let presenceObservationId"),
    script.indexOf("  const elements ="));
  const refresh = script.slice(script.indexOf("  async function refreshPresence("),
    script.indexOf("  function renderPresence("));
  const context = vm.createContext({
    apiRequest: () => new Promise((resolve, reject) => pending.push({ resolve, reject })),
    renderPresence: (id, value) => rendered.push([id, value]),
  });
  vm.runInContext(state + refresh + "\nthis.refresh = refreshPresence;", context);
  return { pending, rendered, refresh: context.refresh };
}

test("older response cannot overwrite newer observation", async () => {
  const { pending, rendered, refresh } = harness(source);
  const older = refresh("pc");
  const newer = refresh("pc");
  pending[1].resolve("offline");
  await newer;
  pending[0].resolve("online");
  await older;
  assert.deepEqual(rendered, [["pc", "offline"]]);
});

test("observations are independent per machine", async () => {
  const { pending, rendered, refresh } = harness(source);
  const a = refresh("a");
  const b = refresh("b");
  pending[1].resolve("offline");
  pending[0].resolve("online");
  await Promise.all([a, b]);
  assert.deepEqual(rendered, [["b", "offline"], ["a", "online"]]);
});

test("obsolete rejection is ignored; current rejection propagates", async () => {
  const { pending, rendered, refresh } = harness(source);
  const older = refresh("pc");
  const newer = refresh("pc");
  pending[0].reject(new Error("obsolete"));
  await older;
  pending[1].reject(new Error("current"));
  await assert.rejects(newer, /current/);
  assert.deepEqual(rendered, []);
});
