#!/usr/bin/env python3
"""Playwright phone screenshots (390×844) for report acceptance."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from reelscan.config import Settings  # noqa: E402
from reelscan.report.render import load_report_json, render_html  # noqa: E402

OUT = ROOT / "docs" / "manual-checks" / "2026-12-05-phone-standout-390x844"
VIEWPORT = {"width": 390, "height": 844}
SLIDE_NAMES = [
    "01-standout",
    "02-hook",
    "03-body",
    "04-pacing",
    "05-ending",
    "06-scores",
]


def _word_count_html(html: str) -> int:
    text = re.sub(r"<script[\s\S]*?</script>", " ", html, flags=re.I)
    text = re.sub(r"<style[\s\S]*?</style>", " ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"&[a-z]+;", " ", text, flags=re.I)
    return len(text.split())


def _capture(html_path: Path, out_dir: Path) -> None:
    from playwright.sync_api import sync_playwright

    out_dir.mkdir(parents=True, exist_ok=True)
    uri = html_path.resolve().as_uri()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport=VIEWPORT, has_touch=True, is_mobile=True)
        page.goto(uri, wait_until="networkidle")
        assert page.locator("section.slide").count() == 6
        tabs = page.locator("#tabs button")
        for i, name in enumerate(SLIDE_NAMES):
            tabs.nth(i).click()
            page.wait_for_timeout(350)
            page.screenshot(path=str(out_dir / f"{name}.png"), full_page=False)
        browser.close()


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: phone_screenshots.py <report.json> [out-dir]", file=sys.stderr)
        return 2
    report_json = Path(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else OUT
    out.mkdir(parents=True, exist_ok=True)
    report, frame_map = load_report_json(report_json)
    html = render_html(report, frame_map, Settings(_env_file=None))
    html_path = out / "report.html"
    html_path.write_text(html, encoding="utf-8")
    words = _word_count_html(html)
    (out / "wordcount.json").write_text(
        json.dumps({"report_words": words, "source": str(report_json)}, indent=2),
        encoding="utf-8",
    )
    _capture(html_path, out)
    print(f"words={words}")
    print(f"wrote screenshots under {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
