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
.venv/bin/reelscan analyze path/to/video.mp4 --out out/ --fake-analysis tests/fixtures/fake-analysis.json
```
