"""Offline tests for the automatic project search and the pausing of sources."""

import base64
import datetime as dt
import unittest
from unittest.mock import patch
from urllib.parse import urlparse

import eu_opportunity_discovery as d
import eu_project_scout as s

NOW = dt.datetime(2026, 12, 28, tzinfo=dt.timezone.utc)
FACTS = {"ai_contributions": "not_stated", "license": "BSD-3-Clause", "contributing_url": None, "ai_passage": None}


def config(count=12):
    return {"repositories": [{"repo": f"core{i}/x", "area": "a", "region": "EU"} for i in range(count)]}


def repo(name, issues=10):
    return {"full_name": name, "owner": {"login": name.split("/")[0]}, "description": "Tool", "topics": ["llm"], "open_issues_count": issues}


def pull(association="CONTRIBUTOR", merged="2026-12-20T00:00:00Z", login="guest", kind="User"):
    return {"merged_at": merged, "author_association": association, "html_url": "https://github.com/p/1",
            "user": {"login": login, "type": kind}}


class Api:
    def __init__(self, repos, locations, pulls=None):
        self.repos, self.locations, self.pulls = repos, locations, pulls or {}
        self.files = {}

    def contents(self, path):
        folder = path.split("/contents", 1)[1].strip("/")
        if folder in self.files:
            return {"type": "file", "encoding": "base64",
                    "content": base64.b64encode(self.files[folder].encode()).decode()}
        inside = [f[len(folder):].strip("/") for f in self.files if f.startswith(folder)]
        return [{"name": n.split("/")[0], "path": f"{folder}/{n}".strip("/"),
                 "type": "dir" if "/" in n else "file"} for n in inside]

    def __call__(self, url):
        path = urlparse(url).path
        if path == "/search/repositories":
            return {"items": self.repos}
        if path.startswith("/users/"):
            return {"location": self.locations.get(path.split("/")[2])}
        if "/contents" in path:
            return self.contents(path)
        return self.pulls.get(path[len("/repos/"):-len("/pulls")], [pull()])


def run(api, state, cfg=None, facts=FACTS):
    def read(_fetch, _name, failures):
        if facts is None:
            failures.append({"error": "offline"})
        return facts or {}
    with patch.object(d, "fetch_project_facts", side_effect=read):
        return s.search(cfg or config(), state, api, now=NOW)


class LocationTests(unittest.TestCase):
    def test_only_european_places_count(self):
        for text, country in (("Berlin, Germany", "Germany"), ("Paris, FR", "France"), ("Zürich", "Switzerland"),
                              ("Europe", "European Union"), ("Athens, GA", None), ("Paris, Texas", None),
                              ("Dublin, OH", None), ("NYC + Paris", None), ("San Francisco", None), ("", None), (None, None)):
            self.assertEqual(s.country_of(text), country, text)


class AiRulesTests(unittest.TestCase):
    """Sentences read in the real rule files on 2026-12-28."""

    def rules(self, files):
        api = Api([], {})
        api.files = files
        return d.read_ai_rules(api, "lab/tool")

    def test_blocking_rules_are_found_and_quoted(self):
        for path, text in (
                ("AI_POLICY.md", "Welcome. **PRs from new contributors are only reviewed live.** Join us."),
                (".github/PULL_REQUEST_TEMPLATE.md", "Using LLMs to complete or edit any part of this checklist "
                 "(including\nlanguage improvements) is **strictly prohibited and will result in a ban**."),
                ("CONTRIBUTING.md", "We do not accept PRs that are fully generated using an LLM/code assistant "
                 "unless triggered by a maintainer.")):
            self.assertTrue(self.rules({path: text})[0], path)

    def test_disclosure_review_and_own_words_do_not_block(self):
        for text in ("This repository accepts PRs written by LLMs in any capacity.",
                     "Do not submit any AI-generated code that you haven't personally reviewed, understood and tested.",
                     "Please do not paste AI generated text in the description of issues, PRs or in comments.",
                     "PRs that appear to violate this policy will be closed without review.",
                     "If your PR was fully AI-generated, add a short disclaimer."):
            self.assertEqual(self.rules({"docs/CONTRIBUTING.md": text}), (None, False), text)

    def test_starter_issues_closed_to_ai(self):
        self.assertEqual(self.rules({"AI_POLICY.md": "**No AI on `good first issue`.** Learn."}), (None, True))

    def test_sources_are_dropped_marked_or_kept_when_unreadable(self):
        def fetch(url):
            name, _, path = url.split("/repos/")[1].partition("/contents")
            if name == "c/x":
                raise ValueError("offline")
            api = Api([], {})
            api.files = {"AI_POLICY.md": {"a/x": "PRs are only reviewed live.", "b/x": "No AI on good first issue."}[name]}
            return api.contents("/contents" + path)
        kept, dropped, errors = d.drop_ai_restricted_sources(
            {"repositories": [{"repo": r} for r in ("a/x", "b/x", "c/x")]}, fetch, now=NOW)
        self.assertEqual(kept, [{"repo": "b/x", "no_ai_on_starter_issues": True}, {"repo": "c/x"}])
        self.assertEqual([(x["repository"], x["reason"]) for x in dropped], [("a/x", "ai_rules")])
        self.assertEqual([x["stage"] for x in errors], ["ai_rules"])


