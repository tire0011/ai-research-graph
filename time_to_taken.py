"""Time to first claim or pull request: how fast new bugs are taken (agent-lab #1442).

Pure functions for one manual, read-only run, not part of the scheduled run;
detectors are the existing ones (WORK_CLAIM #1245/#1278/#1297, FIX_OFFER_RE
#1380). Missing or cut-off data is "unknown", never 0; nothing is posted.
"""

from __future__ import annotations

import datetime as dt

from eu_opportunity_discovery import FIX_OFFER_RE, _is_bot_author, _parse_timestamp
from opportunity_state import WORK_CLAIM

LIMITS_HOURS = (24, 72, 14 * 24)


def time_to_taken(issue, comments, timeline, *, now=None):
    """Hours from opening to the first event that takes the issue (#1442).

    Earliest wins: a claim (WORK_CLAIM) or offer (FIX_OFFER_RE) in a human
    comment, an assignment, or a cross-referenced pull request; bots ignored. A
    fix offered in the issue text is "author_offer" at 0 hours, even when
    comments or the timeline are missing. No event: "still_free" with its
    current age in hours. Missing or cut-off input (comments or timeline None,
    unusable timestamps) is "unknown", never 0, never still_free.
    """
    current = now or dt.datetime.now(dt.timezone.utc)
    if current.tzinfo is None:
        raise ValueError("Current date must be timezone-aware")
    created = _parse_timestamp(issue.get("created_at")) if isinstance(issue, dict) else None
    if created is None:
        return {"status": "unknown", "reason": "issue_created_at"}
    body = issue.get("body")
    if isinstance(body, str) and FIX_OFFER_RE.search(body):
        return {"status": "taken", "kind": "author_offer", "hours": 0.0,
                "at": issue.get("created_at")}
    for data, reason in ((comments, "comments_missing"), (timeline, "timeline_missing")):
        if data is None:
            return {"status": "unknown", "reason": reason}
    events, untimed = [], False
    for comment in comments:
        if not isinstance(comment, dict) or _is_bot_author(comment.get("user")):
            continue
        text = comment.get("body")
        if not isinstance(text, str):
            continue
        kind = ("claim" if WORK_CLAIM.search(text)
                else "offer" if FIX_OFFER_RE.search(text) else None)
        if kind is None:
            continue
        stamp = _parse_timestamp(comment.get("created_at"))
        if stamp is None:
            untimed = True
            continue
        events.append((stamp, kind, comment.get("html_url")))
    for event in timeline:
        if not isinstance(event, dict):
            continue
        name = event.get("event")
        if name == "assigned":
            if _is_bot_author(event.get("actor")) or _is_bot_author(event.get("assignee")):
                continue
            kind, evidence = "assignment", None
        elif name == "cross-referenced":
            source = event.get("source")
            item = source.get("issue") if isinstance(source, dict) else None
            if not isinstance(item, dict) or not isinstance(item.get("pull_request"), dict):
                continue
            if _is_bot_author(item.get("user")) or _is_bot_author(event.get("actor")):
                continue
            kind, evidence = "linked_pr", item.get("html_url")
        else:
            continue
        stamp = _parse_timestamp(event.get("created_at"))
        if stamp is None:
            untimed = True
            continue
        events.append((stamp, kind, evidence))
    if not events:
        if untimed:
            return {"status": "unknown", "reason": "event_time_missing"}
        age = (current - created).total_seconds() / 3600
        return {"status": "still_free", "age_hours": max(0.0, age)}
    stamp, kind, evidence = min(events, key=lambda e: e[0])
    return {"status": "taken", "kind": kind, "at": stamp.isoformat(),
            "hours": max(0.0, (stamp - created).total_seconds() / 3600),
            "evidence": evidence if isinstance(evidence, str) else None}


def _new_stats():
    return {"issues": 0, "author_offer": 0, "still_free": 0, "unknown": 0,
            "limits": {limit: {"taken": 0, "observed": 0} for limit in LIMITS_HOURS}}


def _count(stats, record):
    stats["issues"] += 1
    status = record.get("status")
    if status == "taken" and record.get("kind") == "author_offer":
        stats["author_offer"] += 1
    elif status == "taken" and type(record.get("hours")) in (int, float):
        for limit in LIMITS_HOURS:
            cell = stats["limits"][limit]
            cell["observed"] += 1
            if record["hours"] <= limit:
                cell["taken"] += 1
    elif status == "still_free":
        stats["still_free"] += 1
        age = record.get("age_hours")
        if type(age) in (int, float):
            for limit in LIMITS_HOURS:
                if age >= limit:
                    stats["limits"][limit]["observed"] += 1
    else:
        stats["unknown"] += 1


def taken_summary(records):
    """Per project and in total, how fast issues were taken (#1442).

    Records carry "repository" and one time_to_taken result. Each project and
    the total get "issues", "author_offer", "still_free", "unknown" and, per
    limit in LIMITS_HOURS, {"taken": x, "observed": y}. author_offer is left
    out of the limit counts (0 hours by definition; the decision rule excludes
    it). For a limit L, "observed" holds the issues whose first-L-hours outcome
    is known: every taken issue and every still_free issue at least L hours old;
    younger still_free issues and unknown records are in neither count.
    """
    projects, total = {}, _new_stats()
    for record in records:
        if not isinstance(record, dict) or not isinstance(record.get("repository"), str):
            continue
        _count(projects.setdefault(record["repository"], _new_stats()), record)
        _count(total, record)
    return {"projects": {repo: projects[repo] for repo in sorted(projects)}, "total": total}
