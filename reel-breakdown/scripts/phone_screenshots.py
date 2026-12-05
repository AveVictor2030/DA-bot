#!/usr/bin/env python3
"""Playwright phone screenshots for issue #6 acceptance (390×844)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from reelscan.config import Settings, load_rubric  # noqa: E402
from reelscan.models import FetchedPost, Metrics, Transcript  # noqa: E402
from reelscan.pipeline.analyze import AnalysisOutput, normalize  # noqa: E402
from reelscan.pipeline.extract import extract  # noqa: E402
from reelscan.pipeline.features import measure, propose_risk_zones  # noqa: E402
from reelscan.pipeline.run import _make_report  # noqa: E402
from reelscan.report.render import write_report_bundle  # noqa: E402
from tests.conftest import FIXTURE_DURATION_S, SEGMENTS, _has_filter  # noqa: E402
from tests.helpers import fake_analysis_payload  # noqa: E402
from tests.test_render import _frame_map  # noqa: E402

OUT = ROOT / "docs" / "manual-checks" / "2026-12-04-phone-390x844"
VIEWPORT = {"width": 390, "height": 844}
SLIDE_NAMES = ["01-verdict", "02-hook", "03-body", "04-pacing", "05-ending", "06-keyframe"]

HEADLINE = "Bright open stops the scroll but the ending never asks for a follow"
CAPTION = (
    "World Snooker Tour final frame — practice clip for phone layout. "
    "Long caption to exercise the two-line clamp under the account name on a narrow screen."
)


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
    post = FetchedPost(
        video_path=video,
        source_url="https://www.instagram.com/reel/PhoneLayoutCheck1/",
        account="worldsnookertour",
        caption=CAPTION,
        views=17_012_645,
        likes=1_669_847,
        comments=13_079,
        account_recent_views=[48_000, 52_000, 45_000, 51_000, 47_500, 49_000],
    )
    measured = measure(
        post,
        extracted.info.duration_s,
        extracted.analyzed_s,
        extracted.cuts_s,
        Transcript(),
        rubric["drop_risk"]["silence_gap_s"],
    )
    proposals = propose_risk_zones(measured, rubric)
    data = fake_analysis_payload(rubric)
    data["headline"] = HEADLINE
    # Cluster pins so the renderer nudge is visible on the key-frame slide.
    data["key_frame"]["pins"] = [
        {"x_pct": 48 + i * 0.4, "y_pct": 52 + (i % 2) * 0.3, "title": f"Pin {i}", "note": "n"}
        for i in range(4)
    ]
    # Varied scores so bars read clearly at phone width.
    for i, score in enumerate(data["scores"]):
        score["score"] = [9, 7, 8, 6, 5, 7, 4, 8][i % 8]
    judged = normalize(
        AnalysisOutput.model_validate(data), extracted.frames, measured, proposals, rubric
    )
    report = _make_report(post, extracted, measured, judged, rubric, Transcript())
    report = report.model_copy(
        update={
            "post": report.post.model_copy(update={"width": width, "height": height}),
            "metrics": Metrics(
                views=measured.views,
                likes=measured.likes,
                comments=measured.comments,
                engagement_rate=measured.engagement_rate,
                account_median_views=measured.account_median_views,
                vs_median_pct=measured.vs_median_pct,
            ),
        }
    )
    assert len(report.verdict.headline.split()) <= 14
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
                stats_box = page.locator(".verdict .v-stats").bounding_box()
                assert stats_box is not None and stats_box["width"] >= VIEWPORT["width"] * 0.7
                bar_trk = page.locator(".verdict .v-bars .trk").first.bounding_box()
                assert bar_trk is not None and bar_trk["width"] >= 80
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
