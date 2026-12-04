import pytest

from reelscan import cli
from reelscan.models import Report
from reelscan.pipeline import transcribe
from tests.test_transcribe import FakeWhisper


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    """No .env, no key, and no whisper download."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(transcribe, "load_whisper", lambda size="small": FakeWhisper([]))


def test_analyze_with_fake_claude_writes_report_json_and_html(fixture_video, tmp_path, capsys):
    out = tmp_path / "out"
    assert cli.main(["analyze", str(fixture_video), "--out", str(out), "--fake-claude"]) == 0
    report = Report.model_validate_json((out / "report.json").read_text(encoding="utf-8"))
    assert report.verdict.headline.startswith("Fake analysis")
    html = (out / "report.html").read_text(encoding="utf-8")
    assert html.count('<section class="slide"') == 6
    printed = capsys.readouterr()
    assert "wrote" in printed.out and "wall time" in printed.out
    assert "analyzing…" in printed.err

    (out / "report.html").unlink()
    assert cli.main(["render", str(out / "report.json")]) == 0
    assert (out / "report.html").read_text(encoding="utf-8") == html


def test_url_is_rejected_until_the_instagram_provider_exists(capsys):
    assert cli.main(["analyze", "https://www.instagram.com/reel/abc/", "--fake-claude"]) == 2
    assert "Pass a local video file" in capsys.readouterr().err


def test_missing_key_without_fake_flag(fixture_video, capsys):
    assert cli.main(["analyze", str(fixture_video)]) == 2
    assert "ANTHROPIC_API_KEY is not set" in capsys.readouterr().err


def test_missing_file_fails_cleanly(tmp_path, capsys):
    assert cli.main(["analyze", str(tmp_path / "nope.mp4"), "--fake-claude"]) == 1
    assert "no video file" in capsys.readouterr().err


def test_render_without_report(tmp_path, capsys):
    assert cli.main(["render", str(tmp_path / "report.json")]) == 1
    assert "no report" in capsys.readouterr().err
