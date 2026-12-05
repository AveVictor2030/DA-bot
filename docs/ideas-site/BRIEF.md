# DA Ideas Vault site: build brief for Cursor

**Goal:** build **dreamaspect.co/ideas**, a free vault of proven Instagram ideas that works as a lead magnet. Build it the way **dreamaspect.co/facetune** (`da-report-facetune`) is built: the same stack, the same lead flow and the same brand rules.

Everything Cursor needs is in this folder:

| File | What it is |
|---|---|
| `BRIEF.md` | This document. Wherever the mockups differ from it, this document wins. |
| `design/1-feed.html` … `design/4-gate.html` | The 4 approved mobile screens at 390 × 844. Victor reviewed them and they include his comments. They are mockups for a canvas tool, so read the markup and styles and ignore `support.js`, `<x-dc>`, `<sc-for>` and the `{{…}}` templates. **The numbers in them are sample data.** |
| `ideas.sample.json` | The data contract, filled with the 7 real ideas from Notion. Build the UI against this file first. |

---

## 1. Architecture

- **A new Worker, `da-ideas`.** It has the same shape as `da-report-facetune`: static assets, routed at `dreamaspect.co/ideas*`. It needs no secrets.
- **Data is baked in at build time, not fetched live.** The script `scripts/pull-vault.mjs` reads Notion and writes `public/ideas.json`, `public/covers/{shortcode}.jpg` and one pre-rendered page per idea. After that, `wrangler deploy` ships it.
  - Why: the site has no Notion token, it loads fast and it is indexable. Notion file URLs expire after about an hour, so covers have to be copied at build time anyway.
  - Refresh in v1 is manual: `npm run pull && npm run deploy`. A cron or a button comes later.
- **Leads go through `portal-visits`**, as they do for FaceTune. `da-ideas` stores nothing itself (see §6).

```
Notion (Vault + Posts + Insights) ──pull-vault.mjs──▶ public/ideas.json + covers/ + ideas/{slug}/index.html ──wrangler deploy──▶ dreamaspect.co/ideas
                                                                                   Gate form ──POST──▶ portal-visits (lead:ideas:{email})
```

## 2. Data pull (`scripts/pull-vault.mjs`)

- Use Notion API version `2022-06-28` and a read-only integration token from `.env` (`NOTION_TOKEN`). Never commit the token.

| Notion | Database ID | What to read |
|---|---|---|
| 💡 DA Ideas Vault | `42af02fc538d81c1bb77eb4ff4f31ca3` | Only rows with **Status = Published** |
| 🎞 Posts | `42af02fc538d81f4889befa385730054` | Posts linked through `Example posts`. Use the first one as `example`. |
| 🔎 Idea Insights | data source `collection://42af02fc-538d-8132-8f2e-000b2794e9dd` (open it in Notion to get the database ID) | Rows linked to the idea, **Status = Verified** only |

### Field map (Notion → `ideas.json`)

| JSON | Notion | Rule |
|---|---|---|
| `id` | page id without dashes | |
| `slug` | `Slug` | If `Slug` is empty, kebab-case the title, ASCII only. Slugs must be unique; add `-2` on a clash. |
| `title` | `Idea` | |
| `cardInsight` | `Card insight` | If the idea has a Verified insight with **Card pick**, use that insight's text instead. |
| `why` | `Insight (Proven)` | |
| `industry` / `topic` | `Industry` / `Topic` | Arrays |
| `format`, `hook`, `postType` | `Format`, `Hook`, `Post type` | |
| `goals` | see the next table | Values from the Filters goal list |
| `reelsSampled`, `reelsBreaking`, `brands` | the same fields | `null` when empty. Never use `0` for empty. |
| `diy` | `DIY (Better)` | `null` when empty |
| `freePreview` | `Free preview` | |
| `insights[]` | Verified Idea Insights: `Insight` → `text`, `Type` → `type`, `Evidence` → `evidence`, `Goal fit` → `goals` | Sort by `Strength`, highest first |
| `example.*` | Posts: `Shortcode`, `Post URL`, `Handle`, `Post type`, `Posted`, `Views`, `Likes`, `Comments`, `Reposts`, `Forwards`, `Likes hidden`, `Metrics read`, `x median` | `xMedian` is `null` when `Brand median views` is empty |
| `example.cover` | Posts `Cover file` | Download it to `public/covers/{shortcode}.jpg` (resize to 720 px wide, JPEG quality 80). Set it to `null` if there is no file. |

