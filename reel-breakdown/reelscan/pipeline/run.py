"""Orchestrates the stages and reports progress (SPEC § 6).

fetch -> extract -> transcribe -> features -> analyze -> render
"""

import shutil
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from reelscan.config import Settings
from reelscan.models import FetchedPost, Measured, Metrics, Post, Report, Transcript
from reelscan.pipeline.analyze import Analysis, AnalysisError, ClaudeClient, Judged, analyze
from reelscan.pipeline.extract import extract
from reelscan.pipeline.features import measure, propose_risk_zones
from reelscan.pipeline.transcribe import SpeechModel, transcribe
from reelscan.providers.base import VideoSource
from reelscan.report.render import export_frame, render_file, report_frame_ids

STAGES = ("fetching", "extracting", "transcribing", "analyzing", "rendering")

Progress = Callable[[str], None]


@dataclass(frozen=True)
class RunResult:
    report: Report
    json_path: Path
    html_path: Path
    input_tokens: int | None
    output_tokens: int | None
    analysis_attempts: int
    seconds: float


def _ignore(stage: str) -> None:
    pass


def analyze_with_retry(*args: Any, attempts: int = 2) -> tuple[Analysis, int]:
    """Run the analysis stage, retrying once on AnalysisError before failing the job."""
    for attempt in range(1, attempts + 1):
        try:
            return analyze(*args), attempt
        except AnalysisError:
            if attempt == attempts:
                raise
    raise AssertionError("unreachable")


def build_report(
    post: FetchedPost,
    measured: Measured,
    judged: Judged,
    transcript: Transcript,
    rubric: dict[str, Any],
) -> Report:
    return Report(
        rubric_version=rubric["version"],
        post=Post(
            url=post.source_url,
            account=post.account,
            posted_at=post.posted_at,
            caption=post.caption,
            duration_s=measured.duration_s,
            analyzed_s=measured.analyzed_s,
        ),
        metrics=Metrics(
            views=measured.views,
            likes=measured.likes,
            comments=measured.comments,
            engagement_rate=measured.engagement_rate,
            account_median_views=measured.account_median_views,
            vs_median_pct=measured.vs_median_pct,
        ),
        verdict=judged.verdict,
        hook=judged.hook,
        body=judged.body,
        pacing=judged.pacing,
        ending=judged.ending,
        key_frame=judged.key_frame,
        tests=judged.tests,
        transcript=transcript.segments,
    )


def run(
    source: str,
    out_dir: Path,
    *,
    provider: VideoSource,
    client: ClaudeClient,
    settings: Settings,
    rubric: dict[str, Any],
    speech: SpeechModel | None = None,
    progress: Progress = _ignore,
) -> RunResult:
    """Writes `report.json`, `report.html` and the report's frames to `out_dir/frames/`.

    Working frames and audio live in a temporary directory that is removed at the end.
    """
    started = time.monotonic()
    progress("fetching")
    post = provider.fetch(source)
    with tempfile.TemporaryDirectory(prefix="reelscan-") as tmp:
        work = Path(tmp)
        progress("extracting")
        extracted = extract(post.video_path, rubric, work / "frames", settings.max_duration_s)
        progress("transcribing")
        transcript = transcribe(
            post.video_path, extracted.analyzed_s, work, extracted.info.has_audio, model=speech
        )
        measured = measure(
            post,
            extracted.info.duration_s,
            extracted.analyzed_s,
            extracted.cuts_s,
            transcript,
            rubric["drop_risk"]["silence_gap_s"],
        )
        proposals = propose_risk_zones(measured, rubric)
        progress("analyzing")
        analysis, attempts = analyze_with_retry(
            client,
            settings.analysis_model,
            extracted.frames,
            measured,
            transcript,
            post,
            rubric,
            proposals,
        )
        progress("rendering")
        report = build_report(post, measured, analysis.judged, transcript, rubric)
        out_dir.mkdir(parents=True, exist_ok=True)
        frames_dir = out_dir / "frames"
        shutil.rmtree(frames_dir, ignore_errors=True)
        paths = {f.id: f.path for f in extracted.frames}
        for frame_id in report_frame_ids(report):
            export_frame(paths[frame_id], frames_dir / f"{frame_id}.jpg")
    json_path = out_dir / "report.json"
    json_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    html_path = render_file(json_path, settings.cta_text, settings.cta_url)
    return RunResult(
        report=report,
        json_path=json_path,
        html_path=html_path,
        input_tokens=analysis.input_tokens,
        output_tokens=analysis.output_tokens,
        analysis_attempts=attempts,
        seconds=round(time.monotonic() - started, 1),
    )
