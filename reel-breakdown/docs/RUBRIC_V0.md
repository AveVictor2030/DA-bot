# Analysis rubric v0

**Status: best guesses.** None of the thresholds below have been validated. They will be tuned
after we run our own 25 videos through `reelscan batch` and compare features against performance.
So everything here must live in `rubric/v0.yaml` (numbers) and one prompt file (wording), not be
scattered through code. Each report records `rubric_version`.

## Factors (each scored 1–10, with a one-line reason)

| Factor | What it asks | Signals the model should look at |
|---|---|---|
| **Hook** | Would a cold viewer stop scrolling in the first 3 s? | Frame 1 has a face, motion or a striking image. Text overlay on screen by 1.0 s. First word by 1.0 s. An open question, claim or tension. No logo sting or slow intro. |
| **Pacing** | Does something change often enough to hold attention? | Cuts per 10 s against the band for its format. Longest shot. Pattern interrupts (new speaker, text card, b-roll, zoom). No dead air. |
| **Clarity** | Can you follow it with the sound off? | Burned-in captions, readable size and contrast, ≤ ~7 words on screen at once, one idea per beat. |
| **Authenticity** | Does it feel like real people, not an ad? | Real customers/staff, natural speech, unpolished moments, real location. |
| **Brand integration** | Is the brand present without interrupting? | Product/logo visible in scene (clothing, signage, product in hand) vs. overlays and end cards. Time of first brand appearance. |
| **Payoff** | Does it deliver what the hook promised? | The question is answered or the tension resolved. Ending is not abrupt. There is a reason to watch to the end. |
| **Share potential** | Would someone send, save or comment? | Relatable or useful moment, a question aimed at the viewer, a quotable line, a loop back to the start. |

Scoring anchors: 1–3 = a clear weakness that likely costs views; 4–6 = average for branded social
video; 7–8 = strong; 9–10 = among the best examples of this format. The model should use the full
range and not cluster at 7.

## Hook types (pick one)

`question` · `bold claim` · `result first` · `visual surprise` · `in-the-middle-of-action` ·
`direct address` · `text-led` · `slow intro (no hook)`

## Benchmarks (unvalidated starting points, in `rubric/v0.yaml`)

| Metric | Strong | OK | Weak |
|---|---|---|---|
| First text overlay | ≤ 1.0 s | ≤ 2.0 s | later or none |
| First spoken word | ≤ 1.0 s | ≤ 2.0 s | later |
| First cut or major visual change | ≤ 2.0 s | ≤ 4.0 s | later |
| Cuts per 10 s (talking head / interview) | 2–5 | 1–2 | < 1 |
| Cuts per 10 s (montage / b-roll led) | 4–8 | 2–4 | < 2 |
| Longest shot | ≤ 6 s | ≤ 10 s | > 10 s |
| Duration for reach | 7–45 s | 45–90 s | > 90 s |
| Engagement rate (likes+comments)/views | ≥ 5 % | 2–5 % | < 2 % |

Benchmarks feed the prompt as context ("for reference"), and are used by code only for the
drop-risk rule below. They do not compute scores mechanically in v0; the model scores, informed by
the measured numbers.

## Predicted drop-risk zones (code proposes, model explains)

Code flags a zone when any of these hold; the model writes the `why` and may drop a zone that is
clearly fine in context:

- seconds 0–3 if no text overlay and no speech begins in that window
- any shot longer than the "weak" longest-shot threshold
- any silence gap longer than 2.5 s
- everything after 90 s (long-form tail)

These are shown as shaded bands labelled "predicted drop risk". They are not retention data.

## Key frame

The model picks the single frame that best shows the video's mechanics (usually the busiest one:
people + caption + brand + prop), and places 4–6 pins on distinct things a marketer can copy or
fix. Each pin: a 2–4 word title and one sentence. Pins must point at something visible at that
x/y position.

## Drivers and tests

- **Drivers** (3): the things most likely responsible for performance, each tied to a factor and a
  timestamp. Phrase as "likely", not as proven cause.
- **Tests** (3): concrete changes for the next post, each addressing the lowest-scoring factors.
  One line of what to do, one line of why. Things to try, not guarantees.

## Prompt rules

- The model is told which numbers are measured and must not change them.
- It gets frame index + timestamp before each image, and must cite timestamps in notes.
- It must describe only what is visible or audible; no guesses about budget, intent or audience size.
- Writing style: plain, short sentences, no hype, no emoji, sentence case.

## Tuning plan (after M4)

1. Run 25 of our own videos (winners and losers) through `reelscan batch`.
2. Compare each feature and score between the top and bottom third by views-vs-median.
3. Keep features that separate them; drop or re-weight the rest; adjust thresholds.
4. Save as `rubric/v1.yaml`; reports keep recording which version produced them.
