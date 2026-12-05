#!/usr/bin/env python3
"""Playwright phone screenshots for issue #6 acceptance (390×844)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from reelscan.config import Settings, load_rubric  # noqa: E402
from reelscan.pipeline.extract import extract  # noqa: E402
from reelscan.report.render import write_report_bundle  # noqa: E402
from tests.conftest import FIXTURE_DURATION_S, SEGMENTS, _has_filter  # noqa: E402
from tests.helpers import build_report  # noqa: E402
from tests.test_render import _frame_map  # noqa: E402

OUT = ROOT / "docs" / "manual-checks" / "2026-12-04-phone-390x844"
VIEWPORT = {"width": 390, "height": 844}
SLIDE_NAMES = ["01-verdict", "02-hook", "03-body", "04-pacing", "05-ending", "06-keyframe"]


def _make_video(path: Path, size: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    for source, seconds in SEGMENTS:
        sep = ":" if "=" in source else "="
        args += ["-f", "lavfi", "-i", f"{source}{sep}s={size}:r=30:d={seconds}"]
    args += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={FIXTURE_DURATION_S}"]
    chain = "".join(f"[{i}:v]" for i in range(len(SEGMENTS)))
    chain += f"concat=n={len(SEGMENTS)}:v=1:a=0"
    if _has_filter("drawtext"):
        chain += ",drawtext=text='REEL TEST':fontsize=36:fontcolor=black:x=20:y=40"
    args += [
        "-filter_complex",
        f"{chain}[v]",
        "-map",
        "[v]",
        "-map",
        f"{len(SEGMENTS)}:a",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        str(path),
    ]
    subprocess.run(args, check=True)
    return path


def _write_report(label: str, size: str, width: int, height: int) -> Path:
    work = OUT / "_work" / label
    video = _make_video(work / "video.mp4", size)
    rubric = load_rubric("v0")
    extracted = extract(video, rubric, work / "frames", max_duration_s=180)
    report = build_report(rubric, extracted)
    report = report.model_copy(
        update={
            "post": report.post.model_copy(update={"width": width, "height": height}),
            "verdict": report.verdict.model_copy(
                update={"headline": "Red open works; ending never asks"}
            ),
        }
    )
    dest = work / "report"
    dest.mkdir(parents=True, exist_ok=True)
    _, html_path = write_report_bundle(
        report, _frame_map(extracted), dest, Settings(_env_file=None)
    )
    return html_path


def _capture(html_path: Path, out_dir: Path) -> None:
    from playwright.sync_api import sync_playwright

    out_dir.mkdir(parents=True, exist_ok=True)
    uri = html_path.resolve().as_uri()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport=VIEWPORT)
        page.goto(uri, wait_until="networkidle")
        assert page.locator("section.slide").count() == 6
        tabs = page.locator("#tabs button")
        for i, name in enumerate(SLIDE_NAMES):
            tabs.nth(i).click()
            page.wait_for_timeout(350)
            scroll_w = page.evaluate("() => document.documentElement.scrollWidth")
            client_w = page.evaluate("() => document.documentElement.clientWidth")
            assert scroll_w <= client_w + 1, f"{name}: horizontal scroll {scroll_w}>{client_w}"
            if i == 0:
                for sel in (".verdict h2", ".verdict .v-stats"):
                    box = page.locator(sel).bounding_box()
                    assert box is not None
                    assert box["y"] + box["height"] <= VIEWPORT["height"], (
                        f"{sel} below fold at y={box['y']}+{box['height']}"
                    )
            page.screenshot(path=str(out_dir / f"{name}.png"), full_page=False)
        browser.close()


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    portrait = _write_report("portrait", "360x640", 360, 640)
    landscape = _write_report("landscape", "640x360", 640, 360)
    _capture(portrait, OUT / "portrait")
    _capture(landscape, OUT / "landscape")
    print(f"wrote screenshots under {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
