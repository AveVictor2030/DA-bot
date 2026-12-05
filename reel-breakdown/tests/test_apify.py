"""Unit tests for Apify Instagram fetch with recorded (sanitised) responses."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from reelscan.config import Settings
from reelscan.providers.apify import (
    ApifyInstagram,
    map_post_item,
    map_profile_views,
    normalize_instagram_url,
)
from reelscan.providers.base import FetchError

FIXTURES = Path(__file__).parent / "fixtures" / "apify"


def _load(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class FakeDataset:
    def __init__(self, items):
        self._items = items

    def iterate_items(self):
        yield from self._items


class FakeApifyClient:
    """Stand-in for apify_client.ApifyClient — no network."""

    def __init__(self, responses: list[list[dict]], *, errors: dict[int, Exception] | None = None):
        self._responses = list(responses)
        self._errors = errors or {}
        self.calls: list[tuple[str, dict]] = []
        self._datasets: dict[str, list[dict]] = {}
        self._n = 0

    def actor(self, actor_id: str):
        return _FakeActor(self, actor_id)

    def dataset(self, dataset_id: str):
        return FakeDataset(self._datasets[dataset_id])


class _FakeActor:
    def __init__(self, client: FakeApifyClient, actor_id: str):
        self._client = client
        self.actor_id = actor_id

    def call(self, run_input=None, **kwargs):
        idx = self._client._n
        self._client._n += 1
        self._client.calls.append((self.actor_id, run_input or {}, kwargs))
        if idx in self._client._errors:
            raise self._client._errors[idx]
        items = self._client._responses[idx] if idx < len(self._client._responses) else []
        dataset_id = f"ds-{idx}"
        self._client._datasets[dataset_id] = items
        return {"defaultDatasetId": dataset_id}


def _copy_fixture(url: str, dest: Path, fixture_video: Path) -> None:
    dest.write_bytes(fixture_video.read_bytes())


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (
            "https://www.instagram.com/p/Df9zO_lAJ6P/?avpt=abc&utm=1",
            "https://www.instagram.com/p/Df9zO_lAJ6P/",
        ),
        (
            "https://instagram.com/reel/AbCdEfGhIjK",
            "https://www.instagram.com/reel/AbCdEfGhIjK/",
        ),
        (
            "https://www.instagram.com/reels/AbCdEfGhIjK/?igsh=xyz",
            "https://www.instagram.com/reel/AbCdEfGhIjK/",
        ),
        (
            "http://www.instagram.com/tv/ZzYyXxWwVvU/",
            "https://www.instagram.com/tv/ZzYyXxWwVvU/",
        ),
    ],
)
def test_normalize_instagram_url(raw, expected):
    assert normalize_instagram_url(raw) == expected


def test_normalize_rejects_non_instagram():
    with pytest.raises(FetchError):
        normalize_instagram_url("https://example.com/reel/abc")


def test_map_post_item_fields():
    mapped = map_post_item(_load("post_success.json"))
    assert mapped["video_url"].endswith("demo.mp4")
    assert mapped["account"] == "demo_creator"
    assert mapped["views"] == 12500
    assert mapped["likes"] == 840
    assert mapped["comments"] == 42
    assert mapped["is_video"] is True


def test_map_profile_views_skips_images():
    items = _load("profile_posts.json")
    assert map_profile_views(items) == [1000, 2000, 3000]


def test_fetch_success(fixture_video, tmp_path):
    client = FakeApifyClient(
        [
            [_load("post_success.json")],
            _load("profile_posts.json"),
        ]
    )
    settings = Settings(
        _env_file=None,
        apify_token="test-token",
        data_dir=tmp_path / "data",
    )
    source = ApifyInstagram(
        settings,
        client=client,
        download=lambda url, dest: _copy_fixture(url, dest, fixture_video),
        download_dir=tmp_path / "dl",
    )
    post = source.fetch("https://www.instagram.com/p/Df9zO_lAJ6P/?avpt=1")
    assert post.video_path.is_file()
    assert post.source_url == "https://www.instagram.com/p/Df9zO_lAJ6P/"
    assert post.account == "demo_creator"
    assert post.views == 12500
    assert post.likes == 840
    assert post.comments == 42
    assert post.account_recent_views == [1000, 2000, 3000]
    assert len(client.calls) == 2
    assert client.calls[0][1]["directUrls"] == ["https://www.instagram.com/p/Df9zO_lAJ6P/"]


def test_fetch_no_video(fixture_video, tmp_path):
    client = FakeApifyClient([[_load("post_image_only.json")]])
    settings = Settings(_env_file=None, apify_token="test-token", data_dir=tmp_path / "data")
    source = ApifyInstagram(
        settings,
        client=client,
        download=lambda url, dest: _copy_fixture(url, dest, fixture_video),
        download_dir=tmp_path / "dl",
    )
    with pytest.raises(FetchError, match="no downloadable video"):
        source.fetch("https://www.instagram.com/p/ImageOnly123/")


def test_fetch_baseline_failure_still_returns_post(fixture_video, tmp_path):
    client = FakeApifyClient(
        [[_load("post_success.json")]],
        errors={1: RuntimeError("profile actor down")},
    )
    settings = Settings(_env_file=None, apify_token="test-token", data_dir=tmp_path / "data")
    source = ApifyInstagram(
        settings,
        client=client,
        download=lambda url, dest: _copy_fixture(url, dest, fixture_video),
        download_dir=tmp_path / "dl",
    )
    post = source.fetch("https://www.instagram.com/reel/Df9zO_lAJ6P/")
    assert post.video_path.is_file()
    assert post.account_recent_views == []
    assert len(client.calls) == 2


def test_fetch_missing_token(tmp_path):
    settings = Settings(_env_file=None, apify_token=None, data_dir=tmp_path / "data")
    source = ApifyInstagram(settings, download_dir=tmp_path / "dl")
    with pytest.raises(FetchError, match="could not download"):
        source.fetch("https://www.instagram.com/reel/Df9zO_lAJ6P/")
