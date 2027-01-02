# Persistent scheduled-CI failures (agent-lab #1445)

Manual run on 2027-01-02 (read-only GitHub API, unauthenticated; single manual run, not part of the scheduled run; no workflow change). Fetch: 24 requests — one repo-info request for the default branch and one runs request (`event=schedule`, 30 most recent) per project, plus one jobs request per persistently failing workflow, at most 2 per project. Judgment: 43 further requests (log downloads all denied HTTP 403 "admin rights required"; failure annotations all generic "Process completed with exit code 1"; issue/PR searches on the separate search quota). Projects: the 10 registry projects whose patch check said `patch_checkable = yes` in the #1442 run (2027-01-01, results/TIME_TO_TAKEN.md), registry order; statuses not re-verified. Method: `persistent_failures` (ci_failures.py) returns a workflow only when its two newest completed scheduled runs on the default branch both concluded `failure`; `cancelled` and `skipped` runs are ignored; fewer than two runs is `unknown`, never "no failure". No error text was readable, so nothing is invented below: verdicts rest on failed job/step names, annotations and issue/PR searches, and are judged by an AI agent.

## Projects

| project | scheduled runs read (eligible) | result |
| --- | --- | --- |
| OpenEuroLLM/oellm-eval, OpenEuroLLM/post-training, kyutai-labs/pocket-tts, OpenEuroLLM/JudgeArena, OpenEuroLLM/oellm-autoexp, QuTech-Delft/quantuminspire | 0 | no scheduled CI at all |
| CodeGraphContext/CodeGraphContext | 30 (30) | all success ("Build Test") |
| sktime/sktime | 30 (28) | 5 workflows keep failing |
| shap/shap | 30 (30) | 1 workflow keeps failing |
| skrub-data/skrub | 30 (30) | 1 workflow keeps failing |

## Failures (verdicts judged by an AI agent, 2027-01-02)

| project | workflow | failed step | run | oldest failure in series | verdict | reason |
| --- | --- | --- | --- | --- | --- | --- |
| sktime/sktime | datasets | onboard (3.13, windows-latest): unit test step | [53060352188](https://github.com/sktime/sktime/actions/runs/53060352188) | 2026-12-01 | unsure | error text unreadable (logs need admin rights); no open issue or PR found for the onboarding job |
| sktime/sktime | test all | 16 matrix jobs "other (py, os)": run unit tests | [52030440112](https://github.com/sktime/sktime/actions/runs/52030440112) | 2026-12-06 | unsure | all 16 OS/Python legs fail in the unit-test step; error text unreadable; no open issue names this workflow |
| sktime/sktime | weekly transformers test | test-transformers (CombineTransformers, 3.11): Run targeted test | [51913006107](https://github.com/sktime/sktime/actions/runs/51913006107) | 2026-12-19 | taken | open issue #12532 and open PR #12553: the weekly workflows run skip-tagged estimators |
| sktime/sktime | weekly classifiers test | test-classifiers (ComposableTimeSeriesForestClassifier, HIVECOTEV1, 3.11): Run targeted test | [51901052023](https://github.com/sktime/sktime/actions/runs/51901052023) | 2026-12-19 | taken | same issue #12532 / PR #12553 |
| sktime/sktime | weekly forecasters test | test-forecasters (ARCH, AuroraForecaster, 3.11): Run targeted test | [51888205717](https://github.com/sktime/sktime/actions/runs/51888205717) | 2026-12-05 | taken | same issue #12532 / PR #12553 (the issue names all three weekly workflows) |
| shap/shap | Build wheels | Upload nightly wheels to Anaconda.org: Upload wheels to scientific-python-nightly-wheels | [53140384475](https://github.com/shap/shap/actions/runs/53140384475) | 2026-12-19 | unsure | failed step is the token-dependent Anaconda.org upload (possibly secrets); error text unreadable; no open issue for the current series (bot issue #5332 for an earlier gap was auto-closed) |
| skrub-data/skrub | test | test (windows-latest, ci-py311-transformers): Run tests; Test against nightly dependencies: Run tests | [53122673152](https://github.com/skrub-data/skrub/actions/runs/53122673152) | 2026-12-27 | unsure | error text unreadable; no open issue or PR found; the failing legs are a Windows transformers job and the nightly-dependency job |

## Measure

0 usable of 7 judged (taken 3, unsure 4, infrastructure 0) — below the fixed threshold of at least 2 usable rows, so on this evidence the next step does not add this source to the report. The taken rows name the open issue (sktime/sktime#12532) and pull request (sktime/sktime#12553) for the Nexus patch step.

## Limitations

- Selection: the stored `patch_checkable = yes` list of the #1442 run, not re-verified; 6 of the 10 projects have no scheduled CI at all, so the probe effectively measured 4 projects.
- No log access (HTTP 403, admin rights required) and generic annotations, so the cause is unconfirmed for the 4 "unsure" rows; "nobody on it" is bounded by the search terms used.
- The fetch read failed job/step names for at most 2 workflows per project; the 3 further failing sktime workflows were read during judgment only.
- One manual run on 2027-01-02; runs read per workflow range from 2 (sktime datasets) to 26 (skrub test), and series lengths differ.

## Evidence

- sktime/sktime#12532 (open): "[BUG] weekly estimator workflows run estimators tagged tests:skip_all / tests:skip_by_name" — https://github.com/sktime/sktime/issues/12532
- sktime/sktime#12553 (open PR, fixes #12532) — https://github.com/sktime/sktime/pull/12553
- shap/shap#5332 (closed, automated stale-wheels notice for an earlier gap) — https://github.com/shap/shap/issues/5332

The measuring driver was a throwaway script, not committed, as in #1442; the pure functions and the fetch are in ci_failures.py.
