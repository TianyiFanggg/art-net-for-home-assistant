import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import test from "node:test";
import vm from "node:vm";

const source = await readFile(new URL("../custom_components/artnet_light_patch/frontend/patch.js", import.meta.url), "utf8");

function context() {
  const elements = new Map();
  const sandbox = vm.createContext({
    HTMLElement: class {},
    customElements: {get: (key) => elements.get(key), define: (key, value) => elements.set(key, value)},
    window: {}, document: {}, setTimeout, clearTimeout, structuredClone,
  });
  vm.runInContext(source, sandbox);
  return {sandbox, elements, run: (code) => vm.runInContext(code, sandbox)};
}

test("target exclusions apply per include and overlapping selections are deduplicated", () => {
  const {sandbox, run} = context();
  sandbox.explanation = {
    includes: [
      {type: "area", id: "same", entities: ["light.one", "light.two", "light.group"]},
      {type: "label", id: "same", entities: ["light.one", "light.three"]},
      {type: "entity", id: "light.four", entities: ["light.four"]},
    ],
    excludes: [{removed: [{type: "area", id: "same", entities: ["light.one", "light.two"]}]}],
  };
  // The label still includes one; the unexpanded HA light group stays a group.
  assert.deepEqual(
    JSON.parse(JSON.stringify(run("resolvedTargetEntities(explanation)"))),
    ["light.group", "light.one", "light.three", "light.four"],
  );
});

test("registered HA controls do not trigger an extra load", async () => {
  const {sandbox, elements, run} = context();
  elements.set("ha-selector", class {});
  sandbox.window.loadCardHelpers = () => { throw new Error("Unexpected load"); };
  await run("ensureHASelectors()");
});

test("a direct panel visit loads HA's dashboard module and selector once", async () => {
  const {sandbox, elements, run} = context();
  const calls = [];
  sandbox.document.createElement = (tag) => {
    assert.equal(tag, "partial-panel-resolver");
    return {_getRoutes(panels) {
      assert.equal(panels.lovelace.component_name, "lovelace");
      return {routes: {lovelace: {load: async () => {
        calls.push("dashboard");
        sandbox.window.loadCardHelpers = async () => ({
          createCardElement(config) {
            assert.equal(config.type, "entities");
            return {constructor: {getConfigElement: async () => {
              calls.push("selector"); elements.set("ha-selector", class {});
            }}};
          },
        });
      }}}};
    }};
  };
  await Promise.all([run("ensureHASelectors()"), run("ensureHASelectors()")]);
  assert.deepEqual(calls, ["dashboard", "selector"]);
});

test("a failed HA loader can be retried", async () => {
  const {sandbox, elements, run} = context();
  let attempts = 0;
  sandbox.window.loadCardHelpers = async () => {
    if (++attempts === 1) throw new Error("Temporary load failure");
    return {createCardElement: () => ({constructor: {getConfigElement: async () => {
      elements.set("ha-selector", class {});
    }}})};
  };
  await assert.rejects(run("ensureHASelectors()"), /Temporary load failure/);
  await run("ensureHASelectors()");
  assert.equal(attempts, 2);
});
