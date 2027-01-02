"""Offline tests of rotating issue selection, source parity and manual status tracking."""

import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import opportunity_discovery as od
import opportunity_feedback as fb


class FakeGitHub:
    def __init__(self):
        self.issues = {}
        self.comments = {}
        for number in range(1, 81):
            self.issues[number] = {
                "number": number, "state": "open", "title": f"Task {number}",
                "html_url": f"https://github.com/{od.REPO}/issues/{number}",
                "body": "Just a regular work item", "updated_at": "unchanged",
                "comments": 0, "assignees": [{"login": "Reviewer"}],
                "user": {"login": "Author"},
            }
        self.issues[19]["body"] = "We measured 9.5% faster in an early comparison."
        self.issues[20]["body"] = "__Dependencies__\nIssue #12"
        self.issues[21]["comments"] = 1
        self.comments[21] = [{
            "id": 777, "body": "DPO fails due to OOM on GPU.",
            "html_url": f"https://github.com/{od.REPO}/issues/21#issuecomment-777",
            "updated_at": "unchanged",
        }]
        self.calls = []
        self.edit_on_reread = False
        self.corrupt_comment_on_reread = False
        self.reads = {}

    def __call__(self, url):
        self.calls.append(url)
        path = urlparse(url).path
        query = parse_qs(urlparse(url).query)
        if path.endswith("/issues"):
            page = int(query["page"][0])
            return [self.issues[i] for i in range(1, 81)] if page == 1 else []
        if path.endswith("/timeline"):
            return []  # no cross-referenced PRs in the offline sample
        if path.endswith("/comments/777"):
            result = dict(self.comments[21][0])
            if self.corrupt_comment_on_reread:
                result["body"] = "Edited to remove memory issue"
            return result
        if path.endswith("/comments"):
            issue_number = int(path.split("/")[-2])
            return list(self.comments.get(issue_number, []))
        number = int(path.split("/")[-1])
        self.reads[number] = self.reads.get(number, 0) + 1
        issue = dict(self.issues[number])
        if self.edit_on_reread and self.reads[number] == 2:
            issue["body"] = "Changed after sampling"
        return issue


