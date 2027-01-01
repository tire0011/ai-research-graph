"""Offline tests for multi-organization EU AI discovery and conservative states."""

import base64
import copy
import datetime as dt
import json
import re
import urllib.error
from collections import Counter
from pathlib import Path
import tempfile
import unittest
from urllib.parse import parse_qs, urlparse

import eu_opportunity_discovery as d
import opportunity_feedback as feedback


def registry():
    return {
        "schema": 1, "actor": "tire0011",
        "max_issues_per_repo": 5, "candidate_checks_per_repo": 3,
        "max_new_suggestions": 5,
        "repositories": [
            {"repo": "openaire/iis", "area": "metadata", "region": "EU"},
            {"repo": "OpenEuroLLM/oellm-eval", "area": "evaluation", "region": "EU"},
            {"repo": "kyutai-labs/moshi", "area": "audio", "region": "France"},
        ],
    }


class GitHubFixture:
    def __init__(self):
        self.data = {}
        for repo in ("openaire/iis", "OpenEuroLLM/oellm-eval", "kyutai-labs/moshi"):
            items = []
            for number in range(1, 6):
                item = {
                    "number": number, "state": "open",
                    "title": "Fix reproducible evaluation bug" if number == 1 else
                             f"Document missing test behavior {number}",
                    "body": "Reproduction steps and expected behavior",
                    "updated_at": "2026-11-21T00:00:00Z",
                    "html_url": f"https://github.com/{repo}/issues/{number}",
                    "comments": 0, "assignees": [], "labels": [],
                    "user": {"login": "maintainer"},
                }
                items.append(item)
                self.data[(repo, number)] = item
        self.data[("openaire/iis", 1)]["comments"] = 1
        self.data[("openaire/iis", 1)]["assignees"] = []
        self.data[("openaire/iis", 2)]["assignees"] = [{"login": "someone"}]
        self.data[("openaire/iis", 2)]["labels"] = [{"name": "help wanted"}]
        self.comments = {
            ("openaire/iis", 1): [{
                "html_url": "https://github.com/openaire/iis/issues/1#issuecomment-5",
                "user": {"login": "tire0011"}, "body": "I reviewed this",
            }]
        }
        self.calls = []
        self.partial = False
        self.fail_timeline = False

    def __call__(self, url):
        self.calls.append(url)
        path = urlparse(url).path.split("/")
        repo = "/".join(path[2:4])
        if path[4] == "issues" and len(path) == 5:
            return [copy.deepcopy(self.data[(repo, n)]) for n in range(1, 6)]
        number = int(path[5])
        if len(path) == 6:
            return copy.deepcopy(self.data[(repo, number)])
        if path[6] == "comments":
            return [] if self.partial else copy.deepcopy(self.comments.get((repo, number), []))
        if path[6] == "timeline":
            if self.fail_timeline:
                raise ValueError("unavailable timeline")
            return []
        raise ValueError(f"Unexpected URL: {url}")


class FeedbackTests(unittest.TestCase):
    key = "github:OpenEuroLLM/oellm-eval#1:contribution"
    reference = "https://github.com/OpenEuroLLM/oellm-eval/issues/1"

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.log = Path(directory.name) / "feedback.jsonl"

    def discover(self):
        config = registry()
        config["candidate_checks_per_repo"] = 1
        return d.build(config, GitHubFixture(), feedback_path=self.log,
                       now=dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc))

    def test_mixed_log_and_unknown_project(self):
        old = "github:OpenEuroLLM/Taskboard#7:open_question"
        feedback.record(self.log, old, "reviewed", "alice")
        feedback.record(self.log, self.key, "dismissed", "alice")
        # #1439: any well-formed owner/repo key is accepted — the run's sources
        # include project-scout projects no checked-in file enumerates, and a
        # key that matches no listed issue is inert. Malformed keys stay invalid.
        feedback.record(self.log, "github:unknown/project#1:contribution", "reviewed", "alice")
        for bad in ("github:unknown/project#1", "github:unknownproject#1:contribution",
                    "github:unknown/project#0:contribution"):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(ValueError, "Invalid opportunity ID"):
                    feedback.record(self.log, bad, "reviewed", "alice")
        self.assertEqual(feedback.read_feedback(self.log),
                         {old: "reviewed", self.key: "dismissed",
                          "github:unknown/project#1:contribution": "reviewed"})

    def test_missing_log_and_replayed_decisions_before_check_limit(self):
        self.assertIn(self.reference, [item["issue_url"] for item in self.discover()["new_top5"]])
        for status in ("dismissed", "reviewed", "proposal_prepared", "published",
                       "response_received", "resolved"):
            with self.subTest(status=status):
                feedback.record(self.log, self.key, status, "alice", self.reference)
                result = self.discover()
                urls = [item["issue_url"] for item in result["new_top5"]]
                if status == "reviewed":
                    self.assertIn(self.reference, urls)
                    self.assertFalse(result["already_handled"])
                    continue
                self.assertNotIn(self.reference, urls)
                self.assertIn("https://github.com/OpenEuroLLM/oellm-eval/issues/2", urls)
                self.assertNotIn(self.reference, result["same_source_title_baseline_urls"])
                section = d.markdown(result).split("## Already handled")[1].split("##")[0]
                self.assertIn("OpenEuroLLM/oellm-eval#1", section)
                self.assertIn(status, section)

    def test_broken_log_reports_line(self):
        feedback.record(self.log, self.key, "reviewed", "alice")
        with self.log.open("a", encoding="utf-8") as log:
            log.write("{broken")
        with self.assertRaisesRegex(ValueError, "feedback event on line 2"):
            self.discover()


class ReviewedSourceExpansionTests(unittest.TestCase):
    def test_source_registry_includes_multiple_european_ai_ecosystems(self):
        import json
        from pathlib import Path
        config = json.loads((Path(__file__).resolve().parents[1] /
                             "eu_opportunity_sources.json").read_text(encoding="utf-8"))
        d.validate(config)
        repos = {row["repo"] for row in config["repositories"]}
        expected = {
            "Helsinki-NLP/OpusFilter",
            "Helsinki-NLP/Tatoeba-Challenge",
            "Pleias/Pleias-RAG-Library",
            "kyutai-labs/hibiki",
            "OpenEuroLLM/JudgeArena",
            "OpenEuroLLM/oellm-autoexp",
            "gc-os-ai/mentoring-projects",
            "CodeGraphContext/CodeGraphContext",
            "sktime/sktime",
            "shap/shap",
            "QuTech-Delft/quantuminspire",
        }
        self.assertTrue(expected.issubset(repos))
        self.assertGreaterEqual(len({repo.split("/")[0] for repo in repos}), 8)
        self.assertTrue(all(item.get("repository_url") ==
                            "https://github.com/" + item["repo"]
                            for item in config["repositories"]
                            if item["repo"] in expected))


class RegistryTests(unittest.TestCase):
    def test_multi_org_registry_required(self):
        cfg = registry()
        d.validate(cfg)
        cfg["repositories"][2]["repo"] = cfg["repositories"][0]["repo"]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            d.validate(cfg)

    def test_single_owner_requires_explicit_opt_in(self):
        cfg = registry()
        cfg["repositories"] = [cfg["repositories"][0]]
        with self.assertRaises(ValueError):
            d.validate(cfg)
        d.validate(cfg, allow_single_owner=True)
        result = d.build(cfg, GitHubFixture(), allow_single_owner=True)
        self.assertEqual(result["sources"], 1)
        self.assertEqual(result["sampled_issues"], 5)

    def test_reject_overlarge_registry_and_fetches(self):
        cfg = registry()
        cfg["candidate_checks_per_repo"] = 101
        with self.assertRaisesRegex(ValueError, "candidate_checks"):
            d.validate(cfg)

    def test_repository_listing_ignores_pull_requests(self):
        repo = "openaire/iis"
        def fetch(_):
            return [
                {"number": 1, "state": "open", "title": "Bug",
                 "body": "broken", "updated_at": "today",
                 "html_url": f"https://github.com/{repo}/issues/1"},
                {"number": 2, "pull_request": {}, "state": "open",
                 "title": "PR", "updated_at": "today",
                 "html_url": f"https://github.com/{repo}/issues/2"},
            ]
        self.assertEqual([x["number"] for x in d.list_recent(fetch, repo, 5)], [1])


class CrossProjectTests(unittest.TestCase):
    def test_existing_comment_is_follow_up_not_new(self):
        result = d.build(registry(), GitHubFixture())
        card = next(c for c in result["all_reviewed"]
                    if c["repository"] == "openaire/iis" and c["issue_number"] == 1)
        self.assertEqual(card["state"]["status"], "follow_up")
        self.assertNotIn(card["issue_url"], [c["issue_url"] for c in result["new_top5"]])

    def test_assigned_issue_not_new(self):
        result = d.build(registry(), GitHubFixture())
        card = next(c for c in result["all_reviewed"]
                    if c["repository"] == "openaire/iis" and c["issue_number"] == 2)
        self.assertEqual(card["state"]["status"], "in_progress")

    def test_new_shortlist_caps_five_and_is_cross_organization(self):
        result = d.build(registry(), GitHubFixture())
        self.assertEqual(result["sources"], 3)
        self.assertEqual(result["sampled_issues"], 15)
        self.assertLessEqual(len(result["new_top5"]), 5)
        self.assertTrue(result["new_top5"])
        self.assertTrue({c["repository"] for c in result["all_reviewed"]}.issuperset(
            {"openaire/iis", "OpenEuroLLM/oellm-eval", "kyutai-labs/moshi"}))
        self.assertEqual(len(result["all_reviewed"]), 9)
        self.assertEqual(result["errors"], [])
        self.assertIn("Same-source plain-title baseline", d.markdown(result))

    def test_incomplete_comment_evidence_never_returns_new(self):
        gh = GitHubFixture()
        gh.partial = True
        result = d.build(registry(), gh)
        c = next(c for c in result["all_reviewed"]
                 if c["repository"] == "openaire/iis" and c["issue_number"] == 1)
        self.assertEqual(c["state"]["status"], "needs_review")
        self.assertTrue(result["errors"])

    def test_linked_pr_budget_abstains_without_failing_the_run(self):
        from opportunity_state import MAX_LINKED_PRS

        gh = GitHubFixture()
        repo = "kyutai-labs/moshi"
        issue_url = f"https://github.com/{repo}/issues/1"

        def busy_issue(url):
            if f"/repos/{repo}/issues/1/timeline?" in url:
                return [{"event": "cross-referenced", "source": {"issue": {"pull_request": {
                    "url": f"https://api.github.com/repos/{repo}/pulls/{number}"
                }}}} for number in range(1, MAX_LINKED_PRS + 2)]
            return gh(url)

        result = d.build(registry(), busy_issue)
        issue = next(row for row in result["all_reviewed"] if row["issue_url"] == issue_url)
        self.assertEqual(issue["state"]["status"], "needs_review")
        self.assertEqual(issue["state"]["reason"], "linked_pr_review_budget_exceeded")
        self.assertFalse(result["errors"])
        self.assertEqual(result["fully_checked"], result["candidate_count"] - 1)
        self.assertNotIn(issue, result["new_top5"])
        self.assertIn(issue_url, d.markdown(result))

    def test_missing_pr_context_never_returns_new(self):
        gh = GitHubFixture()
        gh.fail_timeline = True
        result = d.build(registry(), gh)
        self.assertEqual(result["new_top5"], [])
        self.assertTrue(all(c["state"]["status"] == "needs_review"
                            for c in result["all_reviewed"]))

    def test_changed_issue_is_quarantined(self):
        gh = GitHubFixture()
        original = gh.__call__
        def changed(url):
            value = original(url)
            if "/issues/1" in url and "timeline" not in url:
                value["updated_at"] = "changed"
            return value
        result = d.build(registry(), changed)
        self.assertTrue(any(c["state"]["status"] == "needs_review"
                            for c in result["all_reviewed"]))

    def test_old_unassigned_issues_require_fresh_confirmation(self):
        gh = GitHubFixture()
        for number in range(1, 6):
            gh.data[("kyutai-labs/moshi", number)]["updated_at"] = (
                "2024-01-01T00:00:00Z")
        result = d.build(registry(), gh)
        selected = [c for c in result["all_reviewed"]
                    if c["repository"] == "kyutai-labs/moshi"]
        self.assertTrue(selected)
        self.assertTrue(all(c["state"]["status"] == "needs_review"
                            for c in selected))
        self.assertTrue(all(c["state"]["reason"] ==
                            "stale_issue_requires_maintainer_reconfirmation"
                            for c in selected))

    def test_support_questions_are_not_contribution_tasks(self):
        gh = GitHubFixture()
        for number in range(1, 6):
            gh.data[("kyutai-labs/moshi", number)]["labels"] = [
                {"name": "question"}]
        result = d.build(registry(), gh)
        selected = [c for c in result["all_reviewed"]
                    if c["repository"] == "kyutai-labs/moshi"]
        self.assertTrue(selected)
        self.assertTrue(all(c["state"]["reason"] ==
                            "question_not_confirmed_implementation_task"
                            for c in selected))
        self.assertFalse(any(c["repository"] == "kyutai-labs/moshi"
                             for c in result["new_top5"]))

    def test_issue_dates_must_be_timezone_aware(self):
        import datetime as dt
        with self.assertRaises(ValueError):
            d.is_stale("2026-11-21T12:00:00")
        self.assertFalse(d.is_stale(
            "2026-11-20T12:00:00Z",
            now=dt.datetime(2026, 11, 21, tzinfo=dt.timezone.utc)))
        self.assertTrue(d.is_stale(
            "2024-01-01T00:00:00Z",
            now=dt.datetime(2026, 11, 21, tzinfo=dt.timezone.utc)))

    def test_no_writes_or_notifications(self):
        gh = GitHubFixture()
        d.build(registry(), gh)
        # Read-only GETs only: repository endpoints and the issue-search count (#1390).
        self.assertTrue(all(u.startswith(("https://api.github.com/repos/",
                                          "https://api.github.com/search/issues?"))
                            for u in gh.calls))


class PartialDiscoveryTests(unittest.TestCase):
    def test_partial_source_failure_with_successful_listing(self):
        self.assertTrue(d.source_discovery_usable({
            "listings": [{"count": 0}], "detail_checks": [],
            "errors": [{"error": "HTTP 503"}]}))

    def test_partial_source_failure_with_successful_detail(self):
        self.assertTrue(d.source_discovery_usable({
            "listings": [], "detail_checks": [
                {"status": "confirmed_public_metadata"}],
            "errors": [{"error": "HTTP 503"}]}))

    def test_total_failure_with_retained_candidates_is_not_success(self):
        self.assertFalse(d.source_discovery_usable({
            "listings": [], "detail_checks": [{"status": "not_found"}],
            "candidates": [{"url": "historical"}],
            "errors": [{"error": "HTTP 503"}]}))


GOOD_TITLE = "Evaluation script crashes with ValueError on CPU"
GOOD_BODY = ("Steps to reproduce: run eval.py on a laptop. It crashes with a traceback: ValueError: unknown metric. "
             "Expected behavior: the evaluation finishes. Acceptance criteria: exit code 0 and the test suite passes.")
GOOD2_TITLE = "Metadata harvester ignores deleted records"
GOOD2_BODY = ("Steps to reproduce: run the harvester on the fixture set. It fails with an exception: KeyError 'deleted'. "
              "Expected behavior: deleted records are skipped. Acceptance criteria: exit code 0.")
UNCLEAR_TITLE = "Improve the documentation structure"
UNCLEAR_BODY = ("The documentation pages are hard to navigate for new contributors. It would be good to reorganize "
                "the sections and add a short overview page near the top of the index.")
HARDWARE_TITLE = "Training run fails on the full model"
HARDWARE_BODY = ("This bug only appears when training the full model. It needs a TPU to reproduce, and a GPU cluster "
                 "is required to verify the fix. The dataset is gated data that requires special access.")
RFC_TITLE = "RFC: evaluation metrics design"
RFC_BODY = ("Request for comments: should we change how the default metric is weighted? This is an open design "
            "discussion and we would like feedback before anyone implements anything new.")


class SolvabilityTests(unittest.TestCase):
    """Fixtures for the CPU-solvability triage of candidates with state 'new'."""

    NOW = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)
    REPO_A = "openaire/iis"
    REPO_B = "kyutai-labs/moshi"

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.log = Path(directory.name) / "feedback.jsonl"

    def issue(self, repo, number, title, body):
        return {"number": number, "state": "open", "title": title, "body": body,
                "updated_at": "2026-11-21T00:00:00Z", "comments": 0, "assignees": [],
                "labels": [], "user": {"login": "maintainer"},
                "html_url": f"https://github.com/{repo}/issues/{number}"}

    def build_with(self, issues):
        config = {"schema": 1, "actor": "tire0011", "max_issues_per_repo": 5,
                  "candidate_checks_per_repo": 5, "max_new_suggestions": 5,
                  "repositories": [{"repo": r, "area": "test", "region": "EU"} for r in issues]}

        def fetch(url):
            path = urlparse(url).path.split("/")
            repo = "/".join(path[2:4])
            if path[4] == "issues" and len(path) == 5:
                return [copy.deepcopy(item) for item in issues[repo]]
            number = int(path[5])
            item = next(i for i in issues[repo] if i["number"] == number)
            if len(path) == 6:
                return copy.deepcopy(item)
            if path[6] in {"comments", "timeline"}:
                return []
            raise ValueError(f"Unexpected URL: {url}")

        return d.build(config, fetch, feedback_path=self.log, now=self.NOW)

    def card(self, result, repo, number):
        return next(c for c in result["all_reviewed"]
                    if c["repository"] == repo and c["issue_number"] == number)

    def assert_excluded(self, title, body, reason):
        result = self.build_with({
            self.REPO_A: [self.issue(self.REPO_A, 1, title, body)],
            self.REPO_B: [self.issue(self.REPO_B, 1, GOOD_TITLE, GOOD_BODY)],
        })
        card = self.card(result, self.REPO_A, 1)
        self.assertEqual(card["state"]["status"], "new")
        self.assertEqual(card["solvability"]["status"], "excluded")
        self.assertEqual(card["solvability"]["reasons"], [reason])
        self.assertEqual(result["solvability_counts"]["excluded_reasons"], {reason: 1})
        self.assertNotIn(card["issue_url"], [c["issue_url"] for c in result["solvable"]])
        return card, result

    def test_excludes_special_hardware_or_access(self):
        card, result = self.assert_excluded(HARDWARE_TITLE, HARDWARE_BODY,
                                            "special_hardware_or_access")
        self.assertTrue(card["solvability"]["evidence"])
        self.assertEqual([c["repository"] for c in result["solvable"]], [self.REPO_B])

    def test_excludes_too_little_text(self):
        self.assert_excluded("TSS", None, "too_little_text")

    def test_excludes_question_or_design_discussion(self):
        self.assert_excluded(RFC_TITLE, RFC_BODY, "question_or_design_discussion")

    def test_good_issue_is_listed_with_literal_evidence(self):
        result = self.build_with({
            self.REPO_A: [self.issue(self.REPO_A, 7, GOOD_TITLE, GOOD_BODY)],
            self.REPO_B: [self.issue(self.REPO_B, 3, GOOD2_TITLE, GOOD2_BODY)],
        })
        card = self.card(result, self.REPO_A, 7)
        self.assertEqual(card["solvability"]["status"], "solvable")
        self.assertEqual(len(result["solvable"]), 2)
        selected = next(c for c in result["solvable"] if c["issue_url"] == card["issue_url"])
        self.assertEqual((selected["repository"], selected["issue_number"],
                          selected["title"]), (self.REPO_A, 7, GOOD_TITLE))
        self.assertIn("CPU", selected["why"])
        self.assertIn("Steps to reproduce", selected["evidence"])
        text = d.markdown(result)
        self.assertLess(text.index("## Solvable tasks"),
                        text.index("## Up to five new tasks"))
        section = text.split("## Solvable tasks")[1].split("##")[0]
        self.assertIn(f"{self.REPO_A}#7: {GOOD_TITLE}", section)
        self.assertIn("Why:", section)
        self.assertIn('"Steps to reproduce"', section)
        self.assertIn("Excluded as not solvable: 0", section)

    def test_unclear_issue_is_never_counted_as_solvable(self):
        result = self.build_with({
            self.REPO_A: [self.issue(self.REPO_A, 1, UNCLEAR_TITLE, UNCLEAR_BODY)],
            self.REPO_B: [self.issue(self.REPO_B, 1, GOOD_TITLE, GOOD_BODY)],
        })
        card = self.card(result, self.REPO_A, 1)
        self.assertEqual(card["state"]["status"], "new")
        self.assertEqual(card["solvability"]["status"], "unclear")
        self.assertEqual(card["solvability"]["reasons"], ["no_actionable_evidence"])
        self.assertNotIn(card["issue_url"], [c["issue_url"] for c in result["solvable"]])
        counts = result["solvability_counts"]
        self.assertEqual((counts["unclear"], counts["solvable"], counts["selected"]),
                         (1, 1, 1))

    def test_at_most_one_solvable_issue_per_project(self):
        result = self.build_with({
            self.REPO_A: [self.issue(self.REPO_A, 1, GOOD_TITLE, GOOD_BODY),
                          self.issue(self.REPO_A, 2, GOOD2_TITLE, GOOD2_BODY)],
            self.REPO_B: [self.issue(self.REPO_B, 1, GOOD_TITLE, GOOD_BODY)],
        })
        repositories = [c["repository"] for c in result["solvable"]]
        self.assertEqual(repositories.count(self.REPO_A), 1)
        self.assertEqual(len(repositories), 2)
        counts = result["solvability_counts"]
        self.assertEqual((counts["solvable"], counts["selected"]), (3, 2))

    def test_no_solvable_issue_at_all(self):
        result = self.build_with({
            self.REPO_A: [self.issue(self.REPO_A, 1, HARDWARE_TITLE, HARDWARE_BODY)],
            self.REPO_B: [self.issue(self.REPO_B, 1, UNCLEAR_TITLE, UNCLEAR_BODY)],
        })
        self.assertEqual(result["solvable"], [])
        counts = result["solvability_counts"]
        self.assertEqual((counts["new_assessed"], counts["excluded"], counts["unclear"],
                          counts["selected"]), (2, 1, 1, 0))
        text = d.markdown(result)
        section = text.split("## Solvable tasks")[1].split("##")[0]
        self.assertIn("No new candidate in this sample was judged solvable", section)
        self.assertIn("Excluded as not solvable: 1 (special_hardware_or_access: 1)", section)
        self.assertIn("Unclear: 1", section)
        # The existing lists and the baseline are kept for comparison.
        self.assertIn("## Up to five new tasks for human review", text)
        self.assertIn("## Same-source plain-title baseline", text)
        self.assertTrue(result["new_top5"])
        self.assertTrue(result["same_source_title_baseline_urls"])


def free_issue(repo, number, title, body, *, created="2026-12-01T00:00:00Z",
               updated="2026-12-20T00:00:00Z", labels=(), comments=0):
    return {"number": number, "state": "open", "title": title, "body": body,
            "created_at": created, "updated_at": updated, "comments": comments,
            "assignees": [], "labels": [{"name": v} for v in labels],
            "user": {"login": "maintainer"},
            "html_url": f"https://github.com/{repo}/issues/{number}"}


