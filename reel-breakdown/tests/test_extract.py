import json
import subprocess

import pytest

from reelscan.pipeline.extract import (
    detect_cuts,
    extract,
    merge_cuts,
    plan_frames,
    probe,
    shots,
)
from tests.conftest import FIXTURE_CUTS_S, FIXTURE_DURATION_S


def _image_size(path):
    out = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    stream = json.loads(out.stdout)["streams"][0]
    return stream["width"], stream["height"]


@pytest.fixture(scope="module")
def extracted(fixture_video, rubric, tmp_path_factory):
    return extract(fixture_video, rubric, tmp_path_factory.mktemp("frames"), max_duration_s=180)


def test_probe_reads_fixture(fixture_video):
    info = probe(fixture_video)
    assert info.duration_s == pytest.approx(FIXTURE_DURATION_S, abs=0.1)
    assert (info.width, info.height) == (360, 640)
    assert info.fps == pytest.approx(30)
    assert info.has_audio


def test_cut_detection_finds_every_known_cut_and_nothing_else(fixture_video, rubric):
    cfg = rubric["extract"]
    cuts = detect_cuts(
        fixture_video, cfg["scene_threshold"], cfg["cut_merge_s"], FIXTURE_DURATION_S
    )
    assert len(cuts) == len(FIXTURE_CUTS_S), cuts
    for found, known in zip(cuts, FIXTURE_CUTS_S, strict=True):
        assert found == pytest.approx(known, abs=0.2)


def test_merge_cuts_drops_cuts_closer_than_gap():
    assert merge_cuts([1.0, 1.2, 1.39, 1.5, 3.0], 0.4) == [1.0, 1.5, 3.0]
    assert merge_cuts([], 0.4) == []


def test_shots_cover_runtime():
    assert shots([2.0, 5.0], 8.0) == [(0.0, 2.0), (2.0, 5.0), (5.0, 8.0)]
    assert shots([], 4.0) == [(0.0, 4.0)]


def test_shot_frames_capped_at_30_and_sampled_evenly():
    cuts = [round(0.5 * i, 2) for i in range(1, 120)]
    specs = plan_frames(60.0, cuts, 30, [0.0, 0.5, 1.0, 1.5, 2.0, 2.5], 30, [5.0, 2.5])
    shot = [s for s in specs if s.kind == "shot"]
    assert len(shot) == 30
    assert shot[0].t == pytest.approx(0.25)
    assert shot[-1].t == pytest.approx(59.75)
    assert [s.t for s in shot] == sorted(s.t for s in shot)


def test_hook_frames_at_half_second_steps(extracted):
    hook = [f for f in extracted.frames if f.kind == "hook"]
    assert [f.t for f in hook] == [0.0, 0.5, 1.0, 1.5, 2.0, 2.5]
    assert all(f.path.is_file() for f in hook)


def test_one_shot_frame_per_shot(extracted):
    shot = [f for f in extracted.frames if f.kind == "shot"]
    assert len(shot) == len(FIXTURE_CUTS_S) + 1
    assert all(f.path.is_file() for f in shot)


def test_three_ending_frames_exist(extracted):
    end = [f for f in extracted.frames if f.kind == "end"]
    assert len(end) == 3
    assert end[0].t == pytest.approx(FIXTURE_DURATION_S - 5.0, abs=0.1)
    assert end[1].t == pytest.approx(FIXTURE_DURATION_S - 2.5, abs=0.1)
    assert end[2].t == pytest.approx(FIXTURE_DURATION_S, abs=0.1)
    assert all(f.path.is_file() for f in end)


def test_frames_resized_to_768_long_edge(extracted):
    assert _image_size(extracted.frames[0].path) == (432, 768)


def test_analysis_stops_at_max_duration(fixture_video, rubric, tmp_path):
    short = extract(fixture_video, rubric, tmp_path, max_duration_s=5.0)
    assert short.analyzed_s == 5.0
    assert short.cuts_s == pytest.approx([2.0, 3.5], abs=0.2)
    assert max(f.t for f in short.frames) < 5.0
