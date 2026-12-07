# Research opportunity discovery — human review

**Read-only experiment. No messages were sent.** Mentions are evidence for triage, not proof of a performance gain, confirmed blocker, or available contributor.

Sample: **50** ID-selected open issues out of **205** open issues, excluding **10** original cases. Seed: 2026-W50. Source re-reads: **50**.

Found **3** source-linked review cards across **3** issues. No automatic impact ranking.

## Up to five new, unclaimed review candidates

None in this sample passed the public state checks. This is not proof that no work exists.


## All source-backed candidates and dispositions

## [55: explore diffusion llm](https://github.com/OpenEuroLLM/Taskboard/issues/55)

- Signal: performance_mention — literal source mention; claim not independently verified
- Required verification: Reported performance phrase, not an independently reproduced gain; request comparable measurements.
- Manual feedback state: new
- Opportunity state: **in_progress** (issue_assigned_activity_unconfirmed)
- State evidence: https://github.com/OpenEuroLLM/Taskboard/issues/55
- Suggested contact (not notified): @dianaonutu (github_assignee)
- Stable ID: github:OpenEuroLLM/Taskboard#55:performance_mention
- Source excerpts:
  - [issue_body](https://github.com/OpenEuroLLM/Taskboard/issues/55): gnificantly reducing inference time (InceptionLabs reports a 10x speedup in decoding with Mercury). The number of generation steps is def (SHA256 a3b81b9b7f1c25b13f8940c7ca0ac1c2894d4594f4bc8f0cc549d2b953689b70)

## [153: Context length extension experiments with Yarn + Longrope](https://github.com/OpenEuroLLM/Taskboard/issues/153)

- Signal: reported_memory_issue — literal source mention; claim not independently verified
- Required verification: Reported memory difficulty; reproduce it and locate the failure phase.
- Manual feedback state: new
- Opportunity state: **in_progress** (issue_assigned_activity_unconfirmed)
- State evidence: https://github.com/OpenEuroLLM/Taskboard/issues/153
- Suggested contact (not notified): @luomajouni (github_assignee)
- Stable ID: github:OpenEuroLLM/Taskboard#153:reported_memory_issue
- Source excerpts:
  - [issue_comment](https://github.com/OpenEuroLLM/Taskboard/issues/153#issuecomment-3569547105): ength for training - Context parallel needed to be used to avoid OOM - Comparing the models with Ruler & Helmet evals - Out of 13 R (SHA256 3ce3d12a70c5fe1e4e9e1e301f8fa9122efccec5ad81bcd5a7bdae1f5a8c3d4c)

## [216: sparse multilingual models scaling experiments](https://github.com/OpenEuroLLM/Taskboard/issues/216)

- Signal: reported_memory_issue — literal source mention; claim not independently verified
- Required verification: Reported memory difficulty; reproduce it and locate the failure phase.
- Manual feedback state: new
- Opportunity state: **in_progress** (issue_assigned_activity_unconfirmed)
- State evidence: https://github.com/OpenEuroLLM/Taskboard/issues/216
- Suggested contact (not notified): @aaronkl, @swag2198, @dharmsen, @abhash-er (github_assignee)
- Stable ID: github:OpenEuroLLM/Taskboard#216:reported_memory_issue
- Source excerpts:
  - [issue_comment](https://github.com/OpenEuroLLM/Taskboard/issues/216#issuecomment-5088095350): | | 0.4B | 87.5% | 4 | EP=4 | oom | oom | oom | (SHA256 c1d914c077407aaac40a6712c100c3d9c12e4dff5e290da9ea27f75c51937963)

## Limitations

Deterministic, weekly rotating 50-issue sample of currently open tasks; heuristic text triage only, not verified impact or a project-wide ranking. Cross-referenced PRs and assignees indicate possible activity, not a fix. Only a bounded timeline is checked; absence of a PR is not proof none exists. New means unclaimed in observed public evidence, not maintainer-approved. Human review required before communication; no posts sent.

Feedback is human-entered, not automatically verified against GitHub. Absence from a rotating sample does not indicate an issue is resolved.