class FreeAndSolvableTests(unittest.TestCase):
    """Fixtures for the free-and-solvable section, modelled on real issues read
    on 2026-12-24 (kyutai-labs/pocket-tts#447, shap/shap#3926, sktime/sktime#5280,
    kyutai-labs/moshi#429); shortened synthetic copies, not the live issues."""

    NOW = dt.datetime(2026, 12, 24, tzinfo=dt.timezone.utc)
    REPOS = ("kyutai-labs/pocket-tts", "shap/shap", "sktime/sktime",
             "kyutai-labs/moshi", "pgmpy/pgmpy", "Helsinki-NLP/OpusFilter")

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.log = Path(directory.name) / "feedback.jsonl"
        self.calls = []

    def build_with(self, recent, labelled=(), comments=(), timelines=(), pulls=(),
                  rules=None):
        config = {"schema": 1, "actor": "tire0011", "max_issues_per_repo": 10,
                  "max_labelled_issues_per_repo": 10, "candidate_checks_per_repo": 10,
                  "max_new_suggestions": 5,
                  "repositories": [{"repo": r, "area": "test", "region": "EU"}
                                   for r in self.REPOS]}
        if rules:
            config["repositories"][0]["contribution_rules"] = rules
        comments, timelines, pulls = dict(comments), dict(timelines), dict(pulls)

        def fetch(url):
            self.calls.append(url)
            parsed = urlparse(url)
            path = parsed.path.split("/")
            repo = "/".join(path[2:4])
            prefix = f"https://github.com/{repo}/"
            if path[4] == "issues" and len(path) == 5:
                rows = labelled if parse_qs(parsed.query).get("labels") else recent
                return copy.deepcopy([r for r in rows if r["html_url"].startswith(prefix)])
            if path[4] == "pulls":
                return copy.deepcopy(pulls[(repo, int(path[5]))])
            number = int(path[5])
            if len(path) == 6:
                return copy.deepcopy(next(
                    r for r in list(recent) + list(labelled)
                    if r["number"] == number and r["html_url"].startswith(prefix)))
            if path[6] in {"comments", "timeline"}:
                table = comments if path[6] == "comments" else timelines
                return copy.deepcopy(table.get((repo, number), []))
            raise ValueError(f"Unexpected URL: {url}")

        return d.build(config, fetch, feedback_path=self.log, now=self.NOW)

    def card(self, result, repo, number):
        return next(c for c in result["all_reviewed"]
                    if c["repository"] == repo and c["issue_number"] == number)

    def test_labelled_older_issue_is_listed_and_checked(self):
        repo = self.REPOS[0]
        older = free_issue(repo, 9, GOOD_TITLE, GOOD_BODY,
                           created="2026-05-02T00:00:00Z", updated="2026-06-01T00:00:00Z",
                           labels=("good first issue",))
        recent = [free_issue(repo, 1, GOOD_TITLE, GOOD_BODY),
                  free_issue(self.REPOS[4], 1, GOOD2_TITLE, GOOD2_BODY)]
        result = self.build_with(recent, labelled=[older])
        card = self.card(result, repo, 9)
        self.assertEqual(card["state"]["status"], "new")
        self.assertEqual(result["errors"], [])
        self.assertTrue(any("labels=" in u for u in self.calls))
        entry = next(c for c in result["free_and_solvable"] if c["issue_number"] == 9)
        self.assertEqual(entry["age_days"],
                         (self.NOW - dt.datetime(2026, 5, 2, tzinfo=dt.timezone.utc)).days)
        self.assertEqual(entry["last_activity_at"], "2026-06-01T00:00:00Z")

    def test_problem_cases_are_not_solvable(self):
        # Modelled on real issues read on 2026-12-24: shap/shap#3926 (hardware
        # named only in the title, body headings alone look actionable),
        # kyutai-labs/pocket-tts#447 (title "TSS"; "reproduce" in a
        # non-reproduction sense, no expected result; since #1315 the text that
        # calls itself feedback is triaged as not_solvable/feedback_only),
        # kyutai-labs/moshi#429 (support question under a "### Question" heading).
        cases = [
            (self.REPOS[1], 3926, "BUG: TPU ",
             "### Issue Description\n\nInstalling shap in kaggle TPU fails with this error: "
             "NewConnectionError, temporary failure in name resolution.\n\n### Traceback\n\n"
             "_No response_\n\n### Expected Behavior\n\n_No response_\n",
             "excluded", ["special_hardware_or_access"], "new"),
            (self.REPOS[0], 447, "TSS",
             "Feedback on Pocket TTS voice cloning quality. Hello Kyutai team, I have been "
             "testing Pocket TTS with several voice samples and the generated voices sound "
             "considerably different from the original recordings, with a strong Spanish "
             "accent. I would like to know whether these limitations are already known. "
             "Improving this would help users who want to reproduce voices with different "
             "regional accents accurately. Thank you for your work on Pocket TTS.\n",
             "not_solvable", ["feedback_only"], "new"),
            (self.REPOS[3], 429, "PyTorch 2.10+ support for the official STT path",
             "### Due diligence\n\n- [x] I checked the FAQ.\n\n### Question\n\nIs there a "
             "supported Moshi revision for the official STT PyTorch path using PyTorch 2.10 "
             "or later, and could the dependency range be updated once compatibility is "
             "validated? Could you clarify which revision you recommend for a reproducible "
             "reference? This is a dependency/support question about a published advisory.\n",
             "excluded", ["question_or_design_discussion"], "new"),
        ]
        for repo, number, title, body, status, reasons, state in cases:
            with self.subTest(issue=f"{repo}#{number}"):
                row = free_issue(repo, number, title, body)
                result = self.build_with(
                    [row, free_issue(self.REPOS[4], 1, GOOD_TITLE, GOOD_BODY)])
                card = self.card(result, repo, number)
                self.assertEqual(card["state"]["status"], state)
                self.assertEqual(card["solvability"]["status"], status)
                self.assertEqual(card["solvability"]["reasons"], reasons)
                self.assertNotIn(card["issue_url"],
                                 [c["issue_url"] for c in result["free_and_solvable"]])

    def test_claimed_issue_with_offer_comment_is_not_free(self):
        # Modelled on sktime/sktime#5280: a genuine bug report that a commenter
        # already offered to take.
        repo = self.REPOS[2]
        body = ("**Describe the bug**\nThe split of `gen_y_X_train_test` is wrong when `cv_X` "
                "is not specified.\n\n**To Reproduce**\n```python\nfor y_train, y_test, x_train, "
                "x_test in gen_y_X_train_test(y, X, cv, None):\n    print(y_train.shape, "
                "x_test.shape)\n```\nThe output shows y_test and X_test dimensions differ.\n\n"
                "**Expected behavior**\nI assumed the dimensions of y_test and X_test are equal.\n")
        row = free_issue(repo, 5280, "[BUG] Wrong split from nested `gen_y_X_train_test`",
                         body, comments=1)
        comment = {"user": {"login": "contributor"}, "author_association": "NONE",
                   "body": "Hi, I'd like to take this if it's still wanted.",
                   "html_url": f"https://github.com/{repo}/issues/5280#issuecomment-1"}
        result = self.build_with([row, free_issue(self.REPOS[4], 1, GOOD_TITLE, GOOD_BODY)],
                                 comments={(repo, 5280): [comment]})
        card = self.card(result, repo, 5280)
        self.assertEqual(card["state"]["status"], "needs_review")
        self.assertEqual(card["state"]["reason"], "implementation_offer_requires_coordination")
        self.assertNotIn(card["issue_url"], [c["issue_url"] for c in result["free_and_solvable"]])

    def test_offer_phrases_in_comment_are_not_free(self):
        repo = self.REPOS[0]
        for text in ("I'd like to work on this", "Can I take this?",
                     "I am working on a fix for this",
                     "Please assign this issue to me if nobody is working on it"):
            with self.subTest(text=text):
                row = free_issue(repo, 7, GOOD_TITLE, GOOD_BODY, comments=1)
                comment = {"user": {"login": "contributor"}, "body": text,
                           "html_url": f"https://github.com/{repo}/issues/7#issuecomment-1"}
                result = self.build_with(
                    [row, free_issue(self.REPOS[4], 1, GOOD2_TITLE, GOOD2_BODY)],
                    comments={(repo, 7): [comment]})
                card = self.card(result, repo, 7)
                self.assertEqual(card["state"]["status"], "needs_review")
                self.assertEqual(card["state"]["reason"],
                                 "implementation_offer_requires_coordination")

    def test_work_claim_by_issue_author_is_not_free(self):
        # Modelled on pgmpy/pgmpy#3767 read on 2026-12-24: the issue author
        # commented "Asking it to be assigned. I already have a fix and a test
        # ready."; the issue must not be listed as free.
        repo = self.REPOS[4]
        row = free_issue(repo, 3767, GOOD_TITLE, GOOD_BODY, comments=1)
        comment = {"user": {"login": "maintainer"},
                   "body": "Asking it to be assigned. I already have a fix and a test ready.",
                   "html_url": f"https://github.com/{repo}/issues/3767#issuecomment-1"}
        result = self.build_with(
            [row, free_issue(self.REPOS[0], 1, GOOD2_TITLE, GOOD2_BODY)],
            comments={(repo, 3767): [comment]})
        card = self.card(result, repo, 3767)
        self.assertEqual(card["state"]["status"], "needs_review")
        self.assertEqual(card["state"]["reason"], "work_claim_requires_coordination")
        self.assertNotIn(card["issue_url"],
                         [c["issue_url"] for c in result["free_and_solvable"]])

    def test_project_rules_shown_next_to_free_and_solvable_entries(self):
        rules = ProjectRulesTests.RULES
        result = self.build_with(
            [free_issue(self.REPOS[0], 1, GOOD_TITLE, GOOD_BODY),
             free_issue(self.REPOS[4], 1, GOOD2_TITLE, GOOD2_BODY)], rules=rules)
        entry = next(c for c in result["free_and_solvable"]
                     if c["repository"] == self.REPOS[0])
        self.assertEqual(entry["project_rules"], rules)
        other = next(c for c in result["free_and_solvable"]
                     if c["repository"] == self.REPOS[4])
        self.assertNotIn("project_rules", other)
        result["dropped_sources"] = [{"repository": "org/dormant",
                                      "reason": "no_merged_pull_request_within_12_months",
                                      "checked_on": "2026-12-24"},
                                     {"repository": "org/rules", "reason": "ai_rules",
                                      "quote": "PRs are only reviewed live.", "checked_on": "2026-12-24"}]
        text = d.markdown(result)
        section = text.split("## Free and solvable")[1].split("##")[0]
        self.assertIn("maintainer agreement before a pull request: required", section)
        self.assertIn("PRs that are opened without prior agreement", section)
        self.assertIn("AI use disclosed or texts written by a person: no hard rule stated",
                      section)
        self.assertIn("blob/HEAD/CONTRIBUTING.rst", section)
        self.assertIn("## Dropped from this week's check", text)
        self.assertIn("org/dormant", text)
        self.assertIn("org/rules — ai_rules (checked 2026-12-24): `PRs are only reviewed live.`", text)

    def test_linked_open_pull_request_is_not_free(self):
        repo = self.REPOS[0]
        row = free_issue(repo, 7, GOOD_TITLE, GOOD_BODY)
        timeline = [{"event": "cross-referenced", "source": {"issue": {"pull_request": {
            "url": f"https://api.github.com/repos/{repo}/pulls/30"}}}}]
        pull = {"html_url": f"https://github.com/{repo}/pull/30", "state": "open",
                "merged_at": None, "user": {"login": "someone"},
                "created_at": "2026-12-22T00:00:00Z"}
        result = self.build_with([row, free_issue(self.REPOS[4], 1, GOOD2_TITLE, GOOD2_BODY)],
                                 timelines={(repo, 7): timeline}, pulls={(repo, 30): pull})
        card = self.card(result, repo, 7)
        self.assertEqual(card["state"]["status"], "in_progress")
        self.assertIn("open_cross_referenced_pr", card["state"]["reason"])
        self.assertNotIn(card["issue_url"], [c["issue_url"] for c in result["free_and_solvable"]])

    def test_free_and_solvable_caps_and_fields(self):
        rows = [free_issue(repo, n, GOOD_TITLE, GOOD_BODY)
                for repo in self.REPOS for n in (1, 2, 3)]
        result = self.build_with(rows)
        entries = result["free_and_solvable"]
        self.assertEqual(len(entries), 10)
        self.assertTrue(all(v <= 2 for v in Counter(
            c["repository"] for c in entries).values()))
        for card in entries:
            self.assertTrue(card["issue_url"].startswith("https://github.com/"))
            self.assertIsInstance(card["age_days"], int)
            self.assertTrue(card["last_activity_at"])
            self.assertIn("no assignee", card["why_free"])
            self.assertIn("CPU", card["why_solvable"])
        section = d.markdown(result).split("## Free and solvable")[1].split("##")[0]
        self.assertIn(entries[0]["issue_url"], section)
        self.assertIn(" days, last activity ", section)
        self.assertIn("why free and solvable:", section)

    def test_request_budget_is_bounded(self):
        from opportunity_state import MAX_LINKED_PRS, MAX_TIMELINE_PAGES
        rows = [free_issue(repo, n, GOOD_TITLE, GOOD_BODY, comments=1)
                for repo in self.REPOS for n in (1, 2, 3)]
        comments = {(repo, n): [{"user": {"login": "c"}, "body": "Thanks",
                                 "html_url": f"https://github.com/{repo}/issues/{n}#c1"}]
                    for repo in self.REPOS for n in (1, 2, 3)}
        result = self.build_with(rows, comments=comments)
        self.assertEqual(result["errors"], [])
        per_repo_max = (1 + len(d.LABELLED_ISSUE_LABELS)
                        + 10 * (2 + MAX_TIMELINE_PAGES + MAX_LINKED_PRS))
        self.assertLessEqual(len(self.calls), len(self.REPOS) * per_repo_max)
        self.assertEqual(len([u for u in self.calls if "labels=" in u]),
                         len(self.REPOS) * len(d.LABELLED_ISSUE_LABELS))
        self.assertTrue(all(u.startswith("https://api.github.com/") for u in self.calls))

    def test_bot_stale_comment_excludes_as_stale_needs_reconfirmation(self):
        # Modelled on shap/shap#3918 read on 2026-12-24: the only recent event
        # is a github-actions[bot] stale comment; the last human comment is
        # from 2024-12. The report must not rank it as fresh.
        repo = self.REPOS[1]  # shap/shap
        row = free_issue(repo, 3918, GOOD_TITLE, GOOD_BODY,
                         created="2024-12-20T00:00:00Z",
                         updated="2026-12-24T09:05:37Z", comments=2)
        comments = [
            {"user": {"login": "collaborator"}, "author_association": "COLLABORATOR",
             "body": "Design thoughts: custom modules need a wrapper.",
             "created_at": "2024-12-23T00:00:00Z",
             "html_url": f"https://github.com/{repo}/issues/3918#issuecomment-1"},
            {"user": {"login": "github-actions[bot]", "type": "Bot"},
             "body": "This issue has been automatically marked as stale because "
                     "it has not had recent activity.",
             "created_at": "2026-12-24T09:05:37Z",
             "html_url": f"https://github.com/{repo}/issues/3918#issuecomment-2"},
        ]
        result = self.build_with(
            [row, free_issue(self.REPOS[4], 1, GOOD_TITLE, GOOD_BODY)],
            comments={(repo, 3918): comments})
        card = self.card(result, repo, 3918)
        self.assertEqual(card["state"]["status"], "new")
        self.assertEqual(card["solvability"]["status"], "excluded")
        self.assertIn("stale_needs_reconfirmation", card["solvability"]["reasons"])
        self.assertEqual(card["last_human_activity_at"], "2024-12-23T00:00:00Z")
        self.assertNotIn(card["issue_url"],
                         [c["issue_url"] for c in result["free_and_solvable"]])
        counts = result["solvability_counts"]
        self.assertIn("stale_needs_reconfirmation", counts["excluded_reasons"])
        section = d.markdown(result).split("## Solvable tasks")[1].split("##")[0]
        self.assertIn("stale_needs_reconfirmation", section)

    def test_human_reply_after_bot_stale_comment_is_prefiltered_before_selection(self):
        # Modelled on shap/shap#3918: a human reply after the bot stale comment
        # still clears the #1243 stale marking (last activity below is
        # unchanged), but the rule-based hold-up filters now run before ranking
        # and capping (#1304), and the hold-up stale rule flags the bot stale
        # comment itself — the same reason the post-selection re-read already
        # gave — so the issue is listed as pre-filtered instead of taking a
        # place on the list. Since #1315 its solvability status is 'not_free':
        # a dropped candidate must not keep a quotable status in all_reviewed.
        repo = self.REPOS[1]  # shap/shap
        row = free_issue(repo, 3918, GOOD_TITLE, GOOD_BODY,
                         created="2024-12-20T00:00:00Z",
                         updated="2026-12-25T00:00:00Z", comments=3)
        comments = [
            {"user": {"login": "collaborator"}, "author_association": "COLLABORATOR",
             "body": "Design thoughts: custom modules need a wrapper.",
             "created_at": "2024-12-23T00:00:00Z",
             "html_url": f"https://github.com/{repo}/issues/3918#issuecomment-1"},
            {"user": {"login": "github-actions[bot]", "type": "Bot"},
             "body": "This issue has been automatically marked as stale.",
             "created_at": "2026-12-24T09:05:37Z",
             "html_url": f"https://github.com/{repo}/issues/3918#issuecomment-2"},
            {"user": {"login": "maintainer"}, "author_association": "OWNER",
             "body": "Still wanted; thanks for the ping.",
             "created_at": "2026-12-25T00:00:00Z",
             "html_url": f"https://github.com/{repo}/issues/3918#issuecomment-3"},
        ]
        result = self.build_with(
            [row, free_issue(self.REPOS[4], 1, GOOD2_TITLE, GOOD2_BODY)],
            comments={(repo, 3918): comments})
        card = self.card(result, repo, 3918)
        self.assertEqual(card["state"]["status"], "new")
        self.assertEqual(card["solvability"]["status"], "not_free")
        self.assertNotIn("stale_needs_reconfirmation",
                         card["solvability"]["reasons"])
        self.assertEqual(card["last_human_activity_at"], "2026-12-25T00:00:00Z")
        self.assertNotIn(card["issue_url"],
                         [c["issue_url"] for c in result["free_and_solvable"]])
        prefiltered = next(c for c in result["prefiltered"]
                           if c["issue_number"] == 3918)
        self.assertIn("bot_stale_comment", prefiltered["holdup_reasons"])

    def test_no_bot_comments_behaves_as_before(self):
        repo = self.REPOS[0]
        row = free_issue(repo, 7, GOOD_TITLE, GOOD_BODY, comments=1)
        comment = {"user": {"login": "contributor"}, "body": "Thanks for the report.",
                   "created_at": "2026-12-22T00:00:00Z",
                   "html_url": f"https://github.com/{repo}/issues/7#issuecomment-1"}
        result = self.build_with(
            [row, free_issue(self.REPOS[4], 1, GOOD2_TITLE, GOOD2_BODY)],
            comments={(repo, 7): [comment]})
        card = self.card(result, repo, 7)
        self.assertEqual(card["state"]["status"], "new")
        self.assertEqual(card["solvability"]["status"], "solvable")
        self.assertNotIn("stale_needs_reconfirmation",
                         card["solvability"]["reasons"])
        entry = next(c for c in result["free_and_solvable"]
                     if c["issue_number"] == 7)
        # Human comment is the last activity; updated_at matches it here.
        self.assertEqual(entry["last_activity_at"], "2026-12-22T00:00:00Z")

    def test_last_human_activity_pure_function(self):
        issue = {"created_at": "2024-12-20T00:00:00Z",
                 "updated_at": "2026-12-24T09:05:37Z", "labels": []}
        # Bot comment is latest: human timestamp wins, stale marked.
        ts, stale = d.last_human_activity(issue, [
            {"user": {"login": "human"}, "created_at": "2024-12-23T00:00:00Z",
             "body": "thoughts"},
            {"user": {"login": "github-actions[bot]"},
             "created_at": "2026-12-24T09:05:37Z", "body": "marked as stale"},
        ])
        self.assertEqual(ts, "2024-12-23T00:00:00Z")
        self.assertTrue(stale)
        # Human reply after the bot comment: not stale.
        ts, stale = d.last_human_activity(issue, [
            {"user": {"login": "github-actions[bot]"},
             "created_at": "2026-12-24T09:05:37Z", "body": "marked as stale"},
            {"user": {"login": "human"}, "created_at": "2026-12-25T00:00:00Z",
             "body": "still wanted"},
        ])
        self.assertEqual(ts, "2026-12-25T00:00:00Z")
        self.assertFalse(stale)
        # No comments at all: updated_at counts, not stale.
        ts, stale = d.last_human_activity(issue, [])
        self.assertEqual(ts, "2026-12-24T09:05:37Z")
        self.assertFalse(stale)
        # Bot detected by type, not only by [bot] login suffix.
        ts, stale = d.last_human_activity(issue, [
            {"user": {"login": "actions", "type": "Bot"},
             "created_at": "2026-12-24T09:05:37Z", "body": "stale"},
        ])
        self.assertEqual(ts, "2024-12-20T00:00:00Z")
        self.assertTrue(stale)

    def test_closed_pr_outcomes_tell_merged_rejected_abandoned_apart(self):
        # #1388: only an all-abandoned set of closed PRs stops dropping the
        # issue; outcomes are stored on the record; the comment budget is per run.
        repo, other = self.REPOS[0], self.REPOS[1]

        def cross(repo, pr, comments=1):
            return {"event": "cross-referenced", "source": {"issue": {
                "number": pr, "state": "closed", "comments": comments,
                "user": {"login": "dev"},
                "pull_request": {"url": f"https://api.github.com/repos/{repo}/pulls/{pr}",
                                 "merged_at": None}}}}

        def pull(repo, pr):
            return {"html_url": f"https://github.com/{repo}/pull/{pr}", "state": "closed",
                    "merged_at": None, "user": {"login": "dev"},
                    "created_at": "2026-12-01T00:00:00Z"}

        def comment(repo, pr, body, login, association="NONE"):
            return {"user": {"login": login}, "author_association": association, "body": body,
                    "html_url": f"https://github.com/{repo}/issues/{pr}#issuecomment-1"}

        recent = [free_issue(repo, n, GOOD_TITLE, GOOD_BODY, labels=("bug",)) for n in (1, 2)]
        recent.append(free_issue(other, 1, GOOD_TITLE, GOOD_BODY, labels=("bug",)))
        timelines = {(repo, 1): [cross(repo, 7)], (repo, 2): [cross(repo, 8)],
                     (other, 1): [cross(other, 9)]}
        pulls = {(repo, 7): pull(repo, 7), (repo, 8): pull(repo, 8), (other, 9): pull(other, 9)}
        comments = {
            (repo, 7): [comment(repo, 7, "I don't have time to finish this, closing the PR.", "dev")],
            (repo, 8): [comment(repo, 8, "We won't merge this approach.", "lead", "OWNER")],
            (other, 9): [comment(other, 9, "Any update on this?", "someone")],
        }
        result = self.build_with(recent, comments=comments, timelines=timelines, pulls=pulls)
        drop = "closed_cross_referenced_pr_not_proof_of_fix"
        abandoned = self.card(result, repo, 1)
        self.assertEqual((abandoned["state"]["status"], abandoned["state"]["reason"]),
                         ("new", "closed_cross_referenced_prs_abandoned"))
        outcome = abandoned["closed_pr_outcomes"][0]
        self.assertEqual(outcome["outcome"], "abandoned")
        self.assertIn("I don't have time", outcome["quote"])
        self.assertNotIn("event", abandoned["related_prs"][0])  # stored shape unchanged
        rejected = self.card(result, repo, 2)
        self.assertEqual(rejected["state"]["reason"], drop)
        self.assertEqual(rejected["closed_pr_outcomes"][0]["outcome"], "rejected")
        unknown = self.card(result, other, 1)
        self.assertEqual(unknown["state"]["reason"], drop)
        self.assertEqual(unknown["closed_pr_outcomes"][0]["outcome"], "unknown")
        fetched = [u for u in self.calls if u.endswith("comments?per_page=100&page=1")]
        self.assertEqual(len(fetched), 3)  # one comment request per unmerged closed PR
        # the run budget leaves later PRs unknown
        recent = [free_issue(repo, n, GOOD_TITLE, GOOD_BODY, labels=("bug",)) for n in (1, 2)]
        timelines = {(repo, n): [cross(repo, 10 + n)] for n in (1, 2)}
        pulls = {(repo, 10 + n): pull(repo, 10 + n) for n in (1, 2)}
        comments = {(repo, 10 + n): [comment(repo, 10 + n, "I don't have time, closing this.", "dev")]
                    for n in (1, 2)}
        original = d.MAX_CLOSED_PR_OUTCOME_CHECKS
        d.MAX_CLOSED_PR_OUTCOME_CHECKS = 1
        try:
            before = len(self.calls)
            result = self.build_with(recent, comments=comments, timelines=timelines, pulls=pulls)
        finally:
            d.MAX_CLOSED_PR_OUTCOME_CHECKS = original
        self.assertEqual(self.card(result, repo, 1)["state"]["reason"],
                         "closed_cross_referenced_prs_abandoned")
        second = self.card(result, repo, 2)
        self.assertEqual(second["state"]["reason"], drop)
        self.assertEqual(second["closed_pr_outcomes"][0]["reason"], "over_limit")
        fetched = [u for u in self.calls[before:] if "comments?per_page=100" in u]
        self.assertEqual(len(fetched), 1)


