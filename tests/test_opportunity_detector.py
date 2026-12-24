import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

import opportunity_detector as od


def fixture():
    classes = ["reported_speedup_pending_validation", "explicit_upstream_dependency",
               "reported_memory_blocker"] + ["quality_hypothesis"] * 7
    cases = []
    for i, kind in enumerate(classes):
        num = 385 if i == 0 else 391 if i == 1 else 433 if i == 2 else 500 + i
        anchor = f"github:OpenEuroLLM/Taskboard#{num}"
        row = {"anchor_id": anchor, "title": f"Source task {num}",
               "status": "evidence_verified", "graph_status": "exact_parity", "live_state": "open",
               "evidence_class": kind, "source_url": f"https://github.com/OpenEuroLLM/Taskboard/issues/{num}",
               "source_sha256": "a" * 64, "candidate": f"Validate {num}",
               "next_check": f"Reproduce {num}", "issue_author": "Author-One", "assignees": [],
               "evidence": [{"url": f"https://github.com/OpenEuroLLM/Taskboard/issues/{num}",
                             "sha256": "b" * 64, "matched_text": "Original source phrase",
                             "meaning": "Claim reported by the source"}]}
        if i == 0:
            row["assignees"] = ["ReinforcedKnowledge"]
        if i == 1:
            row["declared_dependency"] = {"task_id": "github:OpenEuroLLM/Taskboard#432",
                                          "graph_contains_author_declared_dependency": True}
        if i == 2:
            row["graph_reported_blockers"] = ["github_comment:OpenEuroLLM/Taskboard#6121054773"]
        cases.append(row)
    return {"status": "completed", "selected": 10, "verified": 10,
            "graph_comments_exact": 4, "graph_comments_selected": 4,
            "snapshot_utc": "2026-11-09T00:00:00Z", "cases": cases}


class OpportunityDetectorTests(unittest.TestCase):
    def test_three_typed_proposals_are_source_linked_and_not_sent(self):
        result = od.build(fixture())
        self.assertEqual(result["status"], "review_only")
        self.assertEqual([o["issue_id"].rsplit("#", 1)[-1] for o in result["opportunities"]],
                         ["385", "391", "433"])
        first = result["opportunities"][0]
        self.assertEqual(first["contacts"], ["ReinforcedKnowledge"])
        self.assertEqual(first["contact_basis"], "github_issue_assignee")
        self.assertEqual(first["communication_status"], "human_review_required")
        self.assertFalse(first["sent"])
        self.assertEqual(len(first["evidence"][0]["sha256"]), 64)
        self.assertIn("**human approval required before any outreach**", od.markdown(result))

    def test_author_is_fallback_not_assignee(self):
        result = od.build(fixture())
        second = result["opportunities"][1]
        self.assertEqual(second["contacts"], ["Author-One"])
        self.assertEqual(second["contact_basis"], "issue_author_fallback")
        self.assertEqual(second["related_dependency"], "github:OpenEuroLLM/Taskboard#432")

    def test_unproven_dependency_or_blocker_is_not_a_lead(self):
        data = fixture()
        data["cases"][1]["declared_dependency"]["graph_contains_author_declared_dependency"] = False
        data["cases"][2]["graph_reported_blockers"] = []
        self.assertEqual(len(od.build(data)["opportunities"]), 1)

    def test_closed_issues_are_not_proposed(self):
        data = fixture()
        data["cases"][0]["live_state"] = "closed"
        self.assertEqual(len(od.build(data)["opportunities"]), 2)

    def test_stale_or_partial_audits_fail_closed(self):
        for mutate in (
            lambda d: d.update(status="source_error"),
            lambda d: d.update(graph_comments_exact=3),
            lambda d: d["cases"][0].update(graph_status="stale_or_changed"),
            lambda d: d.update(verified=9),
            lambda d: d["cases"][0]["evidence"][0].update(sha256="not-a-hash"),
        ):
            data = fixture()
            mutate(data)
            with self.assertRaises(ValueError):
                od.build(data)

    def test_cli_writes_only_successful_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            input_path = Path(tmp) / "impact.json"
            input_path.write_text(json.dumps(fixture()), encoding="utf-8")
            self.assertEqual(od.main(["--impact", str(input_path), "--output", tmp, "--offline"]), 0)
            self.assertNotIn("Declared dependency state",
                             (Path(tmp) / "OPPORTUNITIES.md").read_text(encoding="utf-8"))
            self.assertEqual(len(json.loads((Path(tmp) / "opportunities.json").read_text())
                                 ["opportunities"]), 3)
            input_path.write_text(json.dumps({"status": "source_error"}), encoding="utf-8")
            self.assertEqual(od.main(["--impact", str(input_path), "--output", tmp, "--offline"]), 1)


