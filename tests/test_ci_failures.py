"""Offline tests for the persistent-CI-failure probe (agent-lab #1445); no network."""

import unittest
import urllib.error

from ci_failures import fetch_ci_failures, persistent_failures


def run(name, conclusion, *, branch="main", created="2027-01-01T00:00:00Z", rid=1,
        event="schedule", status="completed"):
    return {"name": name, "event": event, "status": status, "conclusion": conclusion,
            "head_branch": branch, "created_at": created, "id": rid,
            "html_url": f"https://github.com/o/r/actions/runs/{rid}"}

def day(n, name="ci", conclusion="failure", **kw):
    return run(name, conclusion, created=f"2027-01-0{n}T00:00:00Z", rid=n, **kw)


class PersistentFailuresTests(unittest.TestCase):
    def test_two_failures_are_returned(self):
        found = persistent_failures([day(2), day(1)])
        self.assertEqual(found["ci"]["status"], "failure")
        self.assertEqual(found["ci"]["run_id"], 2)
        self.assertEqual(found["ci"]["run_url"], "https://github.com/o/r/actions/runs/2")
        self.assertEqual(found["ci"]["oldest_failure"], "2027-01-01T00:00:00Z")

    def test_failure_then_success_is_not_returned(self):
        self.assertEqual(persistent_failures([day(2, conclusion="success"), day(1)]), {})

    def test_cancelled_and_skipped_runs_are_ignored(self):
        runs = [day(4), day(3, conclusion="cancelled"), day(2, conclusion="skipped"), day(1)]
        found = persistent_failures(runs)
        self.assertEqual(found["ci"]["status"], "failure")
        self.assertEqual(found["ci"]["oldest_failure"], "2027-01-01T00:00:00Z")

    def test_one_run_gives_unknown(self):
        self.assertEqual(persistent_failures([day(1)])["ci"], {"status": "unknown"})

    def test_another_branch_is_ignored(self):
        runs = [day(3, branch="dev"), day(2), day(1)]
        found = persistent_failures(runs)
        self.assertEqual((found["ci"]["status"], found["ci"]["run_id"]), ("failure", 2))
        self.assertEqual(persistent_failures(runs[:1]), {})
        self.assertEqual(persistent_failures([day(2), day(1)], default_branch="dev"), {})

    def test_unbroken_series_stops_at_the_first_success(self):
        runs = [day(4), day(3), day(2, conclusion="success"), day(1)]
        self.assertEqual(persistent_failures(runs)["ci"]["oldest_failure"],
                         "2027-01-03T00:00:00Z")


class FetchCiFailuresTests(unittest.TestCase):
    def test_failed_request_gives_unknown(self):
        def fetch(url):
            raise urllib.error.URLError("no network")
        result = fetch_ci_failures(fetch, "o/r")
        self.assertEqual((result["status"], result["reason"], result["workflows"]),
                         ("unknown", "runs_request", {}))

    def test_failed_jobs_request_gives_unknown_for_that_workflow(self):
        def fetch(url):
            if url.endswith("/jobs"):
                raise urllib.error.URLError("no network")
            return {"workflow_runs": [day(2), day(1)]}
        row = fetch_ci_failures(fetch, "o/r")["workflows"]["ci"]
        self.assertEqual((row["status"], row["reason"]), ("unknown", "jobs_request"))

    def test_failed_steps_and_workflow_cap(self):
        jobs = {"jobs": [{"name": "test", "conclusion": "failure",
                          "steps": [{"name": "pytest", "conclusion": "failure"}]},
                         {"name": "build", "conclusion": "success", "steps": []}]}
        calls = []

        def fetch(url):
            calls.append(url)
            if url.endswith("/jobs"):
                return jobs
            return {"workflow_runs": [day(2, "a"), day(1, "a"), day(2, "b"), day(1, "b"),
                                      day(2, "c"), day(1, "c")]}
        workflows = fetch_ci_failures(fetch, "o/r")["workflows"]
        self.assertEqual(workflows["a"]["failed_steps"], ["test: pytest"])
        self.assertEqual(workflows["b"]["failed_steps"], ["test: pytest"])
        self.assertEqual(workflows["c"]["reason"], "workflow_cap")
        self.assertIsNone(workflows["c"]["failed_steps"])
        self.assertEqual(sum(u.endswith("/jobs") for u in calls), 2)
        with self.assertRaises(ValueError):
            fetch_ci_failures(fetch, "not a repo")