def file_row(repo, path, text):
    """Fixture row usable both as a contents listing entry and as a file body."""
    return {"name": path.rsplit("/", 1)[-1], "path": path, "type": "file",
            "encoding": "base64", "html_url": f"https://github.com/{repo}/blob/main/{path}",
            "content": base64.b64encode(text.encode()).decode()}


def dir_row(path):
    return {"name": path.rsplit("/", 1)[-1], "path": path, "type": "dir"}


def project_responses(repo, *, meta=None, root=(), dotgithub=None, workflows=None,
                      files=None):
    base = f"https://api.github.com/repos/{repo}"
    responses = {base: meta or {"license": {"spdx_id": "Apache-2.0", "name": "Apache 2.0"},
                                "language": "Python", "archived": False,
                                "pushed_at": "2026-12-20T00:00:00Z"},
                 base + "/contents": list(root)}
    if dotgithub is not None:
        responses[base + "/contents/.github"] = list(dotgithub)
    if workflows is not None:
        responses[base + "/contents/.github/workflows"] = list(workflows)
    for path, text in (files or {}).items():
        responses[f"{base}/contents/{path}"] = file_row(repo, path, text)
    return responses


def full_project(repo, contributing="Thanks for contributing. Please run the tests.",
                 readme="# Project\n\nA small European AI project.\n"):
    return project_responses(
        repo, root=[dir_row("tests"), dir_row(".github"),
                    file_row(repo, "CONTRIBUTING.md", contributing),
                    file_row(repo, "README.md", readme)],
        dotgithub=[dir_row("workflows")],
        workflows=[file_row(repo, ".github/workflows/ci.yml", "pytest\n")],
        files={".github/workflows/ci.yml": "python -m pytest tests/\n",
               "CONTRIBUTING.md": contributing, "README.md": readme})


def run_facts(responses, repos):
    """Run add_project_facts against fixtures; return (result, requested URLs)."""
    result = {"free_and_solvable": [{"repository": r} for r in repos],
              "solvable": [], "new_top5": [], "errors": [], "limitations": []}
    calls = []

    def fetch(url):
        calls.append(url)
        if url not in responses:
            raise ValueError(f"No fixture for {url}")
        value = responses[url]
        if isinstance(value, Exception):
            raise value
        return copy.deepcopy(value)
    d.add_project_facts(result, fetch)
    return result, calls


class ProjectFactsTests(unittest.TestCase):
    """Fixtures for the per-project contribution facts: license, language,
    archived, last push, tests, CI and test tool, CONTRIBUTING, CLA/DCO and
    the literal AI-contribution passage."""

    REPO_A = "openaire/iis"
    REPO_B = "kyutai-labs/moshi"

    def test_full_project(self):
        result, calls = run_facts(full_project(self.REPO_A), [self.REPO_A])
        self.assertEqual(result["errors"], [])
        facts = result["project_facts"][0]
        self.assertEqual((facts["license"], facts["language"], facts["archived"],
                          facts["last_push_at"]),
                         ("Apache-2.0", "Python", False, "2026-12-20T00:00:00Z"))
        self.assertEqual((facts["tests"], facts["ci"], facts["test_tool"]),
                         ("present", "present", "pytest"))
        self.assertEqual(facts["contributing"], "present")
        self.assertEqual(facts["contributing_url"],
                         f"https://github.com/{self.REPO_A}/blob/main/CONTRIBUTING.md")
        self.assertEqual((facts["cla_or_dco"], facts["ai_contributions"]),
                         ("not_stated", "not_stated"))
        self.assertIsNone(facts["ai_passage"])
        self.assertTrue(all(u.startswith("https://api.github.com/repos/") for u in calls))

    def test_no_license(self):
        responses = full_project(self.REPO_A)
        responses[f"https://api.github.com/repos/{self.REPO_A}"] = {
            "license": None, "language": None, "archived": False,
            "pushed_at": "2026-12-20T00:00:00Z"}
        facts = run_facts(responses, [self.REPO_A])[0]["project_facts"][0]
        self.assertEqual((facts["license"], facts["language"]), ("none", "none"))

    def test_archived(self):
        responses = full_project(self.REPO_A)
        responses[f"https://api.github.com/repos/{self.REPO_A}"] = {
            "license": {"spdx_id": "MIT", "name": "MIT"}, "language": "Python",
            "archived": True, "pushed_at": "2024-01-01T00:00:00Z"}
        facts = run_facts(responses, [self.REPO_A])[0]["project_facts"][0]
        self.assertIs(facts["archived"], True)
        self.assertEqual(facts["last_push_at"], "2024-01-01T00:00:00Z")

    def test_ai_contributions_forbidden(self):
        text = "We do not accept AI-generated contributions. Submit original work.\n"
        facts = run_facts(full_project(self.REPO_A, contributing=text),
                          [self.REPO_A])[0]["project_facts"][0]
        self.assertEqual(facts["ai_contributions"], "not_allowed")
        self.assertIn("AI-generated", facts["ai_passage"])

    def test_ai_passage_without_prohibition_is_stated_never_allowed(self):
        text = "AI-assisted contributions are welcome if you disclose them.\n"
        facts = run_facts(full_project(self.REPO_A, contributing=text),
                          [self.REPO_A])[0]["project_facts"][0]
        self.assertEqual(facts["ai_contributions"], "stated")
        self.assertNotEqual(facts["ai_contributions"], "allowed")
        self.assertIn("AI-assisted", facts["ai_passage"])

    def test_project_without_ci_or_contributing(self):
        responses = project_responses(
            self.REPO_A, root=[file_row(self.REPO_A, "README.md", "# Project\n")],
            files={"README.md": "# Project\n"})
        result, _ = run_facts(responses, [self.REPO_A])
        facts = result["project_facts"][0]
        self.assertEqual([facts[k] for k in ("tests", "ci", "test_tool", "contributing",
                                             "cla_or_dco", "ai_contributions")],
                         ["absent", "absent", "none_named", "absent",
                          "not_stated", "not_stated"])
        self.assertEqual(result["errors"], [])

    def test_failed_request_marks_unknown_and_keeps_other_projects(self):
        responses = full_project(self.REPO_A)
        responses.update(full_project(self.REPO_B))
        base = f"https://api.github.com/repos/{self.REPO_A}"
        responses[base] = ValueError("boom")
        responses[base + "/contents"] = ValueError("boom")
        result, _ = run_facts(responses, [self.REPO_A, self.REPO_B])
        failed, ok = result["project_facts"]
        for key in ("license", "language", "archived", "last_push_at", "tests", "ci",
                    "test_tool", "contributing", "cla_or_dco", "ai_contributions"):
            self.assertEqual(failed[key], "unknown", key)
        self.assertEqual((ok["license"], ok["ai_contributions"]),
                         ("Apache-2.0", "not_stated"))
        self.assertEqual({e["stage"] for e in result["errors"]},
                         {"project_facts:repo", "project_facts:contents"})
        self.assertTrue(all(e["repository"] == self.REPO_A for e in result["errors"]))
        # A single failed file request leaves the other facts of that project intact.
        responses = full_project(self.REPO_A)
        responses[base + "/contents/CONTRIBUTING.md"] = ValueError("boom")
        result, _ = run_facts(responses, [self.REPO_A])
        facts = result["project_facts"][0]
        self.assertEqual((facts["license"], facts["tests"], facts["contributing"]),
                         ("Apache-2.0", "present", "unknown"))
        self.assertEqual((facts["cla_or_dco"], facts["ai_contributions"]),
                         ("unknown", "unknown"))
        self.assertEqual([e["stage"] for e in result["errors"]],
                         ["project_facts:contributing"])

    def test_request_budget_is_bounded(self):
        repos = [f"org{i}/project{i}" for i in range(7)]
        responses = {}
        for repo in repos:
            responses.update(full_project(repo))
        result, calls = run_facts(responses, repos)
        self.assertEqual([f["repository"] for f in result["project_facts"]],
                         repos[:d.MAX_FACT_PROJECTS])
        # meta, root, .github, workflows, at most two CI files, CONTRIBUTING, README
        self.assertLessEqual(len(calls), d.MAX_FACT_PROJECTS * 8)
        self.assertTrue(all(u.startswith("https://api.github.com/repos/") for u in calls))

    def test_facts_attach_to_discovery_report(self):
        gh = GitHubFixture()
        responses = {}
        for repo in ("openaire/iis", "OpenEuroLLM/oellm-eval", "kyutai-labs/moshi"):
            responses.update(full_project(repo))

        def fetch(url):
            path = urlparse(url).path
            if "/contents" in path or re.fullmatch(r"/repos/[^/]+/[^/]+", path):
                if url not in responses:
                    raise ValueError(f"No fixture for {url}")
                return copy.deepcopy(responses[url])
            return gh(url)

        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        result = d.build(registry(), fetch, feedback_path=Path(directory.name) / "log",
                         now=dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc))
        d.add_project_facts(result, fetch)
        repos = [f["repository"] for f in result["project_facts"]]
        self.assertTrue(repos)
        self.assertLessEqual(len(repos), d.MAX_FACT_PROJECTS)
        self.assertEqual(result["errors"], [])
        text = d.markdown(result)
        self.assertIn("## Project contribution facts", text)
        self.assertIn("test tool: pytest", text)
        self.assertIn("AI-generated contributions: not_stated", text)


class DropDormantSourcesTests(unittest.TestCase):
    """The weekly check drops repositories without a merged PR in 12 months."""

    NOW = dt.datetime(2026, 12, 24, tzinfo=dt.timezone.utc)
    CONFIG = {"schema": 1, "actor": "tire0011", "repositories": [
        {"repo": "org/active", "area": "test", "region": "EU"},
        {"repo": "org/dormant", "area": "test", "region": "EU"}]}

    def test_recent_merge_keeps_and_dormant_is_dropped(self):
        def fetch(url):
            repo = url.split("/repos/")[1].split("/pulls")[0]
            if repo == "org/active":
                return [{"merged_at": "2026-12-01T00:00:00Z"}, {"merged_at": None}]
            return [{"merged_at": None}, {"merged_at": "2025-06-01T00:00:00Z"}]
        kept, dropped, errors = d.drop_dormant_sources(self.CONFIG, fetch, now=self.NOW)
        self.assertEqual([s["repo"] for s in kept], ["org/active"])
        self.assertEqual(errors, [])
        self.assertEqual(dropped, [{"repository": "org/dormant",
                                    "reason": "no_merged_pull_request_within_12_months",
                                    "checked_on": "2026-12-24"}])

    def test_edge_merge_and_failed_checks_keep_repositories(self):
        # A merge exactly at the 12-month edge counts as active.
        kept, dropped, _ = d.drop_dormant_sources(
            self.CONFIG, lambda url: [{"merged_at": "2025-12-24T00:00:00Z"}], now=self.NOW)
        self.assertEqual((len(kept), dropped), (2, []))
        # A failed or invalid check keeps the repository and reports an error,
        # so a transient failure never silently reduces coverage.
        import urllib.error

        def failing(url):
            raise urllib.error.URLError("offline")
        for fetch in (failing, lambda url: {"message": "Not Found"}):
            kept, dropped, errors = d.drop_dormant_sources(self.CONFIG, fetch, now=self.NOW)
            self.assertEqual((len(kept), dropped), (2, []))
            self.assertEqual([e["stage"] for e in errors], ["activity_check"] * 2)
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            d.drop_dormant_sources(self.CONFIG, lambda url: [],
                                   now=dt.datetime(2026, 12, 24))


class ProjectRulesTests(unittest.TestCase):
    """Registry contribution rules are shown next to free-and-solvable entries."""

    NOW = dt.datetime(2026, 12, 24, tzinfo=dt.timezone.utc)
    RULES = {
        "maintainer_agreement_before_pr": {
            "required": True,
            "quote": "PRs that are opened without prior agreement with the maintainers will be closed.",
            "source_url": "https://github.com/skrub-data/skrub/blob/HEAD/CONTRIBUTING.rst"},
        "ai_disclosure_or_human_written_texts": {
            "required": None, "quote": None,
            "source_url": "https://github.com/skrub-data/skrub/blob/HEAD/CONTRIBUTING.rst"}}

    def record(self):
        return {"repository": "skrub-data/skrub", "area": "test", "issue_number": 1,
                "issue_url": "https://github.com/skrub-data/skrub/issues/1", "title": "t",
                "created_at": "2026-12-01T00:00:00Z", "updated_at": "2026-12-20T00:00:00Z",
                "score": 1, "state": {"status": "new", "reason": "r"},
                "solvability": {"status": "solvable", "evidence": ["e"]}}

    def test_rules_attach_to_cards_only_when_stored(self):
        cards = d.pick_free_and_solvable([self.record()], now=self.NOW,
                                         project_rules={"skrub-data/skrub": self.RULES})
        self.assertEqual(cards[0]["project_rules"], self.RULES)
        cards = d.pick_free_and_solvable([self.record()], now=self.NOW)
        self.assertNotIn("project_rules", cards[0])

    def test_validate_rejects_incomplete_rules(self):
        config = {"schema": 1, "actor": "tire0011", "repositories": [
            {"repo": "a/b", "area": "t", "region": "EU",
             "contribution_rules": {"maintainer_agreement_before_pr": {}}},
            {"repo": "c/d", "area": "t", "region": "EU"}]}
        with self.assertRaisesRegex(ValueError, "Invalid contribution rules"):
            d.validate(config)


