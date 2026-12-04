import json
import os
import subprocess
from types import SimpleNamespace

import pytest

from reelscan.pipeline.extract import probe
from reelscan.pipeline.transcribe import transcribe


def _duration(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", path],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(json.loads(out.stdout)["format"]["duration"])


class FakeWhisper:
    def __init__(self, segments):
        self.segments = segments
        self.calls = []

    def transcribe(self, audio, **kwargs):
        self.calls.append((audio, kwargs))
        return iter(self.segments), SimpleNamespace(language="en")


def _word(start, end, text):
    return SimpleNamespace(start=start, end=end, word=text)


def test_tone_only_fixture_gives_empty_transcript(fixture_video, tmp_path):
    fake = FakeWhisper([])
    result = transcribe(fixture_video, 12.0, tmp_path, has_audio=True, model=fake)
    assert result.segments == [] and result.words == []
    samples, kwargs = fake.calls[0]
    assert len(samples) == pytest.approx(12.0 * 16000, abs=1600)
    assert samples.dtype == "float32" and samples.max() > 0.1
    assert _duration(str(tmp_path / "audio.wav")) == pytest.approx(12.0, abs=0.1)
    assert kwargs == {"word_timestamps": True, "vad_filter": True}


def test_no_audio_track_gives_empty_transcript_without_calling_model(tmp_path):
    fake = FakeWhisper([])
    result = transcribe(tmp_path / "silent.mp4", 12.0, tmp_path, has_audio=False, model=fake)
    assert result.segments == [] and fake.calls == []


def test_segments_and_words_are_kept_and_cut_at_analyzed_end(fixture_video, tmp_path):
    fake = FakeWhisper(
        [
            SimpleNamespace(
                start=0.0,
                end=1.6,
                text=" Watch this ",
                words=[_word(0.4, 0.8, " Watch"), _word(0.8, 1.6, " this")],
            ),
            SimpleNamespace(start=2.0, end=2.0, text="  ", words=[]),
            SimpleNamespace(start=4.5, end=6.5, text=" late", words=[_word(4.5, 6.5, " late")]),
            SimpleNamespace(start=7.0, end=8.0, text=" gone", words=[_word(7.0, 8.0, " gone")]),
        ]
    )
    result = transcribe(fixture_video, 5.0, tmp_path, has_audio=True, model=fake)
    assert [s.text for s in result.segments] == ["Watch this", "late"]
    assert result.segments[-1].end_s == 5.0
    assert [(w.start_s, w.text) for w in result.words] == [
        (0.4, "Watch"),
        (0.8, "this"),
        (4.5, "late"),
    ]


@pytest.mark.whisper
@pytest.mark.skipif(
    not os.environ.get("RUN_WHISPER"),
    reason="set RUN_WHISPER=1 to download and run the real faster-whisper model",
)
def test_real_whisper_on_tone_returns_empty_transcript(fixture_video, tmp_path):
    info = probe(fixture_video)
    result = transcribe(fixture_video, info.duration_s, tmp_path, has_audio=info.has_audio)
    assert result.words == []
