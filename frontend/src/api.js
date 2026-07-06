// Thin API client. All calls are same-origin (/api) via the Vite proxy.

export async function getConfig() {
  const r = await fetch("/api/config");
  return r.json();
}

export async function getStates() {
  const r = await fetch("/api/states");
  return (await r.json()).states;
}

export async function startSearch(payload) {
  const r = await fetch("/api/search", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!r.ok) throw new Error((await r.json()).detail || "search failed");
  return r.json();
}

export async function getResults(searchId, filters) {
  const q = new URLSearchParams();
  if (filters.hotOnly) q.set("hot_only", "true");
  if (filters.hasEmail) q.set("has_email", "true");
  if (filters.offer) q.set("offer", filters.offer);
  const r = await fetch(`/api/searches/${searchId}/results?${q}`);
  return r.json();
}

export function exportCsvUrl(searchId, filters) {
  const q = new URLSearchParams();
  if (filters.hotOnly) q.set("hot_only", "true");
  if (filters.hasEmail) q.set("has_email", "true");
  if (filters.offer) q.set("offer", filters.offer);
  return `/api/searches/${searchId}/export.csv?${q}`;
}