class HoldupTests(unittest.TestCase):
    """Hold-up re-read fixtures modelled on real issues read on 2026-12-24
    (shap/shap#3918, pgmpy/pgmpy#3767, mne-tools/mne-python#14780) and real comments
    read on 2026-12-26 (sktime/sktime#3787, deepset-ai/haystack#14467,
    QuTech-Delft/quantuminspire#556, kornia/kornia#7166); shortened copies."""

    NOW = dt.datetime(2026, 12, 26, 18, tzinfo=dt.timezone.utc)

    def entry(self, repo="shap/shap", number=3918, **kw):
        return {**{"repository": repo, "issue_number": number, "title": "t", "age_days": 30,
                   "issue_url": f"https://github.com/{repo}/issues/{number}", "why_free": "w",
                   "why_solvable": "s", "last_activity_at": "2026-12-20T00:00:00Z"}, **kw}

    def issue(self, repo="shap/shap", number=3918, **kw):
        return {**{"number": number, "state": "open", "title": "t", "assignees": [], "labels": [],
                   "comments": 0, "body": "Steps to reproduce and expected behavior are described.",
                   "html_url": f"https://github.com/{repo}/issues/{number}"}, **kw}

    def comment(self, body, login="user", association="NONE", url=None,
                created_at="2026-12-20T00:00:00Z"):
        return {"user": {"login": login}, "author_association": association, "body": body,
                "created_at": created_at, "html_url": url}

    def test_a_named_fixing_commit_means_done(self):
        # asreview/asreview#2563, read on 2026-12-28.
        for body, done in (("Fixed now in d3e863c", True),
                           ("Resolved with commit https://github.com/a/b/commit/d3e863c1f0", True),
                           ("Not fixed in d3e863c", False), ("I hope this is fixed in defaced copies", False),
                           ("This was fixed in the last release?", False)):
            _, reasons, _ = d.holdup(self.entry(), self.issue(), [self.comment(body)], [])
            self.assertEqual("fixed_in_comment" in reasons, done, body)

    def test_shap_3918_stale_bot_and_large_rework_fails(self):
        bot = self.comment("Automatically marked as stale: no recent activity.", login="github-actions[bot]")
        issue = self.issue(body="Large rework discussed; expected behavior follows the rework.")
        ok, reasons, _ = d.holdup(self.entry(), issue, [bot], [])
        self.assertEqual((ok, "bot_stale_comment" in reasons), (False, True))

    def test_pgmpy_3767_claim_fails(self):
        claim = self.comment("Asking it to be assigned. I already have a fix and a test ready.")
        ok, reasons, _ = d.holdup(self.entry(repo="pgmpy/pgmpy", number=3767),
                                  self.issue(repo="pgmpy/pgmpy", number=3767), [claim], [])
        self.assertEqual((ok, "work_claim" in reasons), (False, True))

    def test_assigned_issue_fails(self):
        ok, reasons, _ = d.holdup(self.entry(), self.issue(assignees=[{"login": "someone"}]), [], [])
        self.assertEqual((ok, "assigned" in reasons), (False, True))

    def test_cross_referenced_open_or_merged_pr_fails(self):
        def tl(state, merged):
            return [{"event": "cross-referenced", "source": {"issue": {"state": state,
                    "pull_request": {"merged_at": merged}}}}]
        for state, merged, code in (("open", None, "cross_referenced_open_pr"),
                                    ("closed", "2026-12-01T00:00:00Z", "cross_referenced_merged_pr")):
            with self.subTest(state=state):
                ok, reasons, _ = d.holdup(self.entry(), self.issue(), [], tl(state, merged))
                self.assertEqual((ok, code in reasons), (False, True))
        self.assertTrue(d.holdup(self.entry(), self.issue(), [], tl("closed", None))[0])

    def test_clean_issue_holds_up(self):
        # Modelled on mne-tools/mne-python#14780: no comments, no PR, clear expected result.
        self.assertEqual(d.holdup(self.entry(repo="mne-tools/mne-python", number=14780),
                                  self.issue(repo="mne-tools/mne-python", number=14780), [], []),
                         (True, [], []))

    def test_last_maintainer_comment_verdict_fails(self):
        for body, code in (("Closing as wontfix.", "maintainer_wontfix"),
                           ("This needs discussion first.", "maintainer_needs_discussion"),
                           ("Duplicate of #3917.", "maintainer_duplicate")):
            with self.subTest(body=body):
                c = [self.comment(body, login="maintainer", association="OWNER")]
                ok, reasons, _ = d.holdup(self.entry(), self.issue(), c, [])
                self.assertEqual((ok, code in reasons), (False, True))
        # The same words from a non-maintainer do not fail the entry.
        self.assertTrue(d.holdup(self.entry(), self.issue(), [self.comment("Closing as wontfix.")], [])[0])

    def test_maintainer_agreement_rule(self):
        rules = {"maintainer_agreement_before_pr": {"required": True},
                 "ai_disclosure_or_human_written_texts": {"required": None}}
        entry = self.entry(project_rules=rules)
        self.assertIn("maintainer_agreement_required", d.holdup(entry, self.issue(), [], [])[1])
        agreed = [self.comment("Looks good, please go ahead.", login="maintainer", association="MEMBER")]
        self.assertTrue(d.holdup(entry, self.issue(), agreed, [])[0])
        self.assertTrue(d.holdup(self.entry(), self.issue(), [], [])[0])  # no rule stored

    def test_sktime_3787_ai_comment_with_fix_offer_fails_with_both_reasons(self):
        # Real comment by chammiose on sktime/sktime#3787, 2026-12-26 (shortened): declares
        # itself LLM-generated, reproduces the bug on main, then offers a fix with a test.
        url = "https://github.com/sktime/sktime/issues/3787#issuecomment-8092104329"
        body = ("LLM generated content, by Claude Sonnet 5.6\n\n"
                "This still happens on main (`a1bf0ac`): `ColumnEnsembleTransformer` raises "
                "`TypeError` if the column selector is a callable. Should callables be "
                "supported? I have a small fix with a test ready if so.")
        comment = self.comment(body, login="chammiose", url=url,
                               created_at="2026-12-26T11:42:35Z")
        ok, reasons, evidence = d.holdup(
            self.entry(repo="sktime/sktime", number=3787),
            self.issue(repo="sktime/sktime", number=3787), [comment], [], now=self.NOW)
        self.assertFalse(ok)
        self.assertEqual(set(reasons), {"fix_offered_in_comment", "agent_activity_recent"})
        self.assertEqual(evidence, [url])

    def test_haystack_14467_ai_assisted_reproduction_fails_as_agent_activity(self):
        # Real comment by saditya93 on deepset-ai/haystack#14467, 2026-12-26 (shortened):
        # an AI-assisted baseline experiment that reproduced the reported cost.
        url = "https://github.com/deepset-ai/haystack/issues/14467#issuecomment-8085598283"
        body = ("Thanks for the detailed benchmark. An AI-assisted independent baseline "
                "experiment on official commit `604d296` reproduced the prefix-count cost. "
                "This confirms the baseline bottleneck only; we did not run the proposed "
                "optimization or measure its speedup.")
        comment = self.comment(body, login="saditya93", url=url,
                               created_at="2026-12-26T05:31:23Z")
        ok, reasons, evidence = d.holdup(
            self.entry(repo="deepset-ai/haystack", number=14467),
            self.issue(repo="deepset-ai/haystack", number=14467), [comment], [], now=self.NOW)
        self.assertEqual((ok, reasons, evidence), (False, ["agent_activity_recent"], [url]))

    def test_quantuminspire_556_ai_comment_only_counts_within_14_days(self):
        # Real comment by nachube on QuTech-Delft/quantuminspire#556, 2026-12-04 (shortened):
        # "produced by AI systems" and "The observation persists".
        url = "https://github.com/QuTech-Delft/quantuminspire/issues/556#issuecomment-7408523667"
        body = ("Follow-up with new data (41 jobs of 4096 shots on Tuna-17, 4 December 2026). "
                "Same caveat as before: experiments, analysis and text were produced by AI "
                "systems (Claude, by Anthropic; draft reviewed by Codex, by OpenAI) in a "
                "personal project.\n\n**1. The observation persists.** Three days later, q4 "
                "does not read 1 in 20.2 % of shots.")
        comment = self.comment(body, login="nachube", url=url,
                               created_at="2026-12-04T10:18:35Z")
        entry = self.entry(repo="QuTech-Delft/quantuminspire", number=556)
        issue = self.issue(repo="QuTech-Delft/quantuminspire", number=556)
        # Inside the 14-day window the AI-written reproduction marks the issue as taken.
        ok, reasons, evidence = d.holdup(
            entry, issue, [comment], [],
            now=dt.datetime(2026, 12, 10, tzinfo=dt.timezone.utc))
        self.assertEqual((ok, reasons, evidence), (False, ["agent_activity_recent"], [url]))
        # On 2026-12-26 the comment is 22 days old, outside the window: no reason.
        self.assertEqual(d.holdup(entry, issue, [comment], [], now=self.NOW), (True, [], []))

    def test_kornia_7166_maintainer_comment_does_not_trigger(self):
        # Real comments on kornia/kornia#7166, 2026-12-26 (shortened). The maintainer
        # reproduces the bug and discloses "Written by Codex ... on behalf of", and the
        # reporter discloses "ChatGPT assisted"; none of the narrow AI-declaration or
        # fix-offer phrases match, so the entry still holds up.
        maintainer_url = "https://github.com/kornia/kornia/issues/7166#issuecomment-8093812992"
        maintainer = self.comment(
            "@NIKHILSAI4, I reproduced the NaN and zero Hessians at identity on `d0a261095` "
            "with PyTorch 2.15. Before opening a PR, could you show a concrete optimization "
            "workflow that needs the second derivative at identity? Please keep the scope "
            "open until we have that evidence.\n\nWritten by Codex (gpt-6.3-astra) on "
            "behalf of @ducha-aiki",
            login="ducha-aiki", association="MEMBER", url=maintainer_url,
            created_at="2026-12-26T13:09:21Z")
        reporter_url = "https://github.com/kornia/kornia/issues/7166#issuecomment-8097218282"
        reporter = self.comment(
            "I tested a synthetic Newton-based rotation optimization workflow on upstream "
            "revision `d0a26109`. The alternative therefore works for this optimization "
            "example. I'll keep the scope open for now.\n\nChatGPT assisted with designing "
            "the experiment, and I ran it locally.",
            login="NIKHILSAI4", association="CONTRIBUTOR", url=reporter_url,
            created_at="2026-12-26T15:59:56Z")
        ok, reasons, evidence = d.holdup(
            self.entry(repo="kornia/kornia", number=7166),
            self.issue(repo="kornia/kornia", number=7166), [maintainer, reporter], [],
            now=self.NOW)
        self.assertEqual((ok, reasons, evidence), (True, [], []))

    def test_plain_human_still_happens_comment_does_not_trigger(self):
        # A human reproduction report with no offer and no AI declaration is not a claim.
        comment = self.comment(
            "Still happens on main for me too, same TypeError with a callable selector.",
            login="humanuser",
            url="https://github.com/sktime/sktime/issues/3787#issuecomment-1",
            created_at="2026-12-26T09:00:00Z")
        ok, reasons, evidence = d.holdup(
            self.entry(repo="sktime/sktime", number=3787),
            self.issue(repo="sktime/sktime", number=3787), [comment], [], now=self.NOW)
        self.assertEqual((ok, reasons, evidence), (True, [], []))

    def test_fix_offer_phrases_fail_with_comment_url(self):
        url = "https://github.com/sktime/sktime/issues/3787#issuecomment-9"
        for phrase in ("I have a fix for this.", "I have a small fix ready.",
                       "I prepared a fix and a test.", "a fix and test are ready",
                       "I am happy to open a PR tomorrow.", "happy to submit a PR",
                       "The patch is ready.", "patch ready for review",
                       "I can send a PR with the fix.", "I have a draft PR open.",
                       "I HAVE A FIX AND A TEST READY."):
            with self.subTest(phrase=phrase):
                comment = self.comment(phrase, url=url, created_at="2026-12-26T08:00:00Z")
                ok, reasons, evidence = d.holdup(self.entry(), self.issue(), [comment], [],
                                                now=self.NOW)
                self.assertFalse(ok)
                self.assertIn("fix_offered_in_comment", reasons)
                self.assertEqual(evidence, [url])
        # A question that is not an offer must not match.
        comment = self.comment("Has anyone found a fix for this?", url=url,
                               created_at="2026-12-26T08:00:00Z")
        self.assertEqual(d.holdup(self.entry(), self.issue(), [comment], [], now=self.NOW),
                         (True, [], []))

    def test_ai_comment_with_code_block_and_no_reproduction_words_fails(self):
        url = "https://github.com/sktime/sktime/issues/3787#issuecomment-10"
        body = ("LLM generated content, by Claude Sonnet 5.6\n\n"
                "```python\n"
                "from sktime.transformer import ColumnEnsembleTransformer\n"
                "```\n"
                "This script triggers the problem on main.")
        comment = self.comment(body, login="agent", url=url, created_at="2026-12-26T08:00:00Z")
        ok, reasons, evidence = d.holdup(self.entry(), self.issue(), [comment], [], now=self.NOW)
        self.assertEqual((ok, reasons, evidence), (False, ["agent_activity_recent"], [url]))

    def test_add_holdup_check_quotes_comment_link_for_new_reasons(self):
        url = "https://github.com/sktime/sktime/issues/3787#issuecomment-8092104329"
        body = ("LLM generated content, by Claude Sonnet 5.6\n\nThis still happens on main. "
                "I have a small fix with a test ready if so.")
        entry = self.entry(repo="sktime/sktime", number=3787)
        issue = self.issue(repo="sktime/sktime", number=3787, comments=1)
        comment = self.comment(body, login="chammiose", url=url,
                               created_at="2026-12-26T11:42:35Z")
        counts = dict.fromkeys(("new_assessed", "solvable", "selected", "excluded", "unclear"), 0) \
            | {"excluded_reasons": {}}
        result = {"sources": 1, "sampled_issues": 1, "fully_checked": 1, "actor": "t",
                  "solvable": [], "new_top5": [], "same_source_title_baseline_urls": [],
                  "state_counts": {}, "all_reviewed": [], "errors": [], "limitations": [],
                  "solvability_counts": counts, "free_and_solvable": [entry]}

        def fetch(u):
            if "/comments?" in u:
                return [copy.deepcopy(comment)]
            if "/timeline?" in u:
                return []
            return copy.deepcopy(issue)

        d.add_holdup_check(result, fetch, now=self.NOW)
        self.assertEqual(result["free_and_solvable"], [])
        failed = result["did_not_hold_up"][0]
        self.assertEqual(failed["holdup_reasons"],
                         ["fix_offered_in_comment", "agent_activity_recent"])
        self.assertEqual(failed["holdup_evidence"], [url])
        section = d.markdown(result).split("## Free and solvable")[1]
        self.assertIn("Did not hold up", section)
        self.assertIn(url, section)

    def test_add_holdup_check_moves_failures_and_reports_count(self):
        clean = self.entry(repo="mne-tools/mne-python", number=14780)
        claimed = self.entry(repo="pgmpy/pgmpy", number=3767)
        counts = dict.fromkeys(("new_assessed", "solvable", "selected", "excluded", "unclear"), 0) | {"excluded_reasons": {}}
        result = {"sources": 2, "sampled_issues": 2, "fully_checked": 2, "actor": "t", "solvable": [],
                  "new_top5": [], "same_source_title_baseline_urls": [], "state_counts": {},
                  "all_reviewed": [], "errors": [], "limitations": [], "solvability_counts": counts,
                  "free_and_solvable": [clean, claimed]}
        claim = [self.comment("I already have a fix and a test ready.", login="author")]
        tables = {("mne-tools/mne-python", 14780): (self.issue("mne-tools/mne-python", 14780), [], []),
                  ("pgmpy/pgmpy", 3767): (self.issue("pgmpy/pgmpy", 3767, comments=1), claim, [])}

        def fetch(url):
            parts = urlparse(url).path.split("/")
            issue, comments, timeline = tables[("/".join(parts[2:4]), int(parts[5]))]
            return copy.deepcopy(issue if len(parts) == 6 else comments if parts[6] == "comments" else timeline)

        d.add_holdup_check(result, fetch)
        self.assertEqual([c["issue_number"] for c in result["free_and_solvable"]], [14780])
        self.assertEqual([c["issue_number"] for c in result["did_not_hold_up"]], [3767])
        self.assertIn("work_claim", result["did_not_hold_up"][0]["holdup_reasons"])
        self.assertEqual((result["holdup"]["holding_up"], result["holdup"]["checked"]), (1, 2))
        self.assertEqual(result["errors"], [])
        section = d.markdown(result).split("## Free and solvable")[1]
        self.assertIn("Hold-up: 1 of 2", section)
        self.assertIn("Did not hold up", section)

    def test_unreadable_entry_is_listed_without_failing_the_run(self):
        result = {"free_and_solvable": [self.entry()], "errors": [], "limitations": []}

        def fetch(url):
            raise ValueError("offline")

        d.add_holdup_check(result, fetch)
        self.assertEqual(result["free_and_solvable"], [])
        self.assertEqual(result["did_not_hold_up"][0]["holdup_reasons"], ["unreadable_during_holdup_check"])
        self.assertEqual([e["stage"] for e in result["errors"]], ["holdup_check"])
        self.assertEqual(d.report_errors(result), [])  # listed under errors, but no exit code 2
        result["errors"].append({"repository": "o/r", "stage": "verify", "error": "ValueError"})
        self.assertEqual(len(d.report_errors(result)), 1)


class PreFilterSelectionTests(unittest.TestCase):
    """The rule-based hold-up filters run on every candidate before ranking and
    capping (#1304), so taken issues never use up a place on the list. Fixtures
    modelled on the 2026-12-27 run: shap/shap#3918 (stale label and bot stale
    comment), sktime/sktime#3787 (fix offered in a comment) and one clean issue;
    shortened synthetic copies, deterministic order, no network."""

    NOW = dt.datetime(2026, 12, 27, 9, tzinfo=dt.timezone.utc)
    REPOS = ("shap/shap", "sktime/sktime", "mne-tools/mne-python")
    TITLE = "Evaluation script crashes on CPU"
    RICH_BODY = (GOOD_BODY + " Error message: ValueError. Failing tests: test_eval.")
    CLEAN_BODY = ("Steps to reproduce: run eval.py on a laptop. It crashes with a "
                  "traceback. Expected behavior: the evaluation finishes.")

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.log = Path(directory.name) / "feedback.jsonl"
        self.calls = []

    def issue(self, repo, number, body, *, labels=(), comments=0,
              updated="2026-12-20T00:00:00Z"):
        return {"number": number, "state": "open", "title": self.TITLE, "body": body,
                "created_at": "2026-12-01T00:00:00Z", "updated_at": updated,
                "comments": comments, "assignees": [],
                "labels": [{"name": v} for v in labels],
                "user": {"login": "reporter"},
                "html_url": f"https://github.com/{repo}/issues/{number}"}

    def comment(self, repo, number, body, login, *, created="2026-12-26T08:00:00Z"):
        return {"user": {"login": login}, "author_association": "NONE", "body": body,
                "created_at": created,
                "html_url": f"https://github.com/{repo}/issues/{number}#issuecomment-1"}

    def build_with(self, issues, comments=()):
        config = {"schema": 1, "actor": "tire0011", "max_issues_per_repo": 10,
                  "candidate_checks_per_repo": 10, "max_new_suggestions": 5,
                  "repositories": [{"repo": r, "area": "test", "region": "EU"}
                                   for r in self.REPOS]}
        comments = dict(comments)

        def fetch(url):
            self.calls.append(url)
            path = urlparse(url).path.split("/")
            repo = "/".join(path[2:4])
            prefix = f"https://github.com/{repo}/"
            if path[4] == "issues" and len(path) == 5:
                return copy.deepcopy([i for i in issues
                                      if i["html_url"].startswith(prefix)])
            number = int(path[5])
            if len(path) == 6:
                return copy.deepcopy(next(i for i in issues if i["number"] == number
                                          and i["html_url"].startswith(prefix)))
            if path[6] == "comments":
                return copy.deepcopy(comments.get((repo, number), []))
            if path[6] == "timeline":
                return []
            raise ValueError(f"Unexpected URL: {url}")

        return d.build(config, fetch, feedback_path=self.log, now=self.NOW)

    def taken_fixtures(self):
        """shap#3918-like (stale label + bot stale comment, human reply after),
        sktime#3787-like (fix offered in a comment) and one clean issue; the two
        taken ones carry more literal evidence, so they rank first."""
        shap_bot = self.comment("shap/shap", 3918,
                                "This issue has been automatically marked as stale "
                                "because it has not had recent activity.",
                                "github-actions[bot]")
        shap_human = self.comment("shap/shap", 3918,
                                  "Still reproducible on main, any help welcome.",
                                  "helper", created="2026-12-26T10:00:00Z")
        sktime_offer = self.comment("sktime/sktime", 3787,
                                    "I have a small fix with a test ready if so.",
                                    "chammiose", created="2026-12-26T11:42:35Z")
        issues = [
            self.issue("shap/shap", 3918, self.RICH_BODY, labels=("stale",),
                       comments=2, updated="2026-12-26T10:00:00Z"),
            self.issue("sktime/sktime", 3787, self.RICH_BODY, comments=1,
                       updated="2026-12-26T11:42:35Z"),
            self.issue("mne-tools/mne-python", 14780, self.CLEAN_BODY),
        ]
        comments = {("shap/shap", 3918): [shap_bot, shap_human],
                    ("sktime/sktime", 3787): [sktime_offer]}
        return issues, comments, sktime_offer["html_url"]

    def test_cap_picks_survivors_not_taken_issues(self):
        issues, comments, offer_url = self.taken_fixtures()
        result = self.build_with(issues, comments)
        # All three are judged solvable by the text triage; since #1315 the two
        # taken ones carry status 'not_free' (a hold-up drop must not keep a
        # quotable status), so only the clean issue counts as solvable.
        self.assertEqual(result["solvability_counts"]["solvable"], 1)
        self.assertEqual(result["solvability_counts"]["not_free"], 2)
        # After the change: the pre-filter runs first, so the cap of 2 fills
        # from the survivors and the clean issue is selected.
        solvable, counts, _ = d.pick_solvable(result["all_reviewed"], limit=2)
        self.assertEqual([c["issue_number"] for c in solvable], [14780])
        self.assertEqual(counts["prefiltered"], 2)
        self.assertEqual(counts["prefiltered_reasons"],
                         {"stale": 1, "fix offered": 1})
        # Before the change (pre-filter reasons stripped and the quotable
        # status restored): the cap of 2 picked the two taken ones, which the
        # hold-up check then threw out.
        def old_behavior(card):
            card = {k: v for k, v in card.items() if not k.startswith("prefilter")}
            if (card.get("solvability") or {}).get("status") == "not_free":
                card["solvability"] = {**card["solvability"], "status": "solvable"}
            return card
        before, _, _ = d.pick_solvable([old_behavior(c) for c in result["all_reviewed"]], limit=2)
        self.assertEqual([c["issue_number"] for c in before], [3918, 3787])
        # The build-level lists draw only from survivors as well.
        self.assertEqual([c["issue_number"] for c in result["solvable"]], [14780])
        self.assertEqual([c["issue_number"] for c in result["free_and_solvable"]],
                         [14780])

    def test_taken_issues_are_listed_as_prefiltered_with_reasons(self):
        issues, comments, offer_url = self.taken_fixtures()
        result = self.build_with(issues, comments)
        prefiltered = result["prefiltered"]
        self.assertEqual([c["issue_number"] for c in prefiltered], [3918, 3787])
        shap, sktime = prefiltered
        self.assertEqual(shap["holdup_reasons"], ["stale_label", "bot_stale_comment"])
        self.assertEqual(sktime["holdup_reasons"], ["fix_offered_in_comment"])
        self.assertEqual(sktime["holdup_evidence"], [offer_url])
        text = d.markdown(result)
        self.assertIn("### Did not hold up", text)
        self.assertIn("Pre-filtered: 2 (stale: 1, fix offered: 1).", text)
        self.assertIn("pre-filtered before selection", text)
        self.assertIn("stale_label, bot_stale_comment", text)
        self.assertIn(offer_url, text)

    def test_order_is_deterministic_and_no_network_is_used(self):
        issues, comments, _ = self.taken_fixtures()
        first = self.build_with(issues, comments)
        second = self.build_with(issues, comments)
        for key in ("solvable", "free_and_solvable", "prefiltered"):
            self.assertEqual([c["issue_url"] for c in first[key]],
                             [c["issue_url"] for c in second[key]])
        again, _, _ = d.pick_solvable(first["all_reviewed"], limit=2)
        self.assertEqual([c["issue_url"] for c in again],
                         [c["issue_url"] for c in
                          d.pick_solvable(first["all_reviewed"], limit=2)[0]])
        self.assertTrue(self.calls)
        self.assertTrue(all(u.startswith("https://api.github.com/")
                            for u in self.calls))

    def test_unclear_survivors_queue_for_the_local_solvability_judge(self):
        issues = [
            self.issue("shap/shap", 101, UNCLEAR_BODY, labels=("help wanted",)),
            self.issue("sktime/sktime", 202, UNCLEAR_BODY),
            self.issue("mne-tools/mne-python", 303, UNCLEAR_BODY, comments=1),
        ]
        patch_ready = self.comment("mne-tools/mne-python", 303, "The patch is ready.",
                                   "contributor")
        result = self.build_with(issues, {("mne-tools/mne-python", 303): [patch_ready]})
        # All three stay 'new'; 101 and 202 stay 'unclear'. The patch-ready
        # comment is a fix offer the state check does not catch, so the
        # pre-filter drops 303, which since #1315 carries status 'not_free'.
        for number in (101, 202):
            card = next(c for c in result["all_reviewed"] if c["issue_number"] == number)
            self.assertEqual(card["state"]["status"], "new")
            self.assertEqual(card["solvability"]["status"], "unclear")
        dropped = next(c for c in result["all_reviewed"] if c["issue_number"] == 303)
        self.assertEqual(dropped["solvability"]["status"], "not_free")
        queue = result["solvability_judge_queue"]
        self.assertEqual([q["issue_number"] for q in queue], [101, 202])
        self.assertEqual(queue[0]["issue_url"],
                         "https://github.com/shap/shap/issues/101")
        prefiltered = next(c for c in result["prefiltered"] if c["issue_number"] == 303)
        self.assertEqual(prefiltered["holdup_reasons"], ["fix_offered_in_comment"])
        self.assertIn("queued for the local solvability judge, best ranked first: 2",
                      d.markdown(result))


