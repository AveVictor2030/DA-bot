import subprocess
from pathlib import Path

import pytest

from reelscan.config import load_rubric
from reelscan.pipeline.extract import extract

SEGMENTS = [
    ("color=c=red", 2.0),
    ("testsrc", 1.5),
    ("color=c=blue", 2.5),
    ("color=c=white", 3.0),
    ("testsrc2", 3.0),
]
FIXTURE_CUTS_S = [2.0, 3.5, 6.0, 9.0]
FIXTURE_DURATION_S = 12.0
SIZE = "360x640"
FPS = 30


def _has_filter(name: str) -> bool:
    out = subprocess.run(
        ["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True, check=True
    ).stdout
    return any(line.split()[1:2] == [name] for line in out.splitlines() if line.strip())


@pytest.fixture(scope="session")
def rubric():
    return load_rubric("v0")


@pytest.fixture(scope="session")
def fixture_video(tmp_path_factory) -> Path:
    """Hard cuts at FIXTURE_CUTS_S, a sine track and, where ffmpeg has it, a drawtext overlay."""
    out = tmp_path_factory.mktemp("video") / "fixture.mp4"
    args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    for source, seconds in SEGMENTS:
        sep = ":" if "=" in source else "="
        args += ["-f", "lavfi", "-i", f"{source}{sep}s={SIZE}:r={FPS}:d={seconds}"]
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
        str(out),
    ]
    subprocess.run(args, check=True)
    return out


@pytest.fixture(scope="session")
def extracted(fixture_video, rubric, tmp_path_factory):
    return extract(fixture_video, rubric, tmp_path_factory.mktemp("frames"), max_duration_s=180)
