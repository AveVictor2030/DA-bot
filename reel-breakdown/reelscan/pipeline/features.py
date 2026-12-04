"""Step 3: the measured block (SPEC § 6). Deterministic; no model involved."""

from statistics import median

from reelscan.models import BodyPart, FetchedPost, Measured, TranscriptSegment
from reelscan.pipeline.extract import shots


def cuts_per_10s(cuts_s: list[float], analyzed_s: float) -> float | None:
    if analyzed_s <= 0:
        return None
    return round(len(cuts_s) / analyzed_s * 10, 2)


def longest_shot_s(cuts_s: list[float], analyzed_s: float) -> float | None:
    if analyzed_s <= 0:
        return None
    return round(max(b - a for a, b in shots(cuts_s, analyzed_s)), 3)


def first_cut_s(cuts_s: list[float]) -> float | None:
    return min(cuts_s) if cuts_s else None


def engagement_rate(views: int | None, likes: int | None, comments: int | None) -> float | None:
    if views is None or likes is None or comments is None or views <= 0:
        return None
    return round((likes + comments) / views, 4)


def account_median_views(recent_views: list[int]) -> float | None:
    return float(median(recent_views)) if recent_views else None


def vs_median_pct(views: int | None, recent_views: list[int]) -> float | None:
    base = account_median_views(recent_views)
    if views is None or base is None or base <= 0:
        return None
    return round(views / base - 1, 4)


def first_word_s(transcript: list[TranscriptSegment]) -> float | None:
    spoken = [seg.start_s for seg in transcript if seg.text.strip()]
    return round(min(spoken), 3) if spoken else None


def words_per_second(transcript: list[TranscriptSegment], analyzed_s: float) -> float | None:
    if not transcript or analyzed_s <= 0:
        return None
    words = sum(len(seg.text.split()) for seg in transcript)
    return round(words / analyzed_s, 2)


def silence_gaps_s(
    transcript: list[TranscriptSegment], analyzed_s: float, min_gap_s: float
) -> list[tuple[float, float]]:
    if not transcript:
        return []
    gaps: list[tuple[float, float]] = []
    cursor = 0.0
    for seg in sorted(transcript, key=lambda s: s.start_s):
        if seg.start_s - cursor > min_gap_s:
            gaps.append((round(cursor, 3), round(seg.start_s, 3)))
        cursor = max(cursor, seg.end_s)
    if analyzed_s - cursor > min_gap_s:
        gaps.append((round(cursor, 3), round(analyzed_s, 3)))
    return gaps


def type_share(parts: list[BodyPart]) -> dict[str, float]:
    lengths: dict[str, float] = {}
    for part in parts:
        lengths[part.type] = lengths.get(part.type, 0.0) + max(0.0, part.end_s - part.start_s)
    total = sum(lengths.values())
    if total <= 0:
        return {}
    return {name: round(length / total, 3) for name, length in lengths.items()}


def measure(
    post: FetchedPost,
    duration_s: float,
    analyzed_s: float,
    cuts_s: list[float],
    transcript: list[TranscriptSegment],
    silence_gap_s: float,
) -> Measured:
    return Measured(
        duration_s=round(duration_s, 3),
        analyzed_s=round(analyzed_s, 3),
        cuts_s=cuts_s,
        cuts_per_10s=cuts_per_10s(cuts_s, analyzed_s),
        longest_shot_s=longest_shot_s(cuts_s, analyzed_s),
        first_cut_s=first_cut_s(cuts_s),
        first_word_s=first_word_s(transcript),
        words_per_second=words_per_second(transcript, analyzed_s),
        silence_gaps_s=silence_gaps_s(transcript, analyzed_s, silence_gap_s),
        views=post.views,
        likes=post.likes,
        comments=post.comments,
        engagement_rate=engagement_rate(post.views, post.likes, post.comments),
        account_median_views=account_median_views(post.account_recent_views),
        vs_median_pct=vs_median_pct(post.views, post.account_recent_views),
    )
