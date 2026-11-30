// trends-config: read and edit trends-now/terms.json for the search interest widget.
// GET  -> {config, sha, refresh: {status, conclusion, started}}
// POST {op, cat, group?, term?, name?} with header x-edit-key -> commits terms.json,
//      which triggers the "interest" workflow to pull fresh data.
const REPO = "cardboardclub/trends-now";
const PATH = "terms.json";
const GH = "https://api.github.com";
const MAX_TERMS = 30, MAX_GROUPS = 6, MAX_LEN = 60;

const cors = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "content-type, x-edit-key",
  "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
};
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { ...cors, "content-type": "application/json" } });

async function gh(path: string, init: RequestInit = {}) {
  const r = await fetch(GH + path, {
    ...init,
    headers: {
      Authorization: `Bearer ${Deno.env.get("GH_TOKEN")}`,
      Accept: "application/vnd.github+json",
      "User-Agent": "trends-config",
      ...(init.headers || {}),
    },
  });
  if (!r.ok) throw new Error(`GitHub ${r.status}: ${(await r.text()).slice(0, 200)}`);
  return r.json();
}

const b64decode = (s: string) => new TextDecoder().decode(Uint8Array.from(atob(s.replace(/\n/g, "")), c => c.charCodeAt(0)));
const b64encode = (s: string) => {
  const bytes = new TextEncoder().encode(s);
  let bin = "";
  bytes.forEach(b => (bin += String.fromCharCode(b)));
  return btoa(bin);
};

async function load() {
  const f = await gh(`/repos/${REPO}/contents/${PATH}?ref=main`);
  return { config: JSON.parse(b64decode(f.content)), sha: f.sha as string };
}

async function refreshStatus() {
  try {
    const r = await gh(`/repos/${REPO}/actions/workflows/interest.yml/runs?per_page=1`);
    const run = r.workflow_runs?.[0];
    return run ? { status: run.status, conclusion: run.conclusion, started: run.run_started_at } : null;
  } catch {
    return null;
  }
}

const clean = (s: unknown) => String(s ?? "").replace(/\s+/g, " ").trim().slice(0, MAX_LEN);

function apply(config: any, body: any): string {
  const cat = config.categories.find((c: any) => c.key === body.cat);
  if (!cat) throw new Error("unknown category");
  const group = clean(body.group), term = clean(body.term);
  const all = () => Object.values(cat.groups).flat() as string[];
  const lower = (a: string[]) => a.map(t => t.toLowerCase());
  switch (body.op) {
    case "add_term": {
      if (!term) throw new Error("empty term");
      if (!cat.groups[group]) throw new Error("unknown group");
      if (lower(all()).includes(term.toLowerCase())) throw new Error(`"${term}" is already tracked`);
      if (all().length >= MAX_TERMS) throw new Error(`limit is ${MAX_TERMS} terms per category`);
      cat.groups[group].push(term);
      cat.order = [...(cat.order || []), term];
      return `Track "${term}" in ${cat.label} / ${group}`;
    }
    case "remove_term": {
      if (!cat.groups[group]?.includes(term)) throw new Error("term not found");
      if (all().length <= 1) throw new Error("a category needs at least one term");
      cat.groups[group] = cat.groups[group].filter((t: string) => t !== term);
      if (!cat.groups[group].length) delete cat.groups[group];
      cat.order = (cat.order || []).filter((t: string) => t !== term);
      cat.related_for = (cat.related_for || []).filter((t: string) => t !== term);
      return `Stop tracking "${term}" in ${cat.label}`;
    }
    case "add_group": {
      if (!group) throw new Error("empty group name");
      if (cat.groups[group]) throw new Error("group exists");
      if (Object.keys(cat.groups).length >= MAX_GROUPS) throw new Error(`limit is ${MAX_GROUPS} groups`);
      if (!term) throw new Error("a new group needs a first term");
      if (lower(all()).includes(term.toLowerCase())) throw new Error(`"${term}" is already tracked`);
      cat.groups[group] = [term];
      cat.order = [...(cat.order || []), term];
      return `Add group "${group}" to ${cat.label}`;
    }
    case "remove_group": {
      if (!cat.groups[group]) throw new Error("unknown group");
      if (Object.keys(cat.groups).length <= 1) throw new Error("a category needs at least one group");
      const gone = new Set(cat.groups[group]);
      delete cat.groups[group];
      cat.order = (cat.order || []).filter((t: string) => !gone.has(t));
      cat.related_for = (cat.related_for || []).filter((t: string) => !gone.has(t));
      return `Remove group "${group}" from ${cat.label}`;
    }
    case "toggle_related": {
      if (!all().includes(term)) throw new Error("term not found");
      const rf = cat.related_for || [];
      cat.related_for = rf.includes(term) ? rf.filter((t: string) => t !== term) : [...rf, term].slice(-6);
      return `${rf.includes(term) ? "Stop" : "Start"} related searches for "${term}"`;
    }
    default:
      throw new Error("unknown op");
  }
}

Deno.serve(async req => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: cors });
  try {
    if (req.method === "GET") {
      const [{ config, sha }, refresh] = await Promise.all([load(), refreshStatus()]);
      return json({ config, sha, refresh });
    }
    if (req.method !== "POST") return json({ error: "method not allowed" }, 405);
    if (req.headers.get("x-edit-key") !== Deno.env.get("EDIT_KEY")) return json({ error: "wrong edit key" }, 401);
    const body = await req.json();
    for (let attempt = 0; attempt < 3; attempt++) {
      const { config, sha } = await load();
      let message: string;
      try {
        message = apply(config, body);
      } catch (e) {
        return json({ error: (e as Error).message }, 400);
      }
      try {
        await gh(`/repos/${REPO}/contents/${PATH}`, {
          method: "PUT",
          body: JSON.stringify({
            message,
            content: b64encode(JSON.stringify(config, null, 2) + "\n"),
            sha,
            branch: "main",
            committer: { name: "trends-config", email: "cardboardclub@users.noreply.github.com" },
          }),
        });
        return json({ ok: true, message, config });
      } catch (e) {
        if (!String(e).includes("409")) throw e; // someone else saved first: reload and retry
      }
    }
    return json({ error: "busy, try again" }, 409);
  } catch (e) {
    return json({ error: (e as Error).message }, 500);
  }
});
