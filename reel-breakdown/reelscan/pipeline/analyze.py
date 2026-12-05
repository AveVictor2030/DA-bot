"""Step 4: one Claude call for the judged block (SPEC § 6, RUBRIC_V0).

The output models below are what the model fills in. They carry no numeric bounds because
structured outputs do not enforce them; code clamps and validates in `normalize`.
"""

import base64
import json
from pathlib import Path
from string import Template
from typing import Any, Protocol

import yaml
from pydantic import BaseModel, ValidationError

from reelscan.config import RUBRIC_DIR, Settings
from reelscan.formatters import measured_for_prompt
from reelscan.models import (
    Body,
    BodyPart,
    Check,
    Ending,
    FetchedPost,
    FrameNote,
    Hook,
    KeyFrame,
    Measured,
    NextTest,
    Pacing,
    Pin,
    RiskProposal,
    RiskZone,
    Score,
    Transcript,
    Verdict,
)
from reelscan.pipeline.extract import Frame
from reelscan.pipeline.features import type_share

MAX_TOKENS = 16000


class AnalysisError(Exception):
    pass


class OutScore(BaseModel):
    factor: str
    score: int
    why: str


class OutNote(BaseModel):
    image: str
    note: str


class OutHook(BaseModel):
    type: str
    read: str
    notes: list[OutNote]
    face_s: float | None
    first_word_s: float | None
    first_text_s: float | None
    first_cut_s: float | None


class OutPart(BaseModel):
    start_s: float
    end_s: float
    type: str
    what: str
    keeps: str
    image: str


class OutBody(BaseModel):
    read: str
    parts: list[OutPart]


class OutRisk(BaseModel):
    start_s: float
    end_s: float
    why: str


class OutPacing(BaseModel):
    cuts_s: list[float]
    cuts_per_10s: float | None
    longest_shot_s: float | None
    text_cards_s: list[float]
    risk_zones: list[OutRisk]


class OutCheck(BaseModel):
    name: str
    present: bool
    evidence: str


class OutEnding(BaseModel):
    type: str
    cta_start_s: float | None
    read: str
    notes: list[OutNote]
    checks: list[OutCheck]


class OutPin(BaseModel):
    x_pct: float
    y_pct: float
    title: str
    note: str


class OutKeyFrame(BaseModel):
    image: str
    pins: list[OutPin]


class OutTest(BaseModel):
    title: str
    why: str


class AnalysisOutput(BaseModel):
    headline: str
    drivers: list[str]
    scores: list[OutScore]
    is_ad: bool
    hook: OutHook
    body: OutBody
    pacing: OutPacing
    ending: OutEnding
    key_frame: OutKeyFrame
    tests: list[OutTest]


class Judged(BaseModel):
    verdict: Verdict
    hook: Hook
    body: Body
    pacing: Pacing
    ending: Ending
    key_frame: KeyFrame
    tests: list[NextTest]


class MessagesAPI(Protocol):
    def parse(self, **kwargs: Any) -> Any: ...


class ClaudeClient(Protocol):
    messages: MessagesAPI


def make_client(settings: Settings) -> ClaudeClient:
    import anthropic

    return anthropic.Anthropic(api_key=settings.anthropic_api_key)


def _bullets(items: list[str]) -> str:
    return "\n".join(f"- {item}" for item in items)


def system_prompt(rubric: dict[str, Any], rubric_dir: Path = RUBRIC_DIR) -> str:
    text = (rubric_dir / f"{rubric['version']}_prompt.md").read_text(encoding="utf-8")
    return Template(text).substitute(
        factors=_bullets(rubric["factors"]),
        hook_types=", ".join(f"`{t}`" for t in rubric["hook_types"]),
        body_part_types=", ".join(f"`{t}`" for t in rubric["body_part_types"]),
        ending_types=", ".join(f"`{t}`" for t in rubric["ending_types"]),
        ending_checks="\n".join(f"{i}. {c}" for i, c in enumerate(rubric["ending_checks"], 1)),
        benchmarks=yaml.safe_dump(rubric["benchmarks"], sort_keys=False).strip(),
    )


def _transcript_text(transcript: Transcript) -> str:
    if not transcript.segments:
        return "No speech detected."
    return "\n".join(f"{s.start_s:.2f}–{s.end_s:.2f} s: {s.text}" for s in transcript.segments)


