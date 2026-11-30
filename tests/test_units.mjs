import assert from "node:assert/strict";
import { test } from "node:test";
import { formatMeasure, measure, mountUnitControls, readUnitPreference } from "../assets/units.js";

test("formats quantities and ranges without changing their metric inputs", () => {
  const imperial = { system: "imperial" };
  assert.equal(formatMeasure("snow", 4, { max: 17 }), "4–17 cm");
  assert.equal(formatMeasure("snow", 4, { max: 17, ...imperial }), "1.6–6.7 in");
  assert.equal(formatMeasure("snow", 35, { plus: true, ...imperial }), "13.8+ in");
  assert.equal(formatMeasure("temperature", -10, imperial), "14 °F");
  assert.equal(formatMeasure("temperature", 2, { precise: true, ...imperial }), "35.6 °F");
  assert.equal(formatMeasure("altitude", 1850, imperial), "6,070 ft");
  assert.equal(formatMeasure("wind", 40, imperial), "25 mph");
  assert.equal(formatMeasure("snow", 0, imperial), "0 in");
  assert.equal(formatMeasure("snow", null, imperial), "—");
  assert.equal(formatMeasure("unknown", 1, imperial), "—");
});

test("defaults to metric if the stored choice is absent, invalid or inaccessible", () => {
  assert.equal(readUnitPreference(undefined), "metric");
  assert.equal(readUnitPreference({ getItem: () => "xyz" }), "metric");
  assert.equal(readUnitPreference({ getItem() { throw new Error("Denied"); } }), "metric");
  assert.equal(readUnitPreference({ getItem: () => "imperial" }), "imperial");
});

function page(storage) {
  const buttons = ["metric", "imperial"].map(unitSystem => ({
    dataset: { unitSystem },
    setAttribute(_, value) { this.pressed = value; },
    addEventListener(_, handler) { this.click = handler; },
  }));
  const measurements = [{ dataset: { measure: "snow", value: "4", max: "17" } }];
  const announcement = {};
  return {
    defaultView: { localStorage: storage }, buttons, measurements, announcement,
    querySelectorAll(selector) { return selector === "[data-unit-system]" ? buttons : measurements; },
    querySelector() { return announcement; },
  };
}

test("switching updates already-rendered and newly opened views and remembers the choice", () => {
  const saved = new Map();
  const storage = { getItem: key => saved.get(key), setItem: (key, value) => saved.set(key, value) };
  const root = page(storage);
  mountUnitControls(root);
  assert.equal(root.measurements[0].textContent, "4–17 cm");
  root.buttons[1].click();
  assert.deepEqual(root.buttons.map(b => b.pressed), ["false", "true"]);
  assert.equal(root.measurements[0].textContent, "1.6–6.7 in");
  assert.equal(root.announcement.textContent, "Imperial units selected.");
  assert.match(measure("altitude", 1850), /6,070 ft/);
  const revisit = page(storage);
  mountUnitControls(revisit);
  assert.equal(revisit.buttons[1].pressed, "true");
  assert.equal(revisit.measurements[0].textContent, "1.6–6.7 in");
  revisit.buttons[0].click();
  assert.equal(revisit.measurements[0].textContent, "4–17 cm");
});

test("conversion still works for the page if saving preferences is blocked", () => {
  const root = page({
    getItem() { throw new Error("Denied"); },
    setItem() { throw new Error("Denied"); },
  });
  mountUnitControls(root);
  root.buttons[1].click();
  assert.equal(root.measurements[0].textContent, "1.6–6.7 in");
  assert.equal(root.buttons[1].pressed, "true");
});
