from types import SimpleNamespace

import pytest

from reelscan.config import Settings
from reelscan.fake_claude import FakeClaude
from reelscan.models import Report
from reelscan.pipeline.analyze import AnalysisError
from reelscan.pipeline.run import STAGES, run
from reelscan.providers.localfile import LocalFile
from reelscan.report.render import report_frame_ids
from tests.test_transcribe import FakeWhisper


class FlakyClaude:
    """Refuses the first `failures` calls, then answers like the fake client."""

    def __init__(self, rubric, failures):
        self.inner = FakeClaude(rubric)
        self.failures = failures
        self.calls = 0
        self.messages = self

    def parse(self, **kwargs):
        self.calls += 1
        if self.calls <= self.failures:
            return SimpleNamespace(stop_reason="refusal", parsed_output=None, usage=None)
        return self.inner.messages.parse(**kwargs)


def _run(fixture_video, out, rubric, client, progress=None):
    return run(
        str(fixture_video),
        out,
        provider=LocalFile(),
        client=client,
        settings=Settings(_env_file=None),
        rubric=rubric,
        speech=FakeWhisper([]),
        progress=progress or (lambda stage: None),
    )


def test_run_writes_json_html_and_frames_and_reports_progress(fixture_video, rubric, tmp_path):
    stages = []
    result = _run(fixture_video, tmp_path, rubric, FakeClaude(rubric), stages.append)
    assert stages == list(STAGES)
    report = Report.model_validate_json(result.json_path.read_text(encoding="utf-8"))
    assert report.post.duration_s == pytest.approx(12.0, abs=0.1)
    assert report.pacing.cuts_s == result.report.pacing.cuts_s
    assert report.transcript == []
    assert report.metrics.views is None
    frames = sorted(p.stem for p in (tmp_path / "frames").iterdir())
    assert frames == sorted(report_frame_ids(report))
    html = result.html_path.read_text(encoding="utf-8")
    assert html.count('<section class="slide"') == 6
    assert result.analysis_attempts == 1
    assert result.input_tokens is None


def test_analysis_is_retried_once(fixture_video, rubric, tmp_path):
    client = FlakyClaude(rubric, failures=1)
    result = _run(fixture_video, tmp_path, rubric, client)
    assert client.calls == 2
    assert result.analysis_attempts == 2


def test_second_analysis_failure_fails_the_job(fixture_video, rubric, tmp_path):
    client = FlakyClaude(rubric, failures=2)
    with pytest.raises(AnalysisError, match="refused"):
        _run(fixture_video, tmp_path, rubric, client)
    assert client.calls == 2
    assert not (tmp_path / "report.json").exists()