class UnclearTriageTests(unittest.TestCase):
    """Triage of 'unclear' candidates (#1315); shortened texts of the seven cases
    from the 2026-12-27 report: quantuminspire#559/#556 (Tuna-9/Tuna-17 quantum
    backends), pocket-tts#447 ('TSS' feedback), CodeGraphContext#614 (agree
    first), darts#2489 (new issue), kornia#7134 (handed over), sktime#3787
    (hold-up drop). Synthetic copies, no network."""

    NOW = dt.datetime(2026, 12, 27, 9, tzinfo=dt.timezone.utc)
    REPOS = ("QuTech-Delft/quantuminspire", "kyutai-labs/pocket-tts",
             "CodeGraphContext/CodeGraphContext", "unit8co/darts", "kornia/kornia",
             "sktime/sktime", "mne-tools/mne-python", "Helsinki-NLP/OpusFilter")

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.log = Path(directory.name) / "feedback.jsonl"

    def issue(self, repo, number, title, body, *, labels=(), comments=0):
        return {"number": number, "state": "open", "title": title, "body": body,
                "created_at": "2026-12-01T00:00:00Z", "updated_at": "2026-12-20T00:00:00Z",
                "comments": comments, "assignees": [], "labels": [{"name": v} for v in labels],
                "user": {"login": "reporter"},
                "html_url": f"https://github.com/{repo}/issues/{number}"}

    def comment(self, repo, number, body, login, association="NONE"):
        return {"user": {"login": login}, "author_association": association, "body": body,
                "created_at": "2026-12-26T08:00:00Z",
                "html_url": f"https://github.com/{repo}/issues/{number}#issuecomment-1"}

    def triage_cases(self):
        """The six text cases: (issue, comments, expected reason, quote substring)."""
        qi, cg, kornia = ("QuTech-Delft/quantuminspire",
                          "CodeGraphContext/CodeGraphContext", "kornia/kornia")
        return [
            (self.issue(qi, 559, "Measurements on the Tuna-9 quantum backend",
                        "We ran measurements on the Tuna-9 quantum backend (41 jobs of "
                        "4096 shots). The observation persists across three days."),
             [], "needs_hardware", "Tuna-9"),
            (self.issue(qi, 556, "Follow-up measurements on the Tuna-17 quantum backend",
                        "41 jobs of 4096 shots on the Tuna-17 quantum backend, "
                        "4 December 2026. The observation persists."),
             [], "needs_hardware", "Tuna-17"),
            (self.issue("kyutai-labs/pocket-tts", 447, "TSS",
                        "Feedback on Pocket TTS voice cloning quality. Hello Kyutai team, "
                        "I have been testing Pocket TTS with several voice samples and the "
                        "generated voices sound considerably different from the original "
                        "recordings. Thank you for your work on Pocket TTS."),
             [], "feedback_only", "Feedback"),
            (self.issue(cg, 614, "Add a memory graph endpoint",
                        "Add an endpoint that returns the memory graph of a repository. "
                        "The current API only exposes commit lists and branches.", comments=1),
             [self.comment(cg, 614, "Agree endpoint identity and the response shape "
                                    "before adding anything new.", "maintainer", "MEMBER")],
             "maintainer_redirected", "Agree endpoint identity"),
            (self.issue("unit8co/darts", 2489, "Window parameter for fit",
                        "The fit method should accept a window parameter for the hierarchy. "
                        "Currently only the predict path uses it, which limits the API.",
                        comments=1),
             [self.comment("unit8co/darts", 2489, "Could you open a new issue for this "
                                                  "instead?", "maintainer", "OWNER")],
             "maintainer_redirected", "open a new issue"),
            (self.issue(kornia, 7134, "Rotation conversion loses precision",
                        "The rotation conversion loses precision for large angles. A "
                        "normalized quaternion path would avoid the drift.", comments=2),
             [self.comment(kornia, 7134, "Before opening a PR, could you show evidence "
                                          "that the fix helps?", "maintainer", "MEMBER"),
              self.comment(kornia, 7134, "Feel free to take it over, @alice — I won't have "
                                         "time this month.", "bob", "CONTRIBUTOR")],
             "handed_over", "Feel free to take it over"),
        ]

    def test_pure_triage_reasons(self):
        for issue, comments, reason, quote in self.triage_cases():
            with self.subTest(issue=issue["html_url"]):
                result = d.triage_unclear(issue, comments)
                self.assertEqual(result["reason"], reason)
                self.assertIn(quote, result["quote"])

    def test_no_reason_for_clean_or_non_maintainer_text(self):
        repo = "mne-tools/mne-python"
        issue = self.issue(repo, 14780, "Improve the documentation",
                           "The documentation pages are hard to navigate for new "
                           "contributors. It would be good to reorganize the sections.")
        self.assertIsNone(d.triage_unclear(issue, []))
        for comment in (self.comment(repo, 14780, "Could you open a new issue for this?",
                                     "user", "NONE"),          # not a maintainer
                        self.comment(repo, 14780, "I'm going to step back from this.",
                                     "bob", "CONTRIBUTOR")):   # no @-mention
            self.assertIsNone(d.triage_unclear(issue, [comment]))
        coded = self.issue(repo, 14781, "TSS", "Feedback on the API:\n```\nprint(run(x))\n```")
        self.assertIsNone(d.triage_unclear(coded, []))          # code block present
        # A step-back remark addressed to another user is a handover.
        stepback = self.comment(repo, 14780, "I'm going to step back; @alice can take it "
                                             "from here.", "bob", "CONTRIBUTOR")
        result = d.triage_unclear(issue, [stepback])
        self.assertEqual(result["reason"], "handed_over")
        self.assertIn("step back", result["quote"])

    def test_fixed_awaiting_release_needs_both_statements(self):
        # #1408, modelled on kyutai-labs/pocket-tts#507 read on 2026-12-31.
        repo = "kyutai-labs/pocket-tts"
        fixed = "4.0.2 has the fix (#474), but it is not on PyPI."
        issue = self.issue(repo, 507, "4.0.2 is not on PyPI", fixed)
        result = d.triage_unclear(issue, [])
        self.assertEqual(result["reason"], "fixed_awaiting_release")
        self.assertEqual(result["quote"], "not on PyPI")
        # a named fix alone, or an unpublished version alone, is not enough
        self.assertIsNone(d.triage_unclear(
            self.issue(repo, 508, "Fixed in 4.0.2", "The crash is fixed in 4.0.2."), []))
        self.assertIsNone(d.triage_unclear(
            self.issue(repo, 509, "Release pending", "The release is not on PyPI yet."), []))
        # both statements may sit in one maintainer comment instead
        comment = self.comment(repo, 507, "Fixed by #474, but 4.0.2 is not yet released.",
                               "maintainer", "MEMBER")
        plain = self.issue(repo, 507, "Install fails", "pip install fails with an error.")
        result = d.triage_unclear(plain, [comment])
        self.assertEqual(result["reason"], "fixed_awaiting_release")
        # a non-maintainer comment saying the same does not count
        other = self.comment(repo, 507, "Fixed by #474, but 4.0.2 is not yet released.",
                             "user", "NONE")
        self.assertIsNone(d.triage_unclear(plain, [other]))

    def build_with(self, issues, comments=()):
        config = {"schema": 1, "actor": "tire0011", "max_issues_per_repo": 10,
                  "candidate_checks_per_repo": 10, "max_new_suggestions": 5,
                  "repositories": [{"repo": r, "area": "test", "region": "EU"}
                                   for r in self.REPOS]}
        comments = dict(comments)

        def fetch(url):
            path = urlparse(url).path.split("/")
            repo = "/".join(path[2:4])
            if path[4] == "issues" and len(path) == 5:
                return copy.deepcopy([i for i in issues
                                      if i["html_url"].startswith(f"https://github.com/{repo}/")])
            number = int(path[5])
            if len(path) == 6:
                return copy.deepcopy(next(i for i in issues if i["number"] == number
                                          and f"/{repo}/" in i["html_url"]))
            if path[6] == "comments":
                return copy.deepcopy(comments.get((repo, number), []))
            if path[6] == "timeline":
                return []
            raise ValueError(f"Unexpected URL: {url}")

        return d.build(config, fetch, feedback_path=self.log, now=self.NOW)

    def test_build_triages_the_seven_cases(self):
        cases = self.triage_cases()
        issues = [c[0] for c in cases] + [
            self.issue("sktime/sktime", 3787, "Evaluation script crashes on CPU",
                       "Steps to reproduce: run eval.py on a laptop. It crashes with a "
                       "traceback. Expected behavior: the evaluation finishes.", comments=1),
            self.issue("mne-tools/mne-python", 14780, "Improve the documentation structure",
                       UNCLEAR_BODY, labels=("help wanted",)),
            self.issue("Helsinki-NLP/OpusFilter", 12, "Eval output comparison",
                       "```\nprint(run(eval_set))\n```\nExpected behavior: the output "
                       "matches the stored fixture file for the small eval set."),
        ]
        comments = {("sktime/sktime", 3787): [self.comment(
            "sktime/sktime", 3787, "I have a small fix with a test ready if so.", "chammiose")]}
        for issue, cs, _, _ in cases:
            if cs:
                repo = "/".join(issue["html_url"].split("/")[3:5])
                comments[(repo, issue["number"])] = cs
        result = self.build_with(issues, comments)
        status = {c["issue_number"]: (c.get("solvability") or {}).get("status")
                  for c in result["all_reviewed"]}
        for number in (559, 556, 447, 614, 2489, 7134):
            self.assertEqual(status[number], "not_solvable")
        self.assertEqual(status[3787], "not_free")    # dropped by the hold-up check
        self.assertEqual((status[14780], status[12]), ("unclear", "unclear"))  # survivors
        triaged = {t["issue_number"]: t for t in result["unclear_triaged"]}
        self.assertEqual({n: t["reason"] for n, t in triaged.items()},
                         {c[0]["number"]: c[2] for c in cases})
        self.assertIn("Tuna-9", triaged[559]["quote"])
        self.assertIn("Feel free to take it over", triaged[7134]["quote"])
        for c in result["all_reviewed"]:  # no triaged or dropped candidate stays quotable
            if c["issue_number"] in triaged or c["issue_number"] == 3787:
                self.assertNotIn(status[c["issue_number"]], ("solvable", "unclear"))
        text = d.markdown(result)
        self.assertIn("Unclear triaged: 6 (needs_hardware: 2, feedback_only: 1, "
                      "maintainer_redirected: 2, handed_over: 1).", text)
        self.assertIn("not solvable (handed_over)", text)
        self.assertIn("Tuna-9 quantum backend", text)
        # Remaining unclear ordered: code block + expected result first (#12), then
        # the rest (#14780), although #14780 scores higher.
        order = [c["issue_number"] for c in result["all_reviewed"]
                 if (c.get("solvability") or {}).get("status") == "unclear"]
        self.assertEqual(order, [12, 14780])

    def test_order_unclear_entries_deals_one_per_project(self):
        def card(repo, number, status):
            return {"repository": repo, "issue_number": number, "issue_url":
                    f"https://github.com/{repo}/issues/{number}",
                    "solvability": {"status": status}}
        records = [card("org/a", 1, "unclear"), card("org/b", 1, "unclear"),
                   card("org/a", 2, "unclear"), card("org/b", 2, "unclear"),
                   card("org/c", 1, "solvable"), card("org/a", 3, "unclear")]
        groups = {c["issue_url"]: g for c, g in zip(records, (1, 0, 0, 1, 0, 0))
                  if c["solvability"]["status"] == "unclear"}
        ordered = d.order_unclear_entries(records, groups)
        self.assertEqual([(c["repository"], c["issue_number"]) for c in ordered],
                         [("org/b", 1), ("org/a", 2), ("org/a", 3), ("org/a", 1),
                          ("org/c", 1), ("org/b", 2)])

    def test_add_holdup_check_marks_dropped_entries_not_free(self):
        url = "https://github.com/sktime/sktime/issues/3787"
        entry = {"repository": "sktime/sktime", "issue_number": 3787, "issue_url": url,
                 "title": "t", "age_days": 30, "last_activity_at": "2026-12-20T00:00:00Z",
                 "why_free": "w", "why_solvable": "s"}
        record = {"repository": "sktime/sktime", "issue_number": 3787, "issue_url": url,
                  "title": "t", "area": "t", "score": 1,  # complete card for the #1345 refill
                  "state": {"status": "new", "reason": "r"},
                  "solvability": {"status": "solvable", "reasons": [], "evidence": []}}
        result = {"free_and_solvable": [entry], "all_reviewed": [record],
                  "errors": [], "limitations": []}
        issue = {"number": 3787, "state": "open", "title": "t", "assignees": [],
                 "labels": [], "comments": 1, "body": "b", "html_url": url}
        comment = self.comment("sktime/sktime", 3787,
                               "I have a small fix with a test ready if so.", "chammiose")

        def fetch(u):
            if "/comments?" in u:
                return [copy.deepcopy(comment)]
            return [] if "/timeline?" in u else copy.deepcopy(issue)

        d.add_holdup_check(result, fetch, now=self.NOW)
        self.assertEqual(result["free_and_solvable"], [])
        self.assertEqual(result["did_not_hold_up"][0]["holdup_reasons"],
                         ["fix_offered_in_comment"])
        self.assertEqual(record["solvability"]["status"], "not_free")
        self.assertEqual(result["solvable"], [])  # #1345: it left 'Solvable tasks' too


class UnclearTriageExtensionTests(unittest.TestCase):
    """#1329: the misses of the 2026-12-28 report as shortened real texts
    (synthetic, no network): quantuminspire#559 names Tuna-9 without the words
    'quantum backend', moshi#435 fails on Apple Silicon with mlx, CLIP_benchmark#152
    asks the team a question, JudgeArena#128 asks feedback on a design,
    guidelines#51's maintainer handles it themselves, vaex#2503 lacks only an
    expected result."""

    def triage(self, title, body, comments=()):
        return d.triage_unclear({"title": title, "body": body}, list(comments))

    def comment(self, body, association):
        return {"user": {"login": "maintainer"}, "author_association": association,
                "body": body, "created_at": "2026-12-26T08:00:00Z"}

    def test_named_device_without_quantum_backend_wording(self):
        # quantuminspire#559, shortened: 'Tuna-9' with run words, no 'quantum backend'.
        result = self.triage(
            "Tuna-9: Quantify RuntimeError on back-to-back repeated mid-circuit measure",
            "While characterizing mid-circuit measurement (MCM) backaction in raw cQASM 3.0 "
            "on live `Tuna-9` (86 completed jobs x 16,384 shots), we encountered a backend "
            "execution RuntimeError; consecutive measurements fail during Tuna-9 Quantify "
            "execution.")
        self.assertEqual(result["reason"], "needs_hardware")
        self.assertIn("Tuna-9", result["quote"])

    def test_digit_named_device_needs_quantum_context(self):
        # The same wording without quantum-computing vocabulary is not hardware.
        result = self.triage(
            "Tuna-9 results",
            "We ran measurements on the Tuna-9 backend (41 jobs of 4096 shots). "
            "The observation persists across three days.")
        self.assertIsNone(result)

    def test_apple_silicon_failure_reported_on_it(self):
        # moshi#435, shortened: the title reports the failure on Apple Silicon.
        result = self.triage(
            "moshika-mlx-q4 cannot be started as published on Apple Silicon: missing config.json",
            "Environment: macOS 15.6.1, Apple M2, 16 GB memory. Python 3.13.3, mlx and "
            "mlx-metal 0.26.5. The q4 weights take 5.0 GB on disk.")
        self.assertEqual(result["reason"], "needs_hardware")

    def test_plain_macos_environment_block_is_not_enough(self):
        result = self.triage(
            "Installer script fails",
            "Environment: macOS 15.6.1, Apple M2, 16 GB memory. Python 3.13.3, mlx 0.26.5.\n\n"
            "The setup script fails with a confusing message and exits early.")
        self.assertIsNone(result)

    def test_question_addressed_to_the_team(self):
        # CLIP_benchmark#152, shortened.
        result = self.triage(
            "CTMinfo",
            "Question to LAION team.\n\nScaling open datasets is powerful, but does it "
            "resolve ambiguity in data? What if the real step is eliminating ambiguity "
            "at the data level?")
        self.assertEqual(result["reason"], "question_or_design_discussion")
        self.assertIn("Question to LAION team", result["quote"])

    def test_question_reason_guards_traceback_and_repro_steps(self):
        body = "Question to LAION team.\n\nDoes scaling resolve ambiguity in data?"
        self.assertIsNone(self.triage("CTMinfo", body + "\n\nTraceback (most recent call last):"))
        self.assertIsNone(self.triage("CTMinfo", body + "\n\nSteps to reproduce: run the script."))

    def test_feedback_asked_on_a_design(self):
        # JudgeArena#128, shortened: design walkthrough with code blocks, no
        # traceback and no steps to reproduce.
        result = self.triage(
            "Cache design: content-addressed local SQLite store",
            "# Context\n\nI would like to walk through the current approach and get feedback.\n\n"
            "```text\n{store_root}/completions/{task}/{provider}/{model}/\n```")
        self.assertEqual(result["reason"], "question_or_design_discussion")
        self.assertIn("get feedback", result["quote"])

    def test_maintainer_handling_it_themselves(self):
        # guidelines#51, shortened: the MEMBER answer says 'we are now updating'.
        title = "Add DataCite new relationType values to the Related Identifier property"
        body = ("DataCite 4.6 includes relationType values that are not included in the "
                "controlled list of OpenAIRE's Related Identifier property.")
        handling = ("Thanks for the remark and the suggestion. We will consider as we "
                    "are now updating the guidelines ASAP.")
        result = self.triage(title, body, [self.comment(handling, "MEMBER")])
        self.assertEqual(result["reason"], "maintainer_redirected")
        self.assertIn("updating", result["quote"])
        # Not a maintainer, or considering without a doing word, does not count.
        self.assertIsNone(self.triage(title, body, [self.comment(handling, "NONE")]))
        self.assertIsNone(self.triage(title, body, [self.comment("We will consider it.", "MEMBER")]))

    def test_a_shown_python_crash_is_solvable_without_a_stated_result(self):
        story = "Loading any new dataset stops the program before screening can start, tested with csv, ris and xlsx files. "
        for crash in ("Traceback (most recent call last):\n  File \"x.py\", line 1",
                      "```\nValueError: invalid literal for int() with base 10\n```", "E   pkg.errors.LoadError: no index"):
            result = d.assess_solvability("Load fails", story + "\n" + crash)
            self.assertEqual((result["status"], d.missing_evidence("Load fails", story + "\n" + crash)), ("solvable", []), crash)
            self.assertIn("an error message", d.solvable_why(result))
        # asreview/asreview#2407: only a message in the browser; and a word is no crash.
        for text in ("Steps to reproduce: upload the file. It crashes with 'Whoops, something went wrong'.",
                     "An exception or a ValueError: rare, see reports."):
            self.assertEqual(d.assess_solvability("Import", story + text)["status"], "unclear", text)
        self.assertEqual(d.assess_solvability("Load", story + "\nIt needs a GPU.\nValueError: x")["status"], "excluded")

    def test_missing_evidence_uses_the_solvable_rules_own_checks(self):
        # vaex#2503, shortened: 'Expected: that ...' is not the literal pattern.
        self.assertEqual(d.missing_evidence(
            "a forked child process hangs forever",
            "Steps to reproduce: run the script. Expected: that a forked child does not "
            "hang silently."), ["expected_result"])
        self.assertEqual(d.missing_evidence("CTMinfo", "Does scaling resolve ambiguity?"),
                         ["reproduction", "error_message", "expected_result"])
        self.assertEqual(d.missing_evidence(
            "Crash on startup", "Traceback: ValueError. Expected behavior: exit code 0."), [])

    def build_issue(self, repo, number, title, body):
        return {"number": number, "state": "open", "title": title, "body": body,
                "created_at": "2026-12-01T00:00:00Z", "updated_at": "2026-12-20T00:00:00Z",
                "comments": 0, "assignees": [], "labels": [], "user": {"login": "reporter"},
                "html_url": f"https://github.com/{repo}/issues/{number}"}

    def test_build_records_missing_and_report_lists_nearly(self):
        issues = [
            self.build_issue("vaexio/vaex", 2503, "a forked child process hangs",
                             "Steps to reproduce: run the script with blake3 on large data. "
                             "Expected: that a forked child does not hang silently and the "
                             "parent waits for workers that answer."),
            self.build_issue("LAION-AI/CLIP_benchmark", 152, "Improve the documentation structure",
                             "The documentation pages are hard to navigate for new contributors "
                             "and the sections should be reorganized with a short overview page "
                             "near the top of the index."),
        ]
        config = {"schema": 1, "actor": "tire0011", "max_issues_per_repo": 10,
                  "candidate_checks_per_repo": 10, "max_new_suggestions": 5,
                  "repositories": [{"repo": r, "area": "test", "region": "EU"}
                                   for r in ("vaexio/vaex", "LAION-AI/CLIP_benchmark")]}

        def fetch(url):
            path = urlparse(url).path.split("/")
            repo = "/".join(path[2:4])
            if path[4] == "issues" and len(path) == 5:
                return copy.deepcopy([i for i in issues if f"/{repo}/" in i["html_url"]])
            if len(path) == 6:
                return copy.deepcopy(next(i for i in issues if f"/{repo}/" in i["html_url"]))
            return []

        with tempfile.TemporaryDirectory() as tmp:
            result = d.build(config, fetch, feedback_path=Path(tmp) / "feedback.jsonl",
                             now=dt.datetime(2026, 12, 28, tzinfo=dt.timezone.utc))
        solv = {c["issue_number"]: c["solvability"] for c in result["all_reviewed"]}
        self.assertEqual(solv[2503]["status"], "unclear")
        self.assertEqual(solv[2503]["missing"], ["expected_result"])
        self.assertEqual(solv[152]["missing"], ["reproduction", "error_message", "expected_result"])
        text = d.markdown(result)
        self.assertIn("Unclear because of: expected_result 2, error_message 1, reproduction 1.",
                      text)
        self.assertIn("Nearly solvable", text)
        self.assertEqual(text.count("— missing: "), 1)  # only the one-item candidate
        self.assertIn("https://github.com/vaexio/vaex/issues/2503", text)


class NoPatchTriageTests(unittest.TestCase):
    """#1354: five quoted issues whose own text shows there is no patch to
    write, as shortened real texts (synthetic, no network): clawmetry#6748 is a
    weekly digest, lightly#2085 aggregated scan totals, quantuminspire#556 says
    'not an SDK bug', pocket-tts#488 complains about a trained model's output,
    rai#752's MEMBER says there is only so much we can do. The controls keep no
    reason: rai#906, haystack#14518, a bug titled 'Weekly digest crashes on
    empty input', a scan finding that names one file and line, 'not sure if
    this is a bug', the same limited words from a non-maintainer,
    CodeGraphContext#2103 and lightly-train#1048."""

    def triage(self, title, body, comments=()):
        return d.triage_unclear({"title": title, "body": body}, list(comments))

    def comment(self, body, association):
        return {"user": {"login": "user"}, "author_association": association,
                "body": body, "created_at": "2026-12-26T08:00:00Z"}

    def test_status_report_digest_title(self):
        # clawmetry#6748, shortened: the title starts with the digest label and a date.
        result = self.triage(
            "Weekly digest -- 2026-11-30 (Little Clawbot branding ships)",
            "## Shipped\n\n- v0.12.949 shipped via #6725\n- 16 Dependabot dep-bumps merged")
        self.assertEqual(result["reason"], "status_report")
        self.assertIn("Weekly digest", result["quote"])

    def test_scan_report_aggregated_findings(self):
        # lightly#2085, shortened: scanner totals, no file and line named.
        result = self.triage(
            "[Security] Automated static analysis findings for lightly-ai/lightly",
            "We ran automated static analysis and share the aggregated results: "
            "CodeQL 24 open findings (9 critical / 15 high), Dependabot 0.")
        self.assertEqual(result["reason"], "scan_report")
        self.assertIn("static analysis", result["quote"])

    def test_author_says_no_bug(self):
        # quantuminspire#556, shortened: the author states it is not an SDK bug.
        result = self.triage(
            "Parity checks on q2 fail more often than each check alone",
            "This is a user observation about backend behaviour, not an SDK bug. "
            "We do not know the cause; this is an observation, not a diagnosis.")
        self.assertEqual(result["reason"], "author_says_no_bug")
        self.assertIn("not an SDK bug", result["quote"])

    def test_model_quality_output_complaint(self):
        # pocket-tts#488, shortened: a trained model mispronounces homographs.
        result = self.triage(
            "New models still struggle with homographs",
            "The new English models still usually fail the same homographs. "
            "Pocket will instead say \"going liv\".")
        self.assertEqual(result["reason"], "model_quality")
        self.assertIn("homographs", result["quote"])

    def test_maintainer_says_limited(self):
        # rai#752, shortened: the MEMBER answer limits what the project can do.
        title, body = "executors behind warning", "The warning appears with either executor."
        limited = "Unfortunately, there is only so much we can do using the ROS 2 Python API."
        result = self.triage(title, body, [self.comment(limited, "MEMBER")])
        self.assertEqual(result["reason"], "maintainer_says_limited")
        self.assertIn("only so much we can do", result["quote"])
        # The same words from other users do not count.
        for association in ("NONE", "CONTRIBUTOR"):
            with self.subTest(association=association):
                self.assertIsNone(self.triage(title, body, [self.comment(limited, association)]))

    def test_controls_keep_no_reason(self):
        # rai#906 and haystack#14518, shortened: workable bug reports.
        for title, body in (
                ("Nav2Toolkit drops configured ROS write restrictions",
                 "The toolkit constructs the mutating tool without forwarding the "
                 "permission fields.\n```\nNavigateToPoseTool(connector=self.connector)\n```\n"
                 "Expected behavior: a mutating tool should reject a forbidden action."),
                ("FallbackChatGenerator does not switch generators when a call fails",
                 "**Describe the bug**\nWhen the primary returned status=\"failed\", the "
                 "backup never got called.\n\n**Expected behavior**\nA failed generation "
                 "should trigger the next generator in the list.")):
            with self.subTest(title=title):
                self.assertIsNone(self.triage(title, body))
                self.assertIsNone(d.triage_comment_reasons({"title": title, "body": body}, []))
        # A bug whose title merely starts with a digest label, no date after it.
        self.assertIsNone(self.triage(
            "Weekly digest crashes on empty input",
            "Steps to reproduce: run the digest on an empty inbox. It crashes with a "
            "traceback. Expected behavior: the digest skips empty inputs."))
        # A scan finding that names one file and line is a patchable defect.
        self.assertIsNone(self.triage(
            "[Security] CodeQL finding in the loss module",
            "CodeQL flags one issue: src/lightly/loss.py:42 allows SQL injection. "
            "Aggregated totals: 1 finding."))
        # 'Not sure if this is a bug' is not the author saying there is no bug.
        self.assertIsNone(self.triage(
            "Connection drops intermittently",
            "Not sure if this is a bug in the SDK or my setup. The connection drops "
            "after an hour."))
        # CodeGraphContext#2103 and lightly-train#1048, shortened.
        self.assertIsNone(self.triage(
            "feat(mcp): expose background job cancellation through cancel_job tool",
            "## Problem statement\n\nThere is no MCP tool that calls cancel_job().\n"
            "## Proposed interface\n\n- job_id: required string."))
        self.assertIsNone(self.triage(
            "[BUG] Object detection: GT clipping changes mAP",
            "### Describe the Bug\n\n1. GT clipping changes object detection mAP.\n"
            "### Steps to Reproduce\n\n1. Compare val mAP before and after #1025."))


