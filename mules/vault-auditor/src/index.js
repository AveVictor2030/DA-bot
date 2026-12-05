// vault-auditor: checks the Ideas Vault in Notion every day.
// It writes what each row lacks into its "Missing" column and sends a short report to Telegram.
// It only reads Notion and writes the "Missing" column. It never changes any other field.

const NOTION = "https://api.notion.com/v1";
const NOTION_VERSION = "2022-06-28";

const DB = {
  vault: "42af02fc538d81c1bb77eb4ff4f31ca3",
  posts: "42af02fc538d81f4889befa385730054",
  sources: "42af02fc538d8145a964e82196b49122",
};

// Days without a pump run before a Running source counts as late.
const CADENCE_DAYS = { Hourly: 1, Daily: 2, Weekly: 8 };

// ---------- Notion helpers ----------

async function notion(env, path, method = "GET", body) {
  for (let attempt = 0; attempt < 4; attempt++) {
    const res = await fetch(NOTION + path, {
      method,
      headers: {
        Authorization: `Bearer ${env.NOTION_TOKEN}`,
        "Notion-Version": NOTION_VERSION,
        "Content-Type": "application/json",
      },
      body: body ? JSON.stringify(body) : undefined,
    });
    if (res.status === 429 || res.status >= 500) {
      const wait = Number(res.headers.get("Retry-After")) || 1 + attempt;
      await sleep(wait * 1000);
      continue;
    }
    const data = await res.json();
    if (!res.ok) throw new Error(`Notion ${method} ${path}: ${res.status} ${data.message || ""}`);
    return data;
  }
  throw new Error(`Notion ${method} ${path}: still rate limited`);
}

