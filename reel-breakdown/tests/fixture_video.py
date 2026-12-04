"""The synthetic fixture video (SPEC § 9). Run `python -m tests.fixture_video tests/fixture.mp4`
to write one by hand."""

import subprocess
import sys
from pathlib import Path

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


def make_fixture_video(out: Path) -> Path:
    """Hard cuts at FIXTURE_CUTS_S, a sine track and, where ffmpeg has it, a drawtext overlay."""
    out.parent.mkdir(parents=True, exist_ok=True)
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


if __name__ == "__main__":
    print(make_fixture_video(Path(sys.argv[1] if len(sys.argv) > 1 else "tests/fixture.mp4")))
