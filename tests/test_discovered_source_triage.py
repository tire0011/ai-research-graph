import datetime as dt
import unittest
from unittest.mock import patch

from discovered_source_triage import analyze, MAX_METADATA


class DiscoveredSourceTriageTests(unittest.TestCase):
    now = dt.datetime(2026, 11, 24, tzinfo=dt.timezone.utc)
    config = {"schema": 1, "actor": "tester", "max_issues_per_repo": 15,
              "candidate_checks_per_repo": 3, "max_new_suggestions": 5,
              "repositories": [{"repo": "Known/seed", "area": "research", "region": "EU"},
                               {"repo": "Another/seed", "area": "research", "region": "EU"}]}

    def snapshot(self, names):
        return {"schema": 2, "retrieved_at": self.now.isoformat(),
                "candidates": [{"url": "https://github.com/" + name, "evidence": []}
                               for name in names]}

    def fetch(self, url):
        owner, name = url.split("/")[-2:]
        return {"full_name": owner + "/" + name, "owner": {"login": owner},
                "description": "Multilingual dataset evaluation benchmark", "topics": ["nlp"],
                "license": {"spdx_id": "MIT"}, "has_issues": True,
                "pushed_at": "2026-11-23T00:00:00Z"}

    @patch("discovered_source_triage.build")
    def test_existing_pipeline_and_evidence(self, build):
        build.return_value = {"errors": [], "new_top5": [
            {"repository": "known/new", "labels": ["help wanted"], "title": "Fix parser",
             "issue_url": "https://github.com/known/new/issues/1"}]}
        result = analyze(self.config, self.snapshot(["Known/seed", "Known/new", "Unknown/new"]),
                         self.fetch, now=self.now)
        self.assertEqual(result["pool_size"], 2)
        self.assertEqual(len(result["tasks"]), 1)
        self.assertEqual(result["tasks"][0]["invitation_status"], "public_issue_label")
        self.assertEqual(result["tasks"][0]["affiliation_status"], "curated_owner_context_only")
        unknown = next(r for r in result["metadata"] if r["repo"] == "unknown/new")
        self.assertEqual(unknown["affiliation_status"], "unknown")
        self.assertEqual(result["topic_hypotheses"][0]["status"], "unverified_topic_overlap")
        self.assertIn("evaluation", result["topic_hypotheses"][0]["shared_areas"])
        self.assertEqual(len(result["topic_hypotheses"][0]["evidence"]), 2)
        scoped = build.call_args.args[0]
        self.assertTrue(all("UNVERIFIED" in r["region"] for r in scoped["repositories"]))
        self.assertEqual(len(self.config["repositories"]), 2)

    @patch("discovered_source_triage.build")
    def test_identity_gate_and_missing_license_does_not_hide_tasks(self, build):
        build.return_value = {"errors": [], "new_top5": [{"repository": "unknown/nolicense", "labels": [], "title": "Inspect issue", "issue_url": "https://github.com/unknown/nolicense/issues/1"}]}
        def fetch(url):
            row = self.fetch(url)
            if url.endswith("/bad"):
                row["full_name"] = "unrelated/repo"
            elif url.endswith("/nolicense"):
                row["license"] = None
            elif url.endswith("/archived"):
                row["archived"] = True
            return row
        result = analyze(self.config, self.snapshot(["known/bad", "unknown/nolicense", "third/archived"]),
                         fetch, now=self.now)
        self.assertEqual(len(result["errors"]), 1)
        self.assertEqual(result["issue_repositories"], ["unknown/nolicense"])
        self.assertEqual(result["tasks"][0]["reuse_status"], "license_review_required")
        self.assertIsNone(result["tasks"][0]["license_spdx"])
        self.assertEqual(result["filter_counts"]["unknown_license_among_topical"], 1)
        build.assert_called_once()

    @patch("discovered_source_triage.build")
    def test_rotation_and_distinct_owners(self, build):
        build.return_value = {"errors": [], "new_top5": []}
        names = [f"known/repo{i:02}" for i in range(30)] + ["unknown/one"]
        snapshot = self.snapshot(names)
        first = analyze(self.config, snapshot, self.fetch, now=self.now)
        self.assertEqual(len(first["selected"]), MAX_METADATA)
        self.assertIn("https://github.com/unknown/one", first["selected"])
        second = analyze(self.config, snapshot, self.fetch, previous=first,
                         now=self.now + dt.timedelta(days=7))
        self.assertFalse(set(first["selected"]) & set(second["selected"]))
        self.assertEqual(len(second["selected"]), MAX_METADATA)
        self.assertEqual(len(second["last_attempt"]), 2 * MAX_METADATA)
        self.assertEqual(len(first["last_attempt"]), MAX_METADATA)

    @patch("discovered_source_triage.build")
    def test_single_owner_still_reviews_issues(self, build):
        build.return_value = {"errors": [], "new_top5": []}
        result = analyze(self.config, self.snapshot(["known/new"]), self.fetch, now=self.now)
        self.assertEqual(result["tasks"], [])
        self.assertIsNotNone(result["issue_review"])
        self.assertTrue(build.call_args.kwargs["allow_single_owner"])
        self.assertEqual(result["topic_hypotheses"], [])

    @patch("discovered_source_triage.build")
    def test_topical_overlap_does_not_require_issues_or_license(self, build):
        def fetch(url):
            row = self.fetch(url)
            row["license"] = None
            row["has_issues"] = False
            return row
        result = analyze(self.config, self.snapshot(["known/one", "unknown/two"]),
                         fetch, now=self.now)
        self.assertEqual(len(result["topic_hypotheses"]), 1)
        self.assertEqual(result["issue_repositories"], [])
        self.assertEqual(result["filter_counts"]["technical_signals"], 2)
        build.assert_not_called()


