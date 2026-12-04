import base64
import re

from reelscan.config import Settings
from reelscan.report.render import load_report_json, render_html, write_report_bundle
from tests.helpers import build_report


def _frame_map(extracted):
    return {
        frame.id: "data:image/jpeg;base64,"
        + base64.b64encode(frame.path.read_bytes()).decode("ascii")
        for frame in extracted.frames
    }


def test_render_golden_html(extracted, rubric, tmp_path):
    report = build_report(rubric, extracted)
    json_path, html_path = write_report_bundle(
        report, _frame_map(extracted), tmp_path, Settings(_env_file=None)
    )
    html = html_path.read_text(encoding="utf-8")
    loaded, frame_map = load_report_json(json_path)
    assert loaded == report
    assert len(frame_map) >= 10
    assert html.count('<section class="slide"') == 6
    assert html.count("Hook frame") == 6
    assert html.count('<div class="seg">') == len(report.body.parts)
    assert html.count('<div class="row"><b>') >= 6
    assert html.count('class="pin"') == len(report.key_frame.pins)
    assert "—" in html
    refs = re.findall(r"""(?:src|href)=["']([^"']+)["']""", html)
    allowed = (
        "data:image/jpeg;base64,",
        "https://fonts.googleapis.com",
        "https://fonts.googleapis.com/",
        "https://cdn.prod.website-files.com/",
    )
    assert all(ref.startswith(allowed) for ref in refs)


def test_render_from_report_json_only(extracted, rubric, tmp_path):
    report = build_report(rubric, extracted)
    json_path, _ = write_report_bundle(
        report, _frame_map(extracted), tmp_path, Settings(_env_file=None)
    )
    loaded, frame_map = load_report_json(json_path)
    html = render_html(loaded, frame_map, Settings(_env_file=None))
    assert "predicted drop-risk zones" in html.lower()
    assert "Dream Aspect" in html
    assert "window.location.href" in html
