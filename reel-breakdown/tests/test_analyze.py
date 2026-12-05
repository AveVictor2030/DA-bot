import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from reelscan.config import Settings
from reelscan.models import FetchedPost, Transcript
from reelscan.pipeline.analyze import (
    MAX_TOKENS,
    AnalysisError,
    AnalysisOutput,
    analyze,
    system_prompt,
    user_content,
)
from reelscan.pipeline.features import measure, propose_risk_zones

POST = FetchedPost(video_path=Path("fixture.mp4"), source_url="fixture.mp4", caption="Try it")


class FakeMessages:
    def __init__(self, output=None, stop_reason="end_turn", error=None, raw_text=None):
        self.output = output
        self.stop_reason = stop_reason
        self.error = error
        self.raw_text = raw_text
        self.calls = []

    def parse(self, **kwargs):
        self.calls.append(("parse", kwargs))
        if self.error is not None:
            raise self.error
        return SimpleNamespace(stop_reason=self.stop_reason, parsed_output=self.output)

    def create(self, **kwargs):
        self.calls.append(("create", kwargs))
        if self.error is not None:
            raise self.error
        if self.raw_text is not None:
            text = self.raw_text
        elif self.output is not None:
            payload = (
                self.output.model_dump(mode="json")
                if hasattr(self.output, "model_dump")
                else self.output
            )
            text = json.dumps(payload)
        else:
            text = "{}"
        return SimpleNamespace(
            stop_reason=self.stop_reason,
            content=[SimpleNamespace(text=text)],
            usage=SimpleNamespace(input_tokens=1, output_tokens=1),
        )


class FakeClaude:
    def __init__(self, **kwargs):
        self.messages = FakeMessages(**kwargs)


@pytest.fixture
def measured(extracted):
    return measure(
        POST, extracted.info.duration_s, extracted.analyzed_s, extracted.cuts_s, Transcript(), 2.5
    )


@pytest.fixture
def proposals(measured, rubric):
    return propose_risk_zones(measured, rubric)


def output_dict(rubric):
    note = lambda frame_id: {"image": frame_id, "note": f"note for {frame_id}"}  # noqa: E731
    return {
        "headline": "The red open works; the ending has no ask.",
        "drivers": ["Likely the cut at 2.0 s", "Likely the color change", "Likely the length"],
        "scores": [{"factor": f, "score": 6, "why": "reason"} for f in rubric["factors"]],
        "is_ad": False,
        "hook": {
            "type": "visual surprise",
            "read": "A red frame, then a test pattern at 2.0 s.",
            "notes": [note(f"hook_{i}") for i in range(6)],
            "face_s": None,
            "first_word_s": None,
            "first_text_s": 0.0,
            "first_cut_s": 2.0,
        },
        "body": {
            "read": "Mostly demo.",
            "parts": [
                {
                    "start_s": 3.0,
                    "end_s": 6.0,
                    "type": "Demo",
                    "what": "w",
                    "keeps": "k",
                    "image": "shot_2",
                },
                {
                    "start_s": 6.0,
                    "end_s": 9.0,
                    "type": "Proof",
                    "what": "w",
                    "keeps": "k",
                    "image": "shot_3",
                },
                {
                    "start_s": 9.0,
                    "end_s": 12.0,
                    "type": "Demo",
                    "what": "w",
                    "keeps": "k",
                    "image": "shot_4",
                },
            ],
        },
        "pacing": {
            "cuts_s": [2.0, 3.5, 6.0, 9.0],
            "cuts_per_10s": 3.33,
            "longest_shot_s": 3.0,
            "text_cards_s": [3.5],
            "risk_zones": [{"start_s": 0.0, "end_s": 3.0, "why": "No speech; only color."}],
        },
        "ending": {
            "type": "abrupt",
            "cta_start_s": None,
            "read": "It stops.",
            "notes": [note(f"end_{i}") for i in range(3)],
            "checks": [
                {"name": c, "present": False, "evidence": "Not shown."}
                for c in rubric["ending_checks"]
            ],
        },
        "key_frame": {
            "image": "shot_1",
            "pins": [
                {"x_pct": 10 * i, "y_pct": 20, "title": f"Pin {i}", "note": "n"} for i in range(4)
            ],
        },
        "tests": [{"title": f"Test {i}", "why": "w"} for i in range(3)],
    }


