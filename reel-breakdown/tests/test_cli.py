import json

from reelscan.cli import main
from tests.helpers import fake_analysis_payload


def test_cli_analyze_and_render(monkeypatch, fixture_video, rubric, tmp_path):
    fake = tmp_path / "fake-analysis.json"
    fake.write_text(json.dumps(fake_analysis_payload(rubric)), encoding="utf-8")

    def fake_run(url_or_file, out_dir, **kwargs):
        from reelscan.config import Settings
        from reelscan.pipeline.run import run
        from tests.test_run import EmptySpeech

        return run(
            url_or_file,
            out_dir,
            settings=Settings(_env_file=None),
            speech_model=EmptySpeech(),
            fake_analysis_path=fake,
        )

    monkeypatch.setattr("reelscan.cli.run", fake_run)
    out_dir = tmp_path / "out"
    assert main(["analyze", str(fixture_video), "--out", str(out_dir)]) == 0
    report_json = out_dir / "report.json"
    report_html = out_dir / "report.html"
    assert report_json.is_file() and report_html.is_file()
    rerender = tmp_path / "rerender.html"
    assert main(["render", str(report_json), "--out", str(rerender)]) == 0
    assert rerender.is_file()
    assert "Key frame and next tests" in rerender.read_text(encoding="utf-8")
