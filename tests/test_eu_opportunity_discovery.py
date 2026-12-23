"""Offline tests for multi-organization EU AI discovery and conservative states."""

import copy
import datetime as dt
from pathlib import Path
import tempfile
import unittest
from urllib.parse import urlparse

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
        with self.assertRaisesRegex(ValueError, "Invalid opportunity ID"):
            feedback.record(self.log, "github:unknown/project#1:contribution", "reviewed", "alice")
        self.assertEqual(feedback.read_feedback(self.log), {old: "reviewed", self.key: "dismissed"})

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
            "pgmpy/pgmpy",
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
        self.assertTrue(all(u.startswith("https://api.github.com/repos/") for u in gh.calls))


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


if __name__ == "__main__":
    unittest.main()