def run(rubric, extracted, measured, proposals, data=None, **fake):
    output = AnalysisOutput.model_validate(data or output_dict(rubric))
    client = FakeClaude(output=output, **fake)
    judged = analyze(
        client,
        Settings(_env_file=None).analysis_model,
        extracted.frames,
        measured,
        Transcript(),
        POST,
        rubric,
        proposals,
    )
    create_calls = [c for c in client.messages.calls if c[0] == "create"]
    assert create_calls, "expected messages.create to be the primary path"
    return judged, create_calls[0][1]


def test_analyze_returns_a_valid_judged_block(rubric, extracted, measured, proposals):
    judged, _ = run(rubric, extracted, measured, proposals)
    assert [s.factor for s in judged.verdict.scores] == rubric["factors"]
    assert len(judged.verdict.drivers) == 3 and judged.verdict.is_ad is False
    assert [f.t for f in judged.hook.frames] == [0.0, 0.5, 1.0, 1.5, 2.0, 2.5]
    assert all(f.note for f in judged.hook.frames)
    parts = judged.body.parts
    assert 3 <= len(parts) <= 7
    assert all(p.type in rubric["body_part_types"] for p in parts)
    assert all(a.end_s == b.start_s for a, b in zip(parts, parts[1:], strict=False))
    assert parts[0].start_s >= 0 and parts[-1].end_s <= measured.analyzed_s
    assert judged.ending.type == "abrupt"
    assert [c.name for c in judged.ending.checks] == rubric["ending_checks"]
    assert len(judged.ending.frames) == 3
    assert 3 <= len(judged.key_frame.pins) <= 4
    assert judged.key_frame.t == next(f.t for f in extracted.frames if f.id == "shot_1")
    assert len(judged.tests) == 3


def test_type_share_is_computed_from_part_boundaries(rubric, extracted, measured, proposals):
    judged, _ = run(rubric, extracted, measured, proposals)
    share = judged.body.type_share
    assert share == {
        "Demo": pytest.approx(2 / 3, abs=0.001),
        "Proof": pytest.approx(1 / 3, abs=0.001),
    }
    assert sum(share.values()) == 1.0


def test_wrong_measured_numbers_are_replaced(rubric, extracted, measured, proposals):
    data = output_dict(rubric)
    data["hook"].update(first_word_s=0.2, first_cut_s=99.0)
    data["pacing"].update(cuts_s=[1.0], cuts_per_10s=50.0, longest_shot_s=0.1)
    judged, _ = run(rubric, extracted, measured, proposals, data)
    assert judged.hook.first_word_s is None
    assert judged.hook.first_cut_s == measured.first_cut_s
    assert judged.pacing.cuts_s == measured.cuts_s
    assert judged.pacing.cuts_per_10s == measured.cuts_per_10s
    assert judged.pacing.longest_shot_s == measured.longest_shot_s


def test_scores_and_pins_are_clamped(rubric, extracted, measured, proposals):
    data = output_dict(rubric)
    data["scores"][0]["score"] = 14
    data["scores"][1]["score"] = -3
    data["key_frame"]["pins"][0].update(x_pct=130, y_pct=-5)
    judged, _ = run(rubric, extracted, measured, proposals, data)
    assert [s.score for s in judged.verdict.scores[:2]] == [10, 1]
    assert (judged.key_frame.pins[0].x_pct, judged.key_frame.pins[0].y_pct) == (100, 0)


