# Reel Breakdown

Paste an Instagram video link, get a 6-slide "why it worked" breakdown as a web page.

Dream Aspect lead magnet and internal analysis tool.

- Spec: [docs/SPEC.md](docs/SPEC.md)
- Analysis rubric: [docs/RUBRIC_V0.md](docs/RUBRIC_V0.md)
- How we work: [docs/WORKFLOW.md](docs/WORKFLOW.md)
- Look and layout of the report: open [reference/report-prototype.html](reference/report-prototype.html) in a browser

## Local web app

```bash
python -m venv .venv
.venv/bin/pip install -e '.[dev]'
cp .env.example .env   # then set ANTHROPIC_API_KEY / APIFY_TOKEN as needed
.venv/bin/uvicorn --factory reelscan.web.app:create_app --reload
```

## CLI

```bash
.venv/bin/reelscan analyze path/to/video.mp4 --out out/
```

## Docker

```bash
docker build -t reelscan .
docker run --rm -p 8000:8000 \
  -e ANTHROPIC_API_KEY \
  -e APIFY_TOKEN \
  -e DATA_DIR=/data \
  -e TRUST_PROXY=true \
  -v reelscan-data:/data \
  reelscan
curl -s http://127.0.0.1:8000/healthz
```

## Railway deploy

Root directory for the service: **`reel-breakdown`**.

Set these variables:

| Variable | Notes |
|---|---|
| `ANTHROPIC_API_KEY` | required for analysis |
| `APIFY_TOKEN` | required for Instagram URL fetch |
| `DATA_DIR` | `/data` (attach a volume at `/data`) |
| `TRUST_PROXY` | `true` |
| `ADMIN_TOKEN` | protects `/admin/inspo` and the batch API below |
| `CTA_URL` | report CTA link |
| `PUBLIC_BASE_URL` | public https origin used in emails (e.g. `https://your-app.up.railway.app`) |
| `RESEND_API_KEY` / `EMAIL_FROM` | optional; skip email if unset |
| `PORT` | provided by Railway |

The container listens on `$PORT` (default 8000).

## Batch API (Dream Aspect only)

For running many reels in a row, for example to calibrate the rubric. Send the header
`X-Admin-Token: <ADMIN_TOKEN>`. These jobs have no rate limit, send no email, and add nothing
to the lead or inspiration lists.

- `POST /api/admin/jobs` with `{"url": "https://www.instagram.com/reel/…/"}` returns `{"job_id"}`.
- `GET /api/jobs/{job_id}` shows progress, the same as for any job.
- `GET /api/admin/reports/{report_id}.json` returns the full `report.json`.