class PatchCheckableTests(unittest.TestCase):
    """#1331: patch-check value per project from the file list (no network)."""

    def test_statuses_from_file_lists(self):
        yes = ["pyproject.toml", "pkg/__init__.py", "pkg/mod.py", "tests/test_mod.py"]
        self.assertEqual(d.patch_checkable(yes, None), ("yes", ["tests/test_mod.py"]))
        for paths in (["setup.py", "src/pkg/__init__.py", "src/pkg/mod.py", "tests/test_a.py"],
                      ["pyproject.toml", "pkg/__init__.py", "pkg/mod.py", "pkg/test_mod.py"]):
            self.assertEqual(d.patch_checkable(paths, None)[0], "yes")  # src / in-package
        self.assertEqual(d.patch_checkable(["pyproject.toml", "pkg/mod.py"], None),
                         ("no_python_tests", []))
        self.assertEqual(d.patch_checkable(None, None), ("unknown", []))
        # vaex shape: root installable, source only in a nested installable folder
        vaex = ["setup.py", "packages/core/setup.py", "packages/core/pkg/__init__.py",
                "packages/core/pkg/mod.py", "tests/test_x.py"]
        self.assertEqual(d.patch_checkable(vaex, None),
                         ("tests_outside_package", ["tests/test_x.py"]))
        for paths, led in ((["pkg/__init__.py", "pkg/mod.py", "scripts/test_x.py"],
                            ["scripts/test_x.py"]),        # no installable folder above
                           (["pyproject.toml", "tests/test_x.py", "tests/conftest.py"],
                            ["tests/test_x.py"])):         # installable, but tests only
            self.assertEqual(d.patch_checkable(paths, None), ("tests_outside_package", led))
        paths = ["pyproject.toml", "pkg/__init__.py", "pkg/mod.py", "tests/test_m.py"]
        for spec in ('requires-python = ">=3.15"', 'requires-python = "==3.9.*"',
                     'requires-python = "<3.10"', 'requires-python = "~=3.15"'):
            with self.subTest(spec=spec):  # no version the patch check can run
                self.assertEqual(d.patch_checkable(paths, spec),
                                 ("python_version", ["pyproject.toml"]))
        for spec in ('requires-python = ">=3.9"', 'requires-python = "==3.12"', "garbage", None,
                     'requires-python = ">=3.13.2,<3.14"', 'requires-python = ">=3.14"',
                     'requires-python = "==3.11.*"', 'requires-python = "!=3.12.*"',
                     'requires-python = "~=3.13"', 'requires-python = ">=3.9,<3.12"'):
            with self.subTest(spec=spec):
                self.assertEqual(d.patch_checkable(paths, spec)[0], "yes")
        self.assertEqual(d.patch_checkable(["pyproject.toml"], 'requires-python = ">=3.15"'),
                         ("no_python_tests", []))  # no tests wins over the version

        tree = {"truncated": False, "tree": [{"path": p, "type": "blob"} for p in
                ("pyproject.toml", "pkg/__init__.py", "pkg/mod.py", "tests/test_m.py")]}

        def fetch(url):
            if "/git/trees/" in url:
                return copy.deepcopy(tree)
            if url.endswith("/contents/pyproject.toml"):
                return {"type": "file", "encoding": "base64", "content":
                        base64.b64encode(b'requires-python = ">=3.9"').decode()}
            raise ValueError(url)

        self.assertEqual(d.fetch_patch_check(fetch, "org/repo"),
                         {"status": "yes", "paths": ["tests/test_m.py"]})
        tree["truncated"] = True
        self.assertEqual(d.fetch_patch_check(fetch, "org/repo")["status"], "unknown")
        self.assertEqual(d.fetch_patch_check(lambda u: int("x"), "org/repo"),
                         {"status": "unknown", "paths": []})  # request failed

    def test_needs_system_runtime_from_ros_evidence(self):
        # Modelled on RobotecAI/rai, read on 2026-12-29 (src/rai_bringup/package.xml).
        yes = ["pyproject.toml", "pkg/__init__.py", "pkg/mod.py", "tests/test_mod.py"]
        self.assertEqual(d.patch_checkable(yes + ["src/rai_bringup/package.xml"], None),
                         ("needs_system_runtime", ["src/rai_bringup/package.xml"]))
        # evidence wins over the structural result; a bare ROS mention is not enough
        self.assertEqual(d.patch_checkable(yes, 'description = "Works with ROS"')[0], "yes")
        for text in ('dependencies = ["rclpy"]', "# Install ROS 2 first, see docs.ros.org"):
            status, led = d.patch_checkable(yes, text)
            self.assertEqual((status, bool(led)), ("needs_system_runtime", True), text)

    def test_nested_requires_python_per_folder(self):
        # #1408, modelled on taranis-ai/taranis-ai read on 2026-12-31: no root
        # pyproject.toml; src/worker requires >=3.15,<3.16, src/models allows 3.12
        # but has no tests, so only the folders with tests count.
        mono = ["src/worker/pyproject.toml", "src/worker/worker/__init__.py",
                "src/worker/worker/bot.py", "src/worker/tests/test_bot.py",
                "src/models/pyproject.toml", "src/models/models/__init__.py"]
        nested = {"src/worker": 'requires-python = ">=3.15,<3.16"',
                  "src/models": 'requires-python = ">=3.12,<3.15"'}
        self.assertEqual(d.patch_checkable(mono, None, nested),
                         ("python_version", ["src/worker/pyproject.toml"]))
        # folders differ: mixed, with the excluding folder's pyproject listed
        two = mono + ["src/api/pyproject.toml", "src/api/api/__init__.py",
                     "src/api/api/mod.py", "src/api/tests/test_mod.py"]
        nested2 = dict(nested, **{"src/api": 'requires-python = ">=3.12"'})
        self.assertEqual(d.patch_checkable(two, None, nested2),
                         ("mixed", ["src/worker/pyproject.toml"]))
        # the folder with the tests decides, not the root: root excludes 3.12 but
        # holds no tests, the nested test folder allows it
        root_excl = ["pyproject.toml", "src/pkg/pyproject.toml", "src/pkg/pkg/__init__.py",
                     "src/pkg/pkg/mod.py", "src/pkg/tests/test_mod.py"]
        self.assertEqual(d.patch_checkable(root_excl, 'requires-python = ">=3.15"',
                                          {"src/pkg": 'requires-python = ">=3.12"'})[0], "yes")
        # a setup.py-only folder, an unfetched nested text or an unparseable
        # requires-python never excludes
        setup_only = ["setup.py", "pkg/__init__.py", "pkg/mod.py", "tests/test_mod.py"]
        self.assertEqual(d.patch_checkable(setup_only, None)[0], "yes")
        self.assertEqual(d.patch_checkable(mono, None, {})[0], "yes")  # not fetched
        self.assertEqual(d.patch_checkable(mono, None, {"src/worker": "garbage"})[0], "yes")

    def test_fetch_patch_check_reads_nested_pyprojects_with_a_budget(self):
        # #1408: at most five nested pyproject.toml files per project and run,
        # each fetched once; a failed nested read never excludes and never fails.
        folders = [f"src/p{i}" for i in range(7)]
        paths = ["pyproject.toml"] + [p for f in folders for p in
               (f"{f}/pyproject.toml", f"{f}/pkg/__init__.py", f"{f}/pkg/mod.py",
                f"{f}/tests/test_mod.py")]
        tree = {"truncated": False, "tree": [{"path": p, "type": "blob"} for p in paths]}
        calls = []

        def fetch(url):
            calls.append(url)
            if "/git/trees/" in url:
                return copy.deepcopy(tree)
            name = url.rsplit("/contents/", 1)[1]
            if name == "pyproject.toml":
                return {"type": "file", "encoding": "base64", "content":
                        base64.b64encode(b'requires-python = ">=3.12"').decode()}
            if name.endswith("p2/pyproject.toml"):
                raise ValueError("boom")  # a failed nested read
            return {"type": "file", "encoding": "base64", "content":
                    base64.b64encode(b'requires-python = ">=3.15"').decode()}

        entry = d.fetch_patch_check(fetch, "org/repo")
        contents = [u for u in calls if "/contents/" in u]
        self.assertEqual(len(contents), 1 + d.MAX_NESTED_PYPROJECTS)  # root + five
        self.assertEqual(len(contents), len(set(contents)))  # each fetched once
        # four fetched folders exclude 3.12; the failed read and the two
        # unfetched folders never exclude, so the project is mixed
        self.assertEqual(entry["status"], "mixed")
        self.assertEqual(len(entry["folders"]), 7)
        self.assertEqual(sum(1 for f in entry["folders"] if f["excludes"]), 4)

    def test_issue_patch_status_refines_mixed_per_issue(self):
        # #1408: a folder's result applies only when the issue text names a path
        # in it; otherwise the issue keeps mixed and ranks after yes.
        check = {"status": "mixed", "paths": ["src/worker/pyproject.toml"],
                 "folders": [{"folder": "src/worker", "pyproject": "src/worker/pyproject.toml",
                              "excludes": True},
                             {"folder": "src/api", "pyproject": "src/api/pyproject.toml",
                              "excludes": False}]}
        self.assertEqual(d.issue_patch_status(check, "the bot in src/worker/worker/bot.py crashes"),
                         ("python_version", ["src/worker/pyproject.toml"]))
        self.assertEqual(d.issue_patch_status(check, "see src/api/api/mod.py")[0], "yes")
        self.assertEqual(d.issue_patch_status(check, "no path named")[0], "mixed")
        self.assertEqual(d.issue_patch_status(check, "src/worker/a.py and src/api/b.py")[0], "mixed")
        for status in ("yes", "python_version", "needs_system_runtime", "unknown"):
            self.assertEqual(d.issue_patch_status({"status": status, "paths": ["p"]}, "src/worker/x"),
                             (status, ["p"]))
        self.assertEqual(d.issue_patch_status(None, "text"), (None, []))

    def test_python_version_issues_are_dropped_like_needs_system_runtime(self):
        # #1408: a solvable issue of a python_version project leaves 'Solvable
        # tasks' without using up a place; the yield table agrees (#1380).
        card = {"repository": "org/repo", "area": "t", "issue_number": 1, "issue_url": "u",
                "title": "t", "state": {"status": "new"},
                "solvability": {"status": "solvable", "evidence": ["e"]}, "score": 1}
        checks = {"org/repo": {"status": "python_version", "paths": ["src/w/pyproject.toml"]}}
        solvable, counts, not_testable = d.pick_solvable([card], patch_checks=checks)
        self.assertEqual(solvable, [])
        self.assertEqual([e["issue_number"] for e in not_testable], [1])
        self.assertEqual(not_testable[0]["evidence"], ["src/w/pyproject.toml"])
        stats = d.source_yield([card], checks)
        self.assertEqual(stats["org/repo"]["dropped"], {"not_testable": 1})
        self.assertEqual(stats["org/repo"]["solvable"], 0)
        self.assertEqual(d.issue_yield_statuses([card], checks),
                         {"org/repo": {"org/repo#1": "dropped"}})
        # the per-issue refinement (mixed project, issue names the 3.15 folder) drops too
        refined = dict(card, patch_status="python_version", patch_paths=["src/w/pyproject.toml"])
        mixed = {"org/repo": {"status": "mixed", "paths": ["src/w/pyproject.toml"]}}
        solvable, _, not_testable = d.pick_solvable([refined], patch_checks=mixed)
        self.assertEqual(solvable, [])
        self.assertEqual([e["issue_number"] for e in not_testable], [1])
        self.assertEqual(d.issue_yield_statuses([refined], mixed),
                         {"org/repo": {"org/repo#1": "dropped"}})
        # an issue of a mixed project naming the allowing folder stays selectable
        kept = dict(card, patch_status="yes", patch_paths=[])
        solvable, _, not_testable = d.pick_solvable([kept], patch_checks=mixed)
        self.assertEqual([e["issue_number"] for e in solvable], [1])
        self.assertEqual(not_testable, [])

    def test_build_orders_unclear_by_patch_check(self):
        NOW = dt.datetime(2026, 12, 28, tzinfo=dt.timezone.utc)
        # named so the patch-checkable project sorts last by repository name
        repos = ("zeta/yes", "mid/unknown", "alpha/no")
        code_body = ("```\nprint(run(eval_set))\n```\nExpected behavior: the output "
                     "matches the stored fixture file for the small eval set.")
        issues = [free_issue(r, 1, UNCLEAR_TITLE, UNCLEAR_BODY) for r in repos]
        issues += [free_issue("zeta/yes", 2, "Eval output comparison", code_body),
                   free_issue("alpha/no", 9, GOOD_TITLE, GOOD_BODY)]
        trees = {"zeta/yes": {"truncated": False, "tree": [{"path": p, "type": "blob"}
                 for p in ("pyproject.toml", "pkg/__init__.py", "pkg/mod.py", "tests/test_a.py")]},
                 "alpha/no": {"truncated": False, "tree": [{"path": "README.md", "type": "blob"}]}}
        config = {"schema": 1, "actor": "tire0011", "max_issues_per_repo": 10,
                  "candidate_checks_per_repo": 10, "max_new_suggestions": 5,
                  "repositories": [{"repo": r, "area": "t", "region": "EU"} for r in repos]}

        def fetch(url):
            path = urlparse(url).path.split("/")
            repo = "/".join(path[2:4])
            if path[4] == "git":
                if repo not in trees:  # mid/unknown: the tree request fails
                    raise ValueError("no tree")
                return copy.deepcopy(trees[repo])
            if path[4] == "contents":
                return {"type": "file", "encoding": "base64", "content":
                        base64.b64encode(b'requires-python = ">=3.9"').decode()}
            if path[4] == "issues" and len(path) == 5:
                return [copy.deepcopy(i) for i in issues
                        if i["html_url"].startswith(f"https://github.com/{repo}/")]
            number = int(path[5])
            if len(path) == 6:
                return copy.deepcopy(next(i for i in issues if i["number"] == number
                                          and f"/{repo}/" in i["html_url"]))
            if path[6] in {"comments", "timeline"}:
                return []
            raise ValueError(f"Unexpected URL: {url}")

        with tempfile.TemporaryDirectory() as tmp:
            result = d.build(config, fetch, feedback_path=Path(tmp) / "log", now=NOW)
        self.assertEqual({r: v["status"] for r, v in result["patch_checks"].items()},
                         {"zeta/yes": "yes", "mid/unknown": "unknown",
                          "alpha/no": "no_python_tests"})
        # yes first, then unknown, then the rest; the existing order is kept
        # inside each group (code block + expected result first within zeta/yes)
        order = [(c["repository"], c["issue_number"]) for c in result["all_reviewed"]
                 if (c.get("solvability") or {}).get("status") == "unclear"]
        self.assertEqual(order, [("zeta/yes", 2), ("zeta/yes", 1),
                                 ("mid/unknown", 1), ("alpha/no", 1)])
        # statuses unchanged: unclear stays unclear, solvable stays solvable
        status = {(c["repository"], c["issue_number"]): c["solvability"]["status"]
                  for c in result["all_reviewed"]}
        self.assertEqual(status[("zeta/yes", 2)], "unclear")
        self.assertEqual(status[("alpha/no", 9)], "solvable")


class NotTestableSelectionTests(unittest.TestCase):
    """#1353: a needs_system_runtime issue leaves 'Solvable tasks' without using
    up a place, listed one per line with the evidence. Modelled on RobotecAI/rai
    (ROS 2 toolkit, package.xml manifest) read on 2026-12-29."""

    def test_ros_project_issue_is_listed_but_not_selected(self):
        issues = [free_issue("RobotecAI/rai", 906, GOOD_TITLE, GOOD_BODY),
                  free_issue("mne-tools/mne-python", 14780, GOOD_TITLE, GOOD_BODY)]
        config = {"schema": 1, "actor": "tire0011", "max_issues_per_repo": 10,
                  "candidate_checks_per_repo": 10, "max_new_suggestions": 5,
                  "repositories": [{"repo": r, "area": "t", "region": "EU"}
                                   for r in ("RobotecAI/rai", "mne-tools/mne-python")]}
        tree = {"truncated": False, "tree": [{"path": p, "type": "blob"} for p in
                ("src/rai_bringup/package.xml", "pkg/__init__.py", "pkg/mod.py",
                 "tests/test_mod.py")]}

        def fetch(url):
            path = urlparse(url).path.split("/")
            repo = "/".join(path[2:4])
            if path[4] == "git":
                if repo != "RobotecAI/rai":
                    raise ValueError("no tree")
                return copy.deepcopy(tree)
            if path[4] == "issues" and len(path) == 5:
                return [copy.deepcopy(i) for i in issues if f"/{repo}/" in i["html_url"]]
            if len(path) == 6:
                return copy.deepcopy(next(i for i in issues if i["number"] == int(path[5])
                                          and f"/{repo}/" in i["html_url"]))
            return []  # comments and timeline
        with tempfile.TemporaryDirectory() as tmp:
            result = d.build(config, fetch, feedback_path=Path(tmp) / "log",
                             now=dt.datetime(2026, 12, 29, 13, 30, tzinfo=dt.timezone.utc))
        self.assertEqual(result["patch_checks"]["RobotecAI/rai"]["status"], "needs_system_runtime")
        self.assertEqual([c["issue_number"] for c in result["solvable"]], [14780])
        self.assertEqual([c["issue_number"] for c in result["not_testable"]], [906])
        # the place is not used up: with a limit of one the clean issue wins
        solvable, _, _ = d.pick_solvable(
            result["all_reviewed"], limit=1, patch_checks=result["patch_checks"])
        self.assertEqual([c["issue_number"] for c in solvable], [14780])
        self.assertIn("clear, but not testable by the patch check", d.markdown(result))
        self.assertIn("src/rai_bringup/package.xml", d.markdown(result))

    def test_mixed_project_drops_only_the_issue_naming_the_excluding_folder(self):
        # #1408: the folders with tests differ (src/worker needs 3.15, src/api
        # allows 3.12); the issue naming src/worker is dropped as python_version,
        # the one naming src/api stays selectable.
        repos = ("org/mono", "acme/other")
        issues = [free_issue("org/mono", 1, GOOD_TITLE, GOOD_BODY + " See src/worker/worker/bot.py."),
                  free_issue("org/mono", 2, GOOD_TITLE, GOOD_BODY + " See src/api/api/mod.py."),
                  free_issue("acme/other", 3, GOOD_TITLE, GOOD_BODY)]
        mono_files = [p for f in ("src/worker", "src/api") for p in
                      (f"{f}/pyproject.toml", f"{f}/{f[4:]}/__init__.py", f"{f}/{f[4:]}/mod.py",
                       f"{f}/tests/test_mod.py")]
        texts = {"src/worker/pyproject.toml": 'requires-python = ">=3.15,<3.16"',
                 "src/api/pyproject.toml": 'requires-python = ">=3.12"'}
        config = {"schema": 1, "actor": "tire0011", "max_issues_per_repo": 10,
                  "candidate_checks_per_repo": 10, "max_new_suggestions": 5,
                  "repositories": [{"repo": r, "area": "t", "region": "EU"} for r in repos]}

        def fetch(url):
            path = urlparse(url).path.split("/")
            repo = "/".join(path[2:4])
            if path[4] == "git":
                if repo != "org/mono":
                    raise ValueError("no tree")
                return {"truncated": False, "tree": [{"path": p, "type": "blob"}
                        for p in mono_files]}
            if path[4] == "contents":
                name = "/".join(path[5:])
                return {"type": "file", "encoding": "base64", "content":
                        base64.b64encode(texts[name].encode()).decode()}
            if path[4] == "issues" and len(path) == 5:
                return [copy.deepcopy(i) for i in issues if f"/{repo}/" in i["html_url"]]
            number = int(path[5])
            if len(path) == 6:
                return copy.deepcopy(next(i for i in issues if i["number"] == number
                                          and f"/{repo}/" in i["html_url"]))
            return []  # comments and timeline

        with tempfile.TemporaryDirectory() as tmp:
            result = d.build(config, fetch, feedback_path=Path(tmp) / "log",
                             now=dt.datetime(2026, 12, 30, tzinfo=dt.timezone.utc))
        check = result["patch_checks"]["org/mono"]
        self.assertEqual(check["status"], "mixed")
        self.assertEqual(check["paths"], ["src/worker/pyproject.toml"])
        self.assertEqual([e["issue_number"] for e in result["not_testable"]], [1])
        self.assertEqual(result["not_testable"][0]["evidence"], ["src/worker/pyproject.toml"])
        chosen = {(e["repository"], e["issue_number"]) for e in result["solvable"]}
        self.assertIn(("org/mono", 2), chosen)
        self.assertNotIn(("org/mono", 1), chosen)
        cards = {(c["repository"], c["issue_number"]): c for c in result["all_reviewed"]}
        self.assertEqual(cards[("org/mono", 1)]["patch_status"], "python_version")
        self.assertEqual(cards[("org/mono", 2)]["patch_status"], "yes")
        self.assertEqual(result["source_yield"]["org/mono"]["dropped"], {"not_testable": 1})


