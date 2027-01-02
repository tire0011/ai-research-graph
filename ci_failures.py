"""Persistent scheduled-CI failures on a project's default branch (agent-lab #1445).

Manual, read-only, not part of the scheduled run. A failed request or too few runs
is "unknown", never "no failure"; nothing is posted.
"""

import urllib.error

from eu_opportunity_discovery import API, REPO_RE

IGNORED_CONCLUSIONS = {"cancelled", "skipped"}
FETCH_ERRORS = (ValueError, TypeError, KeyError, AttributeError, urllib.error.URLError,
                TimeoutError)


def _eligible(runs, default_branch):
    """Completed scheduled runs on the default branch, newest first (#1445);
    cancelled and skipped are ignored: they neither count nor break a series."""
    kept = []
    for run in runs if isinstance(runs, list) else []:
        conclusion = run.get("conclusion") if isinstance(run, dict) else None
        if (not isinstance(run, dict) or run.get("event") != "schedule"
                or run.get("status") != "completed"
                or run.get("head_branch") != default_branch
                or not isinstance(conclusion, str) or conclusion in IGNORED_CONCLUSIONS
                or not isinstance(run.get("name"), str)):
            continue
        kept.append(run)
    kept.sort(key=lambda r: (str(r.get("created_at") or ""), r.get("id") or 0), reverse=True)
    return kept


def persistent_failures(runs, *, default_branch="main"):
    """Workflows whose scheduled CI keeps failing (#1445), newest first.

    Returns {workflow: entry} only for a workflow whose two newest completed
    scheduled runs on the default branch both concluded "failure" — status
    "failure" with the newest run's "run_id", "run_url", "newest_at" and
    "oldest_failure" (oldest run of the current unbroken failure series among
    the runs read) — or that has fewer than two runs (status "unknown").
    Any other workflow is absent."""
    groups = {}
    for run in _eligible(runs, default_branch):
        groups.setdefault(run["name"], []).append(run)
    found = {}
    for name, group in groups.items():
        if len(group) < 2:
            found[name] = {"status": "unknown"}
            continue
        if any(run["conclusion"] != "failure" for run in group[:2]):
            continue
        oldest = group[0]
        for run in group:
            if run["conclusion"] != "failure":
                break
            oldest = run
        found[name] = {"status": "failure", "run_id": group[0].get("id"),
                       "run_url": group[0].get("html_url"),
                       "newest_at": group[0].get("created_at"),
                       "oldest_failure": oldest.get("created_at")}
    return dict(sorted(found.items(), reverse=True,
                       key=lambda kv: (str(kv[1].get("newest_at") or ""), kv[1].get("run_id") or 0)))


def _failed_steps(jobs):
    """Failed job and step names of one run's jobs response (#1445)."""
    if not isinstance(jobs, dict) or not isinstance(jobs.get("jobs"), list):
        raise ValueError("Invalid jobs response")
    found = []
    for job in jobs["jobs"]:
        if not isinstance(job, dict) or job.get("conclusion") != "failure":
            continue
        steps = [s for s in job.get("steps") or [] if isinstance(s, dict)
                 and s.get("conclusion") == "failure"]
        found.extend(f"{job.get('name')}: {s.get('name')}" for s in steps)
        if not steps:
            found.append(str(job.get("name")))
    return found


def fetch_ci_failures(fetch, repo, *, default_branch="main", max_workflows=2, per_page=30):
    """Scheduled-CI failures of one project (#1445): one request for recent
    scheduled runs, then one jobs request for the failed job and step names of
    at most max_workflows persistently failing workflows, newest first (further
    ones get failed_steps None, reason "workflow_cap"). A failed request gives
    "unknown", never "no failure", and never fails the run."""
    if not isinstance(repo, str) or not REPO_RE.fullmatch(repo):
        raise ValueError("Invalid repository")
    try:
        data = fetch(f"{API}/repos/{repo}/actions/runs?event=schedule&per_page={per_page}")
        runs = data.get("workflow_runs") if isinstance(data, dict) else None
        if not isinstance(runs, list):
            raise ValueError(f"Invalid runs response for {repo}")
    except FETCH_ERRORS:
        return {"repository": repo, "status": "unknown", "reason": "runs_request", "workflows": {}}
    workflows, read = {}, 0
    for name, entry in persistent_failures(runs, default_branch=default_branch).items():
        if entry["status"] != "failure":
            workflows[name] = {"status": "unknown", "reason": "fewer_than_two_runs"}
            continue
        row = dict(entry)
        if read >= max_workflows:
            row.update({"failed_steps": None, "reason": "workflow_cap"})
        else:
            read += 1
            try:
                row["failed_steps"] = _failed_steps(
                    fetch(f"{API}/repos/{repo}/actions/runs/{entry['run_id']}/jobs"))
            except FETCH_ERRORS:
                row.update({"status": "unknown", "reason": "jobs_request"})
        workflows[name] = row
    return {"repository": repo, "status": "ok", "workflows": workflows}