async function queryAll(env, dbId) {
  const rows = [];
  let cursor;
  do {
    const data = await notion(env, `/databases/${dbId}/query`, "POST", {
      page_size: 100,
      ...(cursor ? { start_cursor: cursor } : {}),
    });
    rows.push(...data.results.filter((r) => !r.archived && !r.in_trash));
    cursor = data.has_more ? data.next_cursor : null;
  } while (cursor);
  return rows;
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// Read a property value in a plain form.
function val(page, name) {
  const p = page.properties?.[name];
  if (!p) return undefined;
  switch (p.type) {
    case "title":
    case "rich_text":
      return (p[p.type] || []).map((t) => t.plain_text).join("").trim();
    case "number":
      return p.number;
    case "select":
      return p.select?.name || "";
    case "status":
      return p.status?.name || "";
    case "multi_select":
      return (p.multi_select || []).map((o) => o.name);
    case "date":
      return p.date?.start || "";
    case "files":
      return p.files || [];
    case "relation":
      return (p.relation || []).map((r) => r.id);
    case "url":
      return p.url || "";
    case "checkbox":
      return p.checkbox;
    default:
      return undefined;
  }
}

const empty = (v) => v === undefined || v === null || v === "" || (Array.isArray(v) && v.length === 0);
const daysSince = (iso, now) => (now - new Date(iso).getTime()) / 86400000;
const norm = (id) => id.replace(/-/g, "");

// ---------- Checks ----------

export function checkPost(page, now, staleDays) {
  const miss = [];
  const type = val(page, "Post type");
  const read = val(page, "Metrics read");
  if (empty(val(page, "Cover file"))) miss.push("No cover");
  if (empty(val(page, "Posted"))) miss.push("No date");
  if (empty(val(page, "Handle"))) miss.push("No handle");
  if (empty(type)) miss.push("No type");
  if (type === "Reel" && empty(val(page, "Views"))) miss.push("No views");
  if (empty(read)) miss.push("No metrics date");
  else if (daysSince(read, now) > staleDays) miss.push("Stale metrics");
  if (empty(val(page, "Snapshots"))) miss.push("No snapshot");
  if (type === "Reel" && empty(val(page, "Brand median views"))) miss.push("No median");
  return miss;
}

export function checkIdea(page, postMissing) {
  const miss = [];
  const posts = val(page, "Example posts") || [];
  if (posts.length === 0) miss.push("No example post");
  if (empty(val(page, "Card insight"))) miss.push("No card insight");
  if (empty(val(page, "Insight (Proven)"))) miss.push("No why");
  if (empty(val(page, "Industry"))) miss.push("No industry");
  if (empty(val(page, "Goal"))) miss.push("No goal");
  if (empty(val(page, "Insights"))) miss.push("No insights");
  if (posts.some((id) => (postMissing.get(norm(id)) || []).length > 0)) miss.push("Post has gaps");
  return miss;
}

export function checkSource(page, now) {
  const status = val(page, "Status");
  if (status === "Broken") return "Broken";
  if (status !== "Running" || val(page, "Mode") !== "Pump (auto)") return null;
  const limit = CADENCE_DAYS[val(page, "Cadence")];
  if (!limit) return null;
  const last = val(page, "Last run");
  if (empty(last)) return "Never ran";
  const d = daysSince(last, now);
  return d > limit ? `Late: last run ${Math.floor(d)} d ago` : null;
}

const sameSet = (a, b) => a.length === b.length && a.every((x) => b.includes(x));

// ---------- Run ----------

export async function audit(env, { write = true } = {}) {
  const now = Date.now();
  const staleDays = Number(env.STALE_DAYS || 30);
  const maxWrites = Number(env.MAX_WRITES || 40);

  const [posts, ideas, sources] = await Promise.all([
    queryAll(env, DB.posts),
    queryAll(env, DB.vault),
    queryAll(env, DB.sources),
  ]);

  const updates = [];
  const counts = {};
  const tally = (list) => list.forEach((m) => (counts[m] = (counts[m] || 0) + 1));

  const postMissing = new Map();
  const postRows = [];
  for (const p of posts) {
    const miss = checkPost(p, now, staleDays);
    postMissing.set(norm(p.id), miss);
    tally(miss);
    postRows.push({ table: "Posts", name: val(p, "Shortcode") || "(no shortcode)", url: p.url, miss });
    if (!sameSet(miss, val(p, "Missing") || [])) updates.push({ id: p.id, miss });
  }

  const ideaRows = [];
  for (const i of ideas) {
    if (val(i, "Status") === "Rejected") continue;
    const miss = checkIdea(i, postMissing);
    tally(miss);
    ideaRows.push({ table: "Vault", name: val(i, "Idea") || "(untitled)", url: i.url, status: val(i, "Status"), miss });
    if (!sameSet(miss, val(i, "Missing") || [])) updates.push({ id: i.id, miss });
  }

  const sourceRows = [];
  for (const s of sources) {
    const problem = checkSource(s, now);
    if (problem) sourceRows.push({ name: val(s, "Source") || "(unnamed)", url: s.url, problem });
  }

  let written = 0;
  const errors = [];
  if (write) {
    for (const u of updates.slice(0, maxWrites)) {
      try {
        await notion(env, `/pages/${u.id}`, "PATCH", {
          properties: { Missing: { multi_select: u.miss.map((name) => ({ name })) } },
        });
        written++;
      } catch (e) {
        errors.push(String(e.message || e));
      }
      await sleep(350);
    }
  }

  return {
    ranAt: new Date(now).toISOString(),
    posts: { total: posts.length, complete: postRows.filter((r) => r.miss.length === 0).length },
    ideas: {
      total: ideaRows.length,
      complete: ideaRows.filter((r) => r.miss.length === 0).length,
      published: ideaRows.filter((r) => r.status === "Published").length,
      publishedWithGaps: ideaRows.filter((r) => r.status === "Published" && r.miss.length > 0).length,
    },
    counts,
    changed: updates.length,
    written,
    pendingWrites: Math.max(0, updates.length - written - errors.length),
    errors,
    sources: sourceRows,
    worst: [...ideaRows, ...postRows].filter((r) => r.miss.length).sort((a, b) => b.miss.length - a.miss.length).slice(0, 8),
  };
}

// ---------- Telegram ----------

const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

export function formatReport(r) {
  const lines = [];
  lines.push("<b>Ideas Vault · audit</b>");
  lines.push(`Ideas: ${r.ideas.complete}/${r.ideas.total} complete · Posts: ${r.posts.complete}/${r.posts.total} complete`);
  if (r.ideas.publishedWithGaps) lines.push(`⚠️ ${r.ideas.publishedWithGaps} published ideas have gaps`);
  const entries = Object.entries(r.counts).sort((a, b) => b[1] - a[1]);
  if (entries.length) {
    lines.push("", "<b>Missing</b>");
    for (const [k, v] of entries) lines.push(`${esc(k)}: ${v}`);
  }
  if (r.sources.length) {
    lines.push("", "<b>Sources</b>");
    for (const s of r.sources) lines.push(`<a href="${esc(s.url)}">${esc(s.name)}</a>: ${esc(s.problem)}`);
  }
  if (r.worst.length) {
    lines.push("", "<b>Most gaps</b>");
    for (const w of r.worst) lines.push(`${w.table} · <a href="${esc(w.url)}">${esc(w.name)}</a>: ${esc(w.miss.join(", "))}`);
  }
  lines.push("", `Rows updated: ${r.written}${r.pendingWrites ? ` (${r.pendingWrites} left for next run)` : ""}`);
  if (r.errors.length) lines.push(`Errors: ${r.errors.length}. First: ${esc(r.errors[0]).slice(0, 200)}`);
  return lines.join("\n");
}

async function sendTelegram(env, text) {
  if (!env.TELEGRAM_BOT_TOKEN || !env.TELEGRAM_CHAT_ID) return false;
  const res = await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/sendMessage`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ chat_id: env.TELEGRAM_CHAT_ID, text, parse_mode: "HTML", disable_web_page_preview: true }),
  });
  return res.ok;
}

async function runAndReport(env, opts) {
  try {
    const report = await audit(env, opts);
    report.telegram = await sendTelegram(env, formatReport(report));
    return report;
  } catch (e) {
    await sendTelegram(env, `<b>Ideas Vault · audit failed</b>\n${esc(e.message || e)}`);
    throw e;
  }
}

export default {
  async scheduled(_event, env, ctx) {
    ctx.waitUntil(runAndReport(env, { write: true }));
  },

  // GET /run?key=AUDIT_KEY        -> run now, write Missing, send Telegram, return JSON
  // GET /run?key=AUDIT_KEY&dry=1  -> only report, write nothing, no Telegram
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname !== "/run") return new Response("vault-auditor", { status: 200 });
    if (!env.AUDIT_KEY || url.searchParams.get("key") !== env.AUDIT_KEY) return new Response("Forbidden", { status: 403 });
    const dry = url.searchParams.get("dry") === "1";
    const report = dry ? await audit(env, { write: false }) : await runAndReport(env, { write: true });
    return Response.json(report);
  },
};
