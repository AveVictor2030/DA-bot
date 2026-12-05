"""Shared number formatting for the report template and model prompts."""

from __future__ import annotations


def format_int(value: int | float | None) -> str:
    if value is None:
        return "—"
    return f"{int(round(value)):,}"


def format_pct(value: float | None) -> str:
    """Fraction → percentage string with at most one decimal (47.8%)."""
    if value is None:
        return "—"
    pct = value * 100
    rounded = round(pct, 1)
    if abs(rounded - round(rounded)) < 1e-9 or abs(rounded) >= 100:
        return f"{rounded:.0f}%"
    return f"{rounded:.1f}%"


def format_vs_median(value: float | None) -> str:
    """vs_median_pct is views/median − 1. At ≥10× show a multiple; else a %."""
    if value is None:
        return "—"
    ratio = value + 1.0
    if ratio >= 10:
        return f"{int(round(ratio))}×"
    pct = value * 100
    rounded = round(pct, 1)
    if abs(rounded - round(rounded)) < 1e-9 or abs(rounded) >= 100:
        return f"{rounded:+.0f}%"
    return f"{rounded:+.1f}%"


def format_number(value: float | None) -> str:
    if value is None:
        return "—"
    if abs(value) >= 100:
        return format_int(value)
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    if "." in text:
        whole, _, frac = text.partition(".")
        text = f"{whole}.{frac[:1]}" if frac else whole
    return text


def measured_for_prompt(measured) -> dict:
    """Measured block for Claude: same rounding rules as the report UI."""
    raw = measured.model_dump(mode="json")
    out = dict(raw)
    if measured.engagement_rate is not None:
        out["engagement_rate_display"] = format_pct(measured.engagement_rate)
    if measured.vs_median_pct is not None:
        out["vs_median_display"] = format_vs_median(measured.vs_median_pct)
    if measured.views is not None:
        out["views_display"] = format_int(measured.views)
    if measured.likes is not None:
        out["likes_display"] = format_int(measured.likes)
    if measured.comments is not None:
        out["comments_display"] = format_int(measured.comments)
    return out
