# Time to first claim or pull request (agent-lab #1442)

Manual run on 2027-01-01 (read-only GitHub API, 161 of 250 requests, single manual run, not part of the scheduled run). Bugs opened in the last 90 days, open and closed, at least 14 days old, at most 10 newest per project, in at most 10 registry projects whose patch check says `patch_checkable = yes` (registry order; patch-check statuses seen: {"yes": 14, "no_python_tests": 9, "tests_outside_package": 2}). Stored data was checked first: neither results/*.json nor the Nexus production snapshot store comment or timeline timestamps, so every issue was read from the API. Detectors: the existing WORK_CLAIM claim pattern (#1245/#1278/#1297), the existing FIX_OFFER_RE offer pattern (#1380), assignments and cross-referenced pull requests; bots ignored. `author_offer` (a fix offered in the issue text) is 0 hours by definition and left out of the taken-within counts. The measuring driver is a throwaway script, not committed, to keep the change under 250 lines; the pure functions are in time_to_taken.py.

| project | issues | author_offer | taken <=24h | taken <=72h | taken <=14d | still_free | unknown |
| --- | --- | --- | --- | --- | --- | --- | --- |
| CodeGraphContext/CodeGraphContext | 10 | 2 | 6/8 | 7/8 | 8/8 | 0 | 0 |
| OpenEuroLLM/JudgeArena | 2 | 0 | 2/2 | 2/2 | 2/2 | 0 | 0 |
| OpenEuroLLM/oellm-autoexp | 5 | 0 | 3/5 | 3/5 | 3/5 | 0 | 0 |
| OpenEuroLLM/oellm-eval | 4 | 0 | 3/4 | 4/4 | 4/4 | 0 | 0 |
| OpenEuroLLM/post-training | 2 | 0 | 2/2 | 2/2 | 2/2 | 0 | 0 |
| QuTech-Delft/quantuminspire | 1 | 0 | 0/1 | 0/1 | 0/1 | 1 | 0 |
| kyutai-labs/pocket-tts | 10 | 0 | 4/10 | 4/10 | 4/10 | 4 | 0 |
| shap/shap | 10 | 2 | 8/8 | 8/8 | 8/8 | 0 | 0 |
| skrub-data/skrub | 10 | 4 | 3/6 | 5/6 | 6/6 | 0 | 0 |
| sktime/sktime | 10 | 1 | 8/9 | 9/9 | 9/9 | 0 | 0 |
| **total** | 64 | 9 | 39/55 | 44/55 | 46/55 | 5 | 0 |

Unknown: 0 of 64 issues (missing or cut-off data); they stand in no rate. taken x/y: x taken within the limit out of y issues observed for at least that long.

## Decision rule and recommendation

Decision rule (fixed before the run; author_offer left out): at least half of the issues observed for 72 hours taken within 72 hours means good bugs are usually taken within a day or two - timing is the problem, the graph has to look sooner and better text rules cannot help much; at most a quarter of the issues observed for 14 days taken within 14 days means good bugs stay free for weeks - timing is not the problem and better text rules can help; anything between is inconclusive; no observed issues means the measurement is missing.

Good bugs are usually taken within a day or two (at least half of the issues observed for 72 hours were taken within 72 hours): timing is the problem, so the graph has to look sooner; better text rules cannot help much.

## Limitations

- Selection, not a random sample: at most 10 `patch_checkable = yes` projects in registry order and their 10 newest bugs at least 14 days old; projects whose git tree is truncated patch-check as "unknown" and are left out.
- A cross-referenced pull request at 0.0 h usually means the maintainer opened the issue and the pull request together, so the issue was never really free; such entries inflate the fast-taken share (many 0.0 h linked_pr rows below).
- Cross-repository pull request references count as linked_pr, consistent with the hold-up pre-filter (e.g. kyutai-labs/pocket-tts#395).
- Claim and offer detection is the existing rule-based detector; offers it misses are not counted, so the measured times are upper bounds of the true time to first take.
- One manual run on 2027-01-01; per-project variance is high (shap/shap and sktime/sktime: nearly all taken within hours; kyutai-labs/pocket-tts: 4 of 10 within 24 h and 4 still free for weeks).

## Evidence

- OpenEuroLLM/oellm-eval#154 (closed): taken by linked_pr after 9.1 h (2026-10-28T23:35:33+00:00); https://github.com/OpenEuroLLM/oellm-eval/pull/155
- OpenEuroLLM/oellm-eval#151 (open): taken by assignment after 0.1 h (2026-10-28T11:29:46+00:00); https://github.com/OpenEuroLLM/oellm-eval/issues/151
- OpenEuroLLM/oellm-eval#149 (closed): taken by assignment after 7.9 h (2026-10-27T16:16:07+00:00); https://github.com/OpenEuroLLM/oellm-eval/issues/149
- OpenEuroLLM/oellm-eval#144 (closed): taken by linked_pr after 30.7 h (2026-10-23T21:25:21+00:00); https://github.com/OpenEuroLLM/oellm-eval/pull/145
- OpenEuroLLM/post-training#74 (open): taken by linked_pr after 0.0 h (2026-11-12T12:04:30+00:00); https://github.com/OpenEuroLLM/post-training/pull/68
- OpenEuroLLM/post-training#63 (closed): taken by linked_pr after 23.9 h (2026-10-24T07:43:50+00:00); https://github.com/OpenEuroLLM/post-training/pull/64
- kyutai-labs/pocket-tts#473 (closed): taken by linked_pr after 1.5 h (2026-12-18T10:34:57+00:00); https://github.com/kyutai-labs/pocket-tts/pull/474
- kyutai-labs/pocket-tts#442 (closed): taken by linked_pr after 0.0 h (2026-11-22T04:55:44+00:00); https://github.com/kyutai-labs/pocket-tts/pull/443
- kyutai-labs/pocket-tts#434 (open): still free after 1135.5 h; https://github.com/kyutai-labs/pocket-tts/issues/434
- kyutai-labs/pocket-tts#419 (open): taken by linked_pr after 1040.3 h (2026-12-21T06:33:40+00:00); https://github.com/kyutai-labs/pocket-tts/pull/480
- kyutai-labs/pocket-tts#413 (closed): still free after 1390.3 h; https://github.com/kyutai-labs/pocket-tts/issues/413
- kyutai-labs/pocket-tts#410 (open): still free after 1412.5 h; https://github.com/kyutai-labs/pocket-tts/issues/410
- kyutai-labs/pocket-tts#395 (closed): taken by linked_pr after 1264.6 h (2026-12-12T14:10:10+00:00); https://github.com/ROCm/hrx-loom-library/pull/135
- kyutai-labs/pocket-tts#393 (closed): taken by linked_pr after 0.7 h (2026-10-20T21:32:43+00:00); https://github.com/kyutai-labs/pocket-tts/pull/394
- kyutai-labs/pocket-tts#391 (closed): taken by linked_pr after 1.8 h (2026-10-20T20:48:21+00:00); https://github.com/kyutai-labs/pocket-tts/pull/392
- kyutai-labs/pocket-tts#372 (open): still free after 1851.1 h; https://github.com/kyutai-labs/pocket-tts/issues/372
- OpenEuroLLM/JudgeArena#167 (closed): taken by assignment after 0.0 h (2026-11-03T08:06:11+00:00); https://github.com/OpenEuroLLM/JudgeArena/issues/167
- OpenEuroLLM/JudgeArena#147 (closed): taken by assignment after 0.0 h (2026-10-28T15:21:37+00:00); https://github.com/OpenEuroLLM/JudgeArena/issues/147
- OpenEuroLLM/oellm-autoexp#76 (open): taken by linked_pr after 341.5 h (2026-11-06T16:40:24+00:00); https://github.com/OpenEuroLLM/oellm-autoexp/pull/80
- OpenEuroLLM/oellm-autoexp#75 (open): taken by linked_pr after 341.0 h (2026-11-06T16:11:47+00:00); https://github.com/OpenEuroLLM/oellm-autoexp/pull/78
- OpenEuroLLM/oellm-autoexp#71 (closed): taken by linked_pr after 0.0 h (2026-10-23T10:33:15+00:00); https://github.com/OpenEuroLLM/oellm-autoexp/pull/72
- OpenEuroLLM/oellm-autoexp#69 (closed): taken by linked_pr after 0.0 h (2026-10-23T10:23:15+00:00); https://github.com/OpenEuroLLM/oellm-autoexp/pull/70
- OpenEuroLLM/oellm-autoexp#67 (closed): taken by linked_pr after 0.0 h (2026-10-23T10:12:08+00:00); https://github.com/OpenEuroLLM/oellm-autoexp/pull/68
- CodeGraphContext/CodeGraphContext#2011 (closed): taken by author_offer after 0.0 h (2026-12-14T21:14:49Z); https://github.com/CodeGraphContext/CodeGraphContext/issues/2011
- CodeGraphContext/CodeGraphContext#2001 (closed): taken by linked_pr after 10.5 h (2026-12-11T21:05:11+00:00); https://github.com/CodeGraphContext/CodeGraphContext/pull/2002
- CodeGraphContext/CodeGraphContext#1993 (closed): taken by linked_pr after 0.8 h (2026-12-10T20:56:32+00:00); https://github.com/CodeGraphContext/CodeGraphContext/pull/1997
- CodeGraphContext/CodeGraphContext#1989 (closed): taken by author_offer after 0.0 h (2026-12-10T17:44:20Z); https://github.com/CodeGraphContext/CodeGraphContext/issues/1989
- CodeGraphContext/CodeGraphContext#1977 (closed): taken by linked_pr after 1.1 h (2026-12-06T12:30:01+00:00); https://github.com/CodeGraphContext/CodeGraphContext/pull/1978
- CodeGraphContext/CodeGraphContext#1976 (closed): taken by linked_pr after 22.8 h (2026-12-07T10:10:52+00:00); https://github.com/CodeGraphContext/CodeGraphContext/pull/1983
- CodeGraphContext/CodeGraphContext#1974 (closed): taken by linked_pr after 5.5 h (2026-12-06T11:05:05+00:00); https://github.com/CodeGraphContext/CodeGraphContext/pull/1975
- CodeGraphContext/CodeGraphContext#1953 (closed): taken by linked_pr after 18.0 h (2026-12-02T21:00:39+00:00); https://github.com/CodeGraphContext/CodeGraphContext/pull/1963
- CodeGraphContext/CodeGraphContext#1940 (closed): taken by claim after 84.6 h (2026-11-26T10:55:29+00:00); https://github.com/CodeGraphContext/CodeGraphContext/issues/1940#issuecomment-7190020798
- CodeGraphContext/CodeGraphContext#1939 (closed): taken by linked_pr after 31.6 h (2026-11-24T05:56:17+00:00); https://github.com/CodeGraphContext/CodeGraphContext/pull/1941
- sktime/sktime#12326 (open): taken by linked_pr after 67.0 h (2026-12-20T20:31:21+00:00); https://github.com/sktime/sktime/pull/12394
- sktime/sktime#12324 (open): taken by linked_pr after 0.1 h (2026-12-18T00:18:24+00:00); https://github.com/sktime/sktime/pull/12325
- sktime/sktime#12315 (open): taken by claim after 16.3 h (2026-12-17T08:54:25+00:00); https://github.com/sktime/sktime/issues/12315#issuecomment-7800609010
- sktime/sktime#12313 (open): taken by linked_pr after 0.0 h (2026-12-16T07:28:33+00:00); https://github.com/sktime/sktime/pull/12314
- sktime/sktime#12309 (open): taken by linked_pr after 7.4 h (2026-12-16T02:05:09+00:00); https://github.com/sktime/sktime/pull/12310
- sktime/sktime#12305 (closed): taken by linked_pr after 0.7 h (2026-12-15T15:01:32+00:00); https://github.com/sktime/sktime/pull/12306
- sktime/sktime#12298 (open): taken by linked_pr after 0.3 h (2026-12-14T17:04:26+00:00); https://github.com/sktime/sktime/pull/12299
- sktime/sktime#12295 (open): taken by linked_pr after 1.3 h (2026-12-14T15:43:27+00:00); https://github.com/sktime/sktime/pull/12296
- sktime/sktime#12290 (open): taken by author_offer after 0.0 h (2026-12-14T10:16:54Z); https://github.com/sktime/sktime/issues/12290
- sktime/sktime#12286 (open): taken by linked_pr after 0.2 h (2026-12-14T06:28:19+00:00); https://github.com/sktime/sktime/pull/12287
- shap/shap#5417 (open): taken by author_offer after 0.0 h (2026-12-12T19:44:03Z); https://github.com/shap/shap/issues/5417
- shap/shap#5410 (open): taken by linked_pr after 0.0 h (2026-12-12T01:59:27+00:00); https://github.com/shap/shap/pull/5411
- shap/shap#5406 (closed): taken by linked_pr after 0.0 h (2026-12-10T10:03:49+00:00); https://github.com/shap/shap/pull/5407
- shap/shap#5403 (open): taken by claim after 9.5 h (2026-12-10T02:58:27+00:00); https://github.com/shap/shap/issues/5403#issuecomment-7573392598
- shap/shap#5401 (closed): taken by linked_pr after 0.0 h (2026-12-09T10:23:43+00:00); https://github.com/shap/shap/pull/5402
- shap/shap#5384 (open): taken by linked_pr after 0.6 h (2026-12-02T09:11:32+00:00); https://github.com/shap/shap/pull/5385
- shap/shap#5382 (open): taken by linked_pr after 0.0 h (2026-12-01T21:41:34+00:00); https://github.com/shap/shap/pull/5383
- shap/shap#5371 (open): taken by linked_pr after 21.1 h (2026-11-29T13:36:55+00:00); https://github.com/shap/shap/pull/5375
- shap/shap#5368 (open): taken by author_offer after 0.0 h (2026-11-28T08:16:31Z); https://github.com/shap/shap/issues/5368
- shap/shap#5366 (open): taken by linked_pr after 5.5 h (2026-11-27T18:06:49+00:00); https://github.com/shap/shap/pull/5367
- QuTech-Delft/quantuminspire#559 (open): still free after 535.6 h; https://github.com/QuTech-Delft/quantuminspire/issues/559
- skrub-data/skrub#2499 (open): taken by author_offer after 0.0 h (2026-12-17T07:21:28Z); https://github.com/skrub-data/skrub/issues/2499
- skrub-data/skrub#2493 (open): taken by linked_pr after 237.3 h (2026-12-18T14:51:54+00:00); https://github.com/skrub-data/skrub/pull/2502
- skrub-data/skrub#2490 (open): taken by claim after 62.0 h (2026-12-11T03:07:54+00:00); https://github.com/skrub-data/skrub/issues/2490#issuecomment-7608382368
- skrub-data/skrub#2487 (closed): taken by author_offer after 0.0 h (2026-12-07T04:05:52Z); https://github.com/skrub-data/skrub/issues/2487
- skrub-data/skrub#2476 (open): taken by author_offer after 0.0 h (2026-11-30T19:22:49Z); https://github.com/skrub-data/skrub/issues/2476
- skrub-data/skrub#2472 (closed): taken by linked_pr after 10.7 h (2026-11-29T00:25:50+00:00); https://github.com/skrub-data/skrub/pull/2473
- skrub-data/skrub#2467 (closed): taken by assignment after 8.5 h (2026-11-27T08:40:23+00:00); https://github.com/skrub-data/skrub/issues/2467
- skrub-data/skrub#2466 (closed): taken by assignment after 14.5 h (2026-11-27T08:39:10+00:00); https://github.com/skrub-data/skrub/issues/2466
- skrub-data/skrub#2464 (open): taken by author_offer after 0.0 h (2026-11-25T09:42:59Z); https://github.com/skrub-data/skrub/issues/2464
- skrub-data/skrub#2463 (open): taken by assignment after 66.2 h (2026-11-27T08:46:46+00:00); https://github.com/skrub-data/skrub/issues/2463
