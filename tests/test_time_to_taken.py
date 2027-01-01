"""Offline tests for the time-to-taken measurement (agent-lab #1442); no network."""

import datetime as dt
import unittest

from time_to_taken import taken_summary, time_to_taken

OPEN = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)


def at(hours): return (OPEN + dt.timedelta(hours=hours)).isoformat()


def issue(body="A crash on load"):
    return {"created_at": at(0), "body": body, "user": {"login": "reporter"},
            "html_url": "https://github.com/o/r/issues/1"}


def comment(body, hours, login="helper"):
    return {"body": body, "created_at": at(hours), "user": {"login": login},
            "html_url": f"https://github.com/o/r/issues/1#issuecomment-{hours}"}


def assigned(hours, actor=None):
    return {"event": "assigned", "created_at": at(hours),
            "actor": actor or {"login": "maintainer"}, "assignee": {"login": "dev"}}


def referenced(hours, user=None, pr=True):
    item = {"user": user or {"login": "dev"}, "html_url": "https://github.com/o/r/pull/2"}
    if pr:
        item["pull_request"] = {"url": "https://api.github.com/repos/o/r/pulls/2"}
    return {"event": "cross-referenced", "created_at": at(hours), "source": {"issue": item}}


class TimeToTakenTests(unittest.TestCase):
    def test_author_offer_in_issue_text_is_zero_hours(self):
        result = time_to_taken(issue("I have a fix ready for this"), None, None, now=OPEN)
        self.assertEqual((result["status"], result["kind"], result["hours"]),
                         ("taken", "author_offer", 0.0))

    def test_claim_offer_and_earliest_event_wins(self):
        comments = [comment("I'd like to work on this", 10),
                    comment("has anyone found a fix?", 2)]  # a question, not a claim
        result = time_to_taken(issue(), comments, [assigned(30), referenced(50)], now=OPEN)
        self.assertEqual((result["status"], result["kind"], result["hours"]),
                         ("taken", "claim", 10.0))
        result = time_to_taken(issue(), comments, [assigned(3)], now=OPEN)
        self.assertEqual((result["kind"], result["hours"]), ("assignment", 3.0))
        offer = time_to_taken(issue(), [comment("Happy to open a PR for this.", 5)], [],
                              now=OPEN)
        self.assertEqual((offer["kind"], offer["hours"]), ("offer", 5.0))

    def test_bots_are_ignored(self):
        bot = {"login": "helper[bot]", "type": "Bot"}
        comments = [comment("/take", 2, login="helper[bot]"),
                    comment("I'd like to work on this", 10)]
        timeline = [assigned(1, actor=bot), referenced(4, user=bot),
                    referenced(6, pr=False)]  # a cross-referenced issue, not a PR
        result = time_to_taken(issue(), comments, timeline, now=OPEN)
        self.assertEqual((result["kind"], result["hours"]), ("claim", 10.0))

    def test_linked_pull_request(self):
        result = time_to_taken(issue(), [], [referenced(50)], now=OPEN)
        self.assertEqual((result["status"], result["kind"], result["hours"],
                          result["evidence"]),
                         ("taken", "linked_pr", 50.0, "https://github.com/o/r/pull/2"))

    def test_still_free_and_unknown(self):
        now = OPEN + dt.timedelta(days=20)
        result = time_to_taken(issue(), [], [], now=now)
        self.assertEqual(result["status"], "still_free")
        self.assertAlmostEqual(result["age_hours"], 480.0)
        for comments, timeline, reason in ((None, [], "comments_missing"),
                                           ([], None, "timeline_missing")):
            result = time_to_taken(issue(), comments, timeline, now=now)
            self.assertEqual((result["status"], result["reason"]), ("unknown", reason))
        bad = {**issue(), "created_at": "not a date"}
        self.assertEqual(time_to_taken(bad, [], [], now=now)["reason"], "issue_created_at")
        untimed = comment("I'd like to work on this", 5)
        untimed["created_at"] = None
        self.assertEqual(time_to_taken(issue(), [untimed], [], now=now)["reason"],
                         "event_time_missing")
        with self.assertRaises(ValueError):
            time_to_taken(issue(), [], [], now=dt.datetime(2026, 12, 1))


class TakenSummaryTests(unittest.TestCase):
    def test_limits_and_denominators(self):
        records = [
            {"repository": "o/a", "status": "taken", "kind": "claim", "hours": 5.0},
            {"repository": "o/a", "status": "taken", "kind": "assignment", "hours": 100.0},
            {"repository": "o/a", "status": "taken", "kind": "author_offer", "hours": 0.0},
            {"repository": "o/a", "status": "still_free", "age_hours": 10.0},
            {"repository": "o/a", "status": "still_free", "age_hours": 400.0},
            {"repository": "o/a", "status": "unknown", "reason": "comments_missing"},
            {"repository": "o/b", "status": "taken", "kind": "linked_pr", "hours": 30.0},
        ]
        summary = taken_summary(records)
        total, a = summary["total"], summary["projects"]["o/a"]
        self.assertEqual((total["issues"], total["author_offer"], total["still_free"],
                          total["unknown"]), (7, 1, 2, 1))
        self.assertEqual((a["issues"], a["author_offer"]), (6, 1))
        # the 5h claim is taken within 24h; the 100h assignment and the 400h
        # still_free issue are observed but not taken; the 10h issue is too
        # young; author_offer and unknown count in neither.
        self.assertEqual(total["limits"][24], {"taken": 1, "observed": 4})
        self.assertEqual(total["limits"][72], {"taken": 2, "observed": 4})
        self.assertEqual(total["limits"][14 * 24], {"taken": 3, "observed": 4})
        self.assertEqual(a["limits"][24], {"taken": 1, "observed": 3})
        self.assertEqual(summary["projects"]["o/b"]["limits"][72],
                         {"taken": 1, "observed": 1})
        self.assertEqual(taken_summary([])["total"]["issues"], 0)
