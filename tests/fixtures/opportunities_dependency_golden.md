# Research opportunities for human review

**Read-only pilot.** Every finding is derived from the independent ten-issue impact audit. No GitHub messages, labels or notifications have been sent. Selection is not a project-wide ranking or a verified acceleration.

Examined **10** purposefully sampled issues; **1** evidence-triggered proposals.

## [github:OpenEuroLLM/Taskboard#391](https://github.com/OpenEuroLLM/Taskboard/issues/391) — Ensuring post-training pipeline works

- Evidence: `explicit_upstream_dependency` (author-declared, not proven blocking).
- Proposed action: Complete LlamaFactory support so a same-configuration TRL throughput comparison can be run.
- Required verification: Verify Taskboard #432 completion, then benchmark comparable SFT/DPO configurations on LUMI.
- Declared dependency state: **stale** (open with no activity in the last 14 days; last activity 2026-12-07T13:39:22+00:00); evidence: [#432](https://github.com/OpenEuroLLM/Taskboard/issues/432)
- Public contact: @Neonkraft (`github_issue_assignee`; please confirm the appropriate person).
- Suggested channel: [existing issue](https://github.com/OpenEuroLLM/Taskboard/issues/391); **human approval required before any outreach**.
- Draft question for review: Would a reproducible check help? Verify Taskboard #432 completion, then benchmark comparable SFT/DPO configurations on LUMI.
- Original-source evidence:
  - [Compare throughput against the existing TRL implementation](https://github.com/OpenEuroLLM/Taskboard/issues/391) (SHA256 `3a88d7745a1405179ae3646bdb738d356f40a27cc7a55bb01974b366af19879f`)
  - [__Dependencies__ Issue #432](https://github.com/OpenEuroLLM/Taskboard/issues/391) (SHA256 `3a88d7745a1405179ae3646bdb738d356f40a27cc7a55bb01974b366af19879f`)
- Author-declared upstream task: `github:OpenEuroLLM/Taskboard#432`.

## Boundaries

Not project-wide, not independently measured speedups; no automated outreach. Declared-dependency states are point-in-time read-only re-checks with a 14-day activity window; a failed read is reported as unknown and nothing is posted
Source evidence is attributed to issue authors/commenters; its scientific claims remain unverified.