class FinalStatusAgreementTests(unittest.TestCase):
    """#1345: 'Solvable tasks' and all_reviewed agree; used-up issues take no quotable place."""

    NOW = dt.datetime(2026, 12, 28, tzinfo=dt.timezone.utc)
    REPOS = ("unit8co/darts", "mne-tools/mne-python", "lightly-ai/lightly-train",
             "OpenEuroLLM/oellm-eval", "vivekchand/clawmetry")
    CRASH_BODY = ("Run eval.py on a laptop. Traceback (most recent call last): "
                  "ValueError: unknown metric on the sample set.")
    BOT_PLAN = ("<!-- bot-autofix -->\n\nHere's the plan: reproduce the crash, patch the "
                "validator, and open a pull request with a regression test.")

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.log = Path(directory.name) / "feedback.jsonl"

    def comment(self, repo, number, body, login, association="NONE"):
        url = f"https://github.com/{repo}/issues/{number}#issuecomment-1"
        return {"user": {"login": login}, "author_association": association, "body": body,
                "created_at": "2026-12-26T08:00:00Z", "html_url": url}

    def build_with(self, issues, comments=()):
        config = {"schema": 1, "actor": "tire0011", "max_issues_per_repo": 10,
                  "candidate_checks_per_repo": 10, "max_new_suggestions": 5,
                  "repositories": [{"repo": r, "area": "t", "region": "EU"} for r in self.REPOS]}
        comments = dict(comments)

        def fetch(url):
            path = urlparse(url).path.split("/")
            repo = "/".join(path[2:4])
            if path[4] == "issues" and len(path) == 5:
                return copy.deepcopy([i for i in issues if f"/{repo}/" in i["html_url"]])
            number = int(path[5])
            if len(path) == 6:
                return copy.deepcopy(next(i for i in issues if i["number"] == number
                                          and f"/{repo}/" in i["html_url"]))
            if path[6] == "comments":
                return copy.deepcopy(comments.get((repo, number), []))
            return []  # timeline; a git-tree request fails into patch_checks "unknown"

        return d.build(config, fetch, feedback_path=self.log, now=self.NOW)

    def card(self, result, repo, number):
        return next(c for c in result["all_reviewed"]
                    if c["repository"] == repo and c["issue_number"] == number)

    def assert_lists_agree(self, result):
        for entry in result["solvable"]:  # every offered issue is solvable in all_reviewed
            card = self.card(result, entry["repository"], entry["issue_number"])
            self.assertEqual(card["solvability"]["status"], "solvable")

    def test_maintainer_redirect_applies_to_a_candidate_judged_solvable(self):
        # darts#2489-like: the shown crash judges the issue solvable, but a MEMBER
        # comment redirects the work to a new issue (#1315); the clean candidate
        # takes its place.
        result = self.build_with(
            [free_issue("unit8co/darts", 2489, GOOD_TITLE, self.CRASH_BODY, comments=1),
             free_issue("mne-tools/mne-python", 14780, GOOD_TITLE, GOOD_BODY)],
            {("unit8co/darts", 2489): [self.comment(
                "unit8co/darts", 2489, "Could you open a new issue for this instead?",
                "maintainer", "MEMBER")]})
        card = self.card(result, "unit8co/darts", 2489)
        self.assertEqual((card["solvability"]["status"], card["solvability"]["reasons"]),
                         ("not_solvable", ["maintainer_redirected"]))
        self.assertEqual([c["issue_number"] for c in result["solvable"]], [14780])
        self.assert_lists_agree(result)

    def test_mixed_set_keeps_used_up_issues_out_of_the_quoted_places(self):
        for repo, number in (("lightly-ai/lightly-train", 1040), ("OpenEuroLLM/oellm-eval", 192)):
            feedback.record(self.log, f"github:{repo}#{number}:contribution", "already_tried",
                            "tire0011", f"https://github.com/{repo}/issues/{number}")
        result = self.build_with(
            [free_issue("mne-tools/mne-python", 14780, GOOD_TITLE, GOOD_BODY),
             free_issue("lightly-ai/lightly-train", 1040, GOOD_TITLE, GOOD_BODY),
             free_issue("OpenEuroLLM/oellm-eval", 192, GOOD_TITLE, GOOD_BODY),
             free_issue("vivekchand/clawmetry", 7175, GOOD_TITLE, self.CRASH_BODY, comments=1)],
            {("vivekchand/clawmetry", 7175): [self.comment(
                "vivekchand/clawmetry", 7175, self.BOT_PLAN, "clawmetry-bot")]})
        status = {c["issue_number"]: c["solvability"]["status"] for c in result["all_reviewed"]}
        self.assertEqual(status, {14780: "solvable", 1040: "not_free", 192: "not_free",
                                 7175: "not_free"})
        self.assertEqual([c["issue_number"] for c in result["solvable"]], [14780])
        self.assert_lists_agree(result)
        self.assertEqual({h["issue"] for h in result["already_handled"]},
                         {"lightly-ai/lightly-train#1040", "OpenEuroLLM/oellm-eval#192"})
        prefiltered = {c["issue_number"]: c for c in result["prefiltered"]}
        self.assertIn("project_bot_working", prefiltered[7175]["holdup_reasons"])

    def test_project_bot_working_needs_a_marker_and_a_plan(self):
        repo = "vivekchand/clawmetry"
        entry = {"repository": repo, "issue_number": 7175,
                 "issue_url": f"https://github.com/{repo}/issues/7175"}
        issue = free_issue(repo, 7175, GOOD_TITLE, "b", comments=1)
        plan = self.comment(repo, 7175, self.BOT_PLAN, "clawmetry-bot")
        ok, reasons, evidence = d.holdup(entry, issue, [plan], [], now=self.NOW)
        self.assertFalse(ok)
        self.assertIn("project_bot_working", reasons)
        self.assertIn(plan["html_url"], evidence)          # comment link kept
        self.assertTrue(any("Here's the plan" in e for e in evidence))  # and the quote
        # A welcome message, a stale notice, a CI comment or a human offer without
        # an automation marker must not trigger the reason.
        for body in ("<!-- bot --> Welcome! Please read the guide first.",
                     "<!-- stale-bot --> This issue has been automatically marked as stale.",
                     "<!-- github-actions --> All checks passed. Coverage: 92%.",
                     "I'll fix this tomorrow."):
            with self.subTest(body=body[:30]):
                comment = self.comment(repo, 7175, body, "someone")
                _, reasons, _ = d.holdup(entry, issue, [comment], [], now=self.NOW)
                self.assertNotIn("project_bot_working", reasons)

    def test_shipped_decision_memory_records_the_tried_issues(self):
        log = Path(__file__).resolve().parents[1] / "results" / "opportunity_feedback.jsonl"
        entries = feedback.read_feedback_entries(log)
        state = {key: entry["status"] for key, entry in entries.items()}
        self.assertEqual(state["github:lightly-ai/lightly-train#1040:contribution"], "already_tried")
        self.assertEqual(state["github:OpenEuroLLM/oellm-eval#192:contribution"], "already_tried")
        judged = {key: entry for key, entry in entries.items() if entry["status"] == "dismissed"}
        expected = [("RobotecAI/rai", 906), ("qdrant/qdrant", 12426), ("qdrant/qdrant", 12424),
                    ("asreview/asreview", 2407), ("lightly-ai/lightly-train", 1048),
                    ("aeon-toolkit/aeon", 4268), ("kyutai-labs/pocket-tts", 510),
                    ("fedbiomed/fedbiomed", 2001), ("lightly-ai/lightly", 1198),
                    ("pykeen/pykeen", 1802), ("QuTech-Delft/quantuminspire", 497),
                    ("taranis-ai/taranis-ai", 1476)]
        self.assertEqual(set(judged), {f"github:{r}#{n}:contribution" for r, n in expected})
        for entry in judged.values():
            self.assertEqual(entry["judged_on"], "2027-01-01")
            self.assertTrue(entry["reason"])


class JudgedMemoryTests(unittest.TestCase):
    """#1439: a dismissed entry with judged_on hides an issue until it changes."""

    NOW = dt.datetime(2027, 1, 3, 12, tzinfo=dt.timezone.utc)
    REPO = "RobotecAI/rai"  # project-scout source, not in the checked-in registry

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.log = Path(directory.name) / "feedback.jsonl"

    def judge(self, number, **extra):
        entry = {"opportunity_id": f"github:{self.REPO}#{number}:contribution",
                 "status": "dismissed", "actor": "tire0011",
                 "judged_on": "2027-01-01", "reason": "needs ROS 2"} | extra
        with self.log.open("a", encoding="utf-8") as log:
            log.write(json.dumps(entry) + "\n")

    def build_with(self, issues):
        config = {"schema": 1, "actor": "tire0011", "max_issues_per_repo": 10,
                  "candidate_checks_per_repo": 2, "max_new_suggestions": 5,
                  "repositories": [{"repo": r, "area": "t", "region": "EU"}
                                   for r in (self.REPO, "c/d")]}

        def fetch(url):
            path = urlparse(url).path.split("/")
            repo = "/".join(path[2:4])
            if path[4] == "issues" and len(path) == 5:
                return copy.deepcopy([i for i in issues if f"/{repo}/" in i["html_url"]])
            if len(path) == 6:
                number = int(path[5])
                return copy.deepcopy(next(i for i in issues if i["number"] == number
                                          and f"/{repo}/" in i["html_url"]))
            return []  # comments, timeline, pulls; git-tree fails into "unknown"

        return d.build(config, fetch, feedback_path=self.log, now=self.NOW)

    def test_unchanged_issue_is_hidden_and_the_next_candidate_moves_up(self):
        self.judge(906)
        result = self.build_with([free_issue(self.REPO, n, GOOD_TITLE, GOOD_BODY)
                                 for n in (906, 907, 908)])
        cards = {c["issue_number"]: c for c in result["all_reviewed"]}
        hidden = cards[906]
        self.assertEqual(hidden["state"]["reason"], "judged_unusable_until_change")
        self.assertEqual(hidden["solvability"]["status"], "not_free")
        self.assertEqual(hidden["judged_reason"], "needs ROS 2")
        quoted = [c["issue_number"] for c in result["all_reviewed"]
                  if (c.get("solvability") or {}).get("status") in {"solvable", "unclear"}]
        offered = quoted + [c["issue_number"] for c in result["solvable"]] \
            + [c["issue_number"] for c in result["free_and_solvable"]]
        self.assertNotIn(906, offered)  # absent from both lists and the quoted places
        self.assertEqual(result["fully_checked"], 2)  # the skip spent no check
        self.assertEqual([cards[n]["state"]["status"] for n in (907, 908)], ["new", "new"])
        self.assertEqual(result["judged_memory"], {"skipped": 1, "returned": 0})
        self.assertNotIn(f"{self.REPO}#906", result["yield_issues"].get(self.REPO, {}))
        self.assertIn("**1** skipped before the full check, **0** came back", d.markdown(result))

    def test_later_updated_at_brings_the_issue_back(self):
        self.judge(906)
        result = self.build_with([
            free_issue(self.REPO, 906, GOOD_TITLE, GOOD_BODY, updated="2027-01-02T08:00:00Z"),
            free_issue(self.REPO, 907, GOOD_TITLE, GOOD_BODY)])
        card = next(c for c in result["all_reviewed"] if c["issue_number"] == 906)
        self.assertEqual(card["state"]["status"], "new")  # assessed again
        self.assertEqual(result["judged_memory"], {"skipped": 0, "returned": 1})

    def test_same_date_or_missing_updated_at_keeps_it_hidden(self):
        entry = {"status": "dismissed", "judged_on": "2027-01-01"}
        for updated, active in ((None, True), ("not a date", True),
                                ("2027-01-01T23:59:59Z", True),  # same date
                                ("2027-01-02T00:00:00Z", False)):  # later date
            with self.subTest(updated=updated):
                self.assertEqual(d.judged_entry_active(entry, updated), active)
        self.assertTrue(d.judged_entry_active({"status": "dismissed"}, "2027-01-02T00:00:00Z"))

    def test_old_entries_without_judged_on_still_work(self):
        feedback.record(self.log, f"github:{self.REPO}#906:contribution", "dismissed",
                        "tire0011", f"https://github.com/{self.REPO}/issues/906")
        result = self.build_with([free_issue(self.REPO, n, GOOD_TITLE, GOOD_BODY)
                                 for n in (906, 907, 908)])
        self.assertEqual(sorted(c["issue_number"] for c in result["all_reviewed"]), [907, 908])
        self.assertEqual({h["issue"] for h in result["already_handled"]}, {f"{self.REPO}#906"})
        self.assertEqual(result["judged_memory"], {"skipped": 0, "returned": 0})

    def test_invalid_judged_on_date_gives_a_clear_error(self):
        key = f"github:{self.REPO}#906:contribution"
        self.judge(906)
        entry = feedback.read_feedback_entries(self.log)[key]
        self.assertEqual((entry["judged_on"], entry["reason"]), ("2027-01-01", "needs ROS 2"))
        self.assertEqual(feedback.read_feedback(self.log), {key: "dismissed"})
        for index, bad in enumerate(("2027-13-01", "tomorrow", "2027-1-1", 20270101)):
            with self.subTest(bad=bad):
                path = self.log.parent / f"bad{index}.jsonl"
                path.write_text(json.dumps({"opportunity_id": key, "status": "dismissed",
                                            "actor": "tire0011", "judged_on": bad}) + "\n",
                                encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "Invalid judged_on date on line 1"):
                    feedback.read_feedback_entries(path)
        self.log.write_text(json.dumps({"opportunity_id": key, "status": "reviewed",
                                        "actor": "tire0011", "judged_on": "2027-01-01"}) + "\n",
                            encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "only fit dismissed entries on line 1"):
            feedback.read_feedback_entries(self.log)


class SourceYieldTests(unittest.TestCase):
    """#1364: fresh-bug check order, per-project yield and budget allocation."""

    NOW = dt.datetime(2026, 12, 29, 12, tzinfo=dt.timezone.utc)

    def issue(self, number, *, created="2026-12-20T00:00:00Z", labels=(), body="text"):
        return {"number": number, "title": "t", "body": body, "created_at": created,
                "labels": [{"name": v} for v in labels]}

    def card(self, repo, number, *, state=None, solvability=None, prefilter=None):
        card = {"repository": repo, "issue_number": number,
                "state": state or {"status": "new", "reason": "r"}}
        if solvability is not None: card["solvability"] = solvability
        if prefilter: card["prefilter_reasons"] = prefilter
        return card

    def project(self, repo, *, checked=0, solvable=0, patch_checkable="unknown"):
        return {"repository": repo, "checked": checked, "solvable": solvable,
                "dropped": {}, "patch_checkable": patch_checkable}

    def test_fresh_bug_rank(self):
        rank = lambda **kw: d.fresh_bug_rank(self.issue(1, **kw), now=self.NOW)
        cases = (({"labels": ("bug",)}, 0), ({"labels": ("type: bugs",)}, 0),
                 ({"body": "see the traceback below"}, 0), ({"body": "```\ncode\n```"}, 0),
                 ({}, 1), ({"created": "2026-09-01T00:00:00Z", "labels": ("bug",)}, 2),
                 ({"created": "bad"}, 2), ({"created": None}, 2),
                 ({"created": "2027-01-01T00:00:00Z"}, 2),
                 ({"created": (self.NOW - dt.timedelta(days=90)).isoformat()}, 1))
        for kw, expected in cases:
            with self.subTest(**kw):
                self.assertEqual(rank(**kw), expected)

    def test_source_yield(self):
        records = [
            self.card("a/b", 1, solvability={"status": "solvable"}),
            self.card("a/b", 2, solvability={"status": "excluded", "reasons": ["hw"]}),
            self.card("a/b", 3, solvability={"status": "unclear"}),
            self.card("a/b", 4, state={"status": "needs_review", "reason": "question"}),
            self.card("c/d", 5, solvability={"status": "not_solvable", "reasons": ["hw"]},
                      prefilter=["stale"]),
            self.card("c/d", 6, state={"status": "needs_review", "reason": "source_or_pr_check_failed"}),
            self.card("c/d", 7, state={"status": "needs_review", "reason": "linked_pr_review_budget_exceeded"}),
        ]
        stats = d.source_yield(records, {"a/b": {"status": "yes"}})
        self.assertEqual(stats["a/b"], {"checked": 4, "solvable": 1, "patch_checkable": "yes",
                                        "dropped": {"hw": 1, "unclear": 1, "question": 1}})
        self.assertEqual(stats["c/d"], {"checked": 1, "solvable": 0, "patch_checkable": "unknown",
                                        "dropped": {"stale": 1, "hw": 1}})  # failed re-reads excluded
        # Missing data stays unknown, never zero.
        missing = d.source_yield([self.card("a/b", 8, solvability={"status": "excluded"})])["a/b"]
        self.assertEqual(missing, {"checked": 1, "solvable": 0, "patch_checkable": "unknown",
                                   "dropped": {"unknown": 1}})
        self.assertEqual(d.source_yield([{"repository": "a/b"}])["a/b"]["dropped"], {"unknown": 1})

    def test_allocate_checks(self):
        projects = [self.project("a/b", solvable=2, patch_checkable="yes"),
                    self.project("c/d", solvable=1, patch_checkable="yes"),
                    self.project("e/f"), self.project("g/h", patch_checkable="no_python_tests")]
        allocation = d.allocate_checks(projects, 16)
        self.assertEqual(sum(allocation.values()), 16)  # never exceeds the budget
        self.assertEqual(allocation["g/h"], 2)          # not testable: minimum only
        self.assertGreater(allocation["a/b"], allocation["e/f"])  # yes before unknown
        self.assertEqual(d.allocate_checks(projects, 8),
                         {p: 2 for p in ("a/b", "c/d", "e/f", "g/h")})
        # 15 full checks without a solvable issue stays at the minimum.
        low = [self.project("a/b", checked=15, patch_checkable="yes"),
               self.project("c/d", checked=14, patch_checkable="yes"),
               self.project("e/f", checked=20, solvable=1, patch_checkable="yes")]
        allocation = d.allocate_checks(low, 12)
        self.assertEqual((allocation["a/b"], sum(allocation.values())), (2, 12))
        self.assertGreater(allocation["c/d"], 2)  # fewer checks: can still recover
        self.assertGreater(allocation["e/f"], 2)   # a solvable issue keeps sharing
        # Too small for all minimums: least-checked first, rotating between runs.
        quiet = [self.project(r) for r in ("a/b", "c/d", "e/f")]
        first = d.allocate_checks(quiet, 4)
        self.assertEqual(first, {"a/b": 2, "c/d": 2})
        grown = [self.project("a/b", checked=2), self.project("c/d", checked=2), self.project("e/f")]
        self.assertEqual(d.allocate_checks(grown, 4), {"e/f": 2, "a/b": 2})
        self.assertEqual(d.allocate_checks(list(reversed(quiet)), 4), first)  # deterministic
        self.assertEqual(d.allocate_checks(quiet, 12), d.allocate_checks(list(reversed(quiet)), 12))
        # #1390: supply 0 keeps the minimum; a count, "unknown" or a missing key changes nothing
        supplied = [dict(self.project("a/b", solvable=3, patch_checkable="yes"), supply=0),
                    dict(self.project("c/d", solvable=1, patch_checkable="yes"), supply=5),
                    dict(self.project("e/f", patch_checkable="yes"), supply="unknown"),
                    self.project("g/h", patch_checkable="yes")]
        allocation = d.allocate_checks(supplied, 16)
        self.assertEqual((sum(allocation.values()), allocation["a/b"]), (16, 2))
        for repo in ("c/d", "e/f", "g/h"):
            self.assertGreater(allocation[repo], 2)
        self.assertEqual(d.allocate_checks(list(reversed(supplied)), 16), allocation)

    def test_supply_query_and_fetch(self):
        today = dt.date(2026, 12, 31)
        self.assertEqual(d.supply_query("a/b", today),
                         "repo:a/b is:issue is:open no:assignee -linked:pr created:>=2026-10-02")
        for args in (("a", today), ("a/b", "2026-12-31")):
            with self.subTest(args=args), self.assertRaises(ValueError):
                d.supply_query(*args)
        calls = []

        def fetch(url):
            calls.append(url)
            return {"total_count": 7, "incomplete_results": False}
        self.assertEqual(d.fetch_supply(fetch, "a/b", today=today), 7)
        self.assertEqual(len(calls), 1)  # one search request per project
        parsed = urlparse(calls[0])
        self.assertEqual((parsed.path, parse_qs(parsed.query)),
                         ("/search/issues", {"q": [d.supply_query("a/b", today)], "per_page": ["1"]}))
        self.assertEqual(d.fetch_supply(lambda u: {"total_count": 0}, "a/b", today=today), 0)
        for response in ({"total_count": 3, "incomplete_results": True}, {"items": []}, ["x"]):
            with self.subTest(response=response):
                self.assertEqual(d.fetch_supply(lambda u: response, "a/b", today=today), "unknown")

        def failed(u):
            raise urllib.error.URLError("down")
        self.assertEqual(d.fetch_supply(failed, "a/b", today=today), "unknown")
        self.assertEqual(d.fetch_supply(failed, "not-a-repo", today=today), "unknown")

    def test_issue_yield_statuses_and_sum_yield(self):
        records = [self.card("a/b", 1, solvability={"status": "solvable"}),
                   self.card("a/b", 2, solvability={"status": "excluded", "reasons": ["hw"]}),
                   self.card("a/b", 3, state={"status": "needs_review",
                                              "reason": "source_or_pr_check_failed"}),
                   self.card("c/d", 4, solvability={"status": "solvable"})]
        current = d.issue_yield_statuses(records, {"c/d": {"status": "needs_system_runtime"}})
        self.assertEqual(current, {"a/b": {"a/b#1": "solvable", "a/b#2": "dropped"},
                                   "c/d": {"c/d#4": "dropped"}})  # failed re-read out, not testable
        today = dt.date(2026, 12, 31)
        history = {"a/b": [{"on": "2026-12-20", "issues": {"a/b#1": "dropped", "a/b#9": "solvable"}},
                           {"on": "2026-12-01", "issues": {"a/b#7": "solvable"}}],  # too old
                   "e/f": [{"on": "bad", "issues": {"e/f#1": "solvable"}}]}
        # a/b#1 was re-checked now: the newest status wins; a/b#9 stays; a/b#7 is out.
        self.assertEqual(d.sum_yield(history, current, today=today),
                         {"a/b": {"checked": 3, "solvable": 2}, "c/d": {"checked": 1, "solvable": 0}})
        self.assertEqual(d.sum_yield(None, current, today=today),
                         {"a/b": {"checked": 2, "solvable": 1}, "c/d": {"checked": 1, "solvable": 0}})
        # window boundary: 13 days old counts, 14 days old does not
        edge = {"a/b": [{"on": "2026-12-18", "issues": {"a/b#1": "solvable"}},
                        {"on": "2026-12-17", "issues": {"a/b#2": "solvable"}}]}
        self.assertEqual(d.sum_yield(edge, {}, today=today), {"a/b": {"checked": 1, "solvable": 1}})

    def test_build_publishes_supply_and_sums_stored_runs(self):
        config = {"schema": 1, "actor": "tire0011", "max_issues_per_repo": 10,
                  "candidate_checks_per_repo": 9, "max_new_suggestions": 5,
                  "repositories": [{"repo": r, "area": "t", "region": "EU"} for r in ("a/b", "c/d")]}

        def fetch(url):
            parsed = urlparse(url)
            if parsed.path == "/search/issues":
                q = parse_qs(parsed.query)["q"][0]
                return {"total_count": 0 if q.startswith("repo:a/b ") else 5,
                        "incomplete_results": False}
            if parsed.path.endswith("/issues"):
                return []  # no open issues; git-tree and contents requests fail into unknown
            raise ValueError(f"Unexpected URL: {url}")

        def build(**kw):
            with tempfile.TemporaryDirectory() as tmp:
                return d.build(config, fetch, feedback_path=Path(tmp) / "f", now=self.NOW, **kw)
        result = build()
        self.assertEqual(result["source_supply"], {"a/b": 0, "c/d": 5})
        self.assertEqual(result["check_allocation"], {"a/b": 2, "c/d": 16})  # supply 0: minimum
        # a stored run from the last 14 days is summed in, each issue once
        history = {"a/b": [{"on": "2026-12-20", "issues": {"a/b#7": "solvable", "a/b#1": "dropped"}}]}
        self.assertEqual(build(yield_history=history)["yield_window"],
                         {"a/b": {"checked": 2, "solvable": 1}})

    def test_build_checks_fresh_bugs_first_and_publishes_yield(self):
        repo = "a/b"
        issues = [
            free_issue(repo, 1, GOOD_TITLE, GOOD_BODY, created="2026-01-05T00:00:00Z"),
            free_issue(repo, 2, "Crash on load", "Traceback (most recent call last):\nValueError: bad",
                       created="2026-12-20T00:00:00Z", labels=("bug",)),
            free_issue(repo, 3, "Document the API", "Please document the endpoints.",
                       created="2026-12-18T00:00:00Z")]
        config = {"schema": 1, "actor": "tire0011", "max_issues_per_repo": 10,
                  "candidate_checks_per_repo": 2, "max_new_suggestions": 5,
                  "repositories": [{"repo": r, "area": "t", "region": "EU"} for r in (repo, "c/d")]}
        def fetch(url):
            path = urlparse(url).path.split("/")
            prefix = f"https://github.com/{'/'.join(path[2:4])}/"
            if path[4] == "issues" and len(path) == 5:
                return copy.deepcopy([i for i in issues if i["html_url"].startswith(prefix)])
            if len(path) == 6:
                return copy.deepcopy(next(i for i in issues if i["html_url"] == f"{prefix}issues/{path[5]}"))
            if path[6] in {"comments", "timeline"}:
                return []
            raise ValueError(f"Unexpected URL: {url}")

        def build(cap):
            config["candidate_checks_per_repo"] = cap
            with tempfile.TemporaryDirectory() as tmp:
                return d.build(config, fetch, feedback_path=Path(tmp) / "f.jsonl", now=self.NOW)

        self.assertEqual(sorted(c["issue_number"] for c in build(2)["all_reviewed"]), [2, 3])
        result = build(3)  # the old issue moves back, not out
        self.assertEqual(sorted(c["issue_number"] for c in result["all_reviewed"]), [1, 2, 3])
        yield_stats = result["source_yield"]
        self.assertEqual(sum(e["checked"] for e in yield_stats.values()), result["fully_checked"])
        self.assertNotIn("c/d", yield_stats)  # no records: absent, not zero
        allocation = result["check_allocation"]
        self.assertEqual(set(allocation), {repo, "c/d"})
        text = d.markdown(result)
        self.assertIn(f"| {repo} | 3 |", text)
        self.assertIn("| c/d | unknown | unknown | unknown |", text)


