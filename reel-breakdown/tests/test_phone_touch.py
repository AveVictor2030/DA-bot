"""Phone deck: vertical scroll works; horizontal gesture does not change slides."""

from __future__ import annotations

import base64
from pathlib import Path

import pytest

from reelscan.config import Settings
from reelscan.report.render import write_report_bundle
from tests.helpers import build_report

pytest.importorskip("playwright.sync_api")


def _frame_map(extracted):
    return {
        frame.id: "data:image/jpeg;base64,"
        + base64.b64encode(frame.path.read_bytes()).decode("ascii")
        for frame in extracted.frames
    }


@pytest.fixture
def report_html(extracted, rubric, tmp_path) -> Path:
    report = build_report(rubric, extracted)
    _, html_path = write_report_bundle(
        report, _frame_map(extracted), tmp_path, Settings(_env_file=None)
    )
    return html_path


def test_phone_vertical_swipe_scrolls_and_horizontal_does_not_change_slide(report_html: Path):
    from playwright.sync_api import sync_playwright

    uri = report_html.resolve().as_uri()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(
            viewport={"width": 390, "height": 844},
            has_touch=True,
            is_mobile=True,
        )
        page = context.new_page()
        page.goto(uri, wait_until="networkidle")
        styles = page.locator("#deck").evaluate(
            """el => ({
              touch: getComputedStyle(el).touchAction,
              ox: getComputedStyle(el).overflowX,
              snap: getComputedStyle(el).scrollSnapType,
            })"""
        )
        assert styles["touch"] == "pan-y"
        assert styles["ox"] == "hidden"
        assert styles["snap"] in {"", "none"}

        page.evaluate(
            """() => {
              const pad = document.createElement('div');
              pad.style.height = '1600px';
              document.body.appendChild(pad);
              window.scrollTo(0, 0);
            }"""
        )
        box = page.locator("#deck").bounding_box()
        assert box is not None
        cx = int(box["x"] + box["width"] / 2)
        cy = int(box["y"] + min(180, box["height"] / 3))

        session = page.context.new_cdp_session(page)
        session.send(
            "Input.dispatchTouchEvent",
            {"type": "touchStart", "touchPoints": [{"x": cx, "y": cy}]},
        )
        for y in range(cy, cy - 240, -20):
            session.send(
                "Input.dispatchTouchEvent",
                {"type": "touchMove", "touchPoints": [{"x": cx, "y": y}]},
            )
        session.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        page.wait_for_timeout(200)
        assert page.evaluate("() => window.scrollY") > 20

        before = page.locator("#tabs button[aria-current=true]").get_attribute("data-i")
        session.send(
            "Input.dispatchTouchEvent",
            {"type": "touchStart", "touchPoints": [{"x": cx, "y": cy}]},
        )
        for x in range(cx, cx - 220, -20):
            session.send(
                "Input.dispatchTouchEvent",
                {"type": "touchMove", "touchPoints": [{"x": x, "y": cy}]},
            )
        session.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        page.evaluate("() => { document.getElementById('deck').scrollLeft += 240; }")
        page.wait_for_timeout(150)
        after = page.locator("#tabs button[aria-current=true]").get_attribute("data-i")
        assert after == before

        page.locator("#tabs button").nth(1).click()
        page.wait_for_timeout(150)
        assert page.locator("#tabs button[aria-current=true]").get_attribute("data-i") == "1"
        browser.close()