class ActionableShortlistTests(unittest.TestCase):
    def task(self, number, **overrides):
        row = {"repository": "Known/seed", "issue_url": f"https://github.com/Known/seed/issues/{number}",
               "state": {"status": "new", "reason": "unassigned"},
               "score": number, "labels": ["help wanted"], "evidence_terms": ["steps to reproduce"]}
        return {**row, **overrides}

    def meta(self, **overrides):
        return [{"repo": "known/seed", "affiliation_status": "curated_owner_context_only",
                 "license_hint": True, "license_spdx": "MIT", **overrides}]

    def test_limit_and_deterministic_order(self):
        from discovered_source_triage import actionable_shortlist
        result = actionable_shortlist([self.task(n) for n in range(1, 6)], self.meta(), {})
        self.assertEqual(len(result["recommendations"]), 3)
        self.assertEqual([x["score"] for x in result["recommendations"]], [5, 4, 3])
        self.assertTrue(all(x["status"] == "ask_first" for x in result["recommendations"]))

    def test_abstain_without_invitation_evidence_or_affiliation(self):
        from discovered_source_triage import actionable_shortlist
        for task, meta in [(self.task(1, labels=[]), self.meta()),
                           (self.task(2, evidence_terms=[]), self.meta()),
                           (self.task(3), self.meta(affiliation_status="unknown")),
                           (self.task(4), self.meta(license_hint=False))]:
            result = actionable_shortlist([task], meta, {})
            self.assertEqual(result["recommendations"], [])
            self.assertEqual(result["dispositions"][0]["status"], "abstain")

    def test_existing_implementation_and_pr_not_recommended(self):
        from discovered_source_triage import actionable_shortlist
        records = [self.task(733, state={"status": "needs_review", "reason": "implementation_offer_requires_coordination"}),
                   self.task(1037, state={"status": "in_progress", "reason": "open_cross_referenced_pr_not_proof_of_fix"})]
        result = actionable_shortlist(records, self.meta(), {})
        self.assertEqual(result["recommendations"], [])
        self.assertEqual([x["status"] for x in result["dispositions"]], ["ask_first", "already_in_progress"])

    def test_shared_reference_is_not_a_confirmed_dependency(self):
        from discovered_source_triage import actionable_shortlist
        leverage = {"candidates": [{"component": "https://github.com/known/seed",
                                    "distinct_source_owners": 2, "references": [{"source_url": "https://github.com/example/repo"}]}]}
        result = actionable_shortlist([self.task(1)], self.meta(), leverage)
        self.assertEqual(result["recommendations"][0]["shared_reference_owners"], 2)
        self.assertEqual(result["recommendations"][0]["status"], "ask_first")


class ImplementationOfferTests(unittest.TestCase):
    def test_evalport_proposer_offer_requires_coordination(self):
        from opportunity_state import classify
        url = "https://github.com/Aleph-Alpha-Research/eval-framework/issues/733"
        issue = {"html_url": url, "state": "open", "user": {"login": "proposer"},
                 "body": "Can put up a draft PR with real e2e output.", "assignees": []}
        result = classify(issue, [], [], actor="tester")
        self.assertEqual(result["reason"], "implementation_offer_requires_coordination")

    def test_offer_in_comment_and_existing_pr(self):
        from opportunity_state import classify
        url = "https://github.com/Aleph-Alpha-Research/eval-framework/issues/1037"
        issue = {"html_url": url, "state": "open", "user": {"login": "proposer"},
                 "body": "Regression in standard error.", "assignees": []}
        comment = {"body": "I can submit a patch.", "user": {"login": "other"},
                   "html_url": url + "#issuecomment-1"}
        self.assertEqual(classify(issue, [comment], [], actor="tester")["status"], "needs_review")
        self.assertEqual(classify(issue, [comment], [{"url": "https://github.com/Aleph-Alpha-Research/eval-framework/pull/1177",
                                                      "state": "open", "author": "other"}], actor="tester")["status"], "in_progress")

    def test_request_is_not_offer(self):
        from opportunity_state import classify
        issue = {"html_url": "https://github.com/example/repo/issues/1", "state": "open",
                 "user": {"login": "proposer"}, "body": "Could someone submit a PR?", "assignees": []}
        self.assertEqual(classify(issue, [], [], actor="tester")["status"], "new")
