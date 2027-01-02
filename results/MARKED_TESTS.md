# Open issues referenced by xfail/skip test markers (agent-lab #1446)

Manual run on 2027-01-02 (read-only; 27 codeload archive downloads + 50 unauthenticated GitHub API requests; single manual run, not part of the scheduled run; no workflow change). Method: at most 15 registry projects whose patch check says `patch_checkable = yes`, in registry order — statuses computed from each default-branch archive's complete file list with the existing `patch_checkable()` (no dormancy filter; differs from the #1442 stored list, see limitations). One archive per project, capped at 100 MB; test `.py` files read in memory with `tarfile`, never extracted, imported or run. Markers found with `ast` (`marked_tests.py`): `pytest.mark.xfail/skip/skipif` (decorators, `pytest.param(marks=...)`, `pytestmark` assignments) and `pytest.xfail()/pytest.skip()` calls; the issue number comes from the reason text or a comment on the marker's lines or the line above (`#123` or a same-repository issue URL; other repositories ignored). The 12 referenced numbers were looked up (cap 60), open issues that are not pull requests kept, and the existing `holdup()` check run on them (pre-filter form; sktime has no registry contribution rules). Verdicts judged by an AI agent on 2027-01-02 from issue titles, bodies, comments and timelines.

## Projects

