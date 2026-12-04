"""A stand-in Claude client for `reelscan analyze --fake-claude`: no network, no key.

It reads the frame lines and durations from the real request, so the whole pipeline runs
unchanged. Every judged text says it is placeholder output.
"""

import re
from types import SimpleNamespace
from typing import Any

from reelscan.pipeline.analyze import AnalysisOutput

PLACEHOLDER = "Placeholder from the fake client; no model was called."
_FRAME = re.compile(r"^Frame \d+ · id (\S+) · (\w+) · t=([\d.]+) s$")
_ANALYZED = re.compile(r"Analyzed: ([\d.]+) s\.")
_PROPOSAL = re.compile(r"^- ([\d.]+)–([\d.]+) s: ")


class _Messages:
    def __init__(self, rubric: dict[str, Any]):
        self.rubric = rubric

    def parse(self, **kwargs: Any) -> Any:
        texts = [b["text"] for b in kwargs["messages"][0]["content"] if b["type"] == "text"]
        intro = texts[0]
        frames = [m.groups() for m in (_FRAME.match(t) for t in texts[1:]) if m]
        match = _ANALYZED.search(intro)
        if match is None:
            raise ValueError("request has no analyzed duration")
        output = self._output(frames, float(match.group(1)), intro)
        return SimpleNamespace(stop_reason="end_turn", parsed_output=output, usage=None)

    def _output(self, frames: list[tuple[str, str, str]], end: float, intro: str) -> Any:
        r = self.rubric
        ids = {kind: [i for i, k, _ in frames if k == kind] for kind in ("hook", "shot", "end")}
        shots = [(i, float(t)) for i, k, t in frames if k == "shot"]
        start = min(3.0, end / 4)
        bounds = [start + (end - start) * n / 3 for n in range(4)]
        types = r["body_part_types"]

        def nearest(t: float) -> str:
            return min(shots, key=lambda s: abs(s[1] - t))[0]

        zones = [
            {"start_s": float(a), "end_s": float(b), "why": PLACEHOLDER}
            for a, b in (m.groups() for m in map(_PROPOSAL.match, intro.splitlines()) if m)
        ]
        note = lambda i: {"image": i, "note": PLACEHOLDER}  # noqa: E731
        return AnalysisOutput.model_validate(
            {
                "headline": "Fake analysis: this report was built without calling Claude",
                "drivers": [PLACEHOLDER] * 3,
                "scores": [{"factor": f, "score": 5, "why": PLACEHOLDER} for f in r["factors"]],
                "is_ad": False,
                "hook": {
                    "type": r["hook_types"][0],
                    "read": PLACEHOLDER,
                    "notes": [note(i) for i in ids["hook"]],
                    "face_s": None,
                    "first_word_s": None,
                    "first_text_s": None,
                    "first_cut_s": None,
                },
                "body": {
                    "read": PLACEHOLDER,
                    "parts": [
                        {
                            "start_s": a,
                            "end_s": b,
                            "type": types[n % len(types)],
                            "what": PLACEHOLDER,
                            "keeps": PLACEHOLDER,
                            "image": nearest((a + b) / 2),
                        }
                        for n, (a, b) in enumerate(zip(bounds, bounds[1:], strict=False))
                    ],
                },
                "pacing": {
                    "cuts_s": [],
                    "cuts_per_10s": None,
                    "longest_shot_s": None,
                    "text_cards_s": [],
                    "risk_zones": zones,
                },
                "ending": {
                    "type": r["ending_types"][-1],
                    "cta_start_s": None,
                    "read": PLACEHOLDER,
                    "notes": [note(i) for i in ids["end"]],
                    "checks": [
                        {"name": c, "present": False, "evidence": PLACEHOLDER}
                        for c in r["ending_checks"]
                    ],
                },
                "key_frame": {
                    "image": ids["shot"][0],
                    "pins": [
                        {"x_pct": x, "y_pct": y, "title": f"Pin {n}", "note": PLACEHOLDER}
                        for n, (x, y) in enumerate([(25, 25), (75, 25), (25, 75), (75, 75)], 1)
                    ],
                },
                "tests": [{"title": f"Test {n}", "why": PLACEHOLDER} for n in (1, 2, 3)],
            }
        )


class FakeClaude:
    def __init__(self, rubric: dict[str, Any]):
        self.messages = _Messages(rubric)