def test_one_too_many_values_are_trimmed_or_merged(rubric, extracted, measured, proposals):
    data = output_dict(rubric)
    data["drivers"].append("Likely one more thing")
    data["tests"].append({"title": "extra", "why": "extra"})
    data["key_frame"]["pins"] += [
        {"x_pct": 70, "y_pct": 70, "title": "Pin 4b", "note": "n"},
        {"x_pct": 80, "y_pct": 80, "title": "Pin 5b", "note": "n"},
        {"x_pct": 90, "y_pct": 90, "title": "Pin 6b", "note": "n"},
    ]
    data["body"]["parts"] = [
        {
            "start_s": 3.0,
            "end_s": 4.0,
            "type": "Demo",
            "what": "w",
            "keeps": "k",
            "image": "shot_1",
        },
        {
            "start_s": 4.0,
            "end_s": 5.0,
            "type": "Demo",
            "what": "w",
            "keeps": "k",
            "image": "shot_1",
        },
        {
            "start_s": 5.0,
            "end_s": 6.0,
            "type": "Demo",
            "what": "w",
            "keeps": "k",
            "image": "shot_2",
        },
        {
            "start_s": 6.0,
            "end_s": 7.0,
            "type": "Proof",
            "what": "w",
            "keeps": "k",
            "image": "shot_2",
        },
        {
            "start_s": 7.0,
            "end_s": 8.0,
            "type": "Demo",
            "what": "w",
            "keeps": "k",
            "image": "shot_3",
        },
        {
            "start_s": 8.0,
            "end_s": 9.0,
            "type": "Demo",
            "what": "w",
            "keeps": "k",
            "image": "shot_3",
        },
        {
            "start_s": 9.0,
            "end_s": 10.0,
            "type": "Demo",
            "what": "w",
            "keeps": "k",
            "image": "shot_4",
        },
        {
            "start_s": 10.0,
            "end_s": 11.0,
            "type": "Demo",
            "what": "w",
            "keeps": "k",
            "image": "shot_4",
        },
    ]
    judged, _ = run(rubric, extracted, measured, proposals, data)
    assert len(judged.verdict.drivers) == 3
    assert len(judged.tests) == 3
    assert len(judged.key_frame.pins) == 4
    assert len(judged.body.parts) == 5


@pytest.mark.parametrize("stop_reason", ["refusal", "max_tokens"])
def test_refusal_and_max_tokens_fail_the_stage(rubric, extracted, measured, proposals, stop_reason):
    with pytest.raises(AnalysisError, match="refused|token limit"):
        run(rubric, extracted, measured, proposals, stop_reason=stop_reason)


def test_truncated_output_fails_the_stage(rubric, extracted, measured, proposals):
    client = FakeClaude(raw_text='{"headline": "cut off')
    with pytest.raises(AnalysisError, match="invalid JSON|did not match|no JSON"):
        analyze(
            client,
            "claude-opus-5-5",
            extracted.frames,
            measured,
            Transcript(),
            POST,
            rubric,
            proposals,
        )


def test_json_wrapped_in_code_fence(rubric, extracted, measured, proposals):
    payload = output_dict(rubric)
    fenced = "```json\n" + json.dumps(payload) + "\n```"
    client = FakeClaude(raw_text=fenced)
    judged = analyze(
        client,
        "claude-opus-5-5",
        extracted.frames,
        measured,
        Transcript(),
        POST,
        rubric,
        proposals,
    )
    assert judged.verdict.headline == payload["headline"]


def test_headline_trimmed_to_12_words(rubric, extracted, measured, proposals):
    data = output_dict(rubric)
    data["headline"] = " ".join(f"word{i}" for i in range(1, 20))
    judged, _ = run(rubric, extracted, measured, proposals, data)
    assert len(judged.verdict.headline.split()) == 12


def test_normalize_enforces_word_limits(rubric, extracted, measured, proposals):
    data = output_dict(rubric)
    long = " ".join(f"w{i}" for i in range(30))
    data["headline"] = long
    data["hook"]["read"] = long
    data["hook"]["notes"] = [{"image": f"hook_{i}", "note": long} for i in range(6)]
    data["body"]["read"] = long
    for part in data["body"]["parts"]:
        part["what"] = long
        part["keeps"] = long
    data["pacing"]["risk_zones"] = [{"start_s": 0.0, "end_s": 3.0, "why": long}]
    data["ending"]["read"] = long
    data["ending"]["notes"] = [{"image": f"end_{i}", "note": long} for i in range(3)]
    data["ending"]["checks"] = [
        {"name": c, "present": i == 0, "evidence": long}
        for i, c in enumerate(rubric["ending_checks"])
    ]
    data["scores"] = [{"factor": f, "score": 6, "why": long} for f in rubric["factors"]]
    data["key_frame"]["pins"] = [
        {"x_pct": 10 * i, "y_pct": 20, "title": long, "note": long} for i in range(5)
    ]
    data["tests"] = [{"title": long, "why": long} for _ in range(3)]
    judged, _ = run(rubric, extracted, measured, proposals, data)
    assert len(judged.verdict.headline.split()) == 12
    assert len(judged.hook.read.split()) == 20
    assert all(len(f.note.split()) == 10 for f in judged.hook.frames)
    assert len(judged.body.read.split()) == 20
    assert all(len(p.what.split()) == 12 for p in judged.body.parts)
    assert all(len(p.keeps.split()) == 10 for p in judged.body.parts)
    assert all(len(z.why.split()) == 12 for z in judged.pacing.risk_zones)
    assert len(judged.ending.read.split()) == 20
    assert all(len(f.note.split()) == 10 for f in judged.ending.frames)
    present = next(c for c in judged.ending.checks if c.present)
    missing = next(c for c in judged.ending.checks if not c.present)
    assert len(present.evidence.split()) == 8
    assert missing.evidence == ""
    assert all(len(s.why.split()) == 8 for s in judged.verdict.scores)
    assert len(judged.key_frame.pins) == 4
    assert all(len(p.title.split()) == 4 for p in judged.key_frame.pins)
    assert all(len(p.note.split()) == 12 for p in judged.key_frame.pins)
    assert all(len(t.title.split()) == 8 for t in judged.tests)
    assert all(len(t.why.split()) == 12 for t in judged.tests)


