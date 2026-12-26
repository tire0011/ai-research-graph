# Research opportunity discovery — human review

**Read-only experiment. No messages were sent.** Mentions are evidence for triage, not proof of a performance gain, confirmed blocker, or available contributor.

Sample: **50** ID-selected open issues out of **214** open issues, excluding **10** original cases. Seed: 2026-W52. Source re-reads: **50**.

## Proposed targets that are no longer free

- [deepset-ai/haystack#14451](https://github.com/deepset-ai/haystack/issues/14451) — claimed by @Boulea7 on 2026-12-25T14:16:52Z: "I prepared a focused fix for this report." (https://github.com/deepset-ai/haystack/issues/14451#issuecomment-8068478342)
- [DLR-RM/stable-baselines3#2185](https://github.com/DLR-RM/stable-baselines3/issues/2185) — claimed by @Rishitha2628 on 2026-08-28T20:02:24Z: "Since there hasn't been a PR for this, I'd be happy to take it." (https://github.com/DLR-RM/stable-baselines3/issues/2185#issuecomment-5457186966)

Ever checked: **167** of **207** currently open issues eligible for sampling (**80.7** %); never checked: **40**; median weeks since last check: **2**.

Found **2** source-linked review cards with **3** signals. No automatic impact ranking.

**0** issues matched `open_question` in this sample. A later author or assignee reply ending in a statement counts as a possible answer.

## Up to five new or stale assigned review candidates

- **Stale assignment** — [#450: HF vs vLLM on oellm-eval](https://github.com/OpenEuroLLM/Taskboard/issues/450) — performance_mention; inspect the evidence before volunteering.

## All source-backed candidates and dispositions

## [438: Qwen3.5 35B-A3B hybrid MoE weak and strong scaling](https://github.com/OpenEuroLLM/Taskboard/issues/438)

- Opportunity state: **follow_up** (actor_commented)
- State evidence: https://github.com/OpenEuroLLM/Taskboard/issues/438#issuecomment-7984138485
- Suggested contact (not notified): @ibaucells (github_assignee)
- Signal: performance_mention — literal source mention; claim not independently verified
  - Required verification: Reported performance phrase, not an independently reproduced gain; request comparable measurements.
  - Manual feedback state: new
  - Stable ID: github:OpenEuroLLM/Taskboard#438:performance_mention
  - Evidence kind: measured_result, summary_fragment
- Signal: reported_memory_issue — literal source mention; claim not independently verified
  - Required verification: Reported memory difficulty; reproduce it and locate the failure phase.
  - Manual feedback state: new
  - Stable ID: github:OpenEuroLLM/Taskboard#438:reported_memory_issue
- Reported numbers (unverified): 6,016 tok/s/GPU · 115.0 TFLOP/s/GPU · −14 % (baseline not stated in excerpt) [c1](https://github.com/OpenEuroLLM/Taskboard/issues/438#issuecomment-6262337241); 7,239 tok/s/GPU · 141.0 TFLOP/s/GPU · 14.3 % MFU · +4 % vs 6,971 [c2](https://github.com/OpenEuroLLM/Taskboard/issues/438#issuecomment-6266459981)
- Source excerpts:
  - [issue_comment](https://github.com/OpenEuroLLM/Taskboard/issues/438#issuecomment-6262337241): x loss, coefficient 1e-3), throughput is 115.0 TFLOP/s/GPU and 6,016 tokens/s/GPU (mean over iterations 11–40). That is −14% compared with for (SHA256 6cc1db6ce05e2f44f26956523311c73ead768d2da7b71a6464b13e299a1e371f)
  - [issue_comment](https://github.com/OpenEuroLLM/Taskboard/issues/438#issuecomment-6266459981): -A3B, 8 nodes, GBS 4096, forced balancing) our stack reaches **7,239 tokens/s/GPU (141.0 TFLOP/s/GPU, 14.3 % MFU)**, +4 % over 6,971. With **r (SHA256 97eb6e20d42a894314520dc2275cabd831964445715c0327fb386f7e2e1ae7cc)
  - [issue_comment](https://github.com/OpenEuroLLM/Taskboard/issues/438#issuecomment-7984138485): ports here are from Oct 19 (best strong scaling at 8 nodes with ~7k tokens/s/GPU; open: mHC-4 OOM on PP stage 0 at 8k, coarser recompute and (SHA256 1e73f2213e25c8131ba7f83dce32f373ddd0303b9f588727564d92f3907e133e)

## [450: HF vs vLLM on oellm-eval](https://github.com/OpenEuroLLM/Taskboard/issues/450)

- Opportunity state: **in_progress** (assigned_stale)
- State evidence: https://github.com/OpenEuroLLM/Taskboard/issues/450
- Suggested contact (not notified): @kargibora (github_assignee)
- Last observed assignee activity (30-day window): none observed
- Signal: performance_mention — literal source mention; claim not independently verified
  - Required verification: Reported performance phrase, not an independently reproduced gain; request comparable measurements.
  - Manual feedback state: new
  - Stable ID: github:OpenEuroLLM/Taskboard#450:performance_mention
  - Evidence kind: summary_fragment
- Source excerpts:
  - [issue_body](https://github.com/OpenEuroLLM/Taskboard/issues/450): reedy decoding and a 512-token cap. | Dataset | vLLM end-to-end speedup | HF accuracy | vLLM accuracy | |---|---:|---:|---:| | ARC-Easy (SHA256 687cf8cd1e5a5c7cd59b4366c982dcbf47f0e1bce909240a208194967041b5b3)

## Limitations

Deterministic, weekly rotating 50-issue sample of currently open tasks; heuristic text triage only, not verified impact or a project-wide ranking. Cross-referenced PRs and assignees indicate possible activity, not a fix. Only a bounded timeline is checked; absence of a PR is not proof none exists. New means unclaimed in observed public evidence, not maintainer-approved. Human review required before communication; no posts sent.

Feedback is human-entered, not automatically verified against GitHub. Absence from a rotating sample does not indicate an issue is resolved.