### Goals for the Filters screen

The Filters screen offers five goals: More views, More shares, More comments, More sales and Launch something. To fill `goals`:

1. Take the union of `Goal fit` across the idea's Verified insights.
2. If that is empty, map from the Vault fields:

| Vault field | Goal |
|---|---|
| Goal = Awareness | More views |
| Goal = Conversion | More sales |
| Goal = Community | More comments |
| Topic contains Launch | Launch something |
| Goal = Trust or Retention | no goal, so the idea shows only when no goal is picked |

### Never export

Internal notes, `Missing`, `Status`, the Source and Drop relations, and any person fields. Export only the keys listed in `ideas.sample.json`.

## 3. Screens

The layout is mobile first and follows the mockups at 390 px. On desktop, center the content at a max width of about 1120 px and show the feed grid in 3–4 columns.

### 1 · Feed (`/ideas`), from `design/1-feed.html`

- **Title:** "Describe what you seek".
- **Search field:**
  - Placeholder: "teasing collab for Jewelry brand". Victor liked the idea of rotating the example every few seconds (industry × goal); do it if it is cheap.
  - The filter icon sits **inside** the field and opens Filters.
- **Grid:** 2 columns of cards. Each card has:
  - the cover at a 9:16 crop,
  - a white `cardInsight` pill on the cover,
  - the title below the cover.
  - **Nothing else.** Victor cut everything extra because it loaded cognition.
- **No cover:** show a flat panel in `#9DC9F5`, `#D8E9FB` or `#ECECEC`, chosen by a hash of the id, with a play icon.
- **Search in v1:** client-side keyword match over title, why, industry, topic, format, hook and goals, with lowercase and word-prefix matching. Do not call an LLM in v1.
- **Default sort:** Most proven.

### 2 · Filters (bottom sheet), from `design/2-filters.html`

**Sort by** (pills, pick one):

| Sort | Order |
|---|---|
| Most proven | `example.xMedian` descending, then `example.views` descending |
| Most recent | `example.posted` descending |
| Most shared | `example.forwards + example.reposts` descending, nulls last |
| Most brands | `brands` descending, nulls last |

- **What do you want?** One pick from the five goals. Victor said he likes this list as it is.
- **Industry:** dropdown, "Any industry" by default. Show only values that exist in the data.
- **Format:** dropdown, labeled "(optional, a way to start)".
- **Clear all**, and a black button **"Show N ideas"** with the live count.
- Keep the filter state in the URL query, so links can be shared.

### 3 · Idea page (`/ideas/{slug}`), from `design/3-idea.html`

Pre-render one static page per idea at `ideas/{slug}/index.html`, with `<title>`, a meta description built from `why`, and OG tags with the cover as the image. Top to bottom:

1. **"← All ideas"**.
2. **Cover strip** with **"Watch the example ↗"**, which links to `example.url` and opens a new tab. Do not embed or re-host the video.
3. **Breaking chip.** Show "Breaking 4.2×" **only if** `example.xMedian >= 3`. Otherwise show no chip, and never show a placeholder number.
4. **Title.**
5. **Stats row:** up to 3 cells, picked in this order from the values that exist:
   - "{reelsBreaking} of {reelsSampled} reels broke out", only if both are set,
   - "{brands} brands tried it",
   - views, forwards, likes and comments on the example.
   - Format numbers as 392K, 4.7M and 2.3K. Hide `likes` when `likesHidden` is set.
   - **Never show** watch time, saves, reach, retention or "% worked".
6. **WHY IT WORKED:** the `why` text, then any extra insights as short lines.
7. **DIY · make it yourself** (arrow, no lock). Show it only when `diy` is not null. It opens the DIY text, which counts toward the hidden weekly limit (§4).
8. **Black CTA "Get help producing it"**, subline "Dream Aspect plans and shoots it with you". It links to `BOOKING_URL` (a config constant that Victor fills in) with `?utm_source=ideas&utm_content={slug}`.

### 4 · Email unlock (bottom sheet), from `design/4-gate.html`

- **Copy:**
  - Heading: "Unlock the whole vault".
  - Text: "Every idea, plus DIY steps and methods as they come out. Free."