def test_request_shape(rubric, extracted, measured, proposals):
    _, call = run(rubric, extracted, measured, proposals)
    assert call["model"] == "claude-opus-5-5"
    assert call["max_tokens"] == MAX_TOKENS == 16000
    assert "output_format" not in call
    for forbidden in ("temperature", "tool_choice", "tools"):
        assert forbidden not in call
    assert [m["role"] for m in call["messages"]] == ["user"]
    content = call["messages"][0]["content"]
    images = [i for i, block in enumerate(content) if block["type"] == "image"]
    assert len(images) == len(extracted.frames)
    for n, (i, frame) in enumerate(zip(images, extracted.frames, strict=True)):
        assert content[i - 1]["text"] == (
            f"Frame {n} · id {frame.id} · {frame.kind} · t={frame.t:.2f} s"
        )
    intro = content[0]["text"]
    assert '"cuts_per_10s": 3.33' in intro
    assert "vs_median_pct is a fraction" in intro
    assert "No speech detected." in intro
    assert "0.00–3.00 s: no speech in the first 3 s" in intro
    assert content[-1]["type"] == "text"
    assert "Return one JSON object" in content[-1]["text"]


def test_system_prompt_fills_every_rubric_list(rubric):
    prompt = system_prompt(rubric)
    assert "$" not in prompt
    for name in rubric["factors"] + rubric["ending_checks"]:
        assert name in prompt
    for name in rubric["hook_types"] + rubric["body_part_types"] + rubric["ending_types"]:
        assert f"`{name}`" in prompt


def test_short_clip_tells_the_model_hook_frames_repeat(extracted, measured, proposals):
    hook = [f for f in extracted.frames if f.kind == "hook"]
    short = [replace(f, t=min(f.t, 1.0)) for f in hook]
    intro = user_content(short, measured, Transcript(), POST, proposals)[0]["text"]
    assert "hook frames repeat the frame before them: hook_3, hook_4, hook_5" in intro


def test_parts_are_made_contiguous_and_kept_inside_the_video(
    rubric, extracted, measured, proposals
):
    data = output_dict(rubric)
    data["body"]["parts"][1].update(start_s=5.5, image="not_a_frame")
    data["body"]["parts"][2].update(end_s=40.0)
    judged, _ = run(rubric, extracted, measured, proposals, data)
    parts = judged.body.parts
    assert parts[1].start_s == parts[0].end_s == 6.0
    assert parts[-1].end_s == measured.analyzed_s
    assert parts[1].image.startswith("shot_")


def test_invalid_answers_fail_with_a_clear_error(rubric, extracted, measured, proposals):
    cases = [
        ("body part type", lambda d: d["body"]["parts"][0].update(type="Montage")),
        ("hook notes missing", lambda d: d["hook"]["notes"].pop()),
        ("scores missing", lambda d: d["scores"].pop()),
        ("key frame", lambda d: d["key_frame"].update(image="nope")),
        (
            "at least 3 pins",
            lambda d: d["key_frame"].update(pins=d["key_frame"]["pins"][:2]),
        ),
    ]
    for match, mutate in cases:
        data = output_dict(rubric)
        mutate(data)
        with pytest.raises(AnalysisError, match=match):
            run(rubric, extracted, measured, proposals, data)


def test_risk_zones_must_come_from_proposals(rubric, extracted, measured, proposals):
    data = output_dict(rubric)
    data["pacing"]["risk_zones"].append({"start_s": 5.0, "end_s": 6.0, "why": "invented"})
    judged, _ = run(rubric, extracted, measured, proposals, data)
    assert [(z.start_s, z.end_s) for z in judged.pacing.risk_zones] == [(0.0, 3.0)]
