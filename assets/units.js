const storageKey = "pnw-ski-units";
const systems = ["metric", "imperial"];
const types = {
  snow: { metric: "cm", imperial: "in", convert: value => value / 2.54, decimals: 1 },
  temperature: { metric: "°C", imperial: "°F", convert: value => value * 9 / 5 + 32, decimals: 0 },
  altitude: { metric: "m", imperial: "ft", convert: value => value / .3048, decimals: 0 },
  wind: { metric: "km/h", imperial: "mph", convert: value => value / 1.609344, decimals: 0 },
};
const formats = [0, 1].map(maximumFractionDigits => new Intl.NumberFormat("en-US", { maximumFractionDigits }));
let active = "metric";

export function formatMeasure(kind, value, { max, plus, precise, system = active } = {}) {
  if (!Object.hasOwn(types, kind) || !Number.isFinite(value)) return "—";
  const type = types[kind];
  const imperial = system === "imperial";
  const digits = precise ? 1 : imperial ? type.decimals : 0;
  const text = number => {
    const formatted = formats[digits].format(imperial ? type.convert(number) : number);
    return formatted === "-0" ? "0" : formatted;
  };
  const first = text(value);
  const last = Number.isFinite(max) ? text(max) : first;
  return `${first === last ? first : `${first}–${last}`}${plus ? "+" : ""} ${type[imperial ? "imperial" : "metric"]}`;
}

export function measure(kind, value, options = {}) {
  if (!Object.hasOwn(types, kind) || !Number.isFinite(value)) return "—";
  const { max, plus, precise } = options;
  const attributes = [
    Number.isFinite(max) ? ` data-max="${max}"` : "",
    plus ? ' data-plus=""' : "",
    precise ? ' data-precise=""' : "",
  ].join("");
  return `<span data-measure="${kind}" data-value="${value}"${attributes}>${formatMeasure(kind, value, options)}</span>`;
}

export function readUnitPreference(storage) {
  try {
    const saved = storage?.getItem(storageKey);
    return systems.includes(saved) ? saved : "metric";
  } catch {
    return "metric";
  }
}

export function mountUnitControls(root) {
  let storage;
  try { storage = root.defaultView.localStorage; } catch { /* Preference lasts for this page. */ }
  active = readUnitPreference(storage);
  const buttons = root.querySelectorAll("[data-unit-system]");
  const announcement = root.querySelector("#unit-announcement");
  const update = () => {
    for (const button of buttons) {
      button.setAttribute("aria-pressed", String(button.dataset.unitSystem === active));
    }
    for (const element of root.querySelectorAll("[data-measure]")) {
      const { measure: kind, value, max, plus, precise } = element.dataset;
      element.textContent = formatMeasure(kind, Number(value), {
        max: max === undefined ? undefined : Number(max), plus: plus !== undefined, precise: precise !== undefined,
      });
    }
  };
  for (const button of buttons) {
    button.addEventListener("click", () => {
      const chosen = button.dataset.unitSystem;
      if (chosen === active || !systems.includes(chosen)) return;
      active = chosen;
      try { storage?.setItem(storageKey, active); } catch { /* The current page still updates. */ }
      update();
      announcement.textContent = active === "metric" ? "Metric units selected." : "Imperial units selected.";
    });
  }
  update();
}
