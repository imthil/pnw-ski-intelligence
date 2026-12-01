import assert from "node:assert/strict";
import test from "node:test";
import { mountShreddersOnline } from "../assets/shredders-online.js";

const dashboard = new URL("https://imthil.github.io/pnw-ski-intelligence/");

test("the live badge skips previews and privacy opt-outs", () => {
  const doc = { querySelector() { assert.fail("The counter should not start"); } };
  mountShreddersOnline(doc, new URL("http://localhost:8000"), {});
  mountShreddersOnline(doc, dashboard, { globalPrivacyControl: true });
  mountShreddersOnline(doc, dashboard, { doNotTrack: "1" });
});

test("the visible badge records an initial view and refreshes without recording another", async t => {
  const image = new EventTarget();
  const badge = { hidden: true, querySelector: () => image };
  const doc = new EventTarget();
  doc.querySelector = () => badge;
  const start = Date.now();
  const clock = t.mock.method(Date, "now", () => start);
  const heartbeat = t.mock.method(globalThis, "fetch", async () => {});
  const timer = t.mock.method(globalThis, "setInterval", () => 1);
  t.mock.method(globalThis, "clearInterval", () => {});
  mountShreddersOnline(doc, dashboard, {});

  assert.equal(new URL(image.src).searchParams.has("rl"), false);
  assert.equal(badge.hidden, true);
  image.dispatchEvent(new Event("load"));
  assert.equal(badge.hidden, false);

  clock.mock.mockImplementation(() => start + 60_000);
  const tick = timer.mock.calls[0].arguments[0];
  await tick();
  assert.equal(heartbeat.mock.callCount(), 1);
  assert.equal(heartbeat.mock.calls[0].arguments[1].referrerPolicy, "no-referrer");
  assert.equal(new URL(image.src).searchParams.get("rl"), "1");

  doc.hidden = true;
  clock.mock.mockImplementation(() => start + 120_000);
  await tick();
  assert.equal(heartbeat.mock.callCount(), 1);
  image.dispatchEvent(new Event("error"));
  assert.equal(badge.hidden, true);
});
