# Research opportunity discovery — human review

**Read-only experiment. No messages were sent.** Mentions are evidence for triage, not proof of a performance gain, confirmed blocker, or available contributor.

Sample: **50** ID-selected open issues out of **213** open issues, excluding **10** original cases. Seed: 2026-W51. Source re-reads: **50**.

Found **2** source-linked review cards with **3** signals. No automatic impact ranking.

**0** issues matched `open_question` in this sample. A later author or assignee reply ending in a statement counts as a possible answer.

## Up to five new or stale assigned review candidates

- **Stale assignment** — [#438: Qwen3.5 35B-A3B hybrid MoE weak and strong scaling](https://github.com/OpenEuroLLM/Taskboard/issues/438) — performance_mention, reported_memory_issue; inspect the evidence before volunteering.

## All source-backed candidates and dispositions

## [438: Qwen3.5 35B-A3B hybrid MoE weak and strong scaling](https://github.com/OpenEuroLLM/Taskboard/issues/438)

- Opportunity state: **in_progress** (assigned_stale)
- State evidence: https://github.com/OpenEuroLLM/Taskboard/issues/438#issuecomment-6262337241
- Suggested contact (not notified): @ibaucells (github_assignee)
- Last observed assignee activity (30-day window): 2026-10-19T07:48:35+00:00
- Signal: performance_mention — literal source mention; claim not independently verified
  - Required verification: Reported performance phrase, not an independently reproduced gain; request comparable measurements.
  - Manual feedback state: new
  - Stable ID: github:OpenEuroLLM/Taskboard#438:performance_mention
  - Evidence kind: measured_result
- Signal: reported_memory_issue — literal source mention; claim not independently verified
  - Required verification: Reported memory difficulty; reproduce it and locate the failure phase.
  - Manual feedback state: new
  - Stable ID: github:OpenEuroLLM/Taskboard#438:reported_memory_issue
- Reported numbers (unverified): 6,016 tok/s/GPU · 115.0 TFLOP/s/GPU · −14 % (baseline not stated in excerpt) [c1](https://github.com/OpenEuroLLM/Taskboard/issues/438#issuecomment-6262337241); 7,239 tok/s/GPU · 141.0 TFLOP/s/GPU · 14.3 % MFU · +4 % vs 6,971 [c2](https://github.com/OpenEuroLLM/Taskboard/issues/438#issuecomment-6266459981)
- Source excerpts:
  - [issue_comment](https://github.com/OpenEuroLLM/Taskboard/issues/438#issuecomment-6262337241): x loss, coefficient 1e-3), throughput is 115.0 TFLOP/s/GPU and 6,016 tokens/s/GPU (mean over iterations 11–40). That is −14% compared with for (SHA256 6cc1db6ce05e2f44f26956523311c73ead768d2da7b71a6464b13e299a1e371f)
  - [issue_comment](https://github.com/OpenEuroLLM/Taskboard/issues/438#issuecomment-6266459981): -A3B, 8 nodes, GBS 4096, forced balancing) our stack reaches **7,239 tokens/s/GPU (141.0 TFLOP/s/GPU, 14.3 % MFU)**, +4 % over 6,971. With **r (SHA256 97eb6e20d42a894314520dc2275cabd831964445715c0327fb386f7e2e1ae7cc)

## [467: Prelude 9B v3 Post-Training (Ablations → Phase 1 SFT → Phase 2 Cooldown → Phase 3 RLVR)](https://github.com/OpenEuroLLM/Taskboard/issues/467)

- Opportunity state: **in_progress** (assigned_active)
- State evidence: https://github.com/OpenEuroLLM/Taskboard/issues/467#issuecomment-7676199280
- Suggested contact (not notified): @jonabur (github_assignee)
- Last observed assignee activity (30-day window): 2026-12-13T16:44:37+00:00
- Signal: performance_mention — literal source mention; claim not independently verified
  - Required verification: Reported performance phrase, not an independently reproduced gain; request comparable measurements.
  - Manual feedback state: new
  - Stable ID: github:OpenEuroLLM/Taskboard#467:performance_mention
  - Evidence kind: summary_fragment
- Source excerpts:
  - [issue_comment](https://github.com/OpenEuroLLM/Taskboard/issues/467#issuecomment-7676199280): *Long-Context ('8/8' TW 'RULER 65k/131k', 'ROCM_AITER_FA' '7.2×' speedup) & 'm-ArenaHard v2.0' ('6/6' battles, '12,948' judgments each):* (SHA256 38b591e23f1aac4989c797f17d9b181961653ba67c5649e1d05f70d3f860285a)

## Limitations

Deterministic, weekly rotating 50-issue sample of currently open tasks; heuristic text triage only, not verified impact or a project-wide ranking. Cross-referenced PRs and assignees indicate possible activity, not a fix. Only a bounded timeline is checked; absence of a PR is not proof none exists. New means unclaimed in observed public evidence, not maintainer-approved. Human review required before communication; no posts sent.

Feedback is human-entered, not automatically verified against GitHub. Absence from a rotating sample does not indicate an issue is resolved.
