import re
import subprocess
from pathlib import Path

import pytest

from reelscan.models import Report
from reelscan.report.render import export_frame, render_file, render_html, report_frame_ids

GOLDEN = Path(__file__).parent / "data" / "golden_report.json"
CTA_TEXT, CTA_URL = "Book a call", "https://www.dreamaspect.co/"
FONT_URLS = {
    "https://fonts.googleapis.com",
    "https://fonts.googleapis.com/css2?family=Red+Hat+Display:wght@400;500;600;700&amp;display=swap",
    "https://cdn.prod.website-files.com/68555b58d40990d30c2c4e53/"
    "6855a001be1706631b79e1a7_Nohemi-Medium.woff2",
}


@pytest.fixture(scope="module")
def golden():
    return Report.model_validate_json(GOLDEN.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def frames_dir(extracted, tmp_path_factory):
    out = tmp_path_factory.mktemp("report_frames")
    for frame in extracted.frames:
        export_frame(frame.path, out / f"{frame.id}.jpg")
    return out


@pytest.fixture(scope="module")
def html(golden, frames_dir):
    return render_html(golden, frames_dir, CTA_TEXT, CTA_URL)


def slides(html):
    return re.findall(r'<section class="slide" data-name="([^"]+)">(.*?)</section>', html, re.S)


def test_six_slides_in_spec_order(html):
    assert [name for name, _ in slides(html)] == [
        "Verdict",
        "Hook",
        "Body",
        "Pacing",
        "Ending",
        "Key frame",
    ]


def test_hook_slide_has_six_frames_with_timestamps(html):
    hook = slides(html)[1][1]
    assert hook.count('<img alt="Frame at') == 6
    badges = re.findall(r'<span class="ts">([^<]+)</span>', hook)
    assert badges == ["0.0 s", "0.5 s", "1.0 s", "1.5 s", "2.0 s", "2.5 s"]


def test_one_row_per_body_part(html, golden):
    body = slides(html)[2][1]
    assert body.count('<div class="seg">') == len(golden.body.parts) == 3
    for part in golden.body.parts:
        assert part.what in body


def test_six_cta_checks_and_three_ending_frames(html):
    ending = slides(html)[4][1]
    assert ending.count('<div class="row">') == 6
    assert ending.count(">Missing</em>") == 6
    assert ending.count('<img alt="Frame at') == 3


def test_pins_and_notes_match(html, golden):
    key = slides(html)[5][1]
    pins = re.findall(
        r'<button class="pin" data-p="(\d)" style="left:([\d.]+)%;top:([\d.]+)%"', key
    )
    assert len(pins) == len(golden.key_frame.pins) == 4
    assert [(float(x), float(y)) for _, x, y in pins] == [
        (p.x_pct, p.y_pct) for p in golden.key_frame.pins
    ]
    assert key.count('<li data-p="') == 4


def test_nulls_render_as_dash(html):
    for label in (
        "Views",
        "Engagement rate",
        "vs account median",
        "Face on screen",
        "First spoken word",
        "First text overlay",
        "CTA starts",
    ):
        assert f"<strong>—</strong><small>{label}</small>" in html
    assert "<strong>2.0 s</strong><small>First cut</small>" in html


def test_no_external_requests_except_fonts_and_the_cta(html):
    refs = re.findall(r'(?:src|href)="([^"]+)"', html) + re.findall(r'url\("([^"]+)"\)', html)
    external = {r for r in refs if not r.startswith("data:")}
    assert external <= FONT_URLS | {CTA_URL}
    assert CTA_URL in external
    images = re.findall(r'<img[^>]+src="([^"]+)"', html)
    assert images and all(src.startswith("data:image/jpeg;base64,") for src in images)
    assert "<script src" not in html


def test_footer_has_counter_and_cta(html):
    assert '<span id="cnt">01 / 06</span>' in html
    assert f'<a href="{CTA_URL}" target="_blank" rel="noopener">{CTA_TEXT}</a>' in html


def test_judged_content_is_labelled(html):
    tags = [re.findall(r'<span class="tag[^"]*">([^<]+)</span>', body) for _, body in slides(html)]
    for i in (0, 1, 2, 4, 5):
        assert "our read" in tags[i]
    assert "predicted drop risk" in tags[3]
    assert "measured" in tags[3]


def test_values_are_html_escaped(golden, frames_dir):
    evil = '<script>alert("x")</script>'
    report = golden.model_copy(deep=True)
    report.verdict.headline = evil
    report.key_frame.pins[0].title = evil
    report.post.caption = 'caption with "quotes" & <b>tags</b>'
    out = render_html(report, frames_dir, CTA_TEXT, CTA_URL)
    assert evil not in out
    assert "&lt;script&gt;alert(&#34;x&#34;)&lt;/script&gt;" in out
    assert 'aria-label="&lt;script&gt;alert(&#34;x&#34;)&lt;/script&gt;"' in out
    assert "&lt;b&gt;tags&lt;/b&gt;" in out


def test_metrics_are_formatted_and_vs_median_is_converted(golden, frames_dir):
    report = golden.model_copy(deep=True)
    report.metrics.views = 20_000
    report.metrics.engagement_rate = 0.05
    report.metrics.vs_median_pct = 1.0
    out = render_html(report, frames_dir, CTA_TEXT, CTA_URL)
    assert "<strong>20,000</strong><small>Views</small>" in out
    assert "<strong>5.0%</strong><small>Engagement rate</small>" in out
    assert "<strong>+100%</strong><small>vs account median</small>" in out
    report.metrics.vs_median_pct = -0.25
    out = render_html(report, frames_dir, CTA_TEXT, CTA_URL)
    assert "<strong>\u221225%</strong><small>vs account median</small>" in out


def test_truncated_video_is_noted(golden, frames_dir):
    report = golden.model_copy(deep=True)
    report.post.duration_s = 240.0
    report.post.analyzed_s = 180.0
    out = render_html(report, frames_dir, CTA_TEXT, CTA_URL)
    assert "Analyzed the first 3:00 of 4:00." in out


def test_missing_frames_render_a_placeholder(golden, tmp_path):
    out = render_html(golden, tmp_path, CTA_TEXT, CTA_URL)
    assert "<img" not in out
    # cover, 6 hook frames, 3 body thumbnails, 3 ending frames, the key frame
    assert out.count("Frame not available") == 14
    assert len(report_frame_ids(golden)) == 6 + 3 + 3 + 1


def test_render_file_writes_html_beside_json(golden, frames_dir, tmp_path):
    json_path = tmp_path / "report.json"
    json_path.write_text(golden.model_dump_json(), encoding="utf-8")
    out = render_file(json_path, CTA_TEXT, CTA_URL, frames_dir)
    assert out == tmp_path / "report.html"
    assert out.read_text(encoding="utf-8").count('<section class="slide"') == 6


def test_export_frame_caps_width_at_600(tmp_path):
    wide = tmp_path / "wide.jpg"
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=s=1280x720:d=1",
            "-frames:v",
            "1",
            str(wide),
        ],
        check=True,
    )
    out = export_frame(wide, tmp_path / "out.jpg")
    size = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=width,height",
            "-of",
            "csv=p=0",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert size == "600,338"