class DiscoveryTests(unittest.TestCase):
    def test_grouped_discovery(self):
        def render():
            gh = FakeGitHub()
            result = od.build(gh, excluded=set(range(1, 19)), seed="2026-W51")
            base = result["candidates"][0]
            comments = [
                {"id": 1, "body": "115 TFLOP/s, 6016 tokens/s, −14% compared with last run. OOM"},
                {"id": 2, "body": "7,239 tokens/s/GPU, +4 % over 6,971. Out of memory"},
            ]
            url = f"https://github.com/{od.REPO}/issues/438"
            for comment in comments:
                comment["html_url"] = f"{url}#issuecomment-{comment['id']}"
            signals = od.identify({"html_url": url}, comments)
            result["candidates"] = [
                dict(base, issue_number=438, issue_url=url, kind=kind, id=kind, evidence=proofs)
                for kind, proofs in signals.items()
            ]
            result["new_top5"] = []
            return od.markdown(result)

        report = render()
        self.assertEqual(report, render())
        self.assertIn("−14 % vs last run [c1]", report)
        self.assertIn("+4 % vs 6,971 [c2]", report)
        self.assertEqual(report.count("## [438:"), 1)
        self.assertEqual(report.count("- Signal:"), 2)
        self.assertEqual(report.count("(SHA256 "), 2)
        for number in (1, 2):
            self.assertEqual(report.split("- Source excerpts:")[1].count(f"#issuecomment-{number}"), 1)
        self.assertIn("Evidence kind: measured_result", report)

    def test_reported_metrics(self):
        url = f"https://github.com/{od.REPO}/issues/438"
        c1 = url + "#issuecomment-6262337241"
        c2 = url + "#issuecomment-6266459981"
        first = ("x loss, coefficient 1e-3), throughput is 115.0 TFLOP/s/GPU and 6,016 tokens/s/GPU "
                 "(mean over iterations 11–40). That is −14% compared with for")
        second = ("-A3B, 8 nodes, GBS 4096, forced balancing) our stack reaches **7,239 tokens/s/GPU "
                  "(141.0 TFLOP/s/GPU, 14.3 % MFU)**, +4 % over 6,971. With **r")
        self.assertEqual(od.extract_reported_metrics(first, c1), [
            od.Metric("115.0", "TFLOP/s/GPU", None, c1),
            od.Metric("6,016", "tokens/s/GPU", None, c1),
            od.Metric("−14", "%", "−14", c1),
        ])
        self.assertIn("−14 % (baseline not stated in excerpt)",
                      od.reported_numbers(od.extract_reported_metrics(first)))
        body = "Earlier −14% vs 123. " + first + "ced balancing."
        self.assertEqual(od.extract_reported_metrics(first, c1, body)[-1],
                         od.Metric("−14", "%", "−14", c1, "forced balancing", "full_comment"))
        self.assertIsNone(od.extract_reported_metrics("+5% on eight nodes")[0].baseline)
        self.assertEqual(od.extract_reported_metrics(second, c2), [
            od.Metric("7,239", "tokens/s/GPU", None, c2),
            od.Metric("141.0", "TFLOP/s/GPU", None, c2),
            od.Metric("14.3", "% MFU", None, c2),
            od.Metric("+4", "%", "+4", c2, "6,971", "excerpt"),
        ])
        self.assertEqual(od.extract_reported_metrics("8 nodes, 50%, 500 tokens/s, 2x"), [])
        self.assertEqual(od.extract_reported_metrics("7.2× speedup vs baseline", c1),
                         [od.Metric("7.2", "×", None, c1)])

    def test_summary_metrics_omitted(self):
        data = od.build(FakeGitHub(), excluded=set(range(1, 19)), seed="2026-W51")
        signal = dict(data["candidates"][0], kind="performance_mention", evidence=[
            dict(quote="6,016 tokens/s/GPU, −14% compared with last run",
                 source_url="https://example.org/run", origin="issue_comment", sha256="hash1"),
        ])
        data.update(candidates=[signal], new_top5=[])
        summary = dict(quote="`ROCM_AITER_FA` `7.2×` speedup & m-ArenaHard v2.0 (6/6 battles, 12,948 judgments each)",
                       source_url=f"https://github.com/{od.REPO}/issues/467#issuecomment-7676199280",
                       origin="issue_comment", sha256="hash3")
        signal["evidence"].append(summary)
        self.assertNotIn("7.2×", next(line for line in od.markdown(data).splitlines()
                                      if "Reported numbers" in line))
        signal["evidence"] = [summary]
        self.assertNotIn("Reported numbers", od.markdown(data))

    def test_performance_evidence_kind(self):
        self.assertEqual(od.performance_evidence_kind("+4 % over 6,971"), "measured_result")
        self.assertEqual(od.performance_evidence_kind(
            "`ROCM_AITER_FA` `7.2×` speedup & m-ArenaHard v2.0 (6/6 battles, 12,948 judgments each)"
        ), "summary_fragment")
        self.assertEqual(od.performance_evidence_kind("500 tokens/s"), "summary_fragment")
        self.assertEqual(od.performance_evidence_kind("2x speedup vs baseline"), "measured_result")

    def test_sample_is_deterministic_rotating_and_excludes_original_cases(self):
        population = od.list_population(FakeGitHub())
        self.assertEqual(len(population), 80)
        selected = od.select(population, {1, 2, 3}, "2026-W46")
        self.assertEqual(selected, od.select(population, {1, 2, 3}, "2026-W46"))
        self.assertEqual(len(selected), 50)
        self.assertTrue({1, 2, 3}.isdisjoint(selected))
        self.assertNotEqual(selected, od.select(population, {1, 2, 3}, "2026-W47"))

    def test_insufficient_population_fails_instead_of_reducing_sample(self):
        with self.assertRaisesRegex(ValueError, "need 50"):
            od.select([{"number": 10}], set(), "seed")

    def test_classifier_keeps_exact_original_phrases(self):
        gh = FakeGitHub()
        speed = od.identify(gh.issues[19], [])["performance_mention"][0]
        self.assertIn(speed["quote"], gh.issues[19]["body"])
        self.assertEqual(speed["sha256"], od.digest(gh.issues[19]["body"]))
        dep = od.identify(gh.issues[20], [])["declared_dependency"][0]
        self.assertEqual(dep["target_issue"], 12)
        mem = od.identify(gh.issues[21], gh.comments[21])["reported_memory_issue"][0]
        self.assertEqual(mem["origin"], "issue_comment")
        self.assertNotIn("performance_mention", od.identify(gh.issues[20], []))

    def test_open_question_card_preserves_comment_and_other_signals(self):
        gh = FakeGitHub()
        comment = gh.comments[21][0]
        question = "Does anyone know how to fix this?"
        comment["body"] += " " + question
        existing = od.identify(gh.issues[21], [comment])
        proof = existing.pop("open_question")[0]
        self.assertEqual(list(existing), ["reported_memory_issue"])
        self.assertEqual(proof["quote"], question)
        self.assertEqual(proof["source_url"], comment["html_url"])
        self.assertEqual(proof["sha256"], od.digest(comment["body"]))
        result = od.build(gh, seed="2026-W46")
        card = next(c for c in result["candidates"] if c["kind"] == "open_question")
        self.assertEqual(card["evidence"], [proof])
        self.assertTrue(fb.ID.fullmatch(card["id"]))
        self.assertIn("question may already be answered off-GitHub; confirm before volunteering",
                      od.markdown(result))

    def test_question_excerpt_survives_grouping_with_dependency(self):
        gh = FakeGitHub()
        question = "Has anyone tested v3.5?"
        gh.issues[20]["body"] += "\n" + question
        result = od.build(gh, excluded=set(range(1, 19)), seed="2026-W51")
        report = od.markdown(result)
        self.assertIn(question, report)
        self.assertIn("Issue #12", report)

    def test_only_later_author_or_assignee_reply_suppresses_question(self):
        issue = FakeGitHub().issues[19]
        issue["body"] += " Any idea why?"
        reply = {"user": {"login": "Other"}, "body": "Use batching.", "html_url": "reply"}
        signals = od.identify(issue, [reply])
        self.assertEqual(signals.pop("open_question")[0]["quote"], "Any idea why?")
        for login in ("author", "Reviewer"):
            reply["user"]["login"] = login
            self.assertEqual(od.identify(issue, [reply]), signals)
            later = {"body": "Has anyone tried this?", "html_url": "later"}
            self.assertIn("open_question", od.identify(issue, [reply, later]))

    def test_question_requires_help_phrase_in_same_prose_sentence(self):
        issue = FakeGitHub().issues[19]
        for body in ("```python\n# Does anyone care?\n```", "~~~\nAny idea?\n~~~",
                     "    Open question?", "Help wanted. Why?", "Not sure how."):
            issue["body"] = body
            self.assertNotIn("open_question", od.identify(issue, []), body)

    def test_verified_cards_are_never_sent_and_feedback_is_preserved(self):
        gh = FakeGitHub()
        feedback = {f"github:{od.REPO}#21:reported_memory_issue": "reviewed"}
        result = od.build(gh, seed="2026-W46", feedback=feedback)
        self.assertEqual(result["sampled"], 50)
        self.assertEqual(result["verified_issue_reads"], 50)
        self.assertEqual(len({c["id"] for c in result["candidates"]}), len(result["candidates"]))
        self.assertTrue(all(c["sent"] is False for c in result["candidates"]))
        self.assertTrue(all(c["communication_status"] == "human_approval_required"
                            for c in result["candidates"]))
        self.assertTrue(all(c["review_status"] == feedback.get(c["id"], "new")
                            for c in result["candidates"]))
        self.assertTrue(all(len(e["sha256"]) == 64 for c in result["candidates"]
                            for e in c["evidence"]))
        self.assertIn("No messages were sent", od.markdown(result))
        self.assertTrue(any("/comments/777" in url for url in gh.calls))

    def test_personal_queue_excludes_previously_touched_and_assigned_work(self):
        gh = FakeGitHub()
        # The live status check is used only for signal-bearing tasks.
        result = od.build(gh, seed="2026-W46", actor="Reviewer")
        self.assertEqual(result["state_actor"], "Reviewer")
        self.assertEqual(result["new_top5"], [])
        self.assertTrue(all(c["opportunity_state"]["status"] == "follow_up"
                            for c in result["candidates"]))
        self.assertIn("Up to five new", od.markdown(result))
        self.assertTrue(any("/timeline?" in url for url in gh.calls))

    def test_truncated_timeline_never_queues_silent_assignment(self):
        gh = FakeGitHub()

        def fetch(url):
            if "/timeline?" in url:
                return [{"event": "labeled"}] * 100
            return gh(url)

        result = od.build(fetch, seed="2026-W46", actor="external-dev")
        self.assertEqual(result["new_top5"], [])
        self.assertEqual({c["opportunity_state"]["reason"] for c in result["candidates"]},
                         {"issue_assigned_activity_unconfirmed"})

    def test_new_queue_is_issue_deduplicated_and_capped(self):
        gh = FakeGitHub()
        for issue in gh.issues.values():
            issue["assignees"] = []
        result = od.build(gh, seed="2026-W46", actor="external-dev")
        new_ids = result["new_top5"]
        self.assertLessEqual(len(new_ids), 5)
        self.assertEqual(len(new_ids), len(set(new_ids)))
        self.assertTrue(all(next(c for c in result["candidates"] if c["id"] == key)
                            ["opportunity_state"]["status"] == "new" for key in new_ids))
        self.assertEqual(len(new_ids), len(result["candidates"]))

    def test_feedback_on_one_signal_suppresses_others_for_same_issue(self):
        gh = FakeGitHub()
        gh.issues[21]["body"] = "This experiment was 12% faster."
        key = f"github:{od.REPO}#21:reported_memory_issue"
        result = od.build(gh, seed="2026-W46", actor="external-dev",
                          feedback={key: "reviewed"})
        cards = [c for c in result["candidates"] if c["issue_number"] == 21]
        self.assertEqual({c["kind"] for c in cards},
                         {"reported_memory_issue", "performance_mention"})
        self.assertTrue(all(c["opportunity_state"]["status"] == "follow_up"
                            for c in cards))
        self.assertFalse(any(key in result["new_top5"] for key in
                             (c["id"] for c in cards)))

    def test_edited_issue_fails_closed(self):
        gh = FakeGitHub()
        gh.edit_on_reread = True
        with self.assertRaisesRegex(ValueError, "changed during source verification"):
            od.build(gh, seed="2026-W46")

    def test_edited_comment_fails_closed(self):
        gh = FakeGitHub()
        gh.corrupt_comment_on_reread = True
        with self.assertRaisesRegex(ValueError, "Changed or invalid"):
            od.build(gh, seed="2026-W46")

    def test_partial_comment_list_fails_closed(self):
        gh = FakeGitHub()
        gh.comments[21] = []
        with self.assertRaisesRegex(ValueError, "partial comment listing"):
            od.build(gh, seed="2026-W46")

    def test_population_pagination_cap_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "page cap"):
            od.list_population(lambda _: [{"number": i} for i in range(100)])

    def test_target_recheck_section_at_top_of_report(self):
        gh = FakeGitHub()

        def fetch(url):
            if "deepset-ai/haystack" not in url:
                return gh(url)
            if url.endswith("/issues/14451"):
                return {"html_url": "https://github.com/deepset-ai/haystack/issues/14451",
                        "state": "open", "body": None, "comments": 1,
                        "user": {"login": "reporter"}, "created_at": "2026-12-01T00:00:00Z"}
            return [{"user": {"login": "Boulea7"}, "created_at": "2026-12-25T14:16:52Z",
                     "html_url": "https://github.com/deepset-ai/haystack/issues/14451#issuecomment-8068478342",
                     "body": "I prepared a focused fix for this report."}]

        result = od.build(fetch, excluded=set(range(1, 19)), seed="2026-W51",
                          targets=["deepset-ai/haystack#14451", "acme/broken#9"])
        recheck = result["target_recheck"]
        self.assertEqual([(r["state"], r.get("author")) for r in recheck["targets"]],
                         [("claimed", "Boulea7")])
        self.assertEqual([e["target"] for e in recheck["errors"]], ["acme/broken#9"])
        report = od.markdown(result)
        self.assertIn("## Proposed targets that are no longer free", report)
        self.assertIn("claimed by @Boulea7", report)
        self.assertLess(report.index("## Proposed targets"), report.index("## Up to five"))
        without = od.build(gh, excluded=set(range(1, 19)), seed="2026-W51")
        self.assertNotIn("Proposed targets", od.markdown(without))


