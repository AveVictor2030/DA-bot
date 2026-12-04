"""Step 1: ffprobe metadata, cut detection and frame grabs (SPEC § 6)."""

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

FrameKind = Literal["hook", "shot", "end"]

_PTS = re.compile(r"pts_time:\s*([0-9.]+)")


class ExtractError(Exception):
    pass


@dataclass(frozen=True)
class VideoInfo:
    duration_s: float
    width: int
    height: int
    fps: float
    has_audio: bool


@dataclass(frozen=True)
class FrameSpec:
    id: str
    t: float
    kind: FrameKind


@dataclass(frozen=True)
class Frame:
    id: str
    t: float
    kind: FrameKind
    path: Path


@dataclass(frozen=True)
class Extracted:
    info: VideoInfo
    analyzed_s: float
    cuts_s: list[float]
    frames: list[Frame]


def run_tool(args: list[str]) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(args, capture_output=True, text=True, check=True)
    except FileNotFoundError as exc:
        raise ExtractError(f"{args[0]} is not installed") from exc
    except subprocess.CalledProcessError as exc:
        raise ExtractError(f"{args[0]} failed: {exc.stderr.strip()[-500:]}") from exc


def _rate(text: str) -> float:
    num, _, den = text.partition("/")
    try:
        value = float(num) / float(den or 1)
    except (ValueError, ZeroDivisionError):
        return 0.0
    return value


def probe(path: Path) -> VideoInfo:
    out = run_tool(
        [
            "ffprobe",
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(path),
        ]
    )
    data = json.loads(out.stdout)
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video is None:
        raise ExtractError("file has no video stream")
    duration = float(data.get("format", {}).get("duration") or video.get("duration") or 0)
    if duration <= 0:
        raise ExtractError("could not read video duration")
    return VideoInfo(
        duration_s=duration,
        width=int(video.get("width") or 0),
        height=int(video.get("height") or 0),
        fps=_rate(video.get("avg_frame_rate") or video.get("r_frame_rate") or "0"),
        has_audio=any(s.get("codec_type") == "audio" for s in streams),
    )


def merge_cuts(cuts: list[float], min_gap_s: float) -> list[float]:
    """Keep the first cut of any run of cuts closer together than min_gap_s."""
    merged: list[float] = []
    for t in sorted(cuts):
        if merged and t - merged[-1] < min_gap_s:
            continue
        merged.append(t)
    return merged


def detect_cuts(path: Path, threshold: float, merge_s: float, until_s: float) -> list[float]:
    out = run_tool(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-t",
            f"{until_s:.3f}",
            "-i",
            str(path),
            "-an",
            "-filter:v",
            f"select='gt(scene,{threshold})',showinfo",
            "-f",
            "null",
            "-",
        ]
    )
    raw = [float(m) for m in _PTS.findall(out.stderr)]
    return [round(t, 3) for t in merge_cuts([t for t in raw if 0 < t < until_s], merge_s)]


def shots(cuts: list[float], duration_s: float) -> list[tuple[float, float]]:
    edges = [0.0, *[c for c in cuts if 0 < c < duration_s], duration_s]
    return [(a, b) for a, b in zip(edges, edges[1:], strict=False) if b > a]


def _even_sample(items: list[Any], cap: int) -> list[Any]:
    if len(items) <= cap:
        return items
    if cap == 1:
        return [items[0]]
    step = (len(items) - 1) / (cap - 1)
    return [items[round(i * step)] for i in range(cap)]


def plan_frames(
    analyzed_s: float,
    cuts: list[float],
    fps: float,
    hook_times_s: list[float],
    shot_cap: int,
    ending_offsets_s: list[float],
) -> list[FrameSpec]:
    last = max(0.0, analyzed_s - (1.0 / fps if fps > 0 else 0.1))
    specs = [
        FrameSpec(f"hook_{i}", round(min(t, last), 3), "hook") for i, t in enumerate(hook_times_s)
    ]
    mids = [round((a + b) / 2, 3) for a, b in shots(cuts, analyzed_s)]
    specs += [FrameSpec(f"shot_{i}", t, "shot") for i, t in enumerate(_even_sample(mids, shot_cap))]
    ending = [round(max(0.0, analyzed_s - off), 3) for off in ending_offsets_s] + [round(last, 3)]
    specs += [FrameSpec(f"end_{i}", t, "end") for i, t in enumerate(ending)]
    return specs


def _scale(long_edge: int) -> str:
    return f"scale='if(gte(iw,ih),{long_edge},-2)':'if(gte(iw,ih),-2,{long_edge})'"


def grab_frame(path: Path, t: float, out: Path, long_edge: int) -> Path:
    run_tool(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-ss",
            f"{t:.3f}",
            "-i",
            str(path),
            "-frames:v",
            "1",
            "-vf",
            _scale(long_edge),
            "-q:v",
            "3",
            str(out),
        ]
    )
    if not out.is_file() or out.stat().st_size == 0:
        raise ExtractError(f"no frame at {t:.3f}s")
    return out


def grab_last_frame(path: Path, until_s: float, out: Path, long_edge: int) -> Path:
    """Decode the last second before until_s and keep the final image it produces."""
    start = max(0.0, until_s - 1.0)
    run_tool(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-ss",
            f"{start:.3f}",
            "-i",
            str(path),
            "-t",
            f"{until_s - start:.3f}",
            "-vf",
            _scale(long_edge),
            "-update",
            "1",
            "-q:v",
            "3",
            str(out),
        ]
    )
    if not out.is_file() or out.stat().st_size == 0:
        raise ExtractError(f"no final frame before {until_s:.3f}s")
    return out


def extract(path: Path, rubric: dict[str, Any], out_dir: Path, max_duration_s: float) -> Extracted:
    cfg = rubric["extract"]
    info = probe(path)
    analyzed = min(info.duration_s, max_duration_s)
    cuts = detect_cuts(path, cfg["scene_threshold"], cfg["cut_merge_s"], analyzed)
    specs = plan_frames(
        analyzed,
        cuts,
        info.fps,
        cfg["hook_frame_times_s"],
        cfg["shot_frame_cap"],
        cfg["ending_offsets_s"],
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    long_edge = cfg["frame_long_edge_px"]
    final = specs[-1]
    frames = [
        Frame(s.id, s.t, s.kind, grab_frame(path, s.t, out_dir / f"{s.id}.jpg", long_edge))
        for s in specs[:-1]
    ]
    final_path = grab_last_frame(path, analyzed, out_dir / f"{final.id}.jpg", long_edge)
    frames.append(Frame(final.id, final.t, final.kind, final_path))
    return Extracted(info=info, analyzed_s=round(analyzed, 3), cuts_s=cuts, frames=frames)
