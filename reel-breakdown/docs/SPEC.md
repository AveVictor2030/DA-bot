# Reel Breakdown — spec v0

## 1. What it is

A visitor pastes an Instagram video URL and their email. A job analyzes the video. The visitor gets
a web page: a 6-slide breakdown of why the video worked (or didn't), with real frames on the left
and notes on the right.

Two uses, one pipeline:

- **Lead magnet**: public page, email-gated, ends with a "book a call" CTA.
- **Internal tool**: a CLI/batch mode that runs the same analysis over a list of videos and exports
  the features as CSV, so we can tune the rubric on our own 25 videos.

Third use, free with the first two:

- **Inspo list**: every link a person drops is saved against their email as an "inspiration"
  entry, whether or not the analysis succeeds. A client can drop videos they like just to collect
  them, and we get a running list of what each client finds inspiring (§ 8a).

Out of scope for v0: accounts/login, payments, TikTok/YouTube, Instagram Insights (retention),
editing a report after it is made.

## 2. User flow

1. Landing page: one URL field, one email field, a "Break it down" button.
2. Submit → job created → status page shows the current stage (fetching → frames → transcript →
   analysis → building report). Target: under 3 minutes for a 60-second video.
3. Done → redirect to `/r/<report_id>`, a self-contained HTML report. The same link is emailed.
4. Failure → a plain message saying what failed and an "upload the video file instead" option.

## 3. The report (6 slides)

`reference/report-prototype.html` is a historical visual reference. Live layout and order follow
this table (issue #17 overrides older slide names). Keep copy short so each slide reads in about
ten seconds; word limits live in the prompt and are enforced in `normalize()`.

| # | Tab | Content |
|---|---|---|
| 01 | **Standout** | Headline. Three stats (views, engagement rate, vs account median). Key frame with 3–4 numbered pins: each pin is one thing that makes this video stand out (most important first). Pin notes beside/under the frame. Phone order: headline → stats → key frame → pin notes. |
| 02 | **Hook (0–3 s)** | Strip of 6 frames at 0.0, 0.5, 1.0, 1.5, 2.0, 2.5 s, each with a timestamp badge and a short note. Stat row: face on screen, first spoken word, first text overlay, first cut. Hook type and one-sentence read. |
| 03 | **Body: what keeps a viewer** | Full width. Body after the hook and before the ending, split into 3–5 parts. Share-of-runtime bar by type. Each part: thumbnail, time range, type chip, what happens, why you keep watching. |
| 04 | **Pacing** | Full width. Timeline 0 → duration: thin black ticks = cuts, thicker blue = text cards/pattern interrupts, shaded bands = predicted drop-risk zones. Stats: cuts, cuts per 10 s, longest shot, text cards. |
| 05 | **Ending and call to action** | Strip of the last 3 frames with notes; ending type and CTA start. Checklist Present/Missing (evidence only when Present), then a one-sentence read. |
| 06 | **Scores and next tests** | Eight score bars (highest in black, rest blue), then 3 tests for the next post. |

`verdict.drivers` stays in the JSON for batch/tuning but is not rendered. No separate cover image
on slide 01 (the key frame is the picture).

Report rules:

- Deck uses `touch-action: pan-y` and `overflow-x: hidden`. No finger-driven horizontal scrolling.
  Slides change via tabs, Previous/Next and arrow keys (programmatic `scrollTo`). On slide change,
  scroll the page so the top of the slide is in view. On phones the tab row is sticky.
- One self-contained HTML file. Frames embedded as base64 JPEG (≤600 px wide, quality ~70).
  No external images or scripts. Fonts are the only external requests.
- Persistent footer bar: `DREAM ASPECT · 0X / 06` and a black CTA button (text and link from env).
- Anything predicted or judged by the model is labelled as such ("predicted", "our read").
  Drop-risk zones are predictions, never drawn as a retention curve. No retention curve in v0.
- A missing value renders as "—". Never invent a number.
- Works at 400 px wide with no sideways page scroll; light and dark themes.

Design (Dream Aspect brand):

- Headings: **Nohemi Medium (500)**, loaded with `@font-face` from
  `https://cdn.prod.website-files.com/68555b58d40990d30c2c4e53/6855a001be1706631b79e1a7_Nohemi-Medium.woff2`,
  fallback `"Red Hat Display", Arial, sans-serif`. Tracking −0.03em, line-height ~1.05.
- Everything else: **Red Hat Display** (Google Fonts), 400 body, 600–700 emphasis.
- Colors only: `#FFFFFF`, `#000000`, blue `#9DC9F5`, light blue `#D8E9FB`, `#FAFAFA`,
  line gray `#D9D9D9`, muted text `#555` / `#949494`. No gradients, emoji, heavy shadows.
- Hairline dividers, small uppercase letter-spaced gray labels, black primary buttons.
- The landing and status pages use the same system.

## 4. Architecture

One Docker container. No separate queue service in v0.

```
Browser ──POST /api/jobs──▶ FastAPI ──▶ jobs table (SQLite)
                               │              │
                               │        worker thread (in-process, N=2)
                               │              │
                               │   fetch → extract → transcribe → analyze → render
                               │              │
Browser ◀─GET /api/jobs/{id}───┘        data/reports/<id>.html + <id>.json
Browser ◀─GET /r/{id}
```

- **Python 3.12, FastAPI, uvicorn.** Server-rendered pages (Jinja2) + a little vanilla JS for polling. No frontend framework.
- **SQLite** file in `data/` for jobs and leads. Jobs that were `running` at startup are re-queued.
- **ffmpeg / ffprobe** for frames, cut detection and audio extraction.
- **faster-whisper** (`small` model, CPU, int8) for the transcript with word timestamps.
- **Claude API** for the visual + judgment pass (§ 6).
- **Apify** for getting the video and public metrics (§ 5).

### Package layout

```
reel-breakdown/
  pyproject.toml  Dockerfile  .env.example
  reelscan/
    config.py            # env settings (pydantic-settings)
    models.py            # Pydantic models: the Report contract (§ 7)
    providers/
      base.py            # VideoSource protocol: fetch(url) -> FetchedPost
      apify.py           # Instagram via Apify
      localfile.py       # a local mp4 (CLI, tests, upload fallback)
    pipeline/
      extract.py         # ffprobe, cut detection, frame grabs
      transcribe.py      # faster-whisper
      features.py        # deterministic metrics from cuts + transcript + metrics
      analyze.py         # Claude call -> judgments
      run.py             # orchestrates stages, emits progress
    report/
      render.py          # Report JSON -> HTML
      template.html.j2
    web/
      app.py  jobs.py  templates/
    cli.py               # `reelscan analyze`, `reelscan batch`
  rubric/v0.yaml         # weights, thresholds, benchmark numbers (§ RUBRIC_V0.md)
  tests/
```

### API

| Method | Path | Body / result |
|---|---|---|
| POST | `/api/jobs` | `{url, email}` → `202 {job_id}`. Validates URL shape and email. Rate limit: 3 jobs per email and per IP per 24 h. |
| POST | `/api/jobs/upload` | multipart `file` (mp4/mov ≤ 200 MB) + `email` → `202 {job_id}` |
| GET | `/api/jobs/{id}` | `{status, stage, progress, report_url?, error?}` |
| GET | `/r/{report_id}` | the report HTML (`report_id` is an unguessable token, not the job id) |
| GET | `/healthz` | `200` |

`status`: `queued | running | done | failed`.
`stage`: `fetching | extracting | transcribing | analyzing | rendering`.

### Config (env)

`ANTHROPIC_API_KEY`, `ANALYSIS_MODEL` (default `claude-opus-5-5`), `APIFY_TOKEN`,
`APIFY_POST_ACTOR`, `APIFY_PROFILE_ACTOR`, `DATA_DIR` (default `./data`), `BASE_URL`,
`CTA_TEXT`, `CTA_URL`, `MAX_DURATION_S` (default `180`), `WORKERS` (default `2`),
`ADMIN_TOKEN`, `RESEND_API_KEY` + `EMAIL_FROM` (M3; if unset, skip email).

## 5. Getting the video

Instagram blocks plain server downloads, so fetching goes through a provider behind one interface:

```python
class FetchedPost(BaseModel):
    video_path: Path
    source_url: str
    account: str | None
    caption: str | None
    posted_at: datetime | None
    views: int | None
    likes: int | None
    comments: int | None
    account_recent_views: list[int]   # last ≤12 posts, may be empty
```

- `ApifyInstagram`: run the post actor for the URL, read `videoUrl` and the public counts from the
  result, download the mp4. Then run the profile actor for the account's last 12 video posts to
  fill `account_recent_views`. Actor IDs come from env so they can be swapped without code changes.
  The baseline step is best-effort: if it fails, leave the list empty and carry on.
- `LocalFile`: wraps an mp4 on disk; all metrics `None`.

Only public posts. If the provider returns no video (private, deleted, image post), fail the job
with a clear message. Shares and saves are not public; they are always `null` in v0.

Videos longer than `MAX_DURATION_S` are analyzed up to that point and the report says so.
Downloaded videos and frames are deleted after the report is rendered.

## 6. Analysis pipeline

Two kinds of output, kept separate in code and in the JSON:

**Measured** (deterministic, `features.py`) — duration, cut timestamps, cuts per 10 s, longest
shot, time of first cut, time of first spoken word, words per second, silence gaps, engagement
rate, vs-median %, share of runtime per body part type (computed from the judged part boundaries).

**Judged** (one Claude call, `analyze.py`) — per-frame notes, on-screen text and when it first
appears, face in first frame, hook type, text-card timestamps, body parts (boundaries, type, what
happens, why you keep watching), ending type and CTA checklist, whether it is an ad, 8 scores with
reasons, drivers, key-frame pick + pins, drop-risk zones, 3 tests.

Steps:

1. `extract`: ffprobe; cut detection with ffmpeg's scene filter (`select='gt(scene,T)'`,
   `T` from the rubric, default 0.30; merge cuts closer than 0.4 s). Frames: the 6 hook frames,
   then one mid-shot frame per shot, capped at 30 (sample evenly if more), then 3 frames from the
   last 5 s (at −5 s, −2.5 s and the final frame). Resize to 768 px long edge.
2. `transcribe`: audio → faster-whisper with word timestamps. No speech → empty transcript, not an error.
3. `features`: compute the measured block.
4. `analyze`: one request to Claude with the frames (each preceded by a text line giving its index
   and timestamp), the transcript with timestamps, the measured block, the caption and the rubric.
   - Use the official `anthropic` Python SDK and **`client.messages.parse()` with a Pydantic output
     model** (structured outputs). Do not use forced `tool_choice` or assistant prefill; current
     models reject both. Do not send `temperature`.
   - `max_tokens=16000`. Check `stop_reason`; treat `refusal` and `max_tokens` as a failed stage.
   - The model must copy measured numbers, not re-estimate them. Code overwrites any measured
     field in the model's answer with the measured value.
   - Pins are returned as `x_pct` / `y_pct` on the chosen key frame.
5. `render`: merge measured + judged into the Report model, write `<id>.json` and `<id>.html`.

Retries: each stage retries once on a transient error; the SDK already retries API calls.

## 7. Data contract (Report JSON)

`models.py` is the source of truth; this is the shape. The report template reads only this.

```jsonc
{
  "rubric_version": "v0",
  "post": {"url": "", "account": null, "posted_at": null, "caption": null,
           "duration_s": 0.0, "analyzed_s": 0.0},
  "metrics": {"views": null, "likes": null, "comments": null,
              "engagement_rate": null, "account_median_views": null, "vs_median_pct": null},
  "verdict": {"headline": "", "drivers": ["", "", ""],
              "scores": [{"factor": "Hook", "score": 7, "why": ""}],    // 8 factors, 1–10
              "is_ad": false},
  "hook": {"type": "", "read": "",
           "frames": [{"t": 0.0, "note": "", "image": "frame id"}],     // 6 items
           "face_s": null, "first_word_s": null, "first_text_s": null, "first_cut_s": null},
  "body": {"read": "",
           "parts": [{"start_s": 0, "end_s": 0, "type": "", "what": "", "keeps": "",
                      "image": "frame id"}],                            // 3–5 new; ≤7 load old
           "type_share": {"Demo": 0.4}},                                // measured from parts
  "pacing": {"cuts_s": [], "cuts_per_10s": 0.0, "longest_shot_s": 0.0,
             "text_cards_s": [], "risk_zones": [{"start_s": 0, "end_s": 0, "why": ""}]},
  "ending": {"type": "", "cta_start_s": null, "read": "",
             "frames": [{"t": 0.0, "note": "", "image": "frame id"}],   // 3 items
             "checks": [{"name": "Spoken ask", "present": true, "evidence": ""}]},  // 6, RUBRIC_V0
  "key_frame": {"t": 0.0, "image": "frame id",
                "pins": [{"x_pct": 0, "y_pct": 0, "title": "", "note": ""}]},  // 3–4 new; ≤6 load old
  "tests": [{"title": "", "why": ""}],                                         // 3
  "transcript": [{"start_s": 0.0, "end_s": 0.0, "text": ""}]
}
```

`engagement_rate = (likes + comments) / views` when all three exist, else `null`.
`vs_median_pct = views / median(account_recent_views) − 1` when both exist, else `null`.

## 8. CLI and batch (internal tool)

```
reelscan analyze <url-or-file> --out out/        # writes report.json + report.html
reelscan batch urls.txt --out out/               # one report per line + features.csv
reelscan render out/report.json                  # re-render HTML without re-analyzing
```

`features.csv` has one row per video: every measured value, every score, hook type, and the public
metrics. This is the dataset for tuning the rubric.

## 8a. Inspo list

- Table `inspo`: `id, email, url, submitted_at, account, caption, cover_path, job_id, report_id,
  status`. The row is written in `POST /api/jobs` **before** the job is queued, so a link is kept
  even if fetching or analysis fails. Account, caption, cover and `report_id` are filled in as the
  job progresses. The same email + URL twice updates the existing row instead of adding one.
- The cover image (one small JPEG) is kept for the list; the video itself is still deleted.
- `GET /admin/inspo?token=…` (token from env `ADMIN_TOKEN`): a table grouped by email with cover,
  account, link, date, status and a link to the report. `GET /admin/inspo.csv` exports it.
- `GET /inspo/{list_token}`: a read-only page of one person's own list (cover grid, each linking to
  its report). The link is included in the report email. `list_token` is an unguessable token
  per email.
