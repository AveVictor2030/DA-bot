import pytest
from pydantic import ValidationError

from reelscan.config import Settings, load_rubric
from reelscan.models import Report
from reelscan.providers.base import FetchError, VideoSource
from reelscan.providers.localfile import LocalFile


def _frames(prefix, n):
    return [{"t": float(i), "note": "", "image": f"{prefix}_{i}"} for i in range(n)]


def report_dict():
    return {
        "rubric_version": "v0",
        "post": {
            "url": "https://www.instagram.com/reel/abc/",
            "duration_s": 12.0,
            "analyzed_s": 12.0,
        },
        "metrics": {},
        "verdict": {
            "headline": "",
            "drivers": ["", "", ""],
            "scores": [{"factor": f"F{i}", "score": 5, "why": ""} for i in range(8)],
            "is_ad": False,
        },
        "hook": {"type": "question", "read": "", "frames": _frames("hook", 6)},
        "body": {
            "read": "",
            "parts": [
                {
                    "start_s": 3 + i,
                    "end_s": 4 + i,
                    "type": "Demo",
                    "what": "",
                    "keeps": "",
                    "image": f"shot_{i}",
                }
                for i in range(3)
            ],
            "type_share": {"Demo": 1.0},
        },
        "pacing": {"cuts_s": [], "text_cards_s": [], "risk_zones": []},
        "ending": {
            "type": "abrupt",
            "read": "",
            "frames": _frames("end", 3),
            "checks": [{"name": f"C{i}", "present": False, "evidence": ""} for i in range(6)],
        },
        "key_frame": {
            "t": 4.0,
            "image": "shot_1",
            "pins": [{"x_pct": 50, "y_pct": 50, "title": "", "note": ""} for _ in range(4)],
        },
        "tests": [{"title": "", "why": ""} for _ in range(3)],
        "transcript": [],
    }


def test_report_contract_accepts_full_shape_with_nulls():
    report = Report.model_validate(report_dict())
    assert report.metrics.views is None
    assert report.hook.first_word_s is None
    assert report.pacing.cuts_per_10s is None


@pytest.mark.parametrize(
    "path, bad",
    [
        (("hook", "frames"), _frames("hook", 5)),
        (("ending", "frames"), _frames("end", 4)),
        (("verdict", "drivers"), ["", ""]),
        (("tests",), [{"title": "", "why": ""}] * 2),
    ],
)
def test_report_contract_enforces_counts(path, bad):
    data = report_dict()
    target = data
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = bad
    with pytest.raises(ValidationError):
        Report.model_validate(data)


def test_scores_and_pins_are_bounded():
    data = report_dict()
    data["verdict"]["scores"][0]["score"] = 11
    with pytest.raises(ValidationError):
        Report.model_validate(data)
    data = report_dict()
    data["key_frame"]["pins"][0]["x_pct"] = 120
    with pytest.raises(ValidationError):
        Report.model_validate(data)


def test_local_file_provider(tmp_path):
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"\x00")
    source = LocalFile()
    assert isinstance(source, VideoSource)
    post = source.fetch(str(video))
    assert post.video_path == video
    assert (post.views, post.likes, post.comments) == (None, None, None)
    assert post.account_recent_views == []
    with pytest.raises(FetchError):
        source.fetch(str(tmp_path / "missing.mp4"))


def test_rubric_and_settings_defaults(monkeypatch):
    rubric = load_rubric("v0")
    assert rubric["extract"]["scene_threshold"] == 0.30
    assert len(rubric["factors"]) == 8
    assert len(rubric["ending_checks"]) == 6
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    settings = Settings(_env_file=None)
    assert settings.anthropic_api_key is None
    assert settings.max_duration_s == 180
    assert settings.cta_text == "Book a call"
