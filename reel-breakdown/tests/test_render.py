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
        "https://www.dreamaspect.co/",
    )
    assert all(ref.startswith(allowed) for ref in refs)


def test_render_from_report_json_only(extracted, rubric, tmp_path):
    report = build_report(rubric, extracted)
    json_path, _ = write_report_bundle(
        report, _frame_map(extracted), tmp_path, Settings(_env_file=None)
    )
    loaded, frame_map = load_report_json(json_path)
    html = render_html(loaded, frame_map, Settings(_env_file=None))
    assert 'data-name="Standout"' in html
    assert 'data-name="Scores and next tests"' in html
    assert "Likely driver" not in html
    assert "touch-action:pan-y" in html
    assert "scroll-snap" not in html
    assert "Dream Aspect" in html
    assert 'id="cta"' in html
    assert "window.location.href" not in html
    assert 'target="_blank"' in html
    assert 'rel="noopener"' in html


def test_tied_top_score_and_edge_pins(extracted, rubric):
    report = build_report(rubric, extracted)
    scores = report.verdict.scores
    tied = [
        score.model_copy(update={"score": 9 if i < 2 else score.score})
        for i, score in enumerate(scores)
    ]
    pins = [
        report.key_frame.pins[0].model_copy(update={"x_pct": 0.0, "y_pct": 100.0}),
        *report.key_frame.pins[1:],
    ]
    report = report.model_copy(
        update={
            "verdict": report.verdict.model_copy(update={"scores": tied}),
            "key_frame": report.key_frame.model_copy(update={"pins": pins}),
        }
    )
    html = render_html(report, _frame_map(extracted), Settings(_env_file=None))
    assert html.count('<i class="top"') == 1
    assert "left:4.0%" in html and "top:96.0%" in html
    assert "white-space:nowrap" in html
    assert 'href="https://www.dreamaspect.co/"' in html


def test_close_pins_are_spread_apart(extracted, rubric):
    from reelscan.report.render import _spread_pins

    report = build_report(rubric, extracted)
    clustered = [
        report.key_frame.pins[0].model_copy(update={"x_pct": 50.0, "y_pct": 50.0}),
        report.key_frame.pins[1].model_copy(update={"x_pct": 51.0, "y_pct": 50.5}),
        report.key_frame.pins[2].model_copy(update={"x_pct": 50.5, "y_pct": 49.5}),
        *report.key_frame.pins[3:],
    ]
    spread = _spread_pins(clustered)
    for i, a in enumerate(spread):
        for b in spread[i + 1 :]:
            dx = a.x_pct - b.x_pct
            dy = a.y_pct - b.y_pct
            assert (dx * dx + dy * dy) ** 0.5 >= 9.0 - 1e-6
