"""Step 5: self-contained HTML report rendering (SPEC § 3, § 8)."""

import json
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from reelscan.config import Settings
from reelscan.formatters import format_int, format_number, format_pct, format_vs_median
from reelscan.models import BodyPart, Report

TEMPLATE_DIR = Path(__file__).resolve().parent
TEMPLATE_NAME = "template.html.j2"
FONT_URL = (
    "https://cdn.prod.website-files.com/68555b58d40990d30c2c4e53/"
    "6855a001be1706631b79e1a7_Nohemi-Medium.woff2"
)

_ENV = Environment(
    loader=FileSystemLoader(TEMPLATE_DIR),
    autoescape=select_autoescape(enabled_extensions=("html", "j2")),
    trim_blocks=True,
    lstrip_blocks=True,
)


class RenderError(Exception):
    pass


def _load_template():
    return _ENV.get_template(TEMPLATE_NAME)


def _fmt_time(value: float | None) -> str:
    if value is None:
        return "—"
    seconds = round(value, 1)
    if seconds < 60:
        return f"{seconds:.1f} s"
    mins = int(seconds // 60)
    rem = seconds - (mins * 60)
    return f"{mins}:{rem:04.1f}"


def _fmt_range(start_s: float, end_s: float) -> str:
    return f"{_fmt_time(start_s)}–{_fmt_time(end_s)}"


def _fmt_int(value: int | None) -> str:
    return format_int(value)


def _fmt_pct(value: float | None) -> str:
    return format_pct(value)


def _fmt_vs_median(value: float | None) -> str:
    return format_vs_median(value)


def _fmt_number(value: float | None) -> str:
    return format_number(value)


def _video_aspect(report: Report) -> str:
    w = report.post.width or 0
    h = report.post.height or 0
    if w > 0 and h > 0:
        return f"{w} / {h}"
    return "9 / 16"


def _part_colors(parts: list[BodyPart]) -> dict[str, str]:
    palette = ["#9DC9F5", "#D8E9FB", "#FFFFFF", "#D9D9D9", "#FAFAFA"]
    colors: dict[str, str] = {}
    for part in parts:
        colors.setdefault(part.type, palette[len(colors) % len(palette)])
    return colors


def _timeline_marks(values: list[float], duration_s: float) -> list[dict[str, float]]:
    if duration_s <= 0:
        return []
    return [{"left_pct": max(0.0, min(100.0, (v / duration_s) * 100))} for v in values]


def _timeline_bands(report: Report) -> list[dict[str, float]]:
    if report.post.analyzed_s <= 0:
        return []
    bands = []
    for zone in report.pacing.risk_zones:
        start = max(0.0, min(100.0, (zone.start_s / report.post.analyzed_s) * 100))
        end = max(0.0, min(100.0, (zone.end_s / report.post.analyzed_s) * 100))
        if end > start:
            bands.append({"left_pct": start, "width_pct": end - start})
    return bands


def _axis_labels(duration_s: float) -> list[str]:
    if duration_s <= 0:
        return ["0:00"] * 5
    return [_fmt_clock(duration_s * i / 4) for i in range(5)]


def _fmt_clock(value: float) -> str:
    total = int(round(value))
    mins, seconds = divmod(total, 60)
    return f"{mins}:{seconds:02d}"


def _frame_map_from_json(raw: dict[str, Any]) -> dict[str, str]:
    data = raw.get("_frames")
    if not isinstance(data, dict) or not data:
        raise RenderError("report.json is missing embedded frame data (_frames)")
    return {str(k): str(v) for k, v in data.items()}


def _validate_frame_map(report: Report, frame_map: dict[str, str]) -> None:
    needed = {
        *[f.image for f in report.hook.frames],
        *[p.image for p in report.body.parts],
        *[f.image for f in report.ending.frames],
        report.key_frame.image,
    }
    missing = sorted(frame_id for frame_id in needed if frame_id not in frame_map)
    if missing:
        raise RenderError(f"missing frame data for: {', '.join(missing)}")


def _clamp_pin(value: float) -> float:
    return max(4.0, min(96.0, value))


def _spread_pins(pins: list, *, min_sep_pct: float = 9.0) -> list:
    """Nudge pin centres so Euclidean distance in % space is at least min_sep_pct."""
    pts = [(_clamp_pin(p.x_pct), _clamp_pin(p.y_pct)) for p in pins]
    for _ in range(40):
        moved = False
        for i in range(len(pts)):
            for j in range(i + 1, len(pts)):
                dx = pts[j][0] - pts[i][0]
                dy = pts[j][1] - pts[i][1]
                dist = (dx * dx + dy * dy) ** 0.5
                if dist >= min_sep_pct:
                    continue
                if dist < 1e-6:
                    dx, dy, dist = min_sep_pct, 0.0, min_sep_pct
                push = (min_sep_pct - dist) / 2.0
                nx, ny = dx / dist, dy / dist
                pts[i] = (
                    _clamp_pin(pts[i][0] - push * nx),
                    _clamp_pin(pts[i][1] - push * ny),
                )
                pts[j] = (
                    _clamp_pin(pts[j][0] + push * nx),
                    _clamp_pin(pts[j][1] + push * ny),
                )
                moved = True
        if not moved:
            break
    return [
        pin.model_copy(update={"x_pct": pts[i][0], "y_pct": pts[i][1]})
        for i, pin in enumerate(pins)
    ]


def _context(report: Report, settings: Settings, frame_map: dict[str, str]) -> dict[str, Any]:
    _validate_frame_map(report, frame_map)
    scores = report.verdict.scores
    top = max(score.score for score in scores)
    score_top_index = next(i for i, score in enumerate(scores) if score.score == top)
    colors = _part_colors(report.body.parts)
    parts_total = sum(part.end_s - part.start_s for part in report.body.parts) or 1.0
    bars = [
        {
            "type": part_type,
            "share": report.body.type_share[part_type],
            "pct": round(report.body.type_share[part_type] * 100),
            "color": colors[part_type],
        }
        for part_type in report.body.type_share
    ]
    display_pins = _spread_pins(report.key_frame.pins)
    return {
        "settings": settings,
        "report": report,
        "frame_map": frame_map,
        "font_url": FONT_URL,
        "slide_total": 6,
        "score_top_index": score_top_index,
        "display_pins": display_pins,
        "video_aspect": _video_aspect(report),
        "part_colors": colors,
        "body_share": bars,
        "body_part_widths": [
            {
                "part": part,
                "color": colors[part.type],
                "share_pct": ((part.end_s - part.start_s) / parts_total) * 100,
            }
            for part in report.body.parts
        ],
        "timeline_cuts": _timeline_marks(report.pacing.cuts_s, report.post.analyzed_s),
        "timeline_text_cards": _timeline_marks(report.pacing.text_cards_s, report.post.analyzed_s),
        "timeline_risks": _timeline_bands(report),
        "axis_labels": _axis_labels(report.post.analyzed_s),
        "fmt_time": _fmt_time,
        "fmt_range": _fmt_range,
        "fmt_int": _fmt_int,
        "fmt_pct": _fmt_pct,
        "fmt_vs_median": _fmt_vs_median,
        "fmt_number": _fmt_number,
    }


def render_html(report: Report, frame_map: dict[str, str], settings: Settings) -> str:
    return _load_template().render(**_context(report, settings, frame_map))


def load_report_json(path: Path) -> tuple[Report, dict[str, str]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    report = Report.model_validate(raw)
    return report, _frame_map_from_json(raw)


def write_report_bundle(
    report: Report,
    frame_map: dict[str, str],
    out_dir: Path,
    settings: Settings,
    stem: str = "report",
) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    html = render_html(report, frame_map, settings)
    json_path = out_dir / f"{stem}.json"
    html_path = out_dir / f"{stem}.html"
    payload = report.model_dump(mode="json")
    payload["_frames"] = frame_map
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    html_path.write_text(html, encoding="utf-8")
    return json_path, html_path