class SearchTests(unittest.TestCase):
    def test_adds_a_european_project_with_its_evidence(self):
        state = s.empty_state()
        report = run(Api([repo("lab/tool"), repo("us/tool"), repo("core1/x")],
                         {"lab": "Vienna", "us": "Boston, MA", "core1": "Berlin"}), state)
        self.assertEqual([e["repo"] for e in state["added"]], ["lab/tool"])
        entry = state["added"][0]
        self.assertEqual((entry["region"], entry["affiliation_evidence_url"], entry["recent_outsider_merge_url"]),
                         ("Austria", "https://github.com/lab", "https://github.com/p/1"))
        self.assertEqual(state["rejected"]["us/tool"]["reason"], "no_european_location")
        self.assertEqual(report["european"], 1)
        d.validate({**config(), "schema": 1, "actor": "a", "max_issues_per_repo": 5, "candidate_checks_per_repo": 3,
                    "max_new_suggestions": 5, "repositories": s.active_sources(config(), state)})

    def test_refuses_ai_ban_missing_license_and_closed_teams(self):
        for facts, pulls, reason in (
                ({**FACTS, "ai_contributions": "not_allowed"}, [pull()], "ai_contributions_not_allowed"),
                ({**FACTS, "license": "none"}, [pull()], "no_license"),
                (FACTS, [pull("MEMBER"), pull(login="x[bot]", kind="Bot"), pull(merged="2026-06-01T00:00:00Z"),
                         pull(merged=None)], "no_recent_outside_contribution")):
            state = s.empty_state()
            run(Api([repo("lab/tool")], {"lab": "Vienna"}, {"lab/tool": pulls}), state, facts=facts)
            self.assertEqual((state["added"], state["rejected"]["lab/tool"]["reason"]), ([], reason))

    def test_refuses_a_project_whose_rules_rule_out_ai_patches(self):
        state = s.empty_state()
        api = Api([repo("lab/tool")], {"lab": "Vienna"})
        api.files = {"AI_POLICY.md": "PRs from new contributors are **only reviewed live**."}
        run(api, state)
        self.assertEqual((state["added"], state["rejected"]["lab/tool"]["reason"]), ([], "ai_rules"))

    def test_only_ai_projects_and_never_an_excluded_one(self):
        for topics, text, expected in ((["data-science", "pyqt6"], "Modular Data Acquisition with Python", False),
                                       (["data-science"], "DataFrame for Python, ML and exploration", True),
                                       (["machine-learning", "neuroimaging"], "Clinical studies", True),
                                       ([], "Send e-mail", False), ([], None, False)):
            self.assertEqual(s.is_ai_project({"topics": topics, "description": text}), expected, text)
        state = s.empty_state()
        run(Api([{**repo("lab/daq"), "topics": ["data-science"]}, repo("old/out")], {"lab": "Vienna", "old": "Paris"}),
            state, {**config(), "excluded": ["Old/Out"]})
        self.assertEqual((state["added"], list(state["rejected"])), ([], ["lab/daq"]))
        state["added"] = [{"repo": "old/out", "area": "a", "region": "EU"}]
        self.assertNotIn("old/out", [x["repo"] for x in s.all_sources({**config(), "excluded": ["Old/Out"]}, state)])

    def test_unreadable_rules_never_add_a_project_and_are_tried_again(self):
        state = s.empty_state()
        report = run(Api([repo("lab/tool")], {"lab": "Vienna"}), state, facts=None)
        self.assertEqual((state["added"], state["rejected"], len(report["errors"])), ([], {}, 1))

    def test_at_most_five_per_search_and_never_above_the_source_limit(self):
        names = [f"lab{i}/tool" for i in range(9)]
        places = {f"lab{i}": "Oslo" for i in range(9)}
        for core, expected in ((12, 5), (d.MAX_SOURCES - 2, 2), (d.MAX_SOURCES, 0)):
            state = s.empty_state()
            run(Api([repo(n) for n in names], places), state, config(core))
            self.assertEqual(len(state["added"]), expected)


