# Discovery sample-coverage ledger

`opportunity_discovery.py` keeps a sample-coverage ledger in
`results/discovery_coverage.json` so the weekly rotating sample in
`results/DISCOVERY.md` can report how much of the open Taskboard backlog has
ever been looked at. This answers the pending decision (agent-lab #1093):
whether the rotating 50-issue sample is enough to find unclaimed tasks, or
whether the sampling has to change (bigger sample, or preferring issues never
seen). Read-only: the ledger records what was sampled; nothing is posted to
GitHub.

## Ledger format

```json
{
  "schema": 1,
  "repo": "OpenEuroLLM/Taskboard",
  "weeks": ["2026-W51", "2026-W52"],
  "issues": {
    "438": {
      "first_week": "2026-W51",
      "last_week": "2026-W52",
      "samples": 2,
      "produced_card": true,
      "first_card_week": "2026-W51"
    }
  }
}
```

Per sampled issue: the issue number (JSON key), the first and last ISO week it
was sampled, how many times it was sampled, whether it ever produced a review
card, and the week of its first card (`null` if none). `first_card_week`
distinguishes cards found on a first check from cards found on a re-check,
which the yield comparison below needs. `weeks` lists every recorded ISO week.

## Update semantics

The discovery run (`python opportunity_discovery.py ... --output results`)
loads the ledger, records the current week's sample, and writes it back next to
`discovery.json` (override with `--coverage-ledger`). The first run of an ISO
week is recorded; re-running the same week (scheduled run plus push-triggered
runs share the weekly seed) changes nothing, so the update is idempotent. A
missing ledger file starts empty; a malformed one fails the run closed. Weeks
are compared as ISO-week Mondays, so gaps are correct across year boundaries.

## Coverage line in DISCOVERY.md

Under `Sample`, when a ledger is loaded:

```
Ever checked: **X** of **N** currently open issues eligible for sampling (**Y** %); never checked: **Z**; median weeks since last check: **W**.
```

- **N** — currently open issues eligible for sampling: the open population
  minus the ten original preselected cases, which the rotation never samples.
  Issues that closed since they were sampled drop out of N.
- **X / Y** — of those, how many appear in the ledger (ever checked), as a
  percentage.
- **Z** — open eligible issues never sampled.
- **W** — median ISO-week gap between the report week and each checked issue's
  last sampled week, over checked issues only (never-checked issues have no
  last check and are counted in Z instead).

The same numbers are stored under `coverage` in `results/discovery.json`.
`results/DISCOVERY.md` and `results/discovery.json` are generated artifacts;
they gain the line on the next discovery run and are not hand-edited.

## Initial backfill

The checked-in ledger was derived once from the git history of
`results/discovery.json` (commits `dbbc008`..`04bc0bd`, ISO weeks 2026-W46 to
2026-W52): for each week the oldest commit's `selected_issue_numbers` and
card-bearing `candidates` were replayed through `update_ledger`, so the first
recorded run of each week wins, matching the live semantics. Weeks before
2026-W46 have no `discovery.json` in history. Note that 2026-W51 had three
distinct samples across its six commits (mid-week population drift changed the
hash-based selection); only the first is recorded. The backfill already shows
the rotation re-picking seen issues: 350 draws over 7 weeks covered 181
distinct issues, with new issues per week declining 50, 40, 32, 21, 12, 15, 11.

## Required workflow change (not applied here)

The push token may not update `.github/workflows`, so this change is described
instead of applied. In `.github/workflows/opportunity-discovery.yml`:

1. Add `results/discovery_coverage.json` to the `path:` list of the
   `Upload results and diagnostics` step, and
2. add `results/discovery_coverage.json` to the `git add` line of the
   `Commit only completed human-review evidence` step.

Without (2) the scheduled run writes the ledger but never commits it, so every
CI run would start from the last committed ledger and coverage would never
advance. No trigger-path change is needed: the ledger code lives in
`opportunity_discovery.py` and its tests in `tests/test_opportunity_discovery.py`,
both already watched by the workflow's `push`/`pull_request` path filters.

## Measuring whether the sampling is fine

After the next 4 weekly runs, compare real coverage with the ideal of about
100 % after ceil(N/50) weeks, and compare card yield per checked issue on first
checks (`first_card_week == first_week`) against re-checks. If the ledger shows
the rotation already reaches at least 90 % of open eligible issues within 5
weeks and re-checks find new cards about as often as first checks, the sampling
is fine and the ledger stays a single line of reporting. Only if coverage
clearly stalls (for example under 70 % after 5 weeks) is a follow-up justified,
such as preferring never-checked issues in `select`.