class CoverageLedgerTests(unittest.TestCase):
    """Offline tests of the sample-coverage ledger over three fake weeks."""

    def three_week_ledger(self):
        ledger = od.empty_ledger()
        ledger = od.update_ledger(ledger, "2026-W51", [1, 2, 3], {2})
        ledger = od.update_ledger(ledger, "2026-W52", [2, 3, 4], set())
        ledger = od.update_ledger(ledger, "2026-W53", [3, 4, 5], {5})
        return ledger

    def test_ledger_records_first_last_count_and_card_per_issue(self):
        ledger = self.three_week_ledger()
        self.assertEqual(ledger["weeks"], ["2026-W51", "2026-W52", "2026-W53"])
        self.assertEqual(ledger["issues"]["1"], {
            "first_week": "2026-W51", "last_week": "2026-W51", "samples": 1,
            "produced_card": False, "first_card_week": None})
        self.assertEqual(ledger["issues"]["2"], {
            "first_week": "2026-W51", "last_week": "2026-W52", "samples": 2,
            "produced_card": True, "first_card_week": "2026-W51"})
        self.assertEqual(ledger["issues"]["3"], {
            "first_week": "2026-W51", "last_week": "2026-W53", "samples": 3,
            "produced_card": False, "first_card_week": None})
        self.assertEqual(ledger["issues"]["5"], {
            "first_week": "2026-W53", "last_week": "2026-W53", "samples": 1,
            "produced_card": True, "first_card_week": "2026-W53"})

    def test_same_week_rerun_is_idempotent(self):
        ledger = self.three_week_ledger()
        # Same week again, even with a different sample or cards: first run wins.
        self.assertEqual(od.update_ledger(ledger, "2026-W52", [2, 3, 4], {4}), ledger)
        self.assertEqual(od.update_ledger(ledger, "2026-W53", [9], {9}), ledger)
        self.assertEqual(ledger["weeks"], ["2026-W51", "2026-W52", "2026-W53"])

    def test_update_does_not_mutate_the_input_ledger(self):
        ledger = od.empty_ledger()
        updated = od.update_ledger(ledger, "2026-W51", [1], set())
        self.assertEqual(ledger, od.empty_ledger())
        self.assertEqual(updated["issues"]["1"]["samples"], 1)

    def test_coverage_counts_only_currently_open_issues(self):
        ledger = self.three_week_ledger()
        # Issue 1 has closed since; issue 6 is open but was never sampled.
        coverage = od.coverage_summary(ledger, [2, 3, 4, 5, 6], "2026-W53")
        self.assertEqual(coverage["open_eligible"], 5)
        self.assertEqual(coverage["ever_checked"], 4)
        self.assertEqual(coverage["never_checked"], 1)
        self.assertEqual(coverage["percent"], 80.0)
        # Last checks: 2 -> W52 (1 week ago), 3/4/5 -> W53 (0); median of [0, 0, 0, 1].
        self.assertEqual(coverage["median_weeks_since_last_check"], 0)

    def test_coverage_median_weeks_since_last_check(self):
        ledger = self.three_week_ledger()
        # Gaps at W53: 1 -> 2, 2 -> 1, 3/4/5 -> 0; sorted [0, 0, 0, 1, 2].
        self.assertEqual(od.coverage_summary(ledger, [1, 2, 3, 4, 5], "2026-W53")
                         ["median_weeks_since_last_check"], 0)
        # Gaps at 2027-W02: 1 -> 4, 2 -> 3, 3/4/5 -> 2; sorted [2, 2, 2, 3, 4].
        self.assertEqual(od.coverage_summary(ledger, [1, 2, 3, 4, 5], "2027-W02")
                         ["median_weeks_since_last_check"], 2)

    def test_week_gaps_cross_year_boundaries(self):
        # 2026 has 53 ISO weeks, so W53 -> 2027-W01 is one week, W52 -> 2027-W01 two.
        ledger = od.update_ledger(od.empty_ledger(), "2026-W53", [1], set())
        self.assertEqual(od.coverage_summary(ledger, [1], "2027-W01")
                         ["median_weeks_since_last_check"], 1)
        ledger = od.update_ledger(od.empty_ledger(), "2026-W52", [1], set())
        self.assertEqual(od.coverage_summary(ledger, [1], "2027-W01")
                         ["median_weeks_since_last_check"], 2)

    def test_invalid_weeks_fail_closed(self):
        for week in ("W51", "2026-W5", "2026-W54", "2026-52", ""):
            with self.assertRaises(ValueError):
                od.week_ordinal(week)
        with self.assertRaises(ValueError):
            od.update_ledger(od.empty_ledger(), "2026-W54", [1], set())

    def test_coverage_line_renders_expected_numbers(self):
        ledger = self.three_week_ledger()
        coverage = od.coverage_summary(ledger, [2, 3, 4, 5, 6], "2026-W53")
        self.assertEqual(
            od.coverage_line(coverage),
            "Ever checked: **4** of **5** currently open issues eligible for sampling "
            "(**80.0** %); never checked: **1**; median weeks since last check: **0**.")

    def test_build_with_ledger_adds_coverage_line(self):
        result = od.build(FakeGitHub(), excluded=set(range(1, 19)), seed="2026-W51",
                          ledger=od.empty_ledger())
        coverage = result["coverage"]
        self.assertEqual(coverage["open_eligible"], 62)
        self.assertEqual(coverage["ever_checked"], 50)
        self.assertEqual(coverage["never_checked"], 12)
        self.assertEqual(coverage["percent"], 80.6)
        self.assertEqual(result["coverage_ledger"]["weeks"], ["2026-W51"])
        self.assertIn(
            "Ever checked: **50** of **62** currently open issues eligible for sampling "
            "(**80.6** %); never checked: **12**; median weeks since last check: **0**.",
            od.markdown(result))

    def test_markdown_without_ledger_has_no_coverage_line(self):
        result = od.build(FakeGitHub(), excluded=set(range(1, 19)), seed="2026-W51")
        self.assertNotIn("coverage", result)
        self.assertNotIn("Ever checked", od.markdown(result))

    def test_ledger_roundtrip_and_bad_file_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ledger.json"
            self.assertEqual(od.load_ledger(path), od.empty_ledger())
            ledger = self.three_week_ledger()
            od.save_ledger(path, ledger)
            self.assertEqual(od.load_ledger(path), ledger)
            path.write_text("not json\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                od.load_ledger(path)
            path.write_text(json.dumps({"schema": 1, "repo": od.REPO, "weeks": [],
                                        "issues": {"1": {"samples": 1}}}), encoding="utf-8")
            with self.assertRaises(ValueError):
                od.load_ledger(path)


class FeedbackTests(unittest.TestCase):
    def test_human_events_are_append_only(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "events.jsonl"
            key = f"github:{od.REPO}#433:reported_memory_issue"
            fb.record(path, key, "reviewed", "tire0011", note="Read source")
            fb.record(path, key, "proposal_prepared", "tire0011")
            fb.record(path, key, "published", "tire0011",
                      reference_url=f"https://github.com/{od.REPO}/issues/433#issuecomment-99")
            fb.record(path, key, "response_received", "tire0011",
                      reference_url=f"https://github.com/{od.REPO}/issues/433#issuecomment-100")
            fb.record(path, key, "resolved", "tire0011",
                      reference_url=f"https://github.com/{od.REPO}/issues/433")
            self.assertEqual(fb.read_feedback(path)[key], "resolved")
            self.assertEqual(len(path.read_text().splitlines()), 5)
            with self.assertRaises(ValueError):
                fb.record(path, key, "reviewed", "tire0011")

    def test_published_requires_link_and_prior_human_review(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "events.jsonl"
            key = f"github:{od.REPO}#433:reported_memory_issue"
            with self.assertRaises(ValueError):
                fb.record(path, key, "published", "tire0011")
            fb.record(path, key, "reviewed", "tire0011")
            fb.record(path, key, "proposal_prepared", "tire0011")
            with self.assertRaisesRegex(ValueError, "explicit GitHub reference"):
                fb.record(path, key, "published", "tire0011")
            self.assertEqual(len(path.read_text().splitlines()), 2)

    def test_bad_feedback_log_is_not_ignored(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "events.jsonl"
            path.write_text("not json\n")
            with self.assertRaises(ValueError):
                fb.read_feedback(path)


if __name__ == "__main__":
    unittest.main()