class PauseTests(unittest.TestCase):
    def result(self, useful=(), dormant=(), errors=()):
        return {"all_reviewed": [{"repository": r, "state": {"status": "new"}, "solvability": {"status": "unclear"}}
                                 for r in useful],
                "dropped_sources": [{"repository": r} for r in dormant], "errors": list(errors)}

    def test_four_weeks_without_a_task_pause_and_eight_weeks_later_retry(self):
        cfg, state, day = config(), s.empty_state(), NOW.date()
        useful = [f"core{i}/x" for i in range(2, 12)]
        s.update_usefulness(cfg, state, self.result(useful), today=day)
        s.update_usefulness(cfg, state, self.result(useful), today=day + dt.timedelta(days=27))
        self.assertEqual(state["paused"], {})
        unread = [{"repository": "core1/x", "stage": "list"}]
        s.update_usefulness(cfg, state, self.result(useful, errors=unread), today=day + dt.timedelta(days=28))
        self.assertEqual(list(state["paused"]), ["core0/x"])  # core1 could not be read
        self.assertNotIn("core0/x", [x["repo"] for x in s.active_sources(cfg, state)])
        s.update_usefulness(cfg, state, self.result(useful + ["core1/x"]), today=day + dt.timedelta(days=84))
        self.assertEqual(state["paused"], {})

    def test_dormant_projects_give_up_their_place_at_once_but_ten_always_stay(self):
        cfg, state = config(), s.empty_state()
        s.update_usefulness(cfg, state, self.result(dormant=[f"core{i}/x" for i in range(5)]), today=NOW.date())
        self.assertEqual(len(state["paused"]), 2)
        self.assertEqual(len(s.active_sources(cfg, state)), s.MIN_ACTIVE)


class YieldHistoryTests(unittest.TestCase):
    """#1390: each run stores its per-issue yield; runs outside the window are pruned."""

    def result(self, issues):
        return {"all_reviewed": [], "dropped_sources": [], "errors": [], "yield_issues": issues}

    def test_runs_are_stored_and_old_ones_pruned(self):
        cfg, state, day = config(3), s.empty_state(), NOW.date()
        issues = {"core0/x": {"core0/x#1": "solvable", "core0/x#2": "dropped"}}
        s.update_usefulness(cfg, state, self.result(issues), today=day)
        self.assertEqual(state["yield_runs"], {"core0/x": [
            {"on": day.isoformat(), "issues": dict(issues["core0/x"])}]})
        later = day + dt.timedelta(days=20)
        s.update_usefulness(cfg, state, self.result(issues), today=later)
        self.assertEqual([e["on"] for e in state["yield_runs"]["core0/x"]], [later.isoformat()])
        # unreadable entries are pruned on the next recording run; same-day runs append
        state["yield_runs"]["core0/x"].append({"on": "bad"})
        s.update_usefulness(cfg, state, self.result(issues), today=later)
        self.assertEqual([e["on"] for e in state["yield_runs"]["core0/x"]],
                         [later.isoformat(), later.isoformat()])


class RunResultTests(unittest.TestCase):
    def test_single_unreadable_issue_or_source_does_not_fail_the_run(self):
        one = [{"stage": "verify"}, {"stage": "list"}, {"stage": "list_labelled"}]
        self.assertEqual(d.report_errors({"sources": 28, "candidate_count": 201, "errors": one}), [])
        self.assertTrue(d.report_errors({"sources": 28, "candidate_count": 201, "errors": [{"stage": "verify"}] * 101}))
        self.assertTrue(d.report_errors({"sources": 28, "candidate_count": 0, "errors": [{"stage": "list"}] * 15}))


if __name__ == "__main__":
    unittest.main()
