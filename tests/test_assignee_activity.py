"""Offline W51 replay. Issue and comment fields recorded 2026-12-18.

The original unconfirmed verdict required a complete timeline with no
same-repository PRs. Only that projection survives in the W51 cache.
"""
import datetime as dt
import json
import unittest
from pathlib import Path

import opportunity_discovery as discovery
from opportunity_state import classify

ROOT = Path(__file__).resolve().parents[1]
RECORDS = json.loads((ROOT / "tests/fixtures/w51_activity.json").read_text())
NOW = dt.datetime.fromisoformat("2026-12-18T07:33:41.834345+00:00")


def replay(snapshot):
    for card in snapshot["candidates"]:
        record = RECORDS[str(card["issue_number"])]
        assert record["issue"]["updated_at"] == card["issue_updated_at"]
        card["opportunity_state"] = classify(
            record["issue"], record["comments"], record["same_repo_prs"],
            actor=snapshot["state_actor"], now=NOW)
    snapshot["new_top5"] = discovery.review_queue(snapshot["candidates"])
    return discovery.markdown(snapshot)


class ActivityTests(unittest.TestCase):
    def test_w51(self):
        snapshot = json.loads((ROOT / "results/discovery.json").read_text())
        if snapshot["seed"] != "2026-W51":
            self.skipTest("Weekly discovery snapshot rotated")
        report = replay(snapshot)
        self.assertEqual(report, (ROOT / "results/DISCOVERY.md").read_text())
        self.assertEqual(report.count("## [438:"), 1)
        self.assertEqual(report.count("(assigned_active)"), 1)
        self.assertEqual(report.count("(assigned_stale)"), 1)
        self.assertEqual(snapshot["new_top5"], [snapshot["candidates"][0]["id"]])
        self.assertIn("**Stale assignment**", report)

    def test_age_and_cutoff(self):
        record = RECORDS["467"]
        comment = record["comments"][-1]
        created = dt.datetime.fromisoformat(comment["created_at"].replace("Z", "+00:00"))
        for age, window, reason in [(5, 30, "assigned_active"), (90, 30, "assigned_stale"),
                                    (90, 90, "assigned_active")]:
            state = classify(record["issue"], list(reversed(record["comments"])), [],
                             actor=None, now=created + dt.timedelta(days=age), activity_days=window)
            self.assertEqual(state["reason"], reason)
            self.assertEqual(state["last_activity_at"], created.isoformat())
            self.assertEqual(state["evidence_urls"], [comment["html_url"]])
        state = classify(record["issue"], [], None, actor=None, timeline_truncated=True)
        self.assertEqual(state["reason"], "issue_assigned_activity_unconfirmed")

    def test_assignee_pr(self):
        def fetch(url):
            if "/timeline?" in url:
                return [{"event": "cross-referenced", "source": {"issue": {"pull_request": {
                    "url": "https://api.github.com/repos/OpenEuroLLM/Taskboard/pulls/1"}}}}]
            return {"html_url": "https://github.com/OpenEuroLLM/Taskboard/pull/1",
                    "state": "open", "user": {"login": "IBaucells"},
                    "created_at": "2026-12-16T00:00:00Z"}

        record = RECORDS["438"]
        prs = discovery.related_pull_requests(fetch, record["issue"]["html_url"])
        state = classify(record["issue"], record["comments"], prs, actor=None, now=NOW)
        self.assertEqual(state["reason"], "assigned_active")
        self.assertEqual(state["evidence_urls"], [prs[0]["url"]])
