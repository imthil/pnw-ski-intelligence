import assert from "node:assert/strict";
import test from "node:test";

test("resort details and maps reuse one dashboard snapshot", async t => {
  const paths = [];
  const sources = { "forecast.json": { schema: 2 }, "snow-maps.json": { schema: 1 } };
  t.mock.method(globalThis, "fetch", async path => {
    paths.push(path);
    return { ok: true, json: async () => ({ schema: 1, sources }) };
  });
  const { loadSource } = await import("../assets/dashboard-data.js?combined");
  const result = await Promise.all([loadSource("forecast.json", 2), loadSource("snow-maps.json", 1)]);
  assert.deepEqual(result, [sources["forecast.json"], sources["snow-maps.json"]]);
  await assert.rejects(loadSource("roads.json", 1), /in dashboard snapshot/);
  assert.deepEqual(paths, ["data/dashboard.json"]);
});

test("standalone files support deployments without a dashboard snapshot", async t => {
  const paths = [];
  t.mock.method(globalThis, "fetch", async path => {
    paths.push(path);
    return { ok: path.endsWith("forecast.json"), json: async () => ({ schema: 2 }) };
  });
  const { loadSource } = await import("../assets/dashboard-data.js?legacy");
  assert.deepEqual(await loadSource("forecast.json", 2), { schema: 2 });
  assert.deepEqual(paths, ["data/dashboard.json", "data/forecast.json"]);
});