- The landing page copy says a dropped link is saved to the person's inspiration list.
- Later (not v0): sync entries to a Notion database.

## 9. Testing

- Tests run with no network and no keys. Providers and the Claude client are injected and faked.
- A synthetic fixture video is generated in a pytest fixture with ffmpeg (`testsrc`/`color`
  segments with hard cuts at known times, a `sine` audio track, `drawtext` overlay), so cut
  detection can be asserted against known timestamps (±0.2 s).
- Golden test: a fixed Report JSON renders to HTML that contains 6 slides, the right number of
  frames and pins, "—" for nulls, and no external `src=` other than fonts.
- A Playwright smoke test (optional in CI) opens the rendered report at 1280 px and 400 px and
  asserts `document.documentElement.scrollWidth <= innerWidth`.

## 10. Privacy and limits

- Store: email, URL, timestamps, report JSON/HTML, one cover image per link. Delete source video and other frames after rendering.
- Landing page states that the email is used to send the report and for Dream Aspect follow-up.
- Public posts only. Rate limits as in § 4.

## 11. Open decisions (owner: Victor)

| Decision | Default until decided |
|---|---|
| Hosting | Any Docker host with a persistent volume (Railway or Fly.io). M3 ships a Dockerfile only. |
| Apify account and which actors | Env-configured; development uses `LocalFile`. |
| Email sender | Resend. If no key, the report link is shown on the page only. |
| CTA text and link | `Book a call` → `https://www.dreamaspect.co/` |
