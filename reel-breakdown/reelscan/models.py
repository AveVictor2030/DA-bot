"""The Report contract (SPEC § 7). The report template reads only these models."""

from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field


class FetchedPost(BaseModel):
    video_path: Path
    source_url: str
    account: str | None = None
    caption: str | None = None
    posted_at: datetime | None = None
    views: int | None = None
    likes: int | None = None
    comments: int | None = None
    account_recent_views: list[int] = Field(default_factory=list)


class TranscriptSegment(BaseModel):
    start_s: float
    end_s: float
    text: str


class TranscriptWord(BaseModel):
    start_s: float
    end_s: float
    text: str


class Transcript(BaseModel):
    segments: list[TranscriptSegment] = Field(default_factory=list)
    words: list[TranscriptWord] = Field(default_factory=list)


class RiskProposal(BaseModel):
    """A drop-risk zone flagged by a code rule (RUBRIC_V0). The model explains or drops it."""

    start_s: float
    end_s: float
    rule: str


class Measured(BaseModel):
    """Deterministic numbers from features.py. The model copies these; it never re-estimates."""

    duration_s: float
    analyzed_s: float
    cuts_s: list[float]
    cuts_per_10s: float | None
    longest_shot_s: float | None
    first_cut_s: float | None
    first_word_s: float | None
    words_per_second: float | None
    silence_gaps_s: list[tuple[float, float]]
    views: int | None
    likes: int | None
    comments: int | None
    engagement_rate: float | None
    account_median_views: float | None
    vs_median_pct: float | None


class Post(BaseModel):
    url: str
    account: str | None = None
    posted_at: datetime | None = None
    caption: str | None = None
    duration_s: float
    analyzed_s: float
    width: int | None = None
    height: int | None = None


class Metrics(BaseModel):
    views: int | None = None
    likes: int | None = None
    comments: int | None = None
    engagement_rate: float | None = None
    account_median_views: float | None = None
    vs_median_pct: float | None = None


class Score(BaseModel):
    factor: str
    score: int = Field(ge=1, le=10)
    why: str


class Verdict(BaseModel):
    headline: str
    drivers: list[str] = Field(min_length=3, max_length=3)
    scores: list[Score] = Field(min_length=8, max_length=8)
    is_ad: bool
    vault_format: str | None = None
    production: str | None = None


class FrameNote(BaseModel):
    t: float
    note: str
    image: str


class Hook(BaseModel):
    type: str
    read: str
    frames: list[FrameNote] = Field(min_length=6, max_length=6)
    face_s: float | None = None
    first_word_s: float | None = None
    first_text_s: float | None = None
    first_cut_s: float | None = None


class BodyPart(BaseModel):
    start_s: float
    end_s: float
    type: str
    what: str
    keeps: str
    image: str


class Body(BaseModel):
    read: str
    parts: list[BodyPart] = Field(min_length=3, max_length=7)
    type_share: dict[str, float]


class RiskZone(BaseModel):
    start_s: float
    end_s: float
    why: str


class Pacing(BaseModel):
    cuts_s: list[float]
    cuts_per_10s: float | None = None
    longest_shot_s: float | None = None
    text_cards_s: list[float]
    risk_zones: list[RiskZone]


class Check(BaseModel):
    name: str
    present: bool
    evidence: str


class Ending(BaseModel):
    type: str
    cta_start_s: float | None = None
    read: str
    frames: list[FrameNote] = Field(min_length=3, max_length=3)
    checks: list[Check] = Field(min_length=6, max_length=6)


class Pin(BaseModel):
    x_pct: float = Field(ge=0, le=100)
    y_pct: float = Field(ge=0, le=100)
    title: str
    note: str


class KeyFrame(BaseModel):
    t: float
    image: str
    pins: list[Pin] = Field(min_length=4, max_length=6)


class NextTest(BaseModel):
    title: str
    why: str


class Report(BaseModel):
    rubric_version: str
    post: Post
    metrics: Metrics
    verdict: Verdict
    hook: Hook
    body: Body
    pacing: Pacing
    ending: Ending
    key_frame: KeyFrame
    tests: list[NextTest] = Field(min_length=3, max_length=3)
    transcript: list[TranscriptSegment]
