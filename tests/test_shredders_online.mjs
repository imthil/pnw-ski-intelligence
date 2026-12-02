import assert from "node:assert/strict";
import test from "node:test";
import { mountShreddersOnline } from "../assets/shredders-online.js";

const dashboard = new URL("https://imthil.github.io/pnw-ski-intelligence/");

function badgeFixture() {
  const image = new EventTarget();
  const count = { hidden: true, querySelector: () => image };
  const fallback = { hidden: false };
  const label = {
    textContent: "Shredders Here 🤘",
    setAttribute(name, value) { this[name] = value; },
  };
  const elements = {
    ".shredders-online-label": label,
    ".shredders-online-count": count,
    ".shredders-online-empty": fallback,
  };
  const badge = { classList: { toggle() {} }, querySelector: selector => elements[selector] };
  const doc = new EventTarget();
  doc.querySelector = () => badge;
  return { doc, image, count, fallback, label };
}

test("the live badge skips previews and privacy opt-outs", () => {
  const doc = { querySelector() { assert.fail("The counter should not start"); } };
  mountShreddersOnline(doc, new URL("http://localhost:8000"), {});
  mountShreddersOnline(doc, dashboard, { globalPrivacyControl: true });
  mountShreddersOnline(doc, dashboard, { doNotTrack: "1" });
});

test("the visible badge records an initial view and refreshes without recording another", async t => {
  const { doc, image, count, fallback } = badgeFixture();
  const start = Date.now();
  const clock = t.mock.method(Date, "now", () => start);
  const heartbeat = t.mock.method(globalThis, "fetch", async () => {});
  const timer = t.mock.method(globalThis, "setInterval", () => 1);
  t.mock.method(globalThis, "clearInterval", () => {});
  mountShreddersOnline(doc, dashboard, {});

  assert.equal(new URL(image.src).searchParams.has("rl"), false);
  assert.equal(count.hidden, true);
  assert.equal(fallback.hidden, false);
  image.dispatchEvent(new Event("load"));
  assert.equal(count.hidden, false);
  assert.equal(fallback.hidden, true);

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
  assert.equal(count.hidden, true);
  assert.equal(fallback.hidden, false);
});

test("a blocked count stays visible as unavailable with a read-only link and no retries", async t => {
  const { doc, image, count, fallback, label } = badgeFixture();
  const start = Date.now();
  const clock = t.mock.method(Date, "now", () => start);
  const heartbeat = t.mock.method(globalThis, "fetch", async () => {});
  const timer = t.mock.method(globalThis, "setInterval", () => 1);
  t.mock.method(globalThis, "clearInterval", () => {});
  mountShreddersOnline(doc, dashboard, {});
  const initialImage = image.src;

  image.dispatchEvent(new Event("error"));
  assert.equal(count.hidden, true);
  assert.equal(fallback.hidden, false);
  assert.equal(new URL(label.href).searchParams.get("rl"), "1");
  assert.match(label["aria-label"], /^Shredders Here 🤘\./);

  clock.mock.mockImplementation(() => start + 60_000);
  doc.dispatchEvent(new Event("visibilitychange"));
  await timer.mock.calls[0].arguments[0]();
  assert.equal(timer.mock.callCount(), 1);
  assert.equal(heartbeat.mock.callCount(), 0);
  assert.equal(image.src, initialImage);
});
