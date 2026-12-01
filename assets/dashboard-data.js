let batch;
export const hourlyFreshness = 2.5;

async function readJSON(file, schema) {
  const response = await fetch(`data/${file}`, { cache: "no-cache" });
  if (!response.ok) throw new Error(`Missing ${file}`);
  const data = await response.json();
  if (data?.schema !== schema) throw new Error(`Unsupported ${file} schema`);
  return data;
}

export function loadDashboard() {
  batch ||= readJSON("dashboard.json", 1).catch(() => null);
  return batch;
}

export async function loadSource(file, schema) {
  const dashboard = await loadDashboard();
  // Standalone source files support older deployments and local updater runs.
  if (!dashboard) return readJSON(file, schema);
  const data = dashboard.sources?.[file];
  if (data?.schema !== schema) throw new Error(`Missing ${file} in dashboard snapshot`);
  return data;
}
