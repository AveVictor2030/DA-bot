---
name: reel-breakdown-analysis
description: How Dream Aspect's Reel Breakdown analyzes one short-form video (Instagram Reel or uploaded file) — what is collected, what is measured by code, what an AI model judges from frames and transcript, and how the conclusions are drawn and checked. Read this before explaining a Reel Breakdown report, reproducing the analysis by hand, or changing the method.
---

# Reel Breakdown analysis (rubric v0)

This document describes the method as it runs in production today. The code is the source of
truth; every section names the file it comes from, under `reel-breakdown/reelscan/`.

**Status of the method: best guesses.** No threshold or score in rubric v0 has been validated
against performance data. Reports record `rubric_version` so results stay comparable when the
rubric changes.

## The one rule that shapes everything

Every value in a report is one of two kinds, and they are never mixed:

- **Measured** — computed by code from the video file, the audio, or the post's public numbers.
  The AI model is given these and must copy them unchanged. After the model replies, code
  overwrites the measured fields with its own values anyway.
- **Judged** — the AI model's read of the frames and transcript. Always worded as a read
  ("likely"), never as a proven cause, and never presented as a number it did not measure.

If you reproduce this analysis by hand, keep that split. Do not estimate a number you can
measure, and do not present an opinion as a measurement.

## Pipeline at a glance

| Step | What happens | Tool | File |
|---|---|---|---|
| 1. Fetch | Video file + public post numbers + account baseline | Apify, or a user upload | `providers/apify.py`, `providers/localfile.py` |
| 2. Extract | Duration, cuts, still frames | ffprobe, ffmpeg | `pipeline/extract.py` |
| 3. Transcribe | Speech to text with word timings | faster-whisper `small` | `pipeline/transcribe.py` |
| 4. Measure | Numbers and proposed drop-risk zones | plain code | `pipeline/features.py` |
| 5. Judge | One AI call with frames, transcript, numbers | Claude (`claude-opus-5-5` by default) | `pipeline/analyze.py`, `rubric/v0_prompt.md` |
| 6. Validate | Clamp, check, overwrite measured fields | plain code | `pipeline/analyze.py` → `normalize()` |
| 7. Render | `report.json` + self-contained `report.html` | Jinja2 | `report/` |

A real 57-second reel took about 140 seconds end to end, about 11,800 input and 6,100 output
tokens for the AI call, and roughly $0.03–0.04 of Apify usage.

All thresholds and option lists live in `rubric/v0.yaml`. All wording given to the model lives in
`rubric/v0_prompt.md`. Nothing about the method is hard-coded elsewhere.

## Step 1 — What is taken from the post

From a public Instagram URL (`/reel/`, `/reels/`, `/p/`, `/tv/`), via the Apify actor
`apify/instagram-scraper`:

- the video file
- account handle, caption, post date
- views, likes, comments (a negative or absent value is stored as unknown, not as zero)
- **account baseline**: the view counts of up to 12 recent videos from the same account

From an uploaded file there are no post numbers at all. The analysis still runs; the metric
fields stay empty.

Not collected: comments text, follower count, shares, saves, watch time, retention. The method
has no real retention data, which is why drop-off is only ever "predicted".

## Step 2 — Which frames are taken, and how

Only the first 180 seconds are analyzed (`MAX_DURATION_S`). A longer video is cut there and the
model is told so.

**Cuts.** ffmpeg's scene-change detector runs over the video with a threshold of `0.30`. Cuts
closer together than 0.4 s are merged into one (keeps the first). The result is a list of cut
times, `cuts_s`.

**Frames.** Three groups, each with an id the model must use when it refers to a frame:

| Group | Ids | When | Why |
|---|---|---|---|
| Hook | `hook_0` … `hook_5` | 0.0, 0.5, 1.0, 1.5, 2.0, 2.5 s | Half-second steps through the first 3 seconds, where a viewer decides to stay |
| Shots | `shot_0` … | The midpoint of every shot (a shot = the stretch between two cuts) | One picture of each distinct scene. Capped at 30; if there are more shots, an even sample is taken |
| Ending | `end_0`, `end_1`, `end_2` | 5.0 s before the end, 2.5 s before the end, the last frame | How the video closes and whether there is an ask |

Frames are JPEGs scaled so the long edge is 768 px. If the clip is shorter than 3 s, later hook
frames repeat the last available frame and the model is told which ones repeat, so it does not
describe a change that is not there.

So a video with no cuts yields 6 + 1 + 3 = 10 frames; a fast montage yields up to 39.

## Step 3 — Transcript

Audio is extracted as 16 kHz mono and transcribed with faster-whisper `small` on CPU, with voice
activity filtering and word-level timestamps. Output: segments (start, end, text) and words
(start, end, text). A video with no audio track or no speech gives an empty transcript, not an
error; the model is told "No speech detected."

## Step 4 — What code measures