| project | patch check | test files read | markers |
| --- | --- | --- | --- |
| sktime/sktime | yes | 480 (0 unparseable) | 14 markers, 12 distinct issues |
| OpenEuroLLM/oellm-eval, OpenEuroLLM/post-training, LAION-AI/CLIP_benchmark, LAION-AI/CLAP, hplt-project/OpusCleaner, kyutai-labs/pocket-tts, Helsinki-NLP/OpusFilter, OpenEuroLLM/JudgeArena, OpenEuroLLM/oellm-autoexp, CodeGraphContext/CodeGraphContext, QuTech-Delft/quantuminspire, skrub-data/skrub, mne-tools/mne-python, deepset-ai/haystack | yes | 1139 (0 unparseable) | 0 |
| shap/shap, Helsinki-NLP/Tatoeba-Challenge | not computed | archive > 100 MB (download capped) | unknown, never "no markers" (shap was `yes` in the #1442 stored run) |
| 10 further registry projects downloaded before the 15-yes cap was reached | no_python_tests (8), tests_outside_package (2) | — | not scanned |

An independent regex cross-check of all 15 archives found no issue-referencing marker the `ast` detector missed; it did confirm one marker correctly ignored because it cites another repository's issue (haystack skips a test citing openai/openai-python#2305).

## Referenced issues (verdicts judged by an AI agent, 2027-01-02)

| issue | age | test (marker) | hold-up result | verdict | reason |
| --- | --- | --- | --- | --- | --- |
| [sktime#7080](https://github.com/sktime/sktime/issues/7080) | 2.3 y | [test_temporian.py:208](https://github.com/sktime/sktime/blob/main/sktime/transformations/tests/test_temporian.py#L208) xfail | ok (no reasons) | usable | the only row that holds up; xfail still on main, fix checkable by removing it; caveat: cause undiagnosed (possibly a temporian version change) and a 2024 helper could not reproduce locally |
| [sktime#10555](https://github.com/sktime/sktime/issues/10555) | 0.5 y | [test_forecasting.py:180](https://github.com/sktime/sktime/blob/main/sktime/benchmarking/tests/test_forecasting.py#L180) xfail | not ok: assigned, open PR #11120, merged PR #10570 | taken | assigned and open fix PR #11120 exists; merged #10570 only added the xfail |
| [sktime#11257](https://github.com/sktime/sktime/issues/11257) | 0.3 y | [test_pytorchforecasting.py:28](https://github.com/sktime/sktime/blob/main/sktime/forecasting/tests/test_pytorchforecasting.py#L28) xfail | not ok: cross_referenced_open_pr | taken | open PR #11260 claims the fix |
| [sktime#6260](https://github.com/sktime/sktime/issues/6260) | 2.7 y | [test_varmax.py:17](https://github.com/sktime/sktime/blob/main/sktime/forecasting/tests/test_varmax.py#L17) skip (×2) | not ok: work_claim, open PR #9154, merged PR #11119 | taken | open PR #9154 states "fixes #6260"; a work claim is in the comments |
| [sktime#7725](https://github.com/sktime/sktime/issues/7725) | 1.9 y | [test_shapelet_transform.py:12](https://github.com/sktime/sktime/blob/main/sktime/transformations/shapelet_transform/tests/test_shapelet_transform.py#L12) xfail | not ok: merged PR #7726, open PR #12427 | taken | open PR #12427 fixes the test and removes the xfail |
| [sktime#5460](https://github.com/sktime/sktime/issues/5460) | 3.2 y | [test_datadownload.py:41](https://github.com/sktime/sktime/blob/main/sktime/datasets/tests/test_datadownload.py#L41) xfail | not ok: cross_referenced_merged_pr (marker-adding PR #5461) | needs hardware or data | sporadic CI timeouts downloading remote UCR/UEA datasets; not a deterministic code defect |
| [sktime#4904](https://github.com/sktime/sktime/issues/4904) | 3.5 y | [test_mlflow_sktime_model_export.py:650](https://github.com/sktime/sktime/blob/main/sktime/utils/tests/test_mlflow_sktime_model_export.py#L650) xfail | not ok: cross_referenced_merged_pr (marker-adding PR #4913) | upstream | contributor: "doesn't look like sktime problem", likely the mlflow 2.5.0 release; maintainer xfail'ed it hoping it goes away upstream |
| [sktime#3930](https://github.com/sktime/sktime/issues/3930) | 4.1 y | [test_feature_importances_.py:24](https://github.com/sktime/sktime/blob/main/sktime/base/_panel/forest/tests/test_feature_importances_.py#L24) xfail (×2) | not ok: cross_referenced_merged_pr (PR #3926, a Dec-2022 sklearn-1.2.0 compat fix) | unsure | cause never diagnosed ("not exactly clear, possibly sklearn interface changes"); no activity since 2022; may be upstream |
| [sktime#7928](https://github.com/sktime/sktime/issues/7928) | 1.8 y | [test_convert_bugfixes.py:32](https://github.com/sktime/sktime/blob/main/sktime/datatypes/tests/test_convert_bugfixes.py#L32) xfail | not ok: cross_referenced_merged_pr (PR #7943, unrelated) | unsure | umbrella issue aggregating many estimator test failures; the marked test is one sub-failure among many |
| [sktime#4835](https://github.com/sktime/sktime/issues/4835) | 3.5 y | [test_kalman_filter.py:762](https://github.com/sktime/sktime/blob/main/sktime/transformations/tests/test_kalman_filter.py#L762) xfail | not ok: cross_referenced_merged_pr (marker-adding PR #4836) | unsure | numpy inhomogeneous-shape ValueError tied to py3.8-3.10; current reproducibility on the supported matrix unconfirmed; no activity since 2023 |

Not judged (row cap of 10): [sktime#5462](https://github.com/sktime/sktime/issues/5462) (xfail, test_datadownload.py:94; hold-up not ok via marker-adding PR #5461; same sporadic remote-data pattern as #5460) and [sktime#6153](https://github.com/sktime/sktime/issues/6153) (xfail, test_base.py:364; hold-up not ok via merged sub-fix PRs; umbrella issue like #7928).

## Measure

1 usable of 10 judged (taken 4, needs hardware or data 1, upstream 1, unsure 3) — below the fixed threshold of at least 2 usable rows, so on this evidence the next step does not add this source to the report. The second not-worth-it criterion also points the same way: 10 of the 12 issues concern soft-dependency integrations, other libraries or remote data rather than the project's own code.

## Limitations

- Selection: patch statuses computed from the default-branch archive (complete file list) with the existing `patch_checkable()`, registry order, no dormancy filter — this selected 15 yes projects, four of which (CLIP_benchmark, CLAP, OpusCleaner, OpusFilter) are not in the #1442 stored list, which applied the weekly run's dormancy filter and API git trees. shap/shap and Tatoeba-Challenge exceeded the 100 MB cap, so their status and markers are unknown, not "no markers".
- Detector scope: pytest marker forms only; `unittest.skip`/`skipUnless` and custom skip decorators are not detected (CodeGraphContext uses `@unittest.skipUnless`), and markers citing other repositories' issues are ignored by design (haystack's skip cites openai-python#2305) — upstream-defect markers are invisible to this probe.
- `cross_referenced_merged_pr` in the hold-up result often means the PR that added the marker referenced the issue, not that the issue was fixed; the verdicts account for this by reading the PR titles, but they remain AI judgments, not maintainer confirmations.
- One manual run on 2027-01-02; old issues were not dropped — age is shown instead — but a marker still on main is only evidence that the defect was accepted, not that it still reproduces.

## Evidence

- Marker-adding PRs (merged): [#5461](https://github.com/sktime/sktime/pull/5461) (xfail remote data loaders, #5460/#5462), [#4836](https://github.com/sktime/sktime/pull/4836) (skip Kalman filter test, #4835), [#4913](https://github.com/sktime/sktime/pull/4913) (xfail mlflow failure, #4904), [#6262](https://github.com/sktime/sktime/pull/6262) (temporary skip, #6260), [#7726](https://github.com/sktime/sktime/pull/7726) (temporary skip, #7725), [#10570](https://github.com/sktime/sktime/pull/10570) (temporarily skip, #10555).
- Open fix PRs behind "taken" verdicts: [#11120](https://github.com/sktime/sktime/pull/11120) (#10555), [#11260](https://github.com/sktime/sktime/pull/11260) (#11257), [#9154](https://github.com/sktime/sktime/pull/9154) (#6260), [#12427](https://github.com/sktime/sktime/pull/12427) (#7725).
- #7080 comment thread: maintainer guidance to reproduce the temporian failure (2024-10-26/30), helper could not reproduce locally; no activity since 2024-10-30 — https://github.com/sktime/sktime/issues/7080
- #4904 comments: "Doesn't look like sktime problem to me, might be related to latest mlflow release" (2023-07-19) — https://github.com/sktime/sktime/issues/4904

The measuring driver (archive download, patch-status computation, issue lookup and hold-up wiring) was a throwaway script, not committed, as in #1442; the marker detection and archive reading are in `marked_tests.py` with offline tests in `tests/test_marked_tests.py`.
