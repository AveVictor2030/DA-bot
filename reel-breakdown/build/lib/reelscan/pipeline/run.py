"""Pipeline orchestration for the CLI and the web worker."""

import base64
import json
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from reelscan.config import Settings, load_rubric
from reelscan.models import Metrics, Post, Report, Transcript
from reelscan.pipeline.analyze import AnalysisError, AnalysisOutput, analyze, make_client, normalize
from reelscan.pipeline.extract import Extracted, extract
from reelscan.pipeline.features import measure, propose_risk_zones
from reelscan.pipeline.transcribe import transcribe
from reelscan.providers.base import VideoSource
from reelscan.providers.localfile import LocalFile
from reelscan.report.render import write_report_bundle

StageName = str
ProgressCallback = Callable[[StageName, float], None]


@dataclass(frozen=True)
class RunResult:
    report: Report
    json_path: Path
    html_path: Path
    video_path: Path | None = None


def _emit(progress: ProgressCallback | None, stage: StageName, value: float) -> None:
    if progress is not None:
        progress(stage, value)


def _make_report(
    post_data, extracted: Extracted, measured, judged, rubric: dict, transcript: Transcript
):
    return Report(
        rubric_version=rubric["version"],
        post=Post(
            url=post_data.source_url,
            account=post_data.account,
            posted_at=post_data.posted_at,
            caption=post_data.caption,
            duration_s=measured.duration_s,
            analyzed_s=measured.analyzed_s,
            width=extracted.info.width or None,
            height=extracted.info.height or None,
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


def _frame_map(frames) -> dict[str, str]:
    return {
        frame.id: "data:image/jpeg;base64,"
        + base64.b64encode(frame.path.read_bytes()).decode("ascii")
        for frame in frames
    }


def _fake_analysis(path: Path, frames, measured, transcript, fetched, rubric, proposals):
    raw = json.loads(path.read_text(encoding="utf-8"))
    try:
        parsed = AnalysisOutput.model_validate(raw)
    except ValidationError as exc:
        raise AnalysisError(f"fake analysis did not match the schema: {exc}") from exc
    return normalize(parsed, frames, measured, proposals, rubric)


def run(
    url_or_file: str,
    out_dir: Path,
    *,
    settings: Settings | None = None,
    source: VideoSource | None = None,
    client=None,
    speech_model=None,
    progress: ProgressCallback | None = None,
    fake_analysis_path: Path | None = None,
    stem: str = "report",
) -> RunResult:
    settings = settings or Settings()
    source = source or LocalFile()
    rubric = load_rubric("v0")
    out_dir = out_dir.expanduser().resolve()
    _emit(progress, "fetching", 0.0)
    fetched = source.fetch(url_or_file)
    _emit(progress, "fetching", 1.0)
    with tempfile.TemporaryDirectory(prefix="reelscan-") as tmp:
        work = Path(tmp)
        _emit(progress, "extracting", 0.0)
        extracted = extract(fetched.video_path, rubric, work / "frames", settings.max_duration_s)
        _emit(progress, "extracting", 1.0)
        _emit(progress, "transcribing", 0.0)
        transcript = transcribe(
            fetched.video_path,
            extracted.analyzed_s,
            work / "audio",
            extracted.info.has_audio,
            model=speech_model,
        )
        _emit(progress, "transcribing", 1.0)
        measured = measure(
            fetched,
            extracted.info.duration_s,
            extracted.analyzed_s,
            extracted.cuts_s,
            transcript,
            rubric["drop_risk"]["silence_gap_s"],
        )
        proposals = propose_risk_zones(measured, rubric)
        _emit(progress, "analyzing", 0.0)
        if fake_analysis_path is not None:
            judged = _fake_analysis(
                fake_analysis_path,
                extracted.frames,
                measured,
                transcript,
                fetched,
                rubric,
                proposals,
            )
        else:
            real_client = client if client is not None else make_client(settings)
            try:
                judged = analyze(
                    real_client,
                    settings.analysis_model,
                    extracted.frames,
                    measured,
                    transcript,
                    fetched,
                    rubric,
                    proposals,
                )
            except AnalysisError:
                judged = analyze(
                    real_client,
                    settings.analysis_model,
                    extracted.frames,
                    measured,
                    transcript,
                    fetched,
                    rubric,
                    proposals,
                )
        _emit(progress, "analyzing", 1.0)
        report = _make_report(fetched, extracted, measured, judged, rubric, transcript)
        _emit(progress, "rendering", 0.0)
        json_path, html_path = write_report_bundle(
            report, _frame_map(extracted.frames), out_dir, settings, stem=stem
        )
        _emit(progress, "rendering", 1.0)
    return RunResult(
        report=report,
        json_path=json_path,
        html_path=html_path,
        video_path=fetched.video_path,
    )