| Field | How it is computed |
|---|---|
| `duration_s`, `analyzed_s` | ffprobe duration; analyzed is capped at 180 s |
| `cuts_s` | Step 2 |
| `cuts_per_10s` | number of cuts ÷ analyzed seconds × 10 |
| `longest_shot_s` | longest stretch between two cuts (or start/end) |
| `first_cut_s` | time of the first cut, or empty if there are none |
| `first_word_s` | start time of the first transcribed word, or empty |
| `words_per_second` | word count ÷ analyzed seconds |
| `silence_gaps_s` | gaps between spoken words longer than 2.5 s (none if there is no speech at all) |
| `engagement_rate` | (likes + comments) ÷ views; empty if any of the three is unknown |
| `account_median_views` | median of the baseline view counts |
| `vs_median_pct` | views ÷ median − 1, as a fraction: `2.0` = three times the median, `-0.5` = half |

**Proposed drop-risk zones.** Code flags a stretch when any rule holds:

- 0–3 s, if no speech starts in that window
- any shot longer than 10 s
- any silence gap longer than 2.5 s
- everything after 90 s

These are proposals. The model either keeps a zone and explains it from what is on screen, or
drops it (for example, a text overlay carries the first 3 seconds even though nobody speaks). The
model may not invent a zone code did not propose; code discards any that do not overlap a
proposal. They are shown as "predicted drop risk" and are not retention data.

## Step 5 — What the AI model is given and asked

One call. The model receives, in this order:

1. caption, account, duration, and a note if the video was cut at 180 s
2. the measured block from Step 4, labelled "copy these exactly; do not re-estimate"
3. the transcript with segment times
4. the proposed drop-risk zones with the rule that fired
5. the list of frame ids by group
6. every frame, each preceded by a line with its index, id, group and timestamp

It replies with one JSON object. Ground rules in the prompt:

- Describe only what is visible in the frames or audible in the transcript. No guesses about
  budget, intent or audience size.
- Cite timestamps ("at 1.5 s").
- Use only the frame ids provided.
- Plain short sentences, no hype, no emoji.

### What it produces

**Eight scores, 1–10, each with a one-line reason**

| Factor | The question | Signals |
|---|---|---|
| Hook | Would a cold viewer stop scrolling in the first 3 s? | Face, motion or striking image in frame 1; text on screen by 1.0 s; first word by 1.0 s; open question, claim or tension; no logo sting or slow intro |
| Pacing | Does something change often enough? | Cuts per 10 s for its format; longest shot; pattern interrupts; no dead air |
| Clarity | Can you follow it with the sound off? | Burned-in captions, readable, about 7 words or fewer on screen, one idea per beat |
| Authenticity | Does it feel like real people, not an ad? | Real customers or staff, natural speech, unpolished moments, real location |
| Brand integration | Is the brand present without interrupting? | Product or logo in the scene versus overlays and end cards; when the brand first appears |
| Payoff | Does it deliver what the hook promised? | Question answered or tension resolved; not abrupt; a reason to watch to the end |
| Call to action | Does the ending say what to do next and why? | The ending checklist; for organic posts, the invitation (comment, follow, share) is judged instead of a sale |
| Share potential | Would someone send, save or comment? | Relatable or useful moment, a question to the viewer, a quotable line, a loop |

Anchors: 1–3 a clear weakness that likely costs views · 4–6 average for branded social video ·
7–8 strong · 9–10 among the best of this format. The model is told to use the full range and not
cluster at 7. **Scores are the model's judgment informed by the measured numbers. No formula
computes them.**

**Verdict** — a headline (at most 14 words), exactly 3 drivers (the things most likely
responsible for performance, each tied to a factor and a timestamp, worded "likely"), and
`is_ad` (true if there is a paid label, a product-and-price focus, or a sales close).

**Hook (0–3 s)** — one type from: question · bold claim · result first · visual surprise ·
in-the-middle-of-action · direct address · text-led · slow intro (no hook). A paragraph on how
the first 3 seconds work. One note per hook frame. Two timings the model reads off the frames:
`face_s` (first face) and `first_text_s` (first text overlay).

**Body** — everything between the hook and the ending, split into 3–7 parts at natural
boundaries (topic change, new speaker, new scene), aligned to cut times where possible. Each
part has:

- a type: Demo · Feature · Benefit · Proof · Story · Q&A · Problem · Offer · Entertainment · Filler
- `what`: what happens on screen and in speech
- `keeps`: the reason a viewer stays for the next part, naming the device (an unanswered
  question, a promised result, escalation, a new face or scene, a visual surprise, a
  countdown or list, humor). If there is none it must say "nothing new; drop risk".
- the frame that best shows it

Code then computes `type_share`: the share of body runtime per type.

**Pacing** — the measured cut numbers, plus `text_cards_s` (full-screen text cards or other
pattern interrupts the model can see) and the kept drop-risk zones with a one-line reason each.

**Ending** — one type from: hard CTA · soft CTA · offer close · payoff · loop · question to
viewer · abrupt. When the call to action starts, if there is one. One note per ending frame.
Six checks, each Present or Missing with evidence (the quote or what is shown, and the time):

1. Spoken ask
2. On-screen ask
3. Offer or reason to act now
4. Next step is clear
5. Proof or risk reversal close to the ask
6. Caption repeats the ask

