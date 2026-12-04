# How we work

Claude is the PM and reviewer. Cursor implements. Victor decides product questions.

## Rules for the implementer

- Take one GitHub issue at a time, in milestone order (M1 before M2, and so on).
- Branch `cursor/<issue-number>-<short-slug>` from `main`. Open a PR whose body starts with `Closes #<n>`.
- Keep PRs under ~600 changed lines where possible. Split if larger.
- Every PR body has:
  - **What changed** (3–6 bullets)
  - **How to verify** (exact commands)
  - **Test output** (pasted `pytest` summary)
  - **Decisions** (anything you chose that the spec left open)
- Do not add dependencies, services or features that the issue does not call for.
- Never commit secrets, downloaded videos, frames or generated reports. `data/` is git-ignored.
- All code lives under `reel-breakdown/`. Do not touch `cursor code`.

## Definition of done

- Acceptance criteria in the issue are all met and shown in "How to verify".
- `pytest` passes locally and in CI. Tests need no network and no API keys
  (providers are faked; see SPEC § Testing).
- `ruff check` and `ruff format --check` pass.
- No number in a report is invented: a value the pipeline could not measure is `null` and renders as "—".

## Review

Claude reviews each PR against the issue's acceptance criteria and either approves in a comment or
lists required changes. Victor merges.