def _repeated_hook_frames(frames: list[Frame]) -> list[str]:
    hook = [f for f in frames if f.kind == "hook"]
    return [b.id for a, b in zip(hook, hook[1:], strict=False) if b.t == a.t]


def user_content(
    frames: list[Frame],
    measured: Measured,
    transcript: Transcript,
    post: FetchedPost,
    proposals: list[RiskProposal],
) -> list[dict[str, Any]]:
    lines = [
        f"Caption: {post.caption or '(none)'}",
        f"Account: {post.account or '(unknown)'}",
        f"Video duration: {measured.duration_s:.2f} s. Analyzed: {measured.analyzed_s:.2f} s.",
    ]
    if measured.analyzed_s < measured.duration_s:
        lines.append(f"Analysis stops at {measured.analyzed_s:.2f} s; the video is longer.")
    repeated = _repeated_hook_frames(frames)
    if repeated:
        lines.append(
            "The clip is shorter than the hook window, so these hook frames repeat the frame "
            f"before them: {', '.join(repeated)}. Do not describe a change that is not there."
        )
    lines += [
        "",
        "Measured (copy these exactly; do not re-estimate):",
        json.dumps(measured_for_prompt(measured), indent=2),
        "vs_median_pct is a fraction: 2.0 means three times the account median, -0.5 means half.",
        "",
        "Transcript:",
        _transcript_text(transcript),
        "",
        "Proposed drop-risk zones (from code rules):",
        "\n".join(f"- {z.start_s:.2f}–{z.end_s:.2f} s: {z.rule}" for z in proposals) or "- none",
        "",
        "Frame ids: hook "
        + ", ".join(f.id for f in frames if f.kind == "hook")
        + "; shots "
        + ", ".join(f.id for f in frames if f.kind == "shot")
        + "; ending "
        + ", ".join(f.id for f in frames if f.kind == "end")
        + ".",
        "Frames follow. Each image is preceded by its index, id and timestamp.",
    ]
    content: list[dict[str, Any]] = [{"type": "text", "text": "\n".join(lines)}]
    for i, frame in enumerate(frames):
        content.append(
            {
                "type": "text",
                "text": f"Frame {i} · id {frame.id} · {frame.kind} · t={frame.t:.2f} s",
            }
        )
        content.append(
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/jpeg",
                    "data": base64.b64encode(frame.path.read_bytes()).decode("ascii"),
                },
            }
        )
    return content


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _trim_words(text: str, max_words: int) -> str:
    """Cut at the word limit with no ellipsis mid-word."""
    words = text.split()
    if len(words) <= max_words:
        return " ".join(words)
    return " ".join(words[:max_words])


def _time(value: float | None, end: float) -> float | None:
    return None if value is None else round(_clamp(value, 0.0, end), 3)


def _notes(notes: list[OutNote], frames: list[Frame], what: str) -> list[FrameNote]:
    by_id = {n.image: n.note for n in notes}
    missing = [f.id for f in frames if f.id not in by_id]
    if missing:
        raise AnalysisError(f"{what} notes missing for frames {', '.join(missing)}")
    return [FrameNote(t=f.t, note=by_id[f.id], image=f.id) for f in frames]


def _one_of(value: str, allowed: list[str], what: str) -> str:
    lookup = {a.lower(): a for a in allowed}
    if value.strip().lower() not in lookup:
        raise AnalysisError(f"{what} {value!r} is not one of the rubric options")
    return lookup[value.strip().lower()]


