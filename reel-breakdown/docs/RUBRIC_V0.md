# Analysis rubric v0

**Status: best guesses.** None of the thresholds below have been validated. They will be tuned
after we run our own 25 videos through `reelscan batch` and compare features against performance.
So everything here must live in `rubric/v0.yaml` (numbers) and one prompt file (wording), not be
scattered through code. Each report records `rubric_version`.

## Factors (8, each scored 1–10, with a one-line reason)

| Factor | What it asks | Signals the model should look at |
|---|---|---|
| **Hook** | Would a cold viewer stop scrolling in the first 3 s? | Frame 1 has a face, motion or a striking image. Text overlay on screen by 1.0 s. First word by 1.0 s. An open question, claim or tension. No logo sting or slow intro. |
| **Pacing** | Does something change often enough to hold attention? | Cuts per 10 s against the band for its format. Longest shot. Pattern interrupts (new speaker, text card, b-roll, zoom). No dead air. |
| **Clarity** | Can you follow it with the sound off? | Burned-in captions, readable size and contrast, ≤ ~7 words on screen at once, one idea per beat. |
| **Authenticity** | Does it feel like real people, not an ad? | Real customers/staff, natural speech, unpolished moments, real location. |
| **Brand integration** | Is the brand present without interrupting? | Product/logo visible in scene (clothing, signage, product in hand) vs. overlays and end cards. Time of first brand appearance. |
| **Payoff** | Does it deliver what the hook promised? | The question is answered or the tension resolved. Ending is not abrupt. There is a reason to watch to the end. |
| **Call to action** | Does the ending tell the viewer what to do next, and give a reason to do it? | The ending checklist below. For organic posts, judge the invitation (comment, follow, share) instead of a sale. |
| **Share potential** | Would someone send, save or comment? | Relatable or useful moment, a question aimed at the viewer, a quotable line, a loop back to the start. |

Scoring anchors: 1–3 = a clear weakness that likely costs views; 4–6 = average for branded social
video; 7–8 = strong; 9–10 = among the best examples of this format. The model should use the full
range and not cluster at 7.

## Hook types (pick one)

`question` · `bold claim` · `result first` · `visual surprise` · `in-the-middle-of-action` ·
`direct address` · `text-led` · `slow intro (no hook)`

## Body: what keeps a viewer

The body is everything between the hook (first ~3 s) and the ending. The model splits it into 3–7
parts at natural boundaries (topic change, new speaker, new scene), aligned to cut timestamps
where possible. For each part:

- **type** — one of: `Demo` (product shown in use) · `Feature` (what it is / does, specs) ·
  `Benefit` (what it does for you) · `Proof` (results, testimonial, numbers, reviews) ·
  `Story` (personal narrative) · `Q&A` (question and answers) · `Problem` (pain or objection) ·
  `Offer` (price, deal, bundle) · `Entertainment` (joke, stunt, vibe) · `Filler` (nothing new)
- **what** — one line: what happens on screen and in speech.
- **keeps** — one line: the reason a viewer stays for the next part. Name the device: an open
  question not yet answered, a promised result, escalation, a new face or scene, a visual
  surprise, a countdown/list, humor. If there is none, say "nothing new; drop risk" plainly.

The slide's read (2–3 sentences) says what the body mostly does (for example "70% demo, one proof
beat, no offer until the end") and whether each part sets up the next.

## Ending and call to action

**Ending type** (pick one): `hard CTA` (direct instruction to buy/sign up) · `soft CTA` (invite,
follow, learn more) · `offer close` (price/deal is the ending) · `payoff` (resolves the hook, no
ask) · `loop` (cuts back to the start) · `question to viewer` · `abrupt` (just stops)

**Checklist** (each Present/Missing with evidence: the quote or what is shown, and the timestamp):

1. Spoken ask
2. On-screen ask (text, button, sticker)
3. Offer or reason to act now (price, discount, deadline, scarcity)
4. Next step is clear (exactly where to go / what to tap)
5. Proof or risk reversal close to the ask (results, reviews, guarantee)
6. Caption repeats the ask

`is_ad`: the model judges whether the video is an ad (a paid label, product-and-price focus, a
sales close). If it is, the read explains how the ending moves a viewer to buy and what is
missing. If it is not, the read explains how the video lands and what it invites (comment,
follow, share, rewatch); missing sales elements are then not counted as faults.

`vault_format` and `production`: tags for the Dream Aspect Ideas Vault in Notion, chosen from
`vault_formats` and `production_levels` in `rubric/v0.yaml`. Those lists must match the Vault's
select options exactly. An answer that is not on the list is stored as null, so the report never
carries a tag the Vault does not have. Both are optional and do not affect the scores.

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
