"""Step 3: the measured block (SPEC § 6). Deterministic; no model involved."""

from statistics import median
from typing import Any

from reelscan.models import (
    BodyPart,
    FetchedPost,
    Measured,
    RiskProposal,
    Transcript,
    TranscriptWord,
)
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


def first_word_s(words: list[TranscriptWord]) -> float | None:
    spoken = [w.start_s for w in words if w.text.strip()]
    return round(min(spoken), 3) if spoken else None


def words_per_second(words: list[TranscriptWord], analyzed_s: float) -> float | None:
    if analyzed_s <= 0:
        return None
    return round(sum(1 for w in words if w.text.strip()) / analyzed_s, 2)


def silence_gaps_s(
    words: list[TranscriptWord], analyzed_s: float, min_gap_s: float
) -> list[tuple[float, float]]:
    """Gaps longer than min_gap_s between spoken words. A video with no speech has none."""
    if not words:
        return []
    gaps: list[tuple[float, float]] = []
    cursor = 0.0
    for word in sorted(words, key=lambda w: w.start_s):
        if word.start_s - cursor > min_gap_s:
            gaps.append((round(cursor, 3), round(word.start_s, 3)))
        cursor = max(cursor, word.end_s)
    if analyzed_s - cursor > min_gap_s:
        gaps.append((round(cursor, 3), round(analyzed_s, 3)))
    return gaps


def type_share(parts: list[BodyPart]) -> dict[str, float]:
    """Share of body runtime per part type. Rounded to 3 places; the shares sum to exactly 1."""
    lengths: dict[str, float] = {}
    for part in parts:
        lengths[part.type] = lengths.get(part.type, 0.0) + max(0.0, part.end_s - part.start_s)
    total = sum(lengths.values())
    if total <= 0:
        return {}
    shares = {name: round(length / total, 3) for name, length in lengths.items()}
    largest = max(shares, key=lambda name: lengths[name])
    shares[largest] = round(1 - sum(v for k, v in shares.items() if k != largest), 3)
    return shares


def measure(
    post: FetchedPost,
    duration_s: float,
    analyzed_s: float,
    cuts_s: list[float],
    transcript: Transcript,
    silence_gap_s: float,
) -> Measured:
    return Measured(
        duration_s=round(duration_s, 3),
        analyzed_s=round(analyzed_s, 3),
        cuts_s=cuts_s,
        cuts_per_10s=cuts_per_10s(cuts_s, analyzed_s),
        longest_shot_s=longest_shot_s(cuts_s, analyzed_s),
        first_cut_s=first_cut_s(cuts_s),
        first_word_s=first_word_s(transcript.words),
        words_per_second=words_per_second(transcript.words, analyzed_s),
        silence_gaps_s=silence_gaps_s(transcript.words, analyzed_s, silence_gap_s),
        views=post.views,
        likes=post.likes,
        comments=post.comments,
        engagement_rate=engagement_rate(post.views, post.likes, post.comments),
        account_median_views=account_median_views(post.account_recent_views),
        vs_median_pct=vs_median_pct(post.views, post.account_recent_views),
    )


def propose_risk_zones(measured: Measured, rubric: dict[str, Any]) -> list[RiskProposal]:
    """Code rules from RUBRIC_V0. Text overlays are judged by the model, so the hook rule
    fires on speech alone and the model drops it when an overlay is on screen."""
    rules = rubric["drop_risk"]
    end = measured.analyzed_s
    zones: list[RiskProposal] = []
    window = min(rules["hook_window_s"], end)
    if window > 0 and (measured.first_word_s is None or measured.first_word_s > window):
        zones.append(RiskProposal(start_s=0.0, end_s=window, rule="no speech in the first 3 s"))
    weak_shot = rubric["benchmarks"]["longest_shot_s"]["ok"]
    for a, b in shots(measured.cuts_s, end):
        if b - a > weak_shot:
            zones.append(RiskProposal(start_s=a, end_s=b, rule=f"shot longer than {weak_shot} s"))
    for a, b in measured.silence_gaps_s:
        zones.append(
            RiskProposal(start_s=a, end_s=b, rule=f"silence over {rules['silence_gap_s']} s")
        )
    tail = rules["long_form_after_s"]
    if end > tail:
        zones.append(RiskProposal(start_s=tail, end_s=end, rule=f"long-form tail after {tail} s"))
    return sorted(zones, key=lambda z: (z.start_s, z.end_s))