If `is_ad` is true, the read explains how the ending moves a viewer to buy and what is missing.
If not, it explains how the video lands and what it invites; missing sales elements are then not
counted as faults.

**Key frame** — the single frame that best shows how the video works, usually the busiest one
(people, caption, brand, prop), with 4–6 pins. Each pin has an x/y position in percent from the
top-left, a 2–4 word title and a one-sentence note, and must point at something actually visible
at that spot. Pins are things a marketer can copy or fix.

**Three tests for the next post** — concrete changes aimed at the lowest-scoring factors: what
to do and why. Things to try, not guarantees.

### Reference benchmarks given to the model

Context only. They do not compute scores. All unvalidated.

| Metric | Strong | OK | Weak |
|---|---|---|---|
| First text overlay | ≤ 1.0 s | ≤ 2.0 s | later or none |
| First spoken word | ≤ 1.0 s | ≤ 2.0 s | later |
| First cut or major visual change | ≤ 2.0 s | ≤ 4.0 s | later |
| Cuts per 10 s, talking head | 2–5 | 1–2 | < 1 |
| Cuts per 10 s, montage | 4–8 | 2–4 | < 2 |
| Longest shot | ≤ 6 s | ≤ 10 s | > 10 s |
| Duration | 7–45 s | 45–90 s | > 90 s |
| Engagement rate | ≥ 5 % | 2–5 % | < 2 % |

## Step 6 — How the reply is checked

The model's JSON is validated before anything is shown (`normalize()`):

- **Measured fields are overwritten** with code's values: `first_word_s`, `first_cut_s`,
  `cuts_s`, `cuts_per_10s`, `longest_shot_s`. Whatever the model wrote there is ignored.
- Scores: all 8 factors must be present; values are clamped to 1–10.
- Hook type, ending type and body part types must be one of the rubric options.
- Every hook frame and every ending frame must have a note.
- All 6 ending checks must be present.
- The key frame must be a real frame id; pin positions are clamped to 0–100; at most 6 pins.
- Body parts are sorted, made contiguous, clamped to the analyzed duration; an empty or
  overlapping part is an error; more than 7 parts are merged down, shortest first.
- Drop-risk zones that do not overlap a code proposal are discarded.
- Headline is cut to 14 words; drivers and tests are cut to 3.
- Timings the model read (`face_s`, `first_text_s`, `cta_start_s`, `text_cards_s`) are clamped
  to the analyzed duration.

If any check fails, the same call is made once more. If it fails again, the job fails; nothing
partial is published.

## Step 7 — Output

`report.json` holds the full result (post, metrics, verdict, hook, body, pacing, ending, key
frame, tests, transcript, `rubric_version`). `report.html` is rendered from that JSON only, with
frames embedded, as a slide deck. Slide order and text length are presentation choices and
change over time; the analysis above does not depend on them.

## How conclusions are drawn — and what they are not

- **"Why it worked" is inference from one video.** The model sees stills and a transcript, plus
  how the post performed against the account's own median. Drivers are the model's best
  explanation, worded "likely". There is no comparison set and no statistical test.
- **The model sees stills, not motion.** Between frames it knows only the cut times and the
  speech. Camera movement, music, sound effects, on-screen animation and editing rhythm inside
  a shot are invisible to it. Music and non-speech audio are not analyzed at all.
- **Drop risk is predicted from rules**, never measured. No retention curve is available.
- **"vs median" depends on the baseline**: up to 12 recent videos from the same account. A small
  or unusual sample moves it a lot. With an upload there is no baseline.
- **Views are whatever the fetch returned** at that moment, for that actor's definition of a
  view.
- **Text timings (`first_text_s`, `face_s`) are read by the model from half-second frames**, so
  they are accurate to about half a second at best.
- **Benchmarks and thresholds are starting guesses.** The plan is to run 25 of Dream Aspect's
  own videos, compare features between the top and bottom third by views-versus-median, keep
  what separates them, and save the result as rubric v1.

## Reproducing this by hand (for an AI without the pipeline)

1. Get the video file and, if public, views, likes, comments and the views of the account's
   recent videos. Record which numbers you could not get; do not fill them in.
2. Take frames at 0.0, 0.5, 1.0, 1.5, 2.0, 2.5 s; one at the midpoint of each shot; and at 5.0 s
   before the end, 2.5 s before the end, and the last frame.
3. Get a transcript with timings.
4. Compute the Step 4 table and the four drop-risk rules. Label these as measured.
5. Fill in the Step 5 outputs using only what the frames and transcript show, citing timestamps.
6. Apply the Step 6 checks to your own output.
7. State the limits from the section above alongside the result.

## Where to change things

| To change | Edit |
|---|---|
| A threshold, frame timing, factor name or option list | `rubric/v0.yaml` (or add `v1.yaml`) |
| What the model is asked or how it should word things | `rubric/v0_prompt.md` |
| A measured number or a drop-risk rule | `pipeline/features.py` |
| Which frames are taken | `pipeline/extract.py` |
| What is validated after the model replies | `pipeline/analyze.py` → `normalize()` |
| The shape of the result | `models.py` |