def _parts(out: OutBody, frames: list[Frame], end: float, types: list[str]) -> list[BodyPart]:
    shots = [f for f in frames if f.kind == "shot"] or frames
    ids = {f.id for f in frames}
    parts: list[BodyPart] = []
    for raw in sorted(out.parts, key=lambda p: p.start_s):
        start = parts[-1].end_s if parts else _clamp(raw.start_s, 0.0, end)
        stop = _clamp(raw.end_s, 0.0, end)
        if stop <= start:
            raise AnalysisError(f"body part {raw.start_s}–{raw.end_s} s is empty or overlaps")
        image = raw.image
        if image not in ids:
            middle = (start + stop) / 2
            image = min(shots, key=lambda f: abs(f.t - middle)).id
        parts.append(
            BodyPart(
                start_s=round(start, 3),
                end_s=round(stop, 3),
                type=_one_of(raw.type, types, "body part type"),
                what=_trim_words(raw.what, 12),
                keeps=_trim_words(raw.keeps, 10),
                image=image,
            )
        )
    while len(parts) > 5:
        spans = [part.end_s - part.start_s for part in parts]
        idx = spans.index(min(spans))
        left = max(0, idx - 1)
        right = min(len(parts) - 1, idx + 1)
        pick = (
            right
            if idx == 0
            else left
            if idx == len(parts) - 1
            else (left if spans[left] <= spans[right] else right)
        )
        a, b = sorted((idx, pick))
        merged = BodyPart(
            start_s=parts[a].start_s,
            end_s=parts[b].end_s,
            type=parts[a].type,
            what=parts[a].what,
            keeps=parts[a].keeps,
            image=parts[a].image,
        )
        parts[a : b + 1] = [merged]
    return parts


def _risk_zones(out: list[OutRisk], proposals: list[RiskProposal], end: float) -> list[RiskZone]:
    zones = []
    for raw in out:
        start, stop = _clamp(raw.start_s, 0.0, end), _clamp(raw.end_s, 0.0, end)
        if stop <= start:
            continue
        if any(start < p.end_s and p.start_s < stop for p in proposals):
            zones.append(
                RiskZone(
                    start_s=round(start, 3),
                    end_s=round(stop, 3),
                    why=_trim_words(raw.why, 12),
                )
            )
    return zones


def normalize(
    out: AnalysisOutput,
    frames: list[Frame],
    measured: Measured,
    proposals: list[RiskProposal],
    rubric: dict[str, Any],
) -> Judged:
    end = measured.analyzed_s
    by_factor = {s.factor.strip().lower(): s for s in out.scores}
    missing = [f for f in rubric["factors"] if f.lower() not in by_factor]
    if missing:
        raise AnalysisError(f"scores missing for {', '.join(missing)}")
    scores = [
        Score(
            factor=f,
            score=int(_clamp(by_factor[f.lower()].score, 1, 10)),
            why=_trim_words(by_factor[f.lower()].why, 8),
        )
        for f in rubric["factors"]
    ]
    by_check = {c.name.strip().lower(): c for c in out.ending.checks}
    missing = [c for c in rubric["ending_checks"] if c.lower() not in by_check]
    if missing:
        raise AnalysisError(f"ending checks missing: {', '.join(missing)}")
    frame_by_id = {f.id: f for f in frames}
    key = frame_by_id.get(out.key_frame.image)
    if key is None:
        raise AnalysisError(f"key frame {out.key_frame.image!r} is not one of the frames")
    parts = _parts(out.body, frames, end, rubric["body_part_types"])
    drivers = out.drivers[:3]
    tests = out.tests[:3]
    pins = out.key_frame.pins[:4]
    if len(pins) < 3:
        raise AnalysisError("key frame needs at least 3 pins")
    headline = _trim_words(out.headline, 12)
    hook_frames = _notes(out.hook.notes, [f for f in frames if f.kind == "hook"], "hook")
    hook_frames = [
        FrameNote(t=f.t, note=_trim_words(f.note, 10), image=f.image) for f in hook_frames
    ]
    end_frames = _notes(out.ending.notes, [f for f in frames if f.kind == "end"], "ending")
    end_frames = [FrameNote(t=f.t, note=_trim_words(f.note, 10), image=f.image) for f in end_frames]
    try:
        return Judged(
            verdict=Verdict(headline=headline, drivers=drivers, scores=scores, is_ad=out.is_ad),
            hook=Hook(
                type=_one_of(out.hook.type, rubric["hook_types"], "hook type"),
                read=_trim_words(out.hook.read, 20),
                frames=hook_frames,
                face_s=_time(out.hook.face_s, end),
                first_word_s=measured.first_word_s,
                first_text_s=_time(out.hook.first_text_s, end),
                first_cut_s=measured.first_cut_s,
            ),
            body=Body(
                read=_trim_words(out.body.read, 20),
                parts=parts,
                type_share=type_share(parts),
            ),
            pacing=Pacing(
                cuts_s=measured.cuts_s,
                cuts_per_10s=measured.cuts_per_10s,
                longest_shot_s=measured.longest_shot_s,
                text_cards_s=sorted(
                    t for t in (_time(v, end) for v in out.pacing.text_cards_s) if t is not None
                ),
                risk_zones=_risk_zones(out.pacing.risk_zones, proposals, end),
            ),
            ending=Ending(
                type=_one_of(out.ending.type, rubric["ending_types"], "ending type"),
                cta_start_s=_time(out.ending.cta_start_s, end),
                read=_trim_words(out.ending.read, 20),
                frames=end_frames,
                checks=[
                    Check(
                        name=c,
                        present=by_check[c.lower()].present,
                        evidence=(
                            ""
                            if not by_check[c.lower()].present
                            else _trim_words(by_check[c.lower()].evidence, 8)
                        ),
                    )
                    for c in rubric["ending_checks"]
                ],
            ),
            key_frame=KeyFrame(
                t=key.t,
                image=key.id,
                pins=[
                    Pin(
                        x_pct=_clamp(p.x_pct, 0, 100),
                        y_pct=_clamp(p.y_pct, 0, 100),
                        title=_trim_words(p.title, 4),
                        note=_trim_words(p.note, 12),
                    )
                    for p in pins
                ],
            ),
            tests=[
                NextTest(title=_trim_words(t.title, 8), why=_trim_words(t.why, 12)) for t in tests
            ],
        )
    except ValidationError as exc:
        raise AnalysisError(f"model output does not fit the report: {exc}") from exc