- **Fields:**
  - "Work email".
  - "You are…" with one pick: Marketing lead at a brand / Agency or creator / Small brand owner.
- **Buttons:** black **Unlock**, and the text link **"Or come back tomorrow for 3 more"**, which closes the sheet.
- **No "20-second update" bar.** Victor deleted it, because one ask is enough.

## 4. Free limits

All limits are hidden. A user never sees a counter.

| What | Free amount | Then |
|---|---|---|
| Opening an idea page | 3 a day per browser (ideas with `freePreview` don't count) | The 4th open shows the Gate over the page. Dismissing it leads back to the feed. |
| Opening DIY | 5 a week per browser | The Gate opens |
| After Unlock | unlimited | |

- Store the counts in `localStorage` with a cookie fallback, and wrap storage calls in try/catch. This is soft gating, not security, so it is fine that a pre-rendered page holds the full text.
- Crawlers and direct visits to `/ideas/{slug}` must still see the full page for SEO. Apply the gate only on the client.

## 5. Look

Follow the **Dream Aspect design guide**, the same as FaceTune:

- **Headings:** Nohemi 500, letter-spacing −0.03em. Load it from `https://cdn.prod.website-files.com/68555b58d40990d30c2c4e53/6855a001be1706631b79e1a7_Nohemi-Medium.woff2`.
- **Everything else:** Red Hat Display (Google Fonts).
- **Colors:** `#FFFFFF`, `#000000`, `#9DC9F5`, `#D8E9FB`, `#FAFAFA` and `#D9D9D9`, plus grays `#555` and `#ECECEC`. No other hues, no gradients, no shadows and no emoji.
- **Primary buttons:** black with white Red Hat Display 600 text, 8px radius.
- **Pages:** light only, to match dreamaspect.co. Add a small "DREAM ASPECT" wordmark in the header or footer, as on FaceTune.
- **Phones:** tap targets of at least 44 px, inputs at 16 px so iOS does not zoom, and a 16 px side gutter with no horizontal scroll at 360 px.

## 6. Leads

- **Reuse the FaceTune lead path in `portal-visits`.** Read its code first to find the endpoint and payload `facetune-portal` uses today, and use them with portal slug `ideas`. The KV key becomes `lead:ideas:{email}`.
- **Payload:** email, role, the idea slug that triggered the Gate, the active filters, UTM parameters and the referrer.
- **Routing:**
  - **Marketing lead at a brand:** a Notion CRM contact and a Telegram ping. Use the same path `portal-visits` already has; do not build a new one.
  - **Other roles:** stored only.
- **Visits:** track them the way FaceTune does. Do not add new analytics vendors.

## 7. Honesty rules (hard)

- Show only public numbers: views, likes, comments, reposts and forwards.
- Never fill an empty value with a placeholder, a sample or a `0`. Hide the element instead.
- Never ship the numbers from the mockups.
- With 0 Published ideas, the feed shows: "First ideas land soon. Leave your email and we'll send them." That line opens the Gate.

## 8. Done when

- [ ] `npm run pull` writes `ideas.json` from Notion and matches the shape of `ideas.sample.json`. It exports only Published ideas.
- [ ] Covers download to `covers/{shortcode}.jpg`. When a cover is missing, the colored placeholder shows.
- [ ] All 4 screens match the mockups at 390 px and look right at 1280 px.
- [ ] Sort, the goal, industry and format filters, and search all work, and filter state survives a reload through the URL.
- [ ] The limits trigger the Gate as described in §4, and a successful Unlock removes them.
- [ ] A Gate submit creates `lead:ideas:{email}` through `portal-visits`, and the brand role reaches Notion CRM and Telegram.
- [ ] Every idea has a static page with OG tags, and `/ideas` appears in the sitemap.
- [ ] Lighthouse mobile scores at least 90 for Performance and Accessibility.
- [ ] Nohemi renders, not a fallback font.

## 9. Open for Victor

1. **`BOOKING_URL`** for "Get help producing it".
2. Is "3 ideas a day, 5 DIY a week" right?
3. Should `/ideas` be added to the site discovery and sitemap in `pricing-proxy` (`workers/shared/discovery.ts`)? Do not bump `REPORT_LASTMOD` for content-only edits.

Before launch, the vault needs Published ideas with covers. Until then, build against `ideas.sample.json`.
