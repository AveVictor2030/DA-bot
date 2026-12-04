"""Step 5: Report JSON -> one self-contained HTML file (SPEC § 3)."""

import base64
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from reelscan.models import Report
from reelscan.pipeline.extract import run_tool

TEMPLATE_DIR = Path(__file__).resolve().parent
FRAME_MAX_WIDTH_PX = 600
FRAME_QSCALE = 5  # ffmpeg mjpeg scale 2–31; 5 is roughly JPEG quality 70
NULL = "—"
MINUS = "\u2212"

# Body part types get colors in order of first appearance. Brand colors and grays only.
PALETTE = [
    ("#9dc9f5", "#000"),
    ("#d8e9fb", "#000"),
    ("#ffffff", "#000"),
    ("#d9d9d9", "#000"),
    ("#949494", "#000"),
    ("#555555", "#fff"),
    ("#000000", "#fff"),
]


def export_frame(src: Path, dst: Path) -> Path:
    """Re-encode a frame for embedding: at most 600 px wide, JPEG quality ~70."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    run_tool(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(src),
            "-vf",
            f"scale='min({FRAME_MAX_WIDTH_PX},iw)':-2",
            "-q:v",
            str(FRAME_QSCALE),
            str(dst),
        ]
    )
    return dst


def report_frame_ids(report: Report) -> list[str]:
    """Every frame id the report shows, in first-use order."""
    ids = [f.image for f in report.hook.frames]
    ids += [p.image for p in report.body.parts]
    ids += [f.image for f in report.ending.frames]
    ids.append(report.key_frame.image)
    return list(dict.fromkeys(ids))


def _data_uris(frames_dir: Path, ids: list[str]) -> dict[str, str]:
    uris = {}
    for frame_id in ids:
        path = frames_dir / f"{frame_id}.jpg"
        if path.is_file():
            data = base64.b64encode(path.read_bytes()).decode("ascii")
            uris[frame_id] = f"data:image/jpeg;base64,{data}"
    return uris


def _secs(value: float | None) -> str:
    return NULL if value is None else f"{value:.1f} s"


def _clock(value: float) -> str:
    if value < 60:
        return f"{value:.1f} s"
    return f"{int(value // 60)}:{int(value % 60):02d}"


def _count(value: float | None) -> str:
    return NULL if value is None else f"{value:,.0f}"


def _pct(value: float | None) -> str:
    return NULL if value is None else f"{value * 100:.1f}%"


def _signed_pct(value: float | None) -> str:
    if value is None:
        return NULL
    return f"{value * 100:+.0f}%".replace("-", MINUS)


def _num(value: float | None, digits: int = 1) -> str:
    return NULL if value is None else f"{value:.{digits}f}"


def _left(t: float, duration: float) -> str:
    return f"{max(0.0, min(100.0, t / duration * 100)):.2f}" if duration > 0 else "0"


def _environment() -> Environment:
    env = Environment(
        loader=FileSystemLoader(TEMPLATE_DIR),
        autoescape=True,
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters.update(
        secs=_secs, clock=_clock, count=_count, pct=_pct, signed_pct=_signed_pct, num=_num
    )
    return env


def render_html(report: Report, frames_dir: Path, cta_text: str, cta_url: str) -> str:
    duration = report.post.analyzed_s
    types = list(dict.fromkeys(p.type for p in report.body.parts))
    colors = {t: PALETTE[i % len(PALETTE)] for i, t in enumerate(types)}
    top_score = max(s.score for s in report.verdict.scores)
    axis = [duration * i / 4 for i in range(5)]
    return (
        _environment()
        .get_template("template.html.j2")
        .render(
            r=report,
            images=_data_uris(frames_dir, report_frame_ids(report)),
            colors=colors,
            top_score=top_score,
            duration=duration,
            left=lambda t: _left(t, duration),
            width=lambda a, b: _left(b - a, duration),
            axis=axis,
            null=NULL,
            cta_text=cta_text,
            cta_url=cta_url,
        )
    )


def render_file(
    json_path: Path, cta_text: str, cta_url: str, frames_dir: Path | None = None
) -> Path:
    """Re-render `report.html` next to `report.json`, reading frames from `frames/` beside it."""
    report = Report.model_validate_json(json_path.read_text(encoding="utf-8"))
    frames = frames_dir or json_path.parent / "frames"
    out = json_path.with_suffix(".html")
    out.write_text(render_html(report, frames, cta_text, cta_url), encoding="utf-8")
    return out