NOW = dt.datetime(2026, 12, 24, tzinfo=dt.timezone.utc)
TASKBOARD = "OpenEuroLLM/Taskboard"
ISSUE_API = "https://api.github.com/repos/OpenEuroLLM/Taskboard/issues"
URL_432 = f"https://github.com/{TASKBOARD}/issues/432"


def github_stub(responses):
    """Fetch stub serving frozen responses; anything unexpected fails loudly."""

    def fetch(url):
        if url not in responses:
            raise OSError(f"no fixture response for {url}")
        return responses[url]

    return fetch


def issue_responses(number, *, state="open", state_reason=None, updated_at="2026-12-01T00:00:00Z",
                    closed_at=None, comments=(), timeline=(), pulls=None):
    """Frozen GitHub responses for one issue read through the bounded path."""
    base = f"{ISSUE_API}/{number}"
    responses = {
        base: {"html_url": f"https://github.com/{TASKBOARD}/issues/{number}", "state": state,
               "state_reason": state_reason, "updated_at": updated_at, "closed_at": closed_at},
        f"{base}/comments?per_page=100&page=1": [
            {"created_at": created, "user": {"login": "someone"}} for created in comments],
        f"{base}/timeline?per_page=100&page=1": list(timeline),
    }
    responses.update(pulls or {})
    return responses


def cross_reference(pr_api_url):
    return {"event": "cross-referenced",
            "source": {"issue": {"pull_request": {"url": pr_api_url}}}}


def pull_response(owner, repo, number, *, merged=True, created_at="2026-12-01T00:00:00Z"):
    return {f"https://api.github.com/repos/{owner}/{repo}/pulls/{number}": {
        "html_url": f"https://github.com/{owner}/{repo}/pull/{number}",
        "state": "closed", "merged_at": "2026-12-02T00:00:00Z" if merged else None,
        "user": {"login": "someone"}, "created_at": created_at}}


def golden_fixture():
    """Ten-case audit whose only proposal is the real Taskboard #391 finding."""
    cases = [{"anchor_id": f"github:OpenEuroLLM/Taskboard#{500 + i}",
              "status": "evidence_verified", "graph_status": "exact_parity",
              "live_state": "open", "evidence_class": "quality_hypothesis"} for i in range(10)]
    cases[1] = {
        "anchor_id": "github:OpenEuroLLM/Taskboard#391",
        "title": "Ensuring post-training pipeline works",
        "status": "evidence_verified", "graph_status": "exact_parity", "live_state": "open",
        "evidence_class": "explicit_upstream_dependency",
        "source_url": "https://github.com/OpenEuroLLM/Taskboard/issues/391",
        "source_sha256": "3a88d7745a1405179ae3646bdb738d356f40a27cc7a55bb01974b366af19879f",
        "candidate": "Complete LlamaFactory support so a same-configuration TRL throughput comparison can be run.",
        "next_check": "Verify Taskboard #432 completion, then benchmark comparable SFT/DPO configurations on LUMI.",
        "issue_author": "zeppelinche-cmd", "assignees": ["Neonkraft"],
        "evidence": [
            {"url": "https://github.com/OpenEuroLLM/Taskboard/issues/391",
             "sha256": "3a88d7745a1405179ae3646bdb738d356f40a27cc7a55bb01974b366af19879f",
             "matched_text": "Compare throughput against the existing TRL implementation",
             "meaning": "A throughput comparison is planned; no result is asserted."},
            {"url": "https://github.com/OpenEuroLLM/Taskboard/issues/391",
             "sha256": "3a88d7745a1405179ae3646bdb738d356f40a27cc7a55bb01974b366af19879f",
             "matched_text": "__Dependencies__ Issue #432",
             "meaning": "The Dependencies section explicitly names the upstream task."}],
        "declared_dependency": {"task_id": "github:OpenEuroLLM/Taskboard#432",
                                "graph_contains_author_declared_dependency": True},
    }
    return {"status": "completed", "selected": 10, "verified": 10,
            "graph_comments_exact": 4, "graph_comments_selected": 4,
            "snapshot_utc": "2026-11-09T00:00:00Z", "cases": cases}


