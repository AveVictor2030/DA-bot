from pathlib import Path

import pytest

from reelscan.models import BodyPart, FetchedPost, TranscriptSegment
from reelscan.pipeline import features as f


def test_cuts_per_10s():
    assert f.cuts_per_10s([2.0, 3.5, 6.0, 9.0], 12.0) == 3.33
    assert f.cuts_per_10s([], 12.0) == 0.0
    assert f.cuts_per_10s([1.0], 0.0) is None


def test_longest_shot_s():
    assert f.longest_shot_s([2.0, 3.5, 6.0, 9.0], 12.0) == 3.0
    assert f.longest_shot_s([], 7.5) == 7.5
    assert f.longest_shot_s([], 0.0) is None


def test_first_cut_s():
    assert f.first_cut_s([3.5, 2.0]) == 2.0
    assert f.first_cut_s([]) is None


def test_engagement_rate():
    assert f.engagement_rate(10_000, 450, 50) == 0.05
    assert f.engagement_rate(None, 450, 50) is None
    assert f.engagement_rate(10_000, None, 50) is None
    assert f.engagement_rate(10_000, 450, None) is None
    assert f.engagement_rate(0, 0, 0) is None


def test_vs_median_pct():
    assert f.vs_median_pct(30_000, [10_000, 20_000, 5_000]) == 2.0
    assert f.vs_median_pct(5_000, [10_000, 10_000]) == -0.5
    assert f.vs_median_pct(None, [10_000]) is None
    assert f.vs_median_pct(30_000, []) is None
    assert f.vs_median_pct(30_000, [0, 0]) is None


def test_transcript_fields_accept_empty_transcript():
    assert f.first_word_s([]) is None
    assert f.words_per_second([], 12.0) is None
    assert f.silence_gaps_s([], 12.0, 2.5) == []


def test_transcript_fields_with_speech():
    transcript = [
        TranscriptSegment(start_s=0.8, end_s=2.0, text="this is the hook"),
        TranscriptSegment(start_s=5.5, end_s=6.5, text="and then"),
    ]
    assert f.first_word_s(transcript) == 0.8
    assert f.words_per_second(transcript, 12.0) == 0.5
    assert f.silence_gaps_s(transcript, 12.0, 2.5) == [(2.0, 5.5), (6.5, 12.0)]


def test_type_share_from_part_boundaries():
    parts = [
        BodyPart(start_s=3, end_s=7, type="Demo", what="", keeps="", image="shot_1"),
        BodyPart(start_s=7, end_s=9, type="Proof", what="", keeps="", image="shot_2"),
        BodyPart(start_s=9, end_s=13, type="Demo", what="", keeps="", image="shot_3"),
    ]
    assert f.type_share(parts) == {"Demo": 0.8, "Proof": 0.2}
    assert f.type_share([]) == {}


def test_measure_with_local_file_leaves_metrics_null():
    post = FetchedPost(video_path=Path("x.mp4"), source_url="x.mp4")
    m = f.measure(post, 12.0, 12.0, [2.0, 3.5, 6.0, 9.0], [], 2.5)
    assert m.cuts_per_10s == 3.33
    assert m.longest_shot_s == 3.0
    assert m.first_cut_s == 2.0
    assert m.first_word_s is None
    assert m.engagement_rate is None
    assert m.account_median_views is None
    assert m.vs_median_pct is None


def test_measure_with_public_metrics():
    post = FetchedPost(
        video_path=Path("x.mp4"),
        source_url="https://www.instagram.com/reel/abc/",
        views=20_000,
        likes=900,
        comments=100,
        account_recent_views=[8_000, 10_000, 12_000],
    )
    m = f.measure(post, 30.0, 30.0, [], [], 2.5)
    assert m.engagement_rate == 0.05
    assert m.account_median_views == 10_000
    assert m.vs_median_pct == pytest.approx(1.0)
