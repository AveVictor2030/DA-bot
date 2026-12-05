"""Step 2: audio -> faster-whisper transcript with word timestamps (SPEC § 6)."""

import wave
from functools import cache
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from reelscan.models import Transcript, TranscriptSegment, TranscriptWord
from reelscan.pipeline.extract import ExtractError, run_tool


class SpeechModel(Protocol):
    def transcribe(self, audio: np.ndarray, **kwargs: Any) -> tuple[Any, Any]: ...


@cache
def load_whisper(size: str = "small") -> SpeechModel:
    from faster_whisper import WhisperModel

    return WhisperModel(size, device="cpu", compute_type="int8")


def extract_audio(video: Path, analyzed_s: float, out: Path) -> Path:
    run_tool(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-t",
            f"{analyzed_s:.3f}",
            "-i",
            str(video),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-f",
            "wav",
            str(out),
        ]
    )
    if not out.is_file() or out.stat().st_size == 0:
        raise ExtractError("could not extract audio")
    return out


def read_samples(wav: Path) -> np.ndarray:
    """faster-whisper's own decoder breaks on newer PyAV, so it gets float samples instead."""
    with wave.open(str(wav), "rb") as f:
        pcm = f.readframes(f.getnframes())
    return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0


def transcribe(
    video: Path,
    analyzed_s: float,
    work_dir: Path,
    has_audio: bool,
    model: SpeechModel | None = None,
) -> Transcript:
    """No audio track or no speech gives an empty transcript, not an error."""
    if not has_audio:
        return Transcript()
    work_dir.mkdir(parents=True, exist_ok=True)
    audio = extract_audio(video, analyzed_s, work_dir / "audio.wav")
    speech = model if model is not None else load_whisper()
    samples = read_samples(audio)
    raw_segments, _info = speech.transcribe(samples, word_timestamps=True, vad_filter=True)
    segments: list[TranscriptSegment] = []
    words: list[TranscriptWord] = []
    for seg in raw_segments:
        text = (seg.text or "").strip()
        if not text or seg.start >= analyzed_s:
            continue
        end = min(seg.end, analyzed_s)
        segments.append(
            TranscriptSegment(start_s=round(seg.start, 3), end_s=round(end, 3), text=text)
        )
        for word in seg.words or []:
            token = (word.word or "").strip()
            if token and word.start < analyzed_s:
                words.append(
                    TranscriptWord(
                        start_s=round(word.start, 3),
                        end_s=round(min(word.end, analyzed_s), 3),
                        text=token,
                    )
                )
    return Transcript(segments=segments, words=words)
