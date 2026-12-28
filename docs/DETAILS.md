# AI Research Graph — feasibility probe

Read-only prototype for linking research metadata across [OpenEuroLLM GitHub](https://github.com/OpenEuroLLM), [Hugging Face](https://huggingface.co/openeurollm) and [OpenAIRE](https://graph.openaire.eu/).

**Goal:** find demonstrable links between live engineering tasks and open research artifacts; measure gaps before proposing any additional infrastructure. This is independent of the Nexus agent project.

**Long-term research direction (proposed):** [From evidence graph to testable, cross-disciplinary hypotheses](../RESEARCH_VISION.md). This records the overarching mission and question trail; exploratory questions are probes, not silent changes to project scope. The existing evidence-mapping and validation work remains the current implemented scope.

## Publication discovery — arXiv pilot

The existing European opportunity workflow now supports the optional `arxiv_discovery` configuration flag (enabled in its checked-in configuration). It uses two generic topical queries over a 21-day overlapping window, at most two pages of 50 results per query and at least 3.1 seconds between requests. Papers are deduplicated by version-independent arXiv ID and retained in `publication_discovery` inside the existing cumulative state. Explicit GitHub/Hugging Face links enter the existing reference frontier; public links remain reference evidence only. Raw author-provided affiliations, where present, are observations; European relevance remains unknown pending independent corroboration. No new curated repository entries, external posting, full-text downloads or mandatory model/API key.

See the official [API documentation](https://info.arxiv.org/help/api/user-manual.html) and [terms](https://info.arxiv.org/help/api/tou.html). Page-budget truncation and failed requests are reported, not interpreted as exhaustive coverage. A valid zero-result feed is distinct from a transport/parser failure. This pilot does not yet resolve institutions, verify EU affiliation, or guarantee discovery of all recent papers. The previously known Multiverse case in issue #56 is a retrospective acceptance case, not an independent holdout.


### Organization enrichment

With `organization_discovery` enabled, at most six papers per run are selected by least-recently attempted version. When Atom affiliations are missing, the first 512 KiB of the canonical versioned arXiv HTML is inspected for explicit LaTeXML author-affiliation elements; the body is not persisted. At most 16 ROR v2 affiliation queries per run are made and successful observations are cached for 30 days. Results are retained in the existing cumulative `organization_discovery` state, with paper/version, original affiliation text, source URL, ROR identifier, match evidence and registry country codes. Ambiguous, absent or budget-deferred results stay unknown. EU means EU-27 location listed in ROR, not proof of author geography, a company's headquarters or collaboration. HTML affiliations are paper-level rather than per-author links. No automatic promotion. [ROR affiliation API](https://ror.readme.io/docs/api-affiliation), [schema](https://ror.readme.io/docs/ror-data-structure). OpenAIRE exact-ID enrichment is described below.

### OpenAIRE exact-ID enrichment

With `openaire_discovery` enabled, the existing discovery workflow queries the [OpenAIRE Graph v4 API](https://graph.openaire.eu/docs/apis/graph-api-v4/) for up to six modern arXiv identifiers per run, using exact PID matching (including arXiv DOI aliases) and at most five records per identifier. It retains organization and grant assertions with their original provenance where supplied, source URL, retrieval timestamp and coverage diagnostics in `openaire_discovery`. Successful results are eligible for refresh after 14 days; failed requests are retried after one day without erasing prior evidence. A missing record is not proof of absence; source assertions are review-only and may derive from the same upstream data as other adapters. Older arXiv identifiers are not queried. No changes to the OpenAIRE Graph, no independent confirmation of funding or author identity, and no CORDIS integration yet.

### Recursive organization-driven discovery

When `organization_expansion` and web discovery are enabled, up to three previously discovered ROR candidates with an EU-27 location are rotated per run. Each candidate's active ROR record must match the exact identifier and still list an EU location. Up to two explicit HTTPS registry website URLs enter the same bounded, robots-aware public-web frontier with provenance; the existing crawler follows further explicit project and code links. No guessed company domains or repository owners. An additional OpenAIRE query per selected organization uses the documented ROR authorship filter, a 90-day publication window and a generic LLM topic query, with five results at most. Research products are review-only query candidates; explicit code repository URLs enter the same frontier. Refresh is after 28 days, with retry after seven days on source errors. At most two organization website URLs are prioritized within (not in addition to) the existing page budget; previously read entry points are eligible for refresh after 28 days. A failed refresh retains old evidence, marked by its timestamp and latest attempt status. New papers from this route are retained as OpenAIRE candidates, not automatically promoted into the arXiv-version pipeline. Missing ROR matches and non-EU registry candidates remain outside this expansion. Existing curated registry, web limits, and no-outreach policy are unchanged. See [ROR single record](https://ror.readme.io/docs/api-single) and [OpenAIRE filters](https://graph.openaire.eu/docs/apis/graph-api-v4/research-products/filter-syntax/).

### External evidence referrals and connection feedback

The configuration may contain `review_referrals` for manually inspected references from discovered issues, even where an external evidence tool's EU affiliation is not established. Explicit GitHub repositories enter the existing review-only candidate frontier; other report URLs are retained but not crawled automatically. CheckPaper was identified via Kyutai AURA issue #1. No paid/authenticated review calls, remote audit-script execution or unverified accuracy claims. `connection_reviews` records human feedback separately from scientific relations; LAION–Kyutai is marked contacted (user-reported), Multiverse not contacted, and CheckPaper contacted with no further outreach requested. Scientific evidence is unchanged. These records are surfaced in discovery reports. Exact configured GitHub owner pairs are suppressed from fresh outreach review in discovered-source triage, with scientific candidates preserved separately. Other ranking paths are not yet covered. See the follow-up issue for evidence-import validation and a unified feedback policy.

### Public audits and technical review packets

With `checkpaper_evidence` enabled, each discovery run reads the public CheckPaper audit index and rotates through at most five audit READMEs. Git blob identity is checked; only explicit versioned arXiv references are linked. Audit metadata includes source, immutable blob URL, short attributed status excerpt and author-response links. Neither audit scripts nor review API are executed; an audit is not a scientific verdict. Source failure preserves past successful records.

With `discovered_collaboration_review` enabled, the existing source triage selects up to four distinct owners from already inspected active repositories, samples at most 30 recent issue/PR records each, uses the existing collaboration matcher and prepares up to ten source-checked review packets via `collaboration_review.py`, including public coordination context. Exact contact pairs are preserved separately and do not generate fresh outreach suggestions. These are retrieval candidates, not confirmed technical handoffs. Missing license, technical compatibility and private coordination remain open. The same-input baseline information is retained; the existing negative evaluation is not superseded. No automated external communication.

## Real GitHub Search API versus graph-context holdout (2026-11-21)

The [preregistered holdout experiment](../studies/github_search_graph_holdout_20261121/README.md) compares real stratified GitHub Search API results with a typed, source-verified GitHub context overlay **on exactly the same previously unreviewed issue pool**. It checks author activity, source changes, linked PRs, literal scholarly or Hugging Face references and source-code paths, while preserving the original native-search ranking and generating a method-blinded evaluation sheet.

This is **not yet a full OpenAIRE-enriched graph retrieval experiment** and no advantage is claimed without independent source-based rating. The live output is a GitHub Actions artifact, not a public contribution recommendation.

## European AI contribution readiness review (2026-11-21)

An [eight-issue non-blinded review](../studies/eu_opportunity_quality_20261121/REVIEW.md) evaluated the initial cross-project pilot's five heuristic suggestions against the five title-only same-pool suggestions. **No heuristic top-five item was independently confirmed as a new scoped coding task.** The title-only baseline contained one plausible but *not maintainer-confirmed* coding opportunity; the review is too small and non-blind to infer a general performance difference.

A [second, separately evaluated review](../studies/eu_opportunity_quality_20261121/SECOND_REVIEW.md) covers five more candidates from the 19-repository pilot. The initial comparison remains frozen and no overall graph ranking advantage is asserted. Additional review cohorts are append-only in the ledger and checked against current sources.

A [subsequent code-level recheck](../studies/eu_opportunity_quality_20261121/CODE_RECHECK.md) showed that the earlier logging suggestion was partly implemented even though its Issue remained open. The original comparison is preserved as historical evidence; the current quality assessment additionally verifies the pinned repository code commit, and abstains if it changes.

The read-only [source-pinned ledger](../studies/eu_opportunity_quality_20261121/reviews.json) is used by [opportunity_quality_review.py](../opportunity_quality_review.py). It adds a separate quality report without changing historical source evidence or tuning ranking weights on inspected examples. Issue update timestamps **and comment counts** invalidate stale reviews; unknown issues remain **unreviewed**, never automatically marked ready. Contributor permissions and human contact are unchanged.

```powershell
python eu_opportunity_discovery.py --sources eu_opportunity_sources.json --output results/european_ai --review-ledger studies/eu_opportunity_quality_20261121/reviews.json
```

Workflow artifacts include `quality_review.json` and `QUALITY_REVIEW.md`. The benchmark is **not** a full GitHub Search API baseline; that requires a separately frozen future pilot.

## European open AI opportunities — cross-project pilot (2026-11-21)

This separate [read-only discovery](../eu_opportunity_discovery.py) broadens the contribution opportunity search beyond OpenEuroLLM. The November 21 [curated source registry](../eu_opportunity_sources.json) named 19 public AI research/tooling repositories across eight organizations, including OpenEuroLLM, LAION, HPLT, OpenAIRE, OpenLLM-France, Kyutai, Helsinki-NLP and Pleias. The initial 13-repository pilot remains pinned in its archived workflow artifacts; the new sample is not directly comparable without adjusting for the expanded source set. The EU selection is a maintained starting set, **not** a complete inventory of all European AI, and public access does not imply maintainer approval to contribute.

The live registry now also reviews GC.OS repositories and the Quantum Inspire SDK. Scheduled discovery reads the public RAISE RSS feed and the HPLT CORDIS results page within the existing page budget. The results adapter records exact CORDIS deliverable links without downloading documents. The HPLT grant-to-software-to-issue trail, HAIQ partner records and EuroHPC AI Factories relationships appear in the source discovery report with their supporting URLs and review dates. The historical GitHub Search holdout uses its preregistered 19 repositories.

The workflow samples the 15 latest-updated open issues per repository, excludes PRs, and selects up to 3 source-verifiable candidate issues per repository for deeper review. It reuses the contributor state tracker to check comments, assignments, issue ownership and cross-referenced PRs. Every candidate has its source URL, reason, disposition and limits. The report presents up to 5 previously untouched, unassigned candidates. A lexical title-only same-pool baseline appears alongside, with no claim of improved precision or scientific impact.

```powershell
python eu_opportunity_discovery.py --sources eu_opportunity_sources.json --output results/european_ai
python -m unittest discover -s tests -v
```

GitHub Actions: [.github/workflows/european-ai-opportunities.yml](../.github/workflows/european-ai-opportunities.yml), scheduled daily or on manual invocation, stores JSON and Markdown as artifacts. There is no posting, no assignment and no issues created.

**Automatic project list (2026-12-28):** [eu_project_scout.py](../eu_project_scout.py) searches GitHub once a week for active Python AI projects with `good first issue` tasks and adds at most five. Each needs a European location in the owner's public profile, an outside contribution merged within 90 days, a licence, and readable contribution rules that do not forbid AI help; the evidence links are stored with the entry. A project without a free task (solvable or unclear) for four weeks is paused, one without any merge in a year at once; both get a new chance after eight weeks. At most 40 projects are active and at least ten always stay. Additions and pauses live in `project_registry.json` on the `eu-discovery-state` branch; `eu_opportunity_sources.json` stays the reviewed core. Projects whose owner names no location are not found, and a profile location is the owner's own statement. Only AI projects are added: an AI topic or an AI term in the description; `data-science` or `neuroimaging` alone is not enough. Projects under `excluded` in `eu_opportunity_sources.json` are neither checked nor added again. A shown Python crash (traceback or error line) counts as solvable without a written expected result, and a comment naming the commit that fixed the issue takes it off the list. Before issues are read, the AI policy, contribution guide and pull request template of every project are checked: a rule an AI-written patch cannot meet (no such patches accepted, new contributors reviewed only live, a ban for AI help) drops the project for that run with the quoted sentence, and it is paused like an inactive one. Disclosure, a review by a person or texts in one's own words do not count as obstacles. Where AI is unwanted only on `good first issue`, just those issues are skipped. The check matches known wordings, so a rule phrased differently can still slip through. A single unreadable issue or source is now only listed; the run fails when more than half are unreadable.

**Sampling limits:** at most 15 recently updated open issues per repo plus up to 10 open issues labelled `good first issue` or `help wanted` (older ones included), and 9 candidate checks each (161 issues checked in the 2026-12-24 measurement), so neither task recall nor 'no opportunities' conclusions are justified. Unknown PR context, missing comments and changed source material are never treated as confirmed new tasks. Support-only questions and tasks with no updates for over 365 days also require human reconfirmation instead of being recommended as fresh contribution slots. Next research gate: have a blinded reviewer compare the frozen shortlist against plain GitHub search for the same repositories and task criteria.

**Solvability triage:** every candidate with state `new` is additionally checked for whether it is solvable on an ordinary CPU machine without special access. Candidates needing special hardware or access (GPU cluster, TPU, quantum hardware, gated data or model), with too little text to act on, or reading as a question or open design discussion (RFC) are excluded with machine-readable reason codes and literal evidence; candidates without a reproduction, error message or acceptance criteria stay `unclear` and are never counted as solvable. `opportunities.json` gains a `solvable` list (at most five tasks, at most one per repository) with a one-line reason and literal evidence per task, plus `solvability_counts` of what was excluded and why; `OPPORTUNITIES.md` opens with a "Solvable tasks" section. The existing new-task list and the title-only baseline are unchanged so both can be compared. The triage is rule-based text matching, not a guarantee, and no workflow change was needed: the weekly run already uploads all of `results/european_ai/`.

**Free and solvable shortlist (2026-12-24):** besides the newest issues, the run now also lists open issues labelled `good first issue` or `help wanted` (one bounded request per label, up to 10 per repo, older issues included) and checks up to 9 candidates per repo. "Free" reuses the conservative state check; offer detection was extended to the forms it missed ("I'd like to work on this", "can I take this", "working on a fix", "please assign this issue to me"). "Solvable" now requires both a described problem and a visible expected result; TPU/GPU/cluster hardware named only in the title and question sections ("### Question") are excluded. `opportunities.json` gains `free_and_solvable` (at most 10 entries, at most 2 per project, each with link, age in days, last activity and one line why free and solvable) and `OPPORTUNITIES.md` a "Free and solvable" section. Requests stay bounded by the registry caps (tested); no workflow change was needed.

**Measurement (2026-12-24, read-only snapshot of all 25 registry repos):** 275 issues listed, 161 checked (target 150-200); 15 judged solvable, and full comment/PR checks showed 10 of the 12 reachable candidates already claimed (open fix PRs or offers in comments, e.g. shap#3709 "I'd like to work on this", pgmpy#3797 "please assign this issue to me"). The section held 2 entries; read in full neither cleanly holds up (shap#3918 is stale-labelled with its root cause tracked in #2994; QuTech-Delft/quantuminspire#238's maintainer wrote "We will add it to our backlog") — below the target of 3 usable entries, so the rules were not loosened. The other 23 projects produced no candidate, mostly for lack of a described problem or expected result (101 of 161 checked), staleness (54), assignment (23) or questions (15); OpenEuroLLM/post-training's two solvable issues are covered by open PRs (#77, #70). The four previously misjudged issues now classify correctly (pocket-tts#447 unclear, shap#3926 hardware-in-title, sktime#5280 claimed, moshi#429 question). Method limits: read-only snapshot via the GitHub API; linked open PRs approximated by PR search mentioning the issue number and verified by hand for every excluded candidate; listings came from the GraphQL issues API (excludes PRs) where the run uses REST with PR filtering.

**Hold-up pre-filter before the cap (2026-12-27):** the run of 2026-12-27 judged 2 candidates solvable, capped the list, and only then did the hold-up re-read throw out both (shap#3918 stale-labelled with a bot stale comment, sktime#3787 with a fix offered in a comment), ending at "Hold-up: 0 of 2". The order was the fault, so the rule-based hold-up filters now run on every `new` candidate inside `build()`, before ranking and capping, using the issue, comments and linked pull requests already read (no extra requests): stale label or bot stale comment, assignee or work claim, linked open pull request, last maintainer verdict, fix offered in a comment, recent AI-written agent activity. `pick_solvable` and `pick_free_and_solvable` rank only survivors, so the lists fill going down the ranked order until the cap is reached or the survivors run out. Dropped candidates are listed under "Did not hold up" with their reasons and a count line (`Pre-filtered: N (stale: a, claimed: b, fix offered: c, ...)`), and `solvability_counts` gains `prefiltered`/`prefiltered_reasons`. Unclear candidates that pass the pre-filter are emitted best ranked first as `solvability_judge_queue` for the free local solvability judge (agent-lab #1264), which previously never got a second look at them. Registry contribution rules (maintainer agreement before a PR) still apply only in the post-selection hold-up re-read, and a human reply after a bot stale comment still clears the #1243 stale marking while the hold-up stale rule itself now pre-filters the issue, exactly as the re-read already did. No workflow change was needed: the daily run already uploads all of `results/european_ai/`. Success measure over the next three runs: at least 2 entries that hold up per run, compared with 0 of 2 on 2026-12-27; if the pre-filtered pool still yields none three runs in a row, the bottleneck is project choice and issue sampling, not the step order.

## Contributor opportunity state tracker (2026-11-21)

The read-only [opportunity discovery](../opportunity_discovery.py) now distinguishes **new personal suggestions** from **follow-ups**, **potentially active work**, **closed tasks**, and **unverified tasks**, using [opportunity_state.py](../opportunity_state.py). The rotating 50-issue selection and source-linked evidence remain unchanged. JSON includes `state_counts` and an issue-deduplicated `new_top5`; Markdown separates that shortlist from the complete review queue.

The weekly workflow uses `--actor tire0011` to identify previous contributions by that account. Other contributors can run:

```powershell
python opportunity_discovery.py --actor your-github-login
```

State checks use the issue author, assignees, verified public comments, manual feedback, and a **bounded live GitHub timeline** followed by checks of cross-referenced PR states. Existing participation becomes a follow-up; PRs/assignees indicate possible activity; missing or partial PR context forces human review. A closed issue is never called new. Only PRs **in the issue's own repository** contribute to the automatic personal follow-up / in-progress classification. Cross-repository PR references are preserved as context, not interpreted as implementation: an ai-research-graph study PR mentioning an external issue is not a fix. Cross-references do **not** prove a PR fixes a task, and a merged PR attached to an open issue remains unverified.

Five historical OpenEuroLLM cases in [tests/test_opportunity_state.py](../tests/test_opportunity_state.py) cover [Taskboard #441](https://github.com/OpenEuroLLM/Taskboard/issues/441), [oellm-eval #163](https://github.com/OpenEuroLLM/oellm-eval/issues/163), [web-data-processing #8](https://github.com/OpenEuroLLM/web-data-processing/issues/8), [oellm-eval #165](https://github.com/OpenEuroLLM/oellm-eval/issues/165), and [oellm-eval #169](https://github.com/OpenEuroLLM/oellm-eval/issues/169). All output is **review-only**: not consent to claim a task. This is a shortlist over the existing narrow lexical discovery, **not** a general-purpose opportunity ranking, and no advantage over ordinary search has yet been shown.

## Freshness gate for research decisions (2026-11-15)

Before acting on a previously identified research overlap or cross-project candidate, use the [small read-only PR status revalidation](../source_revalidation.py). The [four dated source claims](../studies/decision_gate_20261115/status_watch_manifest.json) are preserved as a historical test; the weekly [active watchlist](../studies/decision_gate_20261115/status_watch_active.json) now contains **only the unresolved PR #65**, so the known #174 merge is not reported as a new discovery every week. [PR #43](https://github.com/tire0011/ai-research-graph/pull/43) passed **9 unit tests** and a live **4-PR source check** that detected **one post-review merge**; no scientific or time-saving benefit is claimed. The [weekly/manual workflow](../.github/workflows/source-revalidation.yml) retains its attributable output as an Actions artifact, and [checkpoint 0009](../research_checkpoints/0009-source-drift-2026-11-15.md) preserves the exact decision and limitations. A direct GitHub lookup remains a fair baseline.

## Cross-project matcher: source-reviewed negative result (2026-11-15)

A [three-case preregistered review](../studies/crossmatcher_review_20261115/SELECTION.md) compared the technical-vocabulary matcher with its **same-input full-text top-1** baseline. [Original-source review and labels](../studies/crossmatcher_review_20261115/RESULTS.md): **0/3 actionable suggestions for both**, and lower *topical* relevance for the technical matcher (0 vs 2 ordinal points). This is **one non-blinded reviewer on a previously tuned cohort**, not generalizable precision. The case notes reveal an already-planned, potentially valuable small audio-extraction pilot—not a new team connection.

[PR #44](https://github.com/tire0011/ai-research-graph/pull/44) adds a **non-destructive warning** for suggestions based on only one technical term. It does not filter candidates or claim useful collaboration. [Checkpoint 0010](../research_checkpoints/0010-crossmatcher-negative-2026-11-15.md) preserves the negative result and the decision **not to tune the same cohort further**.

## Feasibility verdict

**A cross-platform evidence graph is feasible; the need for a permanent graph service or MCP is not yet demonstrated.** In the audited snapshot of **920 nodes**, we found **35 explicit URL/ID references**, **89 shared scholarly identifiers**, and **75 metadata declarations**. These are separate evidence levels, not 199 confirmed research dependencies: a shared paper ID or a dataset declaration does **not** prove an artifact was used in training or reproduction. The immediate next step is to test whether the existing, versioned snapshot answers concrete research questions better than direct searches; only then decide whether a shared query service is worth maintaining.

## Critical decision gates (2026-11-15)

The [seven-question decision review protocol](../RESEARCH_DECISION_GATES.md) asks whether a graph candidate addresses the same **measurement and real unmet need** before proposing any collaboration or new implementation. The [Prelude ↔ StateBench review](../studies/decision_gate_20261115/STATEBENCH_VS_PRELUDE.md) found a **measurement mismatch** (generative EOS-first QA vs logprob state tracking) and rejects an immediate integration. The [Arena-Hard reuse recheck](../studies/decision_gate_20261115/ARENAHARD_REUSE_RECHECK.md) corrected a stale PR status after [OpenEuroLLM #174](https://github.com/OpenEuroLLM/oellm-eval/pull/174) merged; reusable validation principles are possible, **not a verified unmet AllenAI need**. [Checkpoint 0008](../research_checkpoints/0008-decision-gates-2026-11-15.md) preserves both decisions and the source-freshness lesson.

**Result:** two evidence-backed review decisions, no new software, training or external outreach; **no graph-vs-plain-search advantage yet measured**.

## Preselected decision audit and on-demand comment evidence (2026-11-15)

[Three new cases](../studies/decision_pilot_20261115/SELECTION.md) were frozen from title/metadata before reading their sources. The [decision audit](../studies/decision_pilot_20261115/RESULTS.md) found **15 public comments across three issues**, but **zero indexed comment edges for those issues** in the bounded graph snapshot. Comments contain completed experiments, result corrections and operational cost questions. Simple GitHub issue-and-comment reading revealed these facts too; this is an **evidence-coverage gap**, not proven graph advantage. [Checkpoint 0005](../research_checkpoints/0005-comment-evidence-2026-11-15.md) preserves the finding.

A small, read-only [manual comment packet command](../decision_comment_packet.py) **reuses** the existing verified comment collector to obtain SHA256-checked evidence on demand for at most five indexed issues; it does not add a crawler, AI judge or global comment index. Unit tests cover source attribution and fail-closed errors. See the [study report](../studies/decision_pilot_20261115/RESULTS.md) for usage, evidence and limits.

## Equal-source research decisions and 2023-cutoff replay (2026-11-15)

- [Frozen, identical three-case source packet](../studies/decision_pilot_20261115/FROZEN_EVIDENCE.json): three OpenEuroLLM task bodies and 15 attributable public comments. The [paired evidence audit script](../paired_decision_evidence.py) checks source parity **without implying decision-quality or time-saving gains**; tests run in GitHub Actions.
- [2023-baseline multilingual hypothesis register](../studies/historical_2023/HYPOTHESES.md) and [2024–2026 outcome inspection](../studies/historical_2023/OUTCOME_REVIEW.md): an explicitly **retrospective, contaminated** exercise. Later language-diversity findings are not valid proof of forecasting by a modern model.
- [Near-prior-art audit](../studies/historical_2023/PRIOR_ART_FOLLOWUP_20261115.md) covers gradient-based multilingual data filtering and controlled cross-language ability transfer; do not present these approaches as novel.
- [Synthesis checkpoint 0006](../research_checkpoints/0006-unified-evidence-2026-11-15.md) keeps the original goals of avoiding duplicated research and finding low-effort interventions alongside testable scientific discovery ideas. The next gate is an **independently reviewed, same-source decision comparison**, not additional crawling infrastructure.

## Source-following decision audit (2026-11-14)

The [four-case decision audit](../results/interventions/DECISION_AUDIT_20261114.md) checks real OpenEuroLLM **overlap, dependency, candidate reuse, and correct-abstention** cases against ordinary issue search and source-following. Its [structured evidence cards](../results/interventions/DECISION_AUDIT_20261114.json) include exact links, proposed smallest actions and stop conditions; [checkpoint 0003](../research_checkpoints/0003-decision-audit-2026-11-14.md) preserves the synthesis. **No automated graph query comparison or measured acceleration was performed:** the central connections were often available from direct source reading, so a fresh blinded same-source baseline is the prerequisite for any further infrastructure.

**Link-correctness replay (2026-11-14):** The [four-case source audit](../results/interventions/TASK_LINK_REPLAY_20261114.md) found and fixed two false cross-repository Markdown issue-number links in the graph. The successful [workflow run](https://github.com/tire0011/ai-research-graph/actions/runs/43645317653) regenerated the snapshot with 982 nodes/407 edges; the corrected graph and a simple canonical-URL baseline both answered the four chosen link cases exactly (4/4). This is **not** a blinded research-decision comparison or proven graph advantage. [Checkpoint 0004](../research_checkpoints/0004-link-correctness-2026-11-14.md) keeps the finding and next review trigger.

## Experimental research-intervention review (2026-11-12)

The [four-language European IFEval source-alignment pilot](../results/interventions/IFEVAL_ALIGNMENT_REVIEW.md) offers a narrower **objective instruction-following** control, with 197 strictly metadata-aligned tasks and 20 candidate checks. A pinned [read-only audit script](../ifeval_alignment.py), eight offline tests and a [successful GitHub Actions run](https://github.com/tire0011/ai-research-graph/actions/runs/43445610677) validate the source alignment. **This is not evidence about the Synthgen judge's general quality scoring**; OpenEuroLLM already has IFEval support, so no replacement evaluator is proposed.

A [decision-focused experiment proposal](../results/interventions/JUDGE_OR_GENERATOR_DECISION.md) connects the already-known Irish judge-pass-rate gap with closed multilingual data-quality work (#32) and existing SFT findings (#186). It asks whether the next intervention should improve the **generator, the judge, or the evaluation design**, and explicitly flags that the published release contains no rejected rows.

The [first live Synthgen baseline](../results/interventions/LIVE_BASELINE_20261112.md)
identified a striking **sample-level** difference in retained judge scores across
four languages, but the small contiguous samples are not representative. An
[alternative multi-model case](../results/interventions/SYNTHGEN_CALIBRATION_CASE.json)
asks whether language-specific score calibration or sampling confounds should
be investigated **before** an expensive PrefScope concept audit.
[Baseline methodology and manual follow-up](../results/interventions/DATA_BASELINE.md).

The [research intervention pilot](../results/interventions/PILOT.md) reframes
cross-project matching as **testable actions that might remove a research
bottleneck**. The first case examines possible reuse of PrefScope to audit
EuroMultiSynth-Instruct data; a separate note explains why the ongoing Prelude
long-context EOS investigation should not receive duplicate advice.

Run the optional [offline multi-model review harness](../research_interventions.py)
with [source-backed case input](../results/interventions/CONCEPT_AUDIT_CASE.json).
It prepares three independent prompts (proposer, skeptic, experimenter) and
validates returned JSON evidence references. **No other LLM has been run here**;
no automated outreach, model voting, test of scientific benefit or claim of
unknown collaborators. The independent prompts can also be executed against **installed local Ollama models** via [the PowerShell 7 runner](../tools/run_local_llm_review.ps1), with [editable example model configuration](../results/interventions/ollama_models.example.json). Tests are in
[`tests/test_research_interventions.py`](../tests/test_research_interventions.py).

## Workflow

The [Research graph probe](../.github/workflows/research-graph.yml) runs on the default branch, manually, and weekly on Monday. It publishes:

- [`results/REPORT.md`](../results/REPORT.md): small human-readable coverage and linkage report.
- [`results/snapshot.json`](../results/snapshot.json): source nodes, edges, provenance URLs, and errors.
- GitHub Actions artifact containing both files.
- [`QUALITY_REVIEW.md`](../QUALITY_REVIEW.md): inspectable baseline audit, false-positive examples and unresolved relationships.
- [`results/QA_EVIDENCE.md`](../results/QA_EVIDENCE.md): four auditable cross-platform question evidence packets, regenerated from the latest graph.
- [`results/RETRIEVAL_BENCHMARK.md`](../results/RETRIEVAL_BENCHMARK.md): first controlled comparison of graph traversal against plain-text search of the same captured records. Includes positive and abstention questions; it is not a live search or MCP benchmark.
- [`results/HOLDOUT_EVIDENCE.md`](../results/HOLDOUT_EVIDENCE.md): ten additional questions sampled from actual issues before examining their bodies, with fresh GitHub source checks, SHA256 text parity, and separate counts of cross-platform evidence and resolvable GitHub task references.
- [`results/RESEARCH_QUESTIONS.md`](../results/RESEARCH_QUESTIONS.md): twenty fixed task-reference questions comparing a graph lookup, an ordinary text search of the same snapshot, and live GitHub issue/PR title search. Includes strict live source-text verification and clearly separated random/reference-rich cohorts.
- [`results/MULTIHOP_EVIDENCE.md`](../results/MULTIHOP_EVIDENCE.md): twenty explicitly scoped two-hop questions (`GitHub task → referenced task → mentioned HF artifact`), with an independently re-read original-source audit and a fair source-following comparison that is also allowed to traverse both hops.
- [`results/IMPACT_EVIDENCE.md`](../results/IMPACT_EVIDENCE.md): ten independently re-read, purposefully chosen OpenEuroLLM change candidates; traces exact issue-body and comment claims, an explicit upstream dependency, provisional throughput evidence and gaps in existing graph coverage.
- [`results/OPPORTUNITIES.md`](../results/OPPORTUNITIES.md): a small **human-review queue** of evidence-backed opportunities with responsible public GitHub contacts, proposed verification and clickable original sources; no messages or labels are sent.
- [`QA_AI_REVIEW.md`](../QA_AI_REVIEW.md): the first one-time AI answer trial, including evidence limits and cases that require abstention.
- [`CASE_STUDY_OPENTHINKER3.md`](../CASE_STUDY_OPENTHINKER3.md): a deeper end-to-end investigation of a real reproduction objective, including data-processing evidence and missing experimental provenance.
- [`EU_AI_ACCELERATION.md`](../EU_AI_ACCELERATION.md): a strategy note on where the levers are to accelerate AI development in the EU, grounded in this repository's measured evidence and public EU programs; hypotheses with falsification conditions, not measured impact.

It uses only public endpoints and the built-in GitHub Actions token. No local PC or GPU is required. The GitHub token is used only for read access to source issues and committing generated results to this repository.

If an essential API fails (e.g. a GitHub gateway timeout), the run keeps the partial diagnostic report as an Actions artifact but **exits unsuccessfully before committing new results**. This preserves the last complete report in the repository.

The retrieval comparison is intentionally narrow: both methods see the same snapshot; the graph uses verified provenance edges and the baseline scans source-record text without joins. Target recall@10 and in-memory timings are descriptive engineering measurements, not evidence of researcher productivity or autonomous AI answer quality. The next experiment needs unseen researcher questions and a live GitHub/Hugging Face search baseline.

The separate [ten-issue holdout study](../.github/workflows/holdout-study.yml) checks newly sampled original GitHub issue texts against the stored graph after a successful graph run. It measures source coverage, textual evidence fidelity, and whether the graph actually has sourced cross-platform relationships for realistic questions. Sources are read again independently with the built-in GitHub token; API failures **fail this companion job without overwriting the last good study**. This is issue-level evidence verification, not a blind evaluation of an autonomous research agent or a comparison of human research time. Multiple result-writing workflows retry their Git rebase/push to avoid losing valid evidence when they complete concurrently.

The separate [twenty-question comparison](../.github/workflows/research-questions.yml) uses twenty fixed task title-search phrases and manually frozen, source-grounded issue/PR reference targets. Ten tasks were sampled by deterministic ID hashing without reading their bodies; ten deliberately contain GitHub references, including cross-repository links. The comparison uses the **same repository, task type, and search phrase** for the graph and text-snapshot methods and GitHub's live issue/PR search API. All methods must identify the correct source task and exact set of indexed target task IDs, including returning no target when none exists. Fresh original GitHub issue/PR text, update timestamps, and a second text-reference parser independently check the frozen targets; inconsistent sources and API errors create diagnostics, **not misleading zeros or replacement of last-good results**. Reported in-memory lookup milliseconds are **not comparable** with live API search latency: index construction, network transfer, caching and rate limits differ. The results are a *technical reference retrieval test*, not a blinded human study, free-form AI answer benchmark, or proof that an MCP server saves research time. The seeded sample and reference-rich sample are reported separately so the enriched positives cannot masquerade as an unbiased population estimate.

The separate [two-hop evidence comparison](../.github/workflows/multihop-benchmark.yml) tests the exact sequence **task mentions task → that task explicitly mentions an indexed Hugging Face resource**. Its 20 fixed cases deliberately include nine positive-source chains and eleven abstention controls, several containing a genuine first-hop GitHub link but no evidenced HF second hop. These are stratified, source-selected cases, **not a blinded or representative sample**. The benchmark re-fetches both source issues/PRs from public GitHub, verifies their bodies and update timestamps, checks frozen path annotations using a raw-text parser, and only then compares graph traversal to a **source-following baseline that is allowed to open the intermediate task and inspect its text**. On source changes or API errors, it records diagnostics without replacing successful evidence. Local timings exclude data acquisition and graph construction, so they cannot establish researcher productivity or the total payoff from operating a persistent service. A link to a dataset or model still does not prove that it was used in training or that an experiment succeeded.

The independent [ten-task change-impact audit](../.github/workflows/impact-study.yml) asks a different question: **which actual tasks might remove a bottleneck, accelerate training or automate research work?** Its deliberately selected issues are not presented as an unbiased top-ten ranking. The companion job independently reads live issue bodies and specific original issue comments, checks frozen source excerpts and SHA256, and distinguishes a provisional reported throughput improvement from a cross-hardware gap, a quality improvement, a reported OOM blocker, a clearly declared task dependency and unmeasured automation ideas. It reports source drift separately from missing source evidence and fails without overwriting last-good results if a required source disappears. The graph now also stores a **bounded sample of those original comments** and their checksums; the audit independently checks whether the selected comment bodies and separately labeled dependency/blocker claims survived indexing. Comments outside that sample remain unindexed, so absence of a blocker in graph edges must not be treated as real-world absence. No time-saving, scientific or causal improvement is inferred solely from cross-references.

The [opportunity detector](../opportunity_detector.py) runs **after** that original-source audit, using its verified JSON rather than unverified text matching. It recognizes three narrowly defined signals: reported speedups awaiting validation, explicitly declared upstream dependencies, and commenter-reported memory blockers. Each record carries original URLs, hashes, evidence limitations, a concrete follow-up check, and the GitHub assignee (or clearly labeled issue-author fallback) read from the public live issue. It **never contacts people or adds tags**; the report and [`results/opportunities.json`](../results/opportunities.json) are review-only suggestions. A stale graph, missing source proof or failed comment parity stops publication rather than creating a misleading recommendation. This is a demonstration of the proposed human–AI interface, not project-wide detection or coordination infrastructure.

**Declared-dependency re-check (2026-12-24):** every `explicit_upstream_dependency` finding now also gets a `dependency_state`, so the report shows whether the declared upstream task still blocks the lead. The detector parses the referenced issue from the finding text (`owner/repo#N` or same-repository `#N`; pull-request references such as `owner/repo/pull/N` or `PR #N` are ignored because a bare number cannot distinguish an issue from a PR) and re-reads it read-only through the same bounded path the opportunity-state check uses: the issue (state, `closed_at`), the first comment page, and the bounded cross-reference timeline with each linked PR's merge status. States: `resolved` (issue closed as completed, or a linked PR merged), `active` (open with activity in the last 14 days), `stale` (open without activity in the last 14 days), `unknown` (read failed, no parseable reference, or the issue was closed without completion such as not planned — a decline is not a resolution). Activity means the newest of the issue's `updated_at`, comment dates and cross-referenced PR dates. The state is rendered as a line with an evidence link directly under "Required verification" in `results/OPPORTUNITIES.md`, and findings whose dependency is `resolved` sort first; all other order is unchanged. Nothing is posted. Measurement on 2026-12-24 against the current sample (Taskboard #391 → declared dependency #432): **stale** — #432 is open, the bounded timeline shows no cross-referenced PRs, and its last activity was 2026-12-07 (17 days earlier, outside the 14-day window); the single extra read cost 3 unauthenticated API requests and about 1 second. Because #432 is not `resolved`, no draft question for #391 was prepared. Workflow note (described here only, not applied): the impact-study workflow runs the detector without `GITHUB_TOKEN`; unauthenticated reads suffice at the current finding rate (at most ~10 requests per dependency finding), but if rate limiting ever appears, the needed change is adding `env: GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}` to the "Produce review-only collaboration proposals" step of `.github/workflows/impact-study.yml`. Local runs can skip the live read with `--offline`.

## Separate Prelude benchmark probes

The independent [Prelude benchmark workflow](../.github/workflows/prelude-benchmarks.yml) starts after a successful graph workflow or manually, without affecting graph collection. It inspects published Prelude checkpoint scores from the
[OpenEuroLLM Prelude benchmark dataset](https://huggingface.co/datasets/openeurollm/prelude-base-eval-scores).
It writes results/PRELUDE_EVAL.md (interpretable comparison and quality verdict)
and results/prelude_eval.json (dataset revision, source filter URLs, original row
indices, raw scores and computed changes). This is an independent companion
probe, not a modification of the research graph's established evidence edges.
It compares only one model, task and metric: prelude_anneal2t / coqa_gen / F1.
The probe reads published Parquet files directly at a pinned Hugging Face dataset commit,
recording their SHA256 checksums. Transient source failures are retried up to three times;
the benchmark job installs a Parquet reader, while the graph workflow stays standard-library-only.
Duplicate checkpoints, missing scores, configuration differences, or a truncated
query block comparison rather than producing misleading numbers. API failure is
recorded in separate `*_error.json` and `*_ERROR.md` diagnostics with a nonzero exit code, **not committed over the last successful reports**. Each successful probe may be saved independently even if the other fails. No benchmark
is rerun, and F1 changes alone do not establish significance or cause.

The companion control analysis compares CoQA generative F1, CoQA multiple-choice
accuracy and SQuAD generative F1. It first verifies each task's checkpoint-series
quality independently, then compares changes across **only checkpoint steps
present in all three tasks**. Results and source evidence are saved as
results/PRELUDE_CONTROLS.md and results/prelude_controls.json. Different
benchmark metrics are not combined into a common quality score; these are
descriptive within-task changes, not evidence of causation or statistical significance.

## Local run (optional)

```powershell
python -m unittest discover -s tests -v
python research_graph.py --output results
python qa_probe.py --snapshot results/snapshot.json --output results/QA_EVIDENCE.md
```

## Evidence and limits

Links explicitly mentioning a complete Hugging Face repository URL/ID are labeled `explicit_reference`; matching a sufficiently specific artifact slug produces a `candidate` needing review. Prefix overlaps (e.g. `tokenizer-256k` vs `tokenizer-256k-v2`) are not accepted as matches, nor are name-only mentions that explicitly refer to a different owner (e.g. `allenai/model` instead of `openeurollm/model`). These labels describe *textual evidence*, not scientific validity or proven dependency. Each edge includes its exact matched text and nearby context for inspection. The probe deliberately does not use an LLM to invent missing relationships.

The graph now also resolves literal GitHub issue/PR cross-references (`#214`, `owner/repo#159`, canonical `/issues/` and `/pull/` URLs), with a separate `explicit_task_reference` / `references_task` edge **only when its target is already present in the indexed GitHub inventory**. Cross-repository references use the explicitly named repository; bare issue numbers refer to the source's own repository. References to unindexed tasks are retained as `unresolved_github_task_references` diagnostics rather than fabricated nodes or dangling edges. These links are textual mentions, **not** verified task dependencies, merged code, or reproducible experimental results. The ten-issue holdout reports them separately so it never conflates an internal task link with a verified external research-artifact link.

### Bounded comment and dependency evidence

To test whether the graph can locate concrete change opportunities, it now fetches all public issue comments for the **ten fixed issues** in `impact_cases.json` (up to three GitHub API pages per issue, with a hard failure rather than silent truncation). Each becomes a separate `issue_comment` node with the complete original text, GitHub URL, update timestamp, author and `body_sha256`; `source_comment` edges attach them to the relevant issue. This is a purposeful sample, **not project-wide comment coverage**. If this essential API collection fails, the graph workflow refuses to replace the last complete snapshot.

The source-aware parser adds a distinct `author_declared_dependency` edge only for a literal, indexed GitHub task reference appearing in a labeled **Dependencies** section or an explicit **blocked by / depends on** statement. For example, Taskboard #391 declares a dependency on #432. Separately, a comment with an explicit failure such as **fails due to OOM** may create a `reported_blocker` edge from that comment to its issue (e.g. #433). Both types retain the source URL and matched text; neither asserts that the dependency actually blocks execution, that the failure was reproduced, or that a change speeds anything up. Ordinary task mentions stay `explicit_task_reference` without being upgraded. The ten-task companion report validates original comment hashes and these separately typed edges against freshly fetched sources.

The probe also extracts explicit **DOI and modern arXiv IDs** from GitHub issue bodies and Hugging Face model/dataset cards, and reads publication `pids` in OpenAIRE Graph. Matching records receive a separate `identifier_match` edge. A shared ID reliably identifies a referenced publication but **does not prove that an implementation uses, reproduces, or validates that paper**. For example, five `openeurollm` Hugging Face models reference arXiv `2609.24797` in metadata, and OpenAIRE's *Complex KDA* publication has the same identifier. DOI `10.48550/arxiv.2609.24797` is recognized as the arXiv mirror.

Hugging Face [model-card metadata](https://huggingface.co/docs/hub/model-cards) can also declare `base_model` and `datasets` by complete Hub repository ID. The probe creates `declared_metadata` edges only when the target repository is present in its indexed Hugging Face inventory. It follows **one hop** of references not present in the initial OpenEuroLLM inventory: at most 40 unique model/dataset targets are checked using the **public** Hugging Face API, with four concurrent workers. Only repositories whose identities the API confirms become additional nodes and edges. When the API returns a **different canonical ID** for the declared reference (e.g. after a rename), both are retained and the link is labeled `verified_redirect` / `declared_metadata_redirect`. Missing, inaccessible or failed lookups remain separate records in `external_hf_target_checks`. The original card declarations and their verification state remain in `external_hf_card_references`. The process does not recursively crawl third-party model cards or use a private token. Confirming a target exists does **not** independently verify training lineage.

The prototype also scans a **bounded sample of up to 32 dataset YAML manifests** under the public [`OpenEuroLLM/training-data-collection`](https://github.com/OpenEuroLLM/training-data-collection) `flag/<dataset>/metadata.yaml` tree, with OpenThoughts3 examined first as a documented test case. GitHub's tree and contents APIs are used against a pinned commit, and the run aborts if the tree listing is truncated or metadata retrieval fails. Explicit `https://huggingface.co/datasets/<owner>/<name>` references create `declared_source_file` / `declares_dataset` edges **only when the HF dataset identity is present or verified through its public API** (up to 12 new identities). Adjacent `etc/textify.py` or `etc/textify.slurm` paths create a separate `co_located_source_code` relationship to the manifest, **not** evidence that the scripts ran. The snapshot retains the scanned commit SHA, file blob SHAs, sample limits, unverified URLs and source errors. This is a targeted metadata probe, not an exhaustive search through all files or repositories and not proof of training on any declared dataset.

Concrete **Weights & Biases run URLs** explicitly linked in indexed GitHub issues/PRs are now kept as `experiment_run_ref` nodes with `explicit_run_reference` edges. For example, [Taskboard #381](https://github.com/OpenEuroLLM/Taskboard/issues/381) links an individual training run while discussing a loss anomaly. Only `https://wandb.ai/<entity>/<project>/runs/<run-id>` links qualify; project dashboards and placeholder run IDs do not. These references are labeled `source_link_only`: the graph has **not** retrieved W&B measurements, verified public access, proven run completion, or independently reproduced the loss figures in the issue. That distinction allows future verified run/benchmark artifacts to be added without upgrading source claims prematurely.

Beyond the OpenEuroLLM keyword search, the workflow resolves up to **80 distinct arXiv citations** from both GitHub tasks and Hugging Face cards using OpenAIRE's documented `ids.arxiv` OR filter (batches of at most 40 IDs). The report now measures which cited IDs actually resolve, which are absent from the API response, and how many artifacts of each source type have resolvable citations. Skipped IDs and failed API batches are recorded explicitly. Older non-numeric arXiv identifier formats are not yet supported. This is bounded citation discovery, not a global research index.

The report separates **open vs closed** GitHub issues and PRs, and measures duplicate IDs, duplicate edges, missing link endpoints, missing update timestamps, and citation-lookup completeness. It also counts publications referenced from both GitHub and Hugging Face; such a two-source bridge does not establish a direct dependency between the engineering task and model. Declared Hugging Face lineage is reported separately from cross-platform references and ambiguous name-only candidates, including the one-hop target-verification outcomes. API failures remain visible; no missing response is silently interpreted as zero hits.

OpenAIRE results are a keyword-search sample plus the bounded citation lookup, not an exhaustive count of OpenEuroLLM research products. The report preserves source errors rather than silently treating missing responses as zero matches. GitHub retrieval has a `max_pages=10` safeguard per repository, so very large projects may need pagination adjustments.

### Next validation step

To run the companion probe locally (optional): python benchmark_probe.py --output results.
GitHub Actions executes this command automatically without the user's PC.

Run an independent LLM over the fixed evidence packets using a supported inference provider, then score answers against sourced citations and unsupported-claim avoidance. The GitHub Actions evidence check does **not** make an LLM call and therefore makes no claim of autonomous AI answer accuracy. Manually annotate name-only candidates and measure recall before considering a common graph service or MCP interface. A reference to an artifact does not establish a causal dependency on it.

## Rotating issue discovery and human feedback (separate pilot)

The [rotating discovery workflow](../.github/workflows/opportunity-discovery.yml) independently samples **50 currently open Taskboard issues**, excluding the original ten purposefully selected impact-study cases. Selection is by reproducible SHA256 ID order with a weekly ISO-week seed, without using the issue descriptions for selection. This is an exploratory sample, not a statistically representative estimate, a project-wide ranking, or an exhaustive search.

The detector re-reads every selected issue and the original supporting comments. It rejects source drift and incomplete comment pagination before writing [results/discovery.json](../results/discovery.json) and [results/DISCOVERY.md](../results/DISCOVERY.md). Rules currently surface **literal memory/OOM reports, performance phrases, and explicit Dependencies-section references**. A phrase match is **not** independent validation of a speedup, blocker, or researcher availability. Evidence includes exact original excerpts, source links and SHA256 checksums. Suggested contacts are public issue assignees or clearly labeled author fallbacks, **never notified automatically**.

The report is generated weekly on Monday or via manual GitHub Actions dispatch, separate from the existing ten-issue impact workflow. PR checks run unit tests without querying live APIs or committing results. On a failed live audit, previous successful reports remain unchanged.

Human decisions can optionally be saved using the append-only [opportunity_feedback.py](../opportunity_feedback.py) log. The log uses a stable issue-and-signal key, so feedback survives weekly sampling rotations; it records `reviewed`, `proposal_prepared`, `published`, `response_received`, `resolved`, or `dismissed` with validated transitions. It **does not send, verify, or infer real GitHub comments**. Published, response, and resolved events require a human-provided GitHub issue or PR link. These are self-reported review statuses, not live platform assertions. To mark an observed card reviewed, for example (PowerShell):

```powershell
python opportunity_feedback.py --issue-id "github:OpenEuroLLM/Taskboard#123:reported_memory_issue" --status reviewed --actor tire0011 --note "Checked original source"
git add results/opportunity_feedback.jsonl
git commit -m "review: record human feedback"
```

Only record real human actions; never mark a comment published unless it was actually posted and has an original link. Review and commit such events manually. If an issue disappears from the rotating sample, this **does not** mean it is fixed or closed.


## European cross-project overlap pilot

The [cross-project audit](../.github/workflows/cross-project-audit.yml) now compares a **small, manually selected, read-only sample of nine public GitHub repositories** across **OpenEuroLLM, LAION-AI, hplt-project and utter-project (EuroLLM)**. The [source registry](../cross_project_sources.json) contains six explicit repo-to-repo hypotheses and separately labeled links to existing collaborations reported by OpenEuroLLM.

The job independently loads and re-loads every repository README, checks source stability and SHA256 hashes, and records linked original README excerpts for matching **literal technical terms** and any direct GitHub repo hyperlinks. Results: [results/CROSS_PROJECT.md](../results/CROSS_PROJECT.md) and [results/cross_project.json](../results/cross_project.json). It runs weekly on Tuesday, on manual dispatch and once on merge; pull requests run offline tests only.

**Strict evidence distinctions:** an official blog describing collaboration is a curated external source, not checked automatically by this GitHub-only audit. A literal shared term is a *topic overlap*, not identical implementation. An explicit GitHub URL in a README proves a mention, **not cooperation or reuse**. None of these are sufficient to claim duplicate code, redundant effort or measured savings; such claims require manual review of current tasks, code, provenance, licenses, existing dependencies and use cases. No automated outreach, labels or GitHub comments. This bounded pilot is not exhaustive, does not yet search cross-project issues, and does not change the existing ten-issue or 50-issue discovery workflows.


## HPLT–OpenEuroLLM code and issue handoff (bounded audit)

The [HPLT code/issue workflow](../.github/workflows/hplt-overlap-audit.yml) extends the preceding README-only EU overlap pilot with a **narrow, original-source comparison** of the Common Crawl download components and HPLT Stage-2 version lineage. The [case registry](../hplt_overlap_cases.json) deliberately scopes two code pairs and five issue pairs; selection is manual, **not a project-wide duplicate detector**.

The audit pins each repository tree to a commit SHA before comparing Git blob hashes. It distinguishes:
- **Byte-identical nontrivial files** (same blob SHA, at least 64 bytes): verified reuse of file *content*, not evidence of shared authorship or unnecessary duplication.
- **Byte-identical trivial files** (such as zero-length module markers): excluded from meaningful reuse counts.
- **Same relative file path, different blob SHA**: a candidate for reviewing version divergence, without claiming the changes are compatible.

For issues, the audit reads the original bodies and current open/closed status twice, checks literal preselected phrases and hashes each body. The five human-review links cover **Common Crawl transfers, robots.txt handling, OpenLID, GlotLID and XML-to-Markdown**. A closed HPLT issue and an open OpenEuroLLM issue suggest potential prior knowledge, **not proof of a solution or of duplicate work**. Comments, historical discussions, code semantics, licenses, acceptance tests and actual reuse are outside the automated evidence level.

The job runs weekly on Wednesday, manually and after merging source changes. It produces [results/HPLT_OVERLAP.md](../results/HPLT_OVERLAP.md) and [results/hplt_overlap.json](../results/hplt_overlap.json) only after a complete successful audit; a source error prevents replacing last-known-good reports. Unit tests run on pull requests without external API access. No automated outreach or changes to external repositories.


## Tracing robots.txt reuse across HPLT and OpenEuroLLM

The [robots.txt reuse source audit](../robots_reuse_audit.py) extends the HPLT overlap study with a **12-source, pinned-code and issue-text trace**. It follows the handoff that the OpenEuroLLM issue already proposes: reusing Jaume's earlier HPLT robots.txt indexing and annotation work. The [curated registry](../robots_reuse_cases.json) distinguishes sitewide historical robots.txt evaluation from the separate HTTP `X-Robots-Tag`, HTML robots meta tag and TDM mechanisms in `warc2text`.

The audit cryptographically verifies each downloaded file against its original Git blob SHA from a pinned commit and re-reads every selected issue. It verifies **the presence of cited implementation steps**, not the correctness of robots.txt matching, AI-training permission policy, runtime throughput or legal compliance.

The corresponding [source report](../results/ROBOTS_REUSE.md) and [machine-readable trace](../results/robots_reuse.json) are generated alongside the existing HPLT audit. The report includes a checklist of acceptance tests for user-agent selection, path matching, historical captures, URL normalization, line-aligned `allowed.zst` masks, and the behavior when an expected mask is missing. Missing `allowed.zst` is not inherently a bug: HPLT intentionally omits this step for some crawl types; however, when the mask is required, silently proceeding without it must be assessed.

This analysis is **read-only** and does not claim a new implementation, verified duplicate work, or a fix. No automatic posting to other projects.


## Collaboration Matcher — the collaboration goal, not a graph speed race

The current research question is **whether separate EU research teams can reuse earlier work and find useful collaborators**, not whether precomputed graph traversal is faster than an equivalent snapshot text scan.



**Pilot precision gate:** after the first live run, general shared words (e.g. `two`, `optional`, `stage`) produced unhelpful suggestions involving dependency-update PRs. The matcher now requires a specific shared technical component (such as `robots.txt` or `OpenLID`) or multiple technical terms and caps score contributions to four signals. This curated technical vocabulary was refined from observed live results: **it is not independent test evidence or a model of all possible research collaboration**, particularly policy/governance topics. The next evaluation must use unseen questions and independent human labels.

The [collaboration matcher](../collaboration_matcher.py) is a **rule-based, auditable baseline** (not an LLM): a bounded registry of [eight public GitHub repositories](../collaboration_sources.json) is scanned for all visible issues and pull requests. Recently created *open* tasks are matched to earlier related work in **other GitHub organizations**. Matching issue numbers are **not** hand-picked. Original titles, body hashes, matched phrases, source links, states, assignees and a separate full-text baseline are kept for each suggestion. Only shortlisted sources are re-fetched and checked for source changes before writing the report.

- [Collaboration matches (human-review queue)](../results/COLLABORATION_MATCHES.md)
- [Structured matches and baseline](../results/collaboration_matches.json)

The [public coordination check](../collaboration_coordination.py) now re-reads each shortlisted issue/PR and its public issue comments to distinguish **exact cross-task references**, **shared authors/assignees/commenters**, **broader repository references**, and **no directly observed public link**. Findings are saved to [results/COLLABORATION_COORDINATION.md](../results/COLLABORATION_COORDINATION.md) and [results/collaboration_coordination.json](../results/collaboration_coordination.json), within the existing weekly cross-project workflow. **Shared participants do not prove successful collaboration; absent public evidence does not prove novelty.** Human review of technical relevance and any private discussions is still needed. No messages are sent.

The matcher runs inside the existing cross-project audit workflow on a weekly/manual schedule and on code changes. It does **not** post comments, send messages, infer that closed PRs were merged, or claim a historic issue is solved. This initial candidate finder is limited to GitHub. Hugging Face and OpenAIRE remain important for a later *cross-platform* evaluation, but must not be represented as covered by this test.

**The measurement that matters next:** ask a reviewer who did not prepare the candidates to label both matcher suggestions *and* same-input full-text search results as actionable reuse, already-coordinated related work or irrelevant. Record precision and useful unique discoveries; compare against the baseline before investing in a graph service, MCP endpoint or LLM ranking. Current benchmark ties are real and do **not** justify a permanent service by themselves.

### Exploratory concept-phrase bridge (separate experiment)

The technical vocabulary gate misses some cross-project work-product relationships. The optional [concept-phrase probe](../concept_bridge_probe.py) explores **rare, adjacent two-word phrases anchored in an active issue title**, including simple singular/plural normalization. It rechecks the selected original source bodies, carries a same-input lexical baseline, and leaves existing technical matches untouched. Run it manually with `python concept_bridge_probe.py`; it has no scheduled workflow and does not contact anyone.

The [first non-blinded case review](../results/CONCEPT_BRIDGE_FIRST_REVIEW.md) documents an OpenEuroLLM model-card reporting task and an earlier, unanswered proposal in LAION's benchmark issue tracker. This hypothesis **was identified manually before the phrase probe was implemented**. Recovering it is a replay check, not an independent discovery or measured accuracy gain. The first two-repository probe also surfaced generic or misleading pairs; an independent reviewer and a frozen future holdout are needed before any wider rollout.

### Requirement-level collaboration triage (manual experiment)

The next question is whether tasks are **potentially duplicative**, have a
**specific complementary handoff**, or could benefit from an **independent
third-party artifact**. Shared terms and benchmark names are not enough.
The [expanded source registry](../collaboration_expanded_sources.json) adds
OpenEuroLLM's eval work, HPLT-WP4 and AllenAI's `olmo-eval`, without changing
the production source registry or scheduled matcher.

The [second case review](../results/COLLABORATION_REVIEW_NEXT_CASES.md) examines
long-context training vs. already-implemented state-tracking evaluations, and
different Arena-Hard scoring/contamination tasks. The optional
[evidence review CLI](../collaboration_review.py) first re-fetches the full
original issue/PR bodies, can inspect public coordination, and checks an
independent reviewer or local LLM's **exact source quotations** and proposed
technical handoff. See the [review protocol](../COLLABORATION_REVIEW_PROTOCOL.md)
for local commands and JSON schema. Model judgments of maturity and practical
compatibility are *not* certified by exact-quote validation. No automatic
contact, no novelty claim and no measured ranking improvement.

### European platform and requirement comparison (separate source layer)

The optional [European ecosystem source registry](../ecosystem_sources.json)
records **AI-on-Demand (AIoD), EOSC EU Node, AI4EOSC and EOSC-ARENA**, using
official platform documentation, including known relations among them. AIoD's
metadata catalogue provides a documented [REST API](https://aiondemand.github.io/AIOD-rest-api/)
and [Python SDK](https://aiondemand.github.io/aiondemand/). The separate,
bounded [AIoD source pilot](../AIOD_SOURCE_ADAPTER.md) can now **request public
REST v2 catalogue metadata** and compare it lexically with the stored GitHub
snapshot; the live **AIoD v2 public listing endpoint was verified** on
2026-11-11 in three bounded samples. See
[pilot findings](../results/aiod/PILOT_FINDINGS.md) for coverage, duplicate
metadata and false-positive limitations. No EOSC adapter is implemented. AIoD also has its own
[semantic search project](https://github.com/aiondemand/aiod-enhanced-interaction),
which must be considered a retrieval baseline rather than rebuilt by default.
The second [targeted search pilot](../results/aiod/TARGETED_REVIEW.md) verifies
five live, open OpenEuroLLM requirements against AIoD search. It retrieves
42 issue-specific results from 15 bounded search calls, but identifies **zero
verified technical handoffs or newly collaborating teams**; single-word
matches dominate. The [search script](../aiod_targeted_search.py) and its
results are separate from the production matcher and scheduled workflows.
EOSC-ARENA publicly plans agent-to-agent interoperability; this is a proposed
work package, *not* proof that a usable integration has shipped.

Run `python ecosystem_requirements.py` to regenerate **six requirement-specific
JSON and Markdown reports** and a combined
[comparison matrix](../results/requirements/OVERVIEW.md). Requirement domains are:
resource/people discovery, duplicate work/reuse, human–agent coordination,
interoperability, joint model work and evidence/provenance. The report links
three earlier GitHub candidate case reviews to relevant domains without
silently promoting them to confirmed collaborations. Machine-readable
[comparison JSON](../results/requirements/comparison.json) preserves official URLs,
documented/planned/adjacent evidence and explicit existing relationships.

The static evidence snapshot was reviewed on 2026-11-11. The pilot limits
pagination, uses v2 resource IDs and records metadata SHA256; a live bounded
API response and nested project descriptions were confirmed. Authentication,
full catalogue coverage, licensing and change detection remain unverified.
**Platform coverage is not a score; missing evidence is not
evidence of a missing feature.**