def golden_432_responses():
    """Frozen read of Taskboard #432 as observed on 2026-12-24: open, last active 2026-12-07."""
    return issue_responses(432, updated_at="2026-12-07T13:39:22Z",
                           comments=["2026-10-12T09:25:45Z", "2026-10-26T12:35:44Z",
                                     "2026-12-07T13:39:22Z"])


class DependencyReferenceParserTests(unittest.TestCase):
    SOURCE = f"https://github.com/{TASKBOARD}/issues/391"

    def test_owner_repo_and_task_id_forms(self):
        for text in ("Depends on OpenEuroLLM/Taskboard#432",
                     "github:OpenEuroLLM/Taskboard#432"):
            self.assertEqual(od.parse_dependency_reference(text, self.SOURCE), URL_432)

    def test_same_repository_bare_form(self):
        self.assertEqual(od.parse_dependency_reference("Verify Taskboard #432 completion", self.SOURCE),
                         URL_432)

    def test_cross_repository_form(self):
        self.assertEqual(od.parse_dependency_reference("blocked by OpenEuroLLM/post-training#65",
                                                       self.SOURCE),
                         "https://github.com/OpenEuroLLM/post-training/issues/65")

    def test_pull_request_references_are_ignored(self):
        for text in ("see https://github.com/OpenEuroLLM/post-training/pull/65",
                     "see OpenEuroLLM/post-training/pull/65",
                     "fixed in PR #65",
                     "see /pull/65",
                     "no reference at all"):
            self.assertIsNone(od.parse_dependency_reference(text, self.SOURCE), text)

    def test_pr_reference_does_not_hide_an_issue_reference(self):
        self.assertEqual(od.parse_dependency_reference("PR #65 blocks #432", self.SOURCE), URL_432)


class DependencyStateTests(unittest.TestCase):
    def test_closed_completed_is_resolved(self):
        fetch = github_stub(issue_responses(432, state="closed", state_reason="completed",
                                            closed_at="2026-12-01T00:00:00Z"))
        observed = od.check_dependency(fetch, URL_432, now=NOW)
        self.assertEqual(observed["state"], "resolved")
        self.assertEqual(observed["reason"], "issue_closed_completed")
        self.assertEqual(observed["closed_at"], "2026-12-01T00:00:00Z")

    def test_closed_not_planned_is_not_resolved(self):
        fetch = github_stub(issue_responses(432, state="closed", state_reason="not_planned",
                                            closed_at="2026-12-01T00:00:00Z"))
        observed = od.check_dependency(fetch, URL_432, now=NOW)
        self.assertEqual(observed["state"], "unknown")
        self.assertEqual(observed["reason"], "issue_closed_not_completed")

    def test_merged_linked_pr_is_resolved(self):
        pr_api = "https://api.github.com/repos/OpenEuroLLM/post-training/pulls/65"
        responses = issue_responses(432, updated_at="2026-10-01T00:00:00Z",
                                    timeline=[cross_reference(pr_api)],
                                    pulls=pull_response("OpenEuroLLM", "post-training", 65))
        observed = od.check_dependency(github_stub(responses), URL_432, now=NOW)
        self.assertEqual(observed["state"], "resolved")
        self.assertEqual(observed["reason"], "linked_pull_request_merged")
        self.assertIn("https://github.com/OpenEuroLLM/post-training/pull/65", observed["evidence_urls"])

    def test_unmerged_linked_pr_is_not_resolved(self):
        pr_api = "https://api.github.com/repos/OpenEuroLLM/post-training/pulls/65"
        responses = issue_responses(432, updated_at="2026-12-20T00:00:00Z",
                                    timeline=[cross_reference(pr_api)],
                                    pulls=pull_response("OpenEuroLLM", "post-training", 65, merged=False))
        observed = od.check_dependency(github_stub(responses), URL_432, now=NOW)
        self.assertEqual(observed["state"], "active")

    def test_open_with_recent_activity_is_active(self):
        fetch = github_stub(issue_responses(432, updated_at="2026-10-01T00:00:00Z",
                                            comments=["2026-12-20T00:00:00Z"]))
        observed = od.check_dependency(fetch, URL_432, now=NOW)
        self.assertEqual(observed["state"], "active")
        self.assertEqual(observed["last_activity_at"], "2026-12-20T00:00:00+00:00")

    def test_open_without_recent_activity_is_stale(self):
        fetch = github_stub(issue_responses(432, updated_at="2026-12-01T00:00:00Z",
                                            comments=["2026-11-20T00:00:00Z"]))
        observed = od.check_dependency(fetch, URL_432, now=NOW)
        self.assertEqual(observed["state"], "stale")
        self.assertEqual(observed["last_activity_at"], "2026-12-01T00:00:00+00:00")

    def test_failed_read_is_unknown_not_resolved(self):
        def failing(url):
            raise OSError("network down")

        record = {"related_dependency": "github:OpenEuroLLM/Taskboard#432",
                  "validation_needed": "check", "evidence": [],
                  "source_url": f"https://github.com/{TASKBOARD}/issues/391"}
        observed = od.recheck_dependency(record, failing, now=NOW)
        self.assertEqual(observed["state"], "unknown")
        self.assertEqual(observed["reason"], "read_failed")

    def test_unparseable_reference_is_unknown(self):
        record = {"related_dependency": None, "validation_needed": "no reference here", "evidence": [],
                  "source_url": f"https://github.com/{TASKBOARD}/issues/391"}
        observed = od.recheck_dependency(record, github_stub({}), now=NOW)
        self.assertEqual(observed["state"], "unknown")
        self.assertEqual(observed["reason"], "no_parseable_reference")


