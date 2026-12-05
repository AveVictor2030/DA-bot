// Local test with a fake Notion API. Run: node mules/vault-auditor/test/run.mjs
import assert from "node:assert";
import { audit, formatReport } from "../src/index.js";

const t = (s) => ({ type: "title", title: s ? [{ plain_text: s }] : [] });
const rt = (s) => ({ type: "rich_text", rich_text: s ? [{ plain_text: s }] : [] });
const num = (n) => ({ type: "number", number: n });
const sel = (s) => ({ type: "select", select: s ? { name: s } : null });
const st = (s) => ({ type: "status", status: { name: s } });
const ms = (a) => ({ type: "multi_select", multi_select: a.map((name) => ({ name })) });
const date = (d) => ({ type: "date", date: d ? { start: d } : null });
const files = (n) => ({ type: "files", files: Array(n).fill({ name: "x.jpg" }) });
const rel = (ids) => ({ type: "relation", relation: ids.map((id) => ({ id })) });

const today = new Date().toISOString().slice(0, 10);
const old = new Date(Date.now() - 45 * 86400000).toISOString().slice(0, 10);

const posts = [
  { id: "p1", url: "https://notion.so/p1", properties: { Shortcode: t("FULL"), "Cover file": files(1), Posted: date(today), Handle: rt("@a"), "Post type": sel("Reel"), Views: num(10), "Metrics read": date(today), Snapshots: rel(["s1"]), "Brand median views": num(5), Missing: ms([]) } },
  { id: "p2", url: "https://notion.so/p2", properties: { Shortcode: t("DfQOYMuuizr"), "Cover file": files(0), Posted: date(today), Handle: rt("@b"), "Post type": sel("Reel"), Views: num(392000), "Metrics read": date(null), Snapshots: rel([]), "Brand median views": num(null), Missing: ms([]) } },
  { id: "p3", url: "https://notion.so/p3", properties: { Shortcode: t("CAR"), "Cover file": files(1), Posted: date(today), Handle: rt("@c"), "Post type": sel("Carousel"), Views: num(null), "Metrics read": date(old), Snapshots: rel(["s2"]), "Brand median views": num(null), Missing: ms(["Stale metrics"]) } },
];
const ideas = [
  { id: "i1", url: "https://notion.so/i1", properties: { Idea: t("Good idea"), Status: st("Published"), "Example posts": rel(["p1"]), "Card insight": rt("392K views"), "Insight (Proven)": rt("why"), Industry: ms(["Real estate"]), Goal: sel("Trust"), Insights: rel(["x"]), Missing: ms([]) } },
  { id: "i2", url: "https://notion.so/i2", properties: { Idea: t("Name <who> lived there"), Status: st("Scraped"), "Example posts": rel(["p2"]), "Card insight": rt("392K views"), "Insight (Proven)": rt(""), Industry: ms(["Real estate"]), Goal: sel(null), Insights: rel([]), Missing: ms([]) } },
  { id: "i3", url: "https://notion.so/i3", properties: { Idea: t("Junk"), Status: st("Rejected"), "Example posts": rel([]), Missing: ms([]) } },
];
const sources = [
  { id: "s1", url: "https://notion.so/s1", properties: { Source: t("@pumped"), Status: st("Running"), Mode: sel("Pump (auto)"), Cadence: sel("Daily"), "Last run": date(old) } },
  { id: "s2", url: "https://notion.so/s2", properties: { Source: t("@manual"), Status: st("Running"), Mode: sel("Drop (manual)"), Cadence: sel("Once"), "Last run": date(null) } },
  { id: "s3", url: "https://notion.so/s3", properties: { Source: t("@broken"), Status: st("Broken"), Mode: sel("Pump (auto)"), Cadence: sel("Daily"), "Last run": date(today) } },
];

const patches = [];
globalThis.fetch = async (url, init) => {
  const body = init.body ? JSON.parse(init.body) : null;
  if (url.includes("/databases/")) {
    const results = url.includes("42af02fc538d81f4889befa385730054") ? posts : url.includes("42af02fc538d81c1bb77eb4ff4f31ca3") ? ideas : sources;
    return new Response(JSON.stringify({ results, has_more: false }), { status: 200 });
  }
  if (url.includes("/pages/")) {
    patches.push({ id: url.split("/pages/")[1], names: body.properties.Missing.multi_select.map((o) => o.name) });
    return new Response("{}", { status: 200 });
  }
  throw new Error("unexpected " + url);
};

const env = { NOTION_TOKEN: "x", STALE_DAYS: "30", MAX_WRITES: "40" };
const r = await audit(env, { write: true });

const byId = Object.fromEntries(patches.map((p) => [p.id, p.names]));
assert.deepStrictEqual(byId.p2, ["No cover", "No metrics date", "No snapshot", "No median"]);
assert.ok(!("p3" in byId), "p3 unchanged (Stale metrics only), no write");
assert.ok(!("p1" in byId), "p1 complete, no write");
assert.ok(!("i1" in byId));
assert.deepStrictEqual(byId.i2, ["No why", "No goal", "No insights", "Post has gaps"]);
assert.ok(!("i3" in byId), "rejected skipped");
assert.deepStrictEqual(r.sources.map((s) => s.name), ["@pumped", "@broken"]);
assert.strictEqual(r.ideas.total, 2);
assert.strictEqual(r.posts.complete, 1);

const text = formatReport(r);
assert.ok(text.includes("&lt;who&gt;"), "HTML escaped");
console.log(text);
console.log("\nOK: all checks passed");
