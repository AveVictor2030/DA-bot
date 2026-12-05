#!/usr/bin/env python3
"""Build a short fixture.mp4 and matching fake-analysis.json for Docker CI."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from reelscan.config import load_rubric  # noqa: E402
from reelscan.pipeline.extract import extract  # noqa: E402
from tests.conftest import FIXTURE_DURATION_S, SEGMENTS, SIZE, _has_filter  # noqa: E402
from tests.helpers import fake_analysis_payload  # noqa: E402


def make_video(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    for source, seconds in SEGMENTS:
        sep = ":" if "=" in source else "="
        args += ["-f", "lavfi", "-i", f"{source}{sep}s={SIZE}:r=30:d={seconds}"]
    args += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={FIXTURE_DURATION_S}"]
    chain = "".join(f"[{i}:v]" for i in range(len(SEGMENTS)))
    chain += f"concat=n={len(SEGMENTS)}:v=1:a=0"
    if _has_filter("drawtext"):
        chain += ",drawtext=text='REEL TEST':fontsize=36:fontcolor=black:x=20:y=40"
    args += [
        "-filter_complex",
        f"{chain}[v]",
        "-map",
        "[v]",
        "-map",
        f"{len(SEGMENTS)}:a",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        str(path),
    ]
    subprocess.run(args, check=True)
    return path


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/reelscan-ci")
    out.mkdir(parents=True, exist_ok=True)
    video = make_video(out / "fixture.mp4")
    rubric = load_rubric("v0")
    extracted = extract(video, rubric, out / "frames", max_duration_s=180)
    payload = fake_analysis_payload(rubric)
    # Align notes to the extracted frame ids (output_dict already does for hook/end).
    (out / "fake-analysis.json").write_text(json.dumps(payload), encoding="utf-8")
    print(video)
    print(out / "fake-analysis.json")
    print(f"frames={len(extracted.frames)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
