from pathlib import Path

import pytest

from reelscan.config import load_rubric
from reelscan.pipeline.extract import extract
from tests.fixture_video import make_fixture_video


@pytest.fixture(scope="session")
def rubric():
    return load_rubric("v0")


@pytest.fixture(scope="session")
def fixture_video(tmp_path_factory) -> Path:
    return make_fixture_video(tmp_path_factory.mktemp("video") / "fixture.mp4")


@pytest.fixture(scope="session")
def extracted(fixture_video, rubric, tmp_path_factory):
    return extract(fixture_video, rubric, tmp_path_factory.mktemp("frames"), max_duration_s=180)