def _content_text(response: Any) -> str:
    parts: list[str] = []
    for block in getattr(response, "content", []) or []:
        text = getattr(block, "text", None)
        if text:
            parts.append(text)
    return "\n".join(parts).strip()


def _parse_json_object(text: str) -> dict[str, Any]:
    raw = text.strip()
    if raw.startswith("```"):
        lines = raw.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        raw = "\n".join(lines).strip()
    start = raw.find("{")
    end = raw.rfind("}")
    if start < 0 or end <= start:
        raise AnalysisError("the model returned no JSON object")
    try:
        data = json.loads(raw[start : end + 1])
    except json.JSONDecodeError as exc:
        raise AnalysisError("the model returned invalid JSON") from exc
    if not isinstance(data, dict):
        raise AnalysisError("the model returned JSON that was not an object")
    return data


def _analyze_via_json(
    client: ClaudeClient,
    model: str,
    frames: list[Frame],
    measured: Measured,
    transcript: Transcript,
    post: FetchedPost,
    rubric: dict[str, Any],
    proposals: list[RiskProposal],
) -> Judged:
    """Primary analysis path: JSON reply, then Pydantic validate + normalize."""
    create = getattr(client.messages, "create", None)
    if create is None:
        raise AnalysisError("structured outputs unavailable and JSON fallback is not supported")
    schema = AnalysisOutput.model_json_schema()
    content = list(user_content(frames, measured, transcript, post, proposals))
    content.append(
        {
            "type": "text",
            "text": (
                "Return one JSON object only (no markdown) that matches this schema:\n"
                + json.dumps(schema, indent=2)
            ),
        }
    )
    try:
        response = create(
            model=model,
            max_tokens=MAX_TOKENS,
            system=system_prompt(rubric),
            messages=[{"role": "user", "content": content}],
        )
    except Exception as exc:
        raise AnalysisError(f"analysis request failed: {exc}") from exc
    if getattr(response, "stop_reason", None) == "refusal":
        raise AnalysisError("the model refused to analyze this video")
    if getattr(response, "stop_reason", None) == "max_tokens":
        raise AnalysisError(f"the analysis hit the {MAX_TOKENS}-token limit before finishing")
    try:
        parsed = AnalysisOutput.model_validate(_parse_json_object(_content_text(response)))
    except ValidationError as exc:
        raise AnalysisError("model output did not match the schema (truncated or refused)") from exc
    return normalize(parsed, frames, measured, proposals, rubric)


def analyze(
    client: ClaudeClient,
    model: str,
    frames: list[Frame],
    measured: Measured,
    transcript: Transcript,
    post: FetchedPost,
    rubric: dict[str, Any],
    proposals: list[RiskProposal],
) -> Judged:
    # JSON path is primary: AnalysisOutput is too large for Anthropic structured-output
    # grammar compilation ("compiled grammar is too large").
    return _analyze_via_json(client, model, frames, measured, transcript, post, rubric, proposals)