class OpenPullRequestMentionTests(unittest.TestCase):
    """#1433: open pull requests are listed before the full checks, so an issue
    one of them names is skipped with reason open_pr_mentions_issue and the
    next candidate of the same project takes the freed place. Offline fixtures.
    """

    NOW = dt.datetime(2026, 12, 31, 12, tzinfo=dt.timezone.utc)

    def pull(self, number, title="", body=None, *, state="open"):
        return {"number": number, "state": state, "title": title, "body": body,
                "html_url": f"https://github.com/a/b/pull/{number}"}

    def test_issues_named_by_open_prs(self):
        pulls = [
            self.pull(10, "Fix #7 and a/b#8",
                      "See https://github.com/a/b/issues/9 and A/B#5."),
            self.pull(11, "Other repositories",
                      "Refs x/y#7 and https://github.com/x/y/issues/8 and #6."),
            self.pull(12, "Template noise",
                      "<!-- #20 -->\n```\n#21\n```\n~~~\n#23\n~~~\nReal #22."),
            self.pull(13, "Closed pull request", "#7", state="closed"),
            self.pull(15, "Duplicate mention", "#7"),
        ]
        self.assertEqual(d.issues_named_by_open_prs("a/b", pulls),
                         {5: 10, 6: 11, 7: 10, 8: 10, 9: 10, 22: 12})
        self.assertEqual(d.issues_named_by_open_prs("a/b", None), {})
        with self.assertRaises(ValueError):
            d.issues_named_by_open_prs("ab", [])

    def test_fetch_open_pr_issue_map_pages_and_failures(self):
        calls = []

        def fetch_for(pages):
            def fetch(url):
                calls.append(url)
                page = int(parse_qs(urlparse(url).query)["page"][0])
                return pages[page]
            return fetch
        full = [self.pull(10, "Fix #7")] + [self.pull(100 + i) for i in range(99)]
        named, status = d.fetch_open_pr_issue_map(fetch_for({1: [self.pull(10, "Fix #7")]}), "a/b")
        self.assertEqual((named, status, len(calls)), ({7: 10}, "ok", 1))
        query = parse_qs(urlparse(calls[0]).query)
        self.assertEqual((query["state"], query["sort"], query["direction"],
                          query["per_page"], query["page"]),
                         (["open"], ["created"], ["desc"], ["100"], ["1"]))
        calls.clear()
        named, status = d.fetch_open_pr_issue_map(
            fetch_for({1: full, 2: [self.pull(11, "Fix #8")]}), "a/b")
        self.assertEqual((named, status, len(calls)),
                         ({7: 10, 8: 11}, "ok", 2))
        calls.clear()
        named, status = d.fetch_open_pr_issue_map(
            fetch_for({1: full, 2: [self.pull(11, "Fix #8")] + [self.pull(200 + i) for i in range(99)]}),
            "a/b")
        self.assertEqual((named, status, len(calls)),
                         ({7: 10, 8: 11}, "partial", 2))  # more pages may exist
        for bad in (lambda u: (_ for _ in ()).throw(urllib.error.URLError("down")),
                    lambda u: {"not": "a list"},
                    lambda u: [self.pull(10, "Fix #7") | {"html_url": "https://x/y/pull/10"}],
                    lambda u: [self.pull(10, "Fix #7") | {"title": None}]):
            with self.subTest(bad=bad):
                self.assertEqual(d.fetch_open_pr_issue_map(bad, "a/b"), ({}, "unknown"))

    def test_build_skips_named_issues_before_the_full_check(self):
        repo = "a/b"
        issues = [free_issue(repo, n, GOOD_TITLE, GOOD_BODY) for n in (1, 2, 3, 4, 5)]
        pulls = [self.pull(50, "Fix #1")]
        timelines = {
            (repo, 2): [{"event": "cross-referenced", "source": {"issue": {
                "state": "closed", "pull_request": {
                    "url": f"https://api.github.com/repos/{repo}/pulls/60",
                    "merged_at": "2026-12-25T00:00:00Z"}}}}],  # merged: no request spent
            (repo, 4): [{"event": "cross-referenced", "source": {"issue": {
                "state": "open", "pull_request": {
                    "url": f"https://api.github.com/repos/{repo}/pulls/61"}}}}]}
        pr_rows = {(repo, n): {"html_url": f"https://github.com/{repo}/pull/{n}",
                               "state": state, "merged_at": merged,
                               "user": {"login": "someone"},
                               "created_at": "2026-12-20T00:00:00Z"}
                   for n, state, merged in ((60, "closed", "2026-12-25T00:00:00Z"),
                                            (61, "open", None))}
        config = {"schema": 1, "actor": "tire0011", "max_issues_per_repo": 10,
                  "candidate_checks_per_repo": 3, "max_new_suggestions": 5,
                  "repositories": [{"repo": r, "area": "t", "region": "EU"}
                                   for r in (repo, "c/d")]}

        def fetch(url):
            path = urlparse(url).path.split("/")
            prefix = f"https://github.com/{'/'.join(path[2:4])}/"
            if len(path) == 5 and path[4] == "pulls":
                if path[2:4] == ["c", "d"]:
                    raise ValueError("listing failed")
                return copy.deepcopy(pulls)
            if len(path) == 5 and path[4] == "issues":
                return copy.deepcopy([i for i in issues if i["html_url"].startswith(prefix)])
            if len(path) == 6 and path[4] == "issues":
                return copy.deepcopy(next(i for i in issues
                                          if i["html_url"] == f"{prefix}issues/{path[5]}"))
            if len(path) == 6 and path[4] == "pulls":
                return copy.deepcopy(pr_rows[("/".join(path[2:4]), int(path[5]))])
            if len(path) == 7 and path[6] == "timeline":
                return copy.deepcopy(timelines.get(("/".join(path[2:4]), int(path[5])), []))
            if len(path) == 7 and path[6] == "comments":
                return []
            raise ValueError(f"Unexpected URL: {url}")

        with tempfile.TemporaryDirectory() as tmp:
            result = d.build(config, fetch, feedback_path=Path(tmp) / "f", now=self.NOW)
        cards = {c["issue_number"]: c for c in result["all_reviewed"]}
        # issue 1 is skipped before its check, so the cap of 3 reaches issue 4;
        # issue 5 stays over the cap even though issue 2 spent no PR request.
        self.assertEqual(sorted(cards), [1, 2, 3, 4])
        skipped = cards[1]
        self.assertEqual(skipped["state"], {
            "status": "in_progress", "reason": "open_pr_mentions_issue",
            "evidence_urls": [f"https://github.com/{repo}/pull/50"]})
        self.assertIsNone(skipped["solvability"])
        self.assertEqual(cards[2]["state"]["reason"],
                         "closed_cross_referenced_pr_not_proof_of_fix")
        self.assertEqual(cards[3]["state"]["status"], "new")
        self.assertEqual(cards[3]["solvability"]["status"], "solvable")
        self.assertEqual(cards[4]["state"]["reason"],
                         "open_cross_referenced_pr_not_proof_of_fix")  # timeline still runs
        self.assertEqual(result["fully_checked"], 3)  # the skip spent no full check
        self.assertEqual(result["open_pr_report"], {
            repo: {"status": "ok", "skipped": 1, "lost": 1},
            "c/d": {"status": "unknown", "skipped": 0, "lost": 0}})
        # the skipped issue is not a full check in the yield table or window
        yield_entry = result["source_yield"][repo]
        self.assertEqual((yield_entry["checked"], yield_entry["solvable"]), (3, 1))
        self.assertEqual(yield_entry["dropped"], {
            "closed_cross_referenced_pr_not_proof_of_fix": 1,
            "open_cross_referenced_pr_not_proof_of_fix": 1})
        self.assertNotIn(f"{repo}#1", result["yield_issues"].get(repo, {}))
        self.assertEqual(result["yield_issues"][repo][f"{repo}#3"], "solvable")
        text = d.markdown(result)
        self.assertIn(f"- {repo}: skipped before the check: 1 (open_pr_mentions_issue), "
                      "full checks still lost to an open pull request: 1.", text)
        self.assertIn("- c/d: skipped before the check: 0 (open_pr_mentions_issue), "
                      "full checks still lost to an open pull request: 0 "
                      "(listing unknown: this filter skipped nothing).", text)

    def test_fix_offer_with_words_or_a_bracket_before_fix(self):
        issue = {"body": GOOD_BODY, "labels": [], "assignees": []}

        def comment(body):
            return {"user": {"login": "member"}, "author_association": "MEMBER",
                    "body": body, "created_at": "2026-12-31T00:00:00Z",
                    "html_url": "https://github.com/a/b/issues/1#issuecomment-1"}
        for body in ("I have a small (Claude-aided) fix ready",
                     "I have a (Claude-aided) fix ready",
                     "I have a small fix ready"):
            with self.subTest(body=body):
                ok, reasons, evidence = d.holdup({}, issue, [comment(body)], [], now=self.NOW)
                self.assertFalse(ok)
                self.assertEqual(reasons, ["fix_offered_in_comment"])
                self.assertEqual(evidence, [comment(body)["html_url"]])
        for body in ("I have a question about the fix", "Has anyone found a fix?"):
            with self.subTest(body=body):
                ok, reasons, _ = d.holdup({}, issue, [comment(body)], [], now=self.NOW)
                self.assertTrue(ok)
                self.assertEqual(reasons, [])


class TracebackLineCheckTests(unittest.TestCase):
    """#1365: a traceback alone must not make an issue solvable."""

    NOW = dt.datetime(2026, 12, 29, 12, tzinfo=dt.timezone.utc)
    TB = ('Traceback (most recent call last):\n  File "/x/site-packages/numpy/core.py", line 1, in a\n    import numpy\n'
          '  File "/x/site-packages/sktime/forecasting/base.py", line 273, in fit\n    self._fit(X, y)\n'
          '  File "/x/site-packages/sktime/utils/validation.py", line 45, in check\n    raise ValueError(msg)\n'
          'ValueError: X must be 2D\n')

    def test_last_project_frame(self):
        self.assertEqual(d.last_project_frame(self.TB, "sktime"), {"path": "sktime/utils/validation.py", "line": 45, "source": "raise ValueError(msg)"})
        flat = ('Traceback (most recent call last): File "/x/site-packages/sktime/a.py", line 7, in f self._fit(X, y) '
                'File "/x/site-packages/sktime/b.py", line 9, in g raise ValueError(msg) ValueError: bad')
        self.assertEqual(d.last_project_frame(flat, "sktime"), {"path": "sktime/b.py", "line": 9, "source": "raise ValueError(msg)"})
        bare = '  File "/x/site-packages/sktime/a.py", line 7, in f\nValueError: x\n'
        for text, pkg in ((self.TB, "pandas"), ("no traceback", "sktime"), (None, "sktime"), (bare, "sktime")):
            with self.subTest(pkg=pkg):
                self.assertIsNone(d.last_project_frame(text, pkg))

    def test_fetch_frame_line(self):
        frame = {"path": "sktime/v.py", "line": 2, "source": "raise ValueError(msg)"}
        def fetch(text):
            return lambda u: {"type": "file", "encoding": "base64", "content": base64.b64encode(text.encode()).decode()}
        check = lambda f: d.fetch_frame_line(f, "sktime/sktime", frame)["status"]
        self.assertEqual(check(fetch("import x\n  raise   ValueError(msg)\n")), "line_present")  # normalised
        self.assertEqual(check(fetch("import x\npass\n")), "line_gone")   # changed line
        self.assertEqual(check(fetch("import x\n")), "line_gone")         # out of range
        self.assertEqual(check(lambda u: {"message": "Not Found"}), "line_gone")
        def not_found(u): raise urllib.error.HTTPError(u, 404, "Not Found", {}, None)
        def failed(u): raise urllib.error.URLError("down")
        self.assertEqual(check(not_found), "line_gone")   # 404: file missing on main
        self.assertEqual(check(failed), "unknown")         # request failed

    def test_approach_undecided(self):
        issue = {"title": "t", "body": "Either we should fix the docs, or we should implement auto-conversion."}
        newcomer = {"user": {"login": "n"}, "author_association": "NONE", "body": "Better validation instead?"}
        for comments in ([], [newcomer]):  # no maintainer decision quoted
            with self.subTest(comments=comments):
                result = d.triage_comment_reasons(issue, comments)
                self.assertEqual(result["reason"], "approach_undecided")
                self.assertIn("Either we should fix the docs", result["quote"])
        member = {"user": {"login": "m"}, "author_association": "MEMBER", "body": "Let's fix the docs for now."}
        self.assertIsNone(d.triage_comment_reasons(issue, [member]))  # one was chosen
        self.assertIsNone(d.triage_comment_reasons({"title": "t", "body": "A plain bug report."}, []))

    def test_build_checks_selected_frames_only(self):
        tb = lambda path, line: (f"Run the fit on a laptop. Traceback (most recent call last):\n"
                                 f'  File "/x/site-packages/{path}", line {line}, in fit\n'
                                 "    broken()\nValueError: bad metric on the sample set here\n")
        either = "Either we should fix the docs, or we should implement auto-conversion. " + tb("sktime/base.py", 3)
        issues = [free_issue("sktime/sktime", 5682, "Docs or auto-conversion", either),
                  free_issue("unit8co/darts", 2489, GOOD_TITLE, tb("darts/fixes.py", 3)),
                  free_issue("kyutai-labs/moshi", 7, GOOD_TITLE, tb("moshi/mod.py", 2))]
        files = {"darts/fixes.py": "import x\npass\nbroken()\n", "moshi/mod.py": "import x\nchanged()\n"}
        config = {"schema": 1, "actor": "tire0011", "max_issues_per_repo": 10, "candidate_checks_per_repo": 10,
                  "max_new_suggestions": 5, "repositories": [{"repo": r, "area": "t", "region": "EU"}
                  for r in ("sktime/sktime", "unit8co/darts", "kyutai-labs/moshi")]}
        calls = []
        def fetch(url):
            calls.append(url)
            path = urlparse(url).path.split("/")
            repo = "/".join(path[2:4])
            if path[4] == "contents":
                return {"type": "file", "encoding": "base64", "content": base64.b64encode(
                    files.get("/".join(path[5:]), "import x\n").encode()).decode()}
            if path[4] == "issues" and len(path) == 5:
                return [copy.deepcopy(i) for i in issues if f"/{repo}/" in i["html_url"]]
            if path[4] == "issues" and len(path) == 6:
                return copy.deepcopy(next(i for i in issues if i["number"] == int(path[5]) and f"/{repo}/" in i["html_url"]))
            return []  # comments, timeline; a git-tree request fails into "unknown"
        with tempfile.TemporaryDirectory() as tmp:
            result = d.build(config, fetch, feedback_path=Path(tmp) / "log", now=self.NOW)
        status = {c["issue_number"]: c["solvability"] for c in result["all_reviewed"]}
        self.assertEqual(status[5682]["reasons"], ["approach_undecided"])  # not selected, not fetched
        self.assertEqual((status[2489]["status"], status[2489]["frame_check"]["status"]), ("solvable", "line_present"))
        self.assertEqual((status[7]["status"], status[7]["frame_check"]["status"]), ("unclear", "line_gone"))
        self.assertEqual([c["issue_number"] for c in result["solvable"]], [2489])
        contents = [u for u in calls if "/contents/" in u]
        self.assertEqual(len(contents), 2)  # one request per selected candidate with a frame
        self.assertFalse(any("sktime/base.py" in u for u in contents))
        text = d.markdown(result)
        self.assertIn("Traceback line check: line_present", text)
        self.assertIn("https://github.com/unit8co/darts/blob/HEAD/darts/fixes.py", text)
        self.assertIn("not solvable (approach_undecided)", text)


class JudgedIssuesReplayTests(unittest.TestCase):
    """#1380: replay hand-judged issues through the whole selection — build(),
    which fills 'Solvable tasks' and the yield table, not single rules."""

    NOW = dt.datetime(2026, 12, 30, 12, 0, tzinfo=dt.timezone.utc)
    FIXTURE = Path(__file__).parent / "fixtures" / "judged_issues.json"

    def test_hand_judged_cases_keep_their_verdict(self):
        cases = json.loads(self.FIXTURE.read_text(encoding="utf-8"))["cases"]
        issues, comments, projects = [], {}, {}
        for case in cases:
            repo, number, rows = (case["repository"], case["issue_number"],
                                  case.get("comments") or [])
            issues.append({"number": number, "state": "open", "title": case["title"],
                           "body": case["body"], "created_at": "2026-12-26T11:45:36Z",
                           "updated_at": "2026-12-26T11:45:36Z", "comments": len(rows),
                           "assignees": [], "labels": [], "user": {"login": "author"},
                           "html_url": f"https://github.com/{repo}/issues/{number}"})
            comments[(repo, number)] = [
                {"user": {"login": r.get("login", "commenter")},
                 "author_association": r.get("author_association", "NONE"), "body": r["body"],
                 "created_at": "2026-12-27T08:00:00Z",
                 "html_url": f"https://github.com/{repo}/issues/{number}#issuecomment-{i + 1}"}
                for i, r in enumerate(rows)]
            projects[repo] = case["project"]
        config = {"schema": 1, "actor": "tire0011", "max_issues_per_repo": 10,
                  "candidate_checks_per_repo": 10, "max_new_suggestions": 5,
                  "repositories": [{"repo": r, "area": "t", "region": "EU"} for r in projects]}

        def fetch(url):
            path = urlparse(url).path.split("/")
            repo = "/".join(path[2:4])
            if path[4] == "git":
                return {"truncated": False, "tree": [{"path": p, "type": "blob"}
                        for p in projects[repo]["files"]]}
            if path[4] == "contents":
                name = "/".join(path[5:])
                text = (projects[repo].get("pyprojects") or {}).get(name)
                if text is None and name == "pyproject.toml":
                    text = projects[repo].get("pyproject")
                if text is None:
                    raise ValueError(f"no pyproject at {name}")
                return {"type": "file", "encoding": "base64",
                        "content": base64.b64encode(text.encode()).decode()}
            if path[4] == "issues" and len(path) == 5:
                return copy.deepcopy([i for i in issues
                                      if i["html_url"].startswith(f"https://github.com/{repo}/")])
            number = int(path[5])
            if len(path) == 6:
                return copy.deepcopy(next(i for i in issues if i["number"] == number
                                          and f"/{repo}/" in i["html_url"]))
            return copy.deepcopy(comments.get((repo, number), [])) if path[6] == "comments" else []

        with tempfile.TemporaryDirectory() as tmp:
            result = d.build(config, fetch, feedback_path=Path(tmp) / "log", now=self.NOW)

        def matching(entries, case):
            return [e for e in entries if e.get("repository") == case["repository"]
                    and e.get("issue_number") == case["issue_number"]]

        for case in cases:
            with self.subTest(issue=f"{case['repository']}#{case['issue_number']}"):
                repo, expected = case["repository"], case["expected"]
                card = next(c for c in result["all_reviewed"] if c["repository"] == repo
                            and c["issue_number"] == case["issue_number"])
                if matching(result["solvable"], case):  # where the selection left it
                    status = "solvable"
                elif matching(result["not_testable"], case):
                    status = "not_testable"
                else:
                    status = (card.get("solvability") or {}).get("status") or card["state"]["status"]
                self.assertEqual(status, expected["status"])
                if expected.get("patch_status"):  # the project's patch-check verdict
                    self.assertEqual(result["patch_checks"][repo]["status"],
                                     expected["patch_status"])
                reasons = (set(card.get("prefilter_reasons") or [])
                           | set((card.get("solvability") or {}).get("reasons") or [])
                           | {card["state"]["reason"]})
                if status == "not_testable":
                    reasons.add(result["patch_checks"][repo]["status"])
                if expected.get("reason"):
                    self.assertIn(expected["reason"], reasons)
                quote = expected.get("quote")  # the judged literal is really there
                if quote:
                    text = "\n".join([case["title"], case["body"]]
                                     + [r["body"] for r in case.get("comments") or []])
                    blob = json.dumps([card, result["patch_checks"].get(repo)]
                                      + sum((matching(result[k], case) for k in
                                             ("not_testable", "prefiltered", "unclear_triaged")), []))
                    self.assertTrue(quote in text or quote in blob)
                entry = result["source_yield"][repo]  # the table agrees with the list
                self.assertEqual(entry["solvable"], 1 if status == "solvable" else 0)
                if status == "not_testable":
                    self.assertEqual(entry["dropped"].get("not_testable"), 1)
                elif expected.get("reason"):
                    self.assertEqual(entry["dropped"].get(expected["reason"]), 1)
        self.assertEqual(sum(e["solvable"] for e in result["source_yield"].values()),
                         len(result["solvable"]))  # same candidates, same total


if __name__ == "__main__":
    unittest.main()
