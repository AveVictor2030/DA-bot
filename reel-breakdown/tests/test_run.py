import json
from types import SimpleNamespace

from reelscan.config import Settings
from reelscan.models import Transcript
from reelscan.pipeline.run import run
from reelscan.providers.localfile import LocalFile
from tests.helpers import fake_analysis_payload
from tests.test_analyze import FakeClaude


class EmptySpeech:
    def transcribe(self, audio, **kwargs):
        return iter([]), SimpleNamespace(language="en")


def test_run_writes_report_json_and_html_with_fake_analysis(fixture_video, rubric, tmp_path):
    fake = tmp_path / "fake-analysis.json"
    fake.write_text(json.dumps(fake_analysis_payload(rubric)), encoding="utf-8")
    progress = []
    result = run(
        str(fixture_video),
        tmp_path / "out",
        settings=Settings(_env_file=None),
        source=LocalFile(),
        speech_model=EmptySpeech(),
        fake_analysis_path=fake,
        progress=lambda stage, value: progress.append((stage, value)),
    )
    assert result.json_path.is_file()
    assert result.html_path.is_file()
    assert [stage for stage, value in progress if value == 1.0] == [
        "fetching",
        "extracting",
        "transcribing",
        "analyzing",
        "rendering",
    ]


def test_run_retries_analysis_once_on_analysis_error(monkeypatch, fixture_video, rubric, tmp_path):
    fake_client = FakeClaude(output=None)
    calls = {"count": 0}

    def fake_analyze(*args, **kwargs):
        calls["count"] += 1
        if calls["count"] == 1:
            from reelscan.pipeline.analyze import AnalysisError

            raise AnalysisError("try again")
        from reelscan.models import FetchedPost
        from reelscan.pipeline.analyze import AnalysisOutput, normalize
        from reelscan.pipeline.features import measure, propose_risk_zones

        fetched = FetchedPost(video_path=fixture_video, source_url=str(fixture_video))
        measured = measure(fetched, 12.0, 12.0, [2.0, 3.5, 6.0, 9.0], Transcript(), 2.5)
        proposals = propose_risk_zones(measured, rubric)
        return normalize(
            AnalysisOutput.model_validate(fake_analysis_payload(rubric)),
            args[2],
            measured,
            proposals,
            rubric,
        )

    monkeypatch.setattr("reelscan.pipeline.run.analyze", fake_analyze)
    result = run(
        str(fixture_video),
        tmp_path / "out",
        settings=Settings(_env_file=None),
        source=LocalFile(),
        client=fake_client,
        speech_model=EmptySpeech(),
    )
    assert result.html_path.is_file()
    assert calls["count"] == 2
