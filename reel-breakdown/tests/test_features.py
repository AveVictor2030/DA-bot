from pathlib import Path

import pytest

from reelscan.models import BodyPart, FetchedPost, Transcript, TranscriptSegment, TranscriptWord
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


def _words(*items):
    return [TranscriptWord(start_s=a, end_s=b, text=t) for a, b, t in items]


def test_transcript_fields_with_no_speech():
    assert f.first_word_s([]) is None
    assert f.words_per_second([], 12.0) == 0.0
    assert f.silence_gaps_s([], 12.0, 2.5) == []


def test_first_word_comes_from_word_timestamps_not_segment_start():
    transcript = Transcript(
        segments=[TranscriptSegment(start_s=0.0, end_s=2.0, text="this is the hook")],
        words=_words((0.9, 1.1, "this"), (1.1, 1.3, "is"), (1.3, 1.5, "the"), (1.5, 2.0, "hook")),
    )
    post = FetchedPost(video_path=Path("x.mp4"), source_url="x.mp4")
    assert f.measure(post, 12.0, 12.0, [], transcript, 2.5).first_word_s == 0.9


def test_words_per_second_and_silence_gaps():
    words = _words((0.8, 1.2, "this"), (1.2, 2.0, "hook"), (5.5, 6.0, "and"), (6.0, 6.5, "then"))
    assert f.words_per_second(words, 12.0) == 0.33
    assert f.silence_gaps_s(words, 12.0, 2.5) == [(2.0, 5.5), (6.5, 12.0)]


def test_type_share_from_part_boundaries():
    parts = [
        BodyPart(start_s=3, end_s=7, type="Demo", what="", keeps="", image="shot_1"),
        BodyPart(start_s=7, end_s=9, type="Proof", what="", keeps="", image="shot_2"),
        BodyPart(start_s=9, end_s=13, type="Demo", what="", keeps="", image="shot_3"),
    ]
    assert f.type_share(parts) == {"Demo": 0.8, "Proof": 0.2}
    thirds = [
        BodyPart(start_s=i, end_s=i + 1, type=t, what="", keeps="", image="shot_0")
        for i, t in enumerate(["Demo", "Proof", "Story"])
    ]
    assert sum(f.type_share(thirds).values()) == 1.0
    assert f.type_share([]) == {}


def test_measure_with_local_file_leaves_metrics_null():
    post = FetchedPost(video_path=Path("x.mp4"), source_url="x.mp4")
    m = f.measure(post, 12.0, 12.0, [2.0, 3.5, 6.0, 9.0], Transcript(), 2.5)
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
    m = f.measure(post, 30.0, 30.0, [], Transcript(), 2.5)
    assert m.engagement_rate == 0.05
    assert m.account_median_views == 10_000
    assert m.vs_median_pct == pytest.approx(1.0)


def _measured(**overrides):
    post = FetchedPost(video_path=Path("x.mp4"), source_url="x.mp4")
    base = f.measure(post, 12.0, 12.0, [2.0, 3.5, 6.0, 9.0], Transcript(), 2.5)
    return base.model_copy(update=overrides)


def test_risk_zone_proposals_follow_rubric_rules(rubric):
    zones = f.propose_risk_zones(_measured(), rubric)
    assert [(z.start_s, z.end_s) for z in zones] == [(0.0, 3.0)]

    spoken = _measured(first_word_s=0.5)
    assert f.propose_risk_zones(spoken, rubric) == []

    long_shot = _measured(first_word_s=0.5, cuts_s=[2.0], analyzed_s=14.0, duration_s=14.0)
    assert [(z.start_s, z.end_s) for z in f.propose_risk_zones(long_shot, rubric)] == [(2.0, 14.0)]

    silence = _measured(first_word_s=0.5, silence_gaps_s=[(4.0, 7.5)])
    assert [(z.start_s, z.end_s) for z in f.propose_risk_zones(silence, rubric)] == [(4.0, 7.5)]

    cuts = [round(i * 5.0, 1) for i in range(1, 24)]
    tail = _measured(first_word_s=0.5, cuts_s=cuts, analyzed_s=120.0, duration_s=120.0)
    assert [(z.start_s, z.end_s) for z in f.propose_risk_zones(tail, rubric)] == [(90.0, 120.0)]