class DependencyReportTests(unittest.TestCase):
    def test_only_dependency_findings_get_the_line(self):
        result = od.build(fixture(), fetch=github_stub(issue_responses(432)), now=NOW)
        rendered = od.markdown(result)
        self.assertEqual(rendered.count("Declared dependency state"), 1)
        for record in result["opportunities"]:
            if record["issue_id"].endswith("#391"):
                self.assertEqual(record["dependency_state"]["state"], "stale")
            else:
                self.assertNotIn("dependency_state", record)

    def test_offline_build_reports_no_dependency_state(self):
        self.assertNotIn("Declared dependency state", od.markdown(od.build(fixture())))

    def test_resolved_dependency_sorts_first(self):
        data = fixture()
        data["cases"][2].update(evidence_class="explicit_upstream_dependency",
                                declared_dependency={"task_id": "github:OpenEuroLLM/Taskboard#777",
                                                     "graph_contains_author_declared_dependency": True})
        data["cases"][2].pop("graph_reported_blockers")
        responses = issue_responses(432, state="closed", state_reason="completed",
                                    closed_at="2026-12-01T00:00:00Z")
        responses.update(issue_responses(777))
        result = od.build(data, fetch=github_stub(responses), now=NOW)
        ids = [record["issue_id"].rsplit("#", 1)[-1] for record in result["opportunities"]]
        self.assertEqual(ids, ["391", "385", "433"])
        states = {record["issue_id"].rsplit("#", 1)[-1]: record["dependency_state"]["state"]
                  for record in result["opportunities"] if "dependency_state" in record}
        self.assertEqual(states, {"391": "resolved", "433": "stale"})

    def test_golden_render_shows_the_391_dependency_line(self):
        result = od.build(golden_fixture(), fetch=github_stub(golden_432_responses()), now=NOW)
        rendered = od.markdown(result)
        golden = (Path(__file__).parent / "fixtures" / "opportunities_dependency_golden.md").read_text(
            encoding="utf-8")
        self.assertEqual(rendered, golden)
        self.assertIn("Declared dependency state: **stale**", rendered)
        self.assertIn(f"[#432]({URL_432})", rendered)

    def test_cli_live_path_writes_dependency_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            input_path = Path(tmp) / "impact.json"
            input_path.write_text(json.dumps(golden_fixture()), encoding="utf-8")
            fetch = github_stub(issue_responses(432, updated_at="2026-10-12T09:25:45Z"))
            self.assertEqual(od.main(["--impact", str(input_path), "--output", tmp], fetch=fetch), 0)
            written = (Path(tmp) / "OPPORTUNITIES.md").read_text(encoding="utf-8")
            self.assertIn("Declared dependency state: **stale**", written)
            data = json.loads((Path(tmp) / "opportunities.json").read_text(encoding="utf-8"))
            self.assertEqual(data["opportunities"][0]["dependency_state"]["issue_url"], URL_432)


if __name__ == "__main__":
    unittest.main()
