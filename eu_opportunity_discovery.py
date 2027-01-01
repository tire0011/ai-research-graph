"""Bounded, evidence-based discovery across a curated set of European open AI repos.

The input registry is reviewed, NOT automatically inferred as "all European AI".
The shortlist is not a claim of project impact or maintainer approval.
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import hashlib
import re
import sys
import urllib.error
import urllib.parse
from collections import Counter
from pathlib import Path

from http_util import get_json as shared_get_json
from opportunity_feedback import DEFAULT_LOG, read_feedback_entries
from opportunity_state import (MAINTAINER_ASSOCIATIONS, WORK_CLAIM, LinkedPullRequestLimitExceeded,
                               MAX_CLOSED_PR_OUTCOME_CHECKS, classify,
                               fetch_closed_pr_outcomes, related_pull_requests)
from opportunity_quality_review import (annotate as annotate_quality,
                                        fetch_code_heads, markdown as quality_markdown)

API = "https://api.github.com"
REPO_RE = re.compile(r"^[\w.-]+/[\w.-]+$")
ACTOR_RE = re.compile(r"^[A-Za-z\d](?:[A-Za-z\d-]{0,37}[A-Za-z\d])?$")
MAX_SOURCES = 40
TERMS = re.compile(r"\b(?:bug|fix|fail(?:ure|ing|ed|s)?|broken|regression|test(?:ing|s)?|"
                   r"benchmark|evaluation|performance|memory|dataset|metadata|"
                   r"compatibility|support|implement|improve|documentation|"
                   r"migration|interopera\w*|reproduc\w*|error|missing|incorrect)\b", re.I)
EVIDENCE_TERMS = re.compile(r"\b(?:reproduc\w*|steps to reproduce|expected behavior|"
                            r"acceptance criteria|test case|traceback|failing tests?)\b", re.I)
VOLUNTEER_LABELS = {"good first issue", "help wanted", "up for grabs", "contributions welcome"}
QUESTION_LABELS = {"question", "support", "discussion", "help"}
FRESHNESS_DAYS = 365
ACTIVITY_WINDOW_DAYS = 365
ACTIVITY_CHECK_PULLS = 100
MIN_SOLVABLE_TEXT_CHARS = 120
MAX_SOLVABLE_TASKS = 5
MAX_FREE_AND_SOLVABLE = 10
MAX_FREE_PER_PROJECT = 2
LABELLED_ISSUE_LABELS = ("good first issue", "help wanted")
HARDWARE_NOUN = (r"(?:gpus?|tpus?|cuda|quantum (?:computers?|hardware|processors?|machines?)|"
                 r"gpu clusters?|compute clusters?|supercomputers?|hpc clusters?)")
SPECIAL_ACCESS_RE = re.compile(
    r"\b(?:needs?|requires?|uses?|using|running|run|trains?|training|executes?|execution|"
    r"depends on|only works on|only runs on)\b[^.\n]{0,80}?\b" + HARDWARE_NOUN + r"\b"
    r"|\b" + HARDWARE_NOUN + r"\b[^.\n]{0,40}?\b(?:required|needed|necessary|only)\b"
    r"|\b(?:gated|private|internal|confidential)[ -](?:data|datasets?|models?|weights|"
    r"checkpoints?|repositories|repos?)\b"
    r"|\b(?:requires?|needs?|requests?|apply for) (?:special |exclusive |early |prior )?access\b"
    r"|\baccess to (?:the )?(?:private|gated|internal|confidential)\b", re.I)
HARDWARE_TITLE_RE = re.compile(r"\b" + HARDWARE_NOUN + r"\b", re.I)
DESIGN_DISCUSSION_RE = re.compile(
    r"\b(?:rfc|requests? for comments?|design discussions?|open design|design proposals?|"
    r"should we|what do (?:you|we) think|open questions?|let['’]?s discuss)\b", re.I)
PROBLEM_EVIDENCE_RE = re.compile(
    r"\b(?:reproduc\w*|steps? to reproduce|actual behaviou?r|failing tests?|"
    r"tracebacks?|stack traces?|error messages?|exceptions?|crash(?:es|ed|ing)?)\b", re.I)
EXPECTED_RESULT_RE = re.compile(
    r"\b(?:expected behaviou?r|expected results?|acceptance criteria|test cases?)\b", re.I)
# A shown Python crash: what should happen instead is clear without being written down.
CRASH_RE = re.compile(r"Traceback \(most recent call last\)|"
                      r"^[ \t>]*(?:E[ \t]+)?(?:\w+\.)*[A-Z]\w*(?:Error|Exception):[ \t]*\S[^\n]{0,80}", re.M)
QUESTION_HEADING_RE = re.compile(r"#{1,6}\s*questions?\b", re.I)


def get_json(url):
    return shared_get_json(url, user_agent="european-open-ai-opportunity-pilot")[0]


def validate(config, *, allow_single_owner=False):
    if config.get("schema") != 1 or not isinstance(config.get("repositories"), list):
        raise ValueError("Unsupported source registry")
    sources = config["repositories"]
    if not (1 if allow_single_owner else 2) <= len(sources) <= MAX_SOURCES:
        raise ValueError("Need a bounded multi-repository registry")
    repos = [x.get("repo") for x in sources if isinstance(x, dict)]
    if (len(repos) != len(sources) or any(not isinstance(x, str) or not REPO_RE.fullmatch(x)
                                         for x in repos) or len(set(repos)) != len(repos)):
        raise ValueError("Invalid or duplicate repositories")
    if not allow_single_owner and len({name.split("/")[0].lower() for name in repos}) < 2:
        raise ValueError("Sources must include multiple organizations")
    for x in sources:
        if not isinstance(x.get("area"), str) or not x["area"].strip() or not x.get("region"):
            raise ValueError("Missing source rationale")
        rules = x.get("contribution_rules")
        if rules is not None and (not isinstance(rules, dict) or set(rules) != {
                "maintainer_agreement_before_pr", "ai_disclosure_or_human_written_texts"}):
            raise ValueError("Invalid contribution rules")
    for key, low, high in (("max_issues_per_repo", 1, 30),
                           ("candidate_checks_per_repo", 1, 10),
                           ("max_labelled_issues_per_repo", 0, 10),
                           ("max_new_suggestions", 1, 10)):
        n = config.get(key, 0)
        if type(n) is not int or not low <= n <= high:
            raise ValueError(f"Invalid bound: {key}")
    actor = config.get("actor")
    if not isinstance(actor, str) or not ACTOR_RE.fullmatch(actor):
        raise ValueError("Invalid contributor login")


def _checked_listing(rows, repo, limit):
    """Validate one GitHub issue listing; pull requests are skipped."""
    if not isinstance(rows, list):
        raise ValueError(f"Invalid GitHub issue listing for {repo}")
    issues = []
    for item in rows:
        if not isinstance(item, dict) or type(item.get("number")) is not int:
            raise ValueError(f"Bad GitHub row in {repo}")
        if "pull_request" in item:
            continue
        if item.get("state") != "open" or item.get("html_url") != (
                f"https://github.com/{repo}/issues/{item['number']}"):
            raise ValueError(f"Invalid issue identity in {repo}")
        if not isinstance(item.get("title"), str) or not isinstance(item.get("updated_at"), str):
            raise ValueError(f"Missing issue text/timestamp in {repo}")
        issues.append(item)
        if len(issues) == limit:
            break
    return issues


def list_recent(fetch, repo, limit):
    """Latest updated open issues, explicitly not exhaustive coverage."""
    query = urllib.parse.urlencode({"state": "open", "sort": "updated",
                                    "direction": "desc", "per_page": 100, "page": 1})
    return _checked_listing(fetch(f"{API}/repos/{repo}/issues?{query}"), repo, limit)


def list_labelled(fetch, repo, limit):
    """Open issues labelled for volunteers, including older ones; bounded per label."""
    issues, seen = [], set()
    for label in LABELLED_ISSUE_LABELS:
        if len(issues) >= limit:
            break
        query = urllib.parse.urlencode({"state": "open", "labels": label, "sort": "updated",
                                        "direction": "desc", "per_page": 100, "page": 1})
        rows = _checked_listing(fetch(f"{API}/repos/{repo}/issues?{query}"), repo,
                                limit - len(issues))
        for item in rows:
            if item["number"] not in seen:
                seen.add(item["number"])
                issues.append(item)
    return issues[:limit]


def merged_within(fetch, repo, since):
    """True when any of the ACTIVITY_CHECK_PULLS most recently updated closed pull
    requests was merged at/after `since`; older hidden merges are not seen."""
    query = urllib.parse.urlencode({"state": "closed", "sort": "updated",
                                    "direction": "desc", "per_page": ACTIVITY_CHECK_PULLS})
    rows = fetch(f"{API}/repos/{repo}/pulls?{query}")
    if not isinstance(rows, list):
        raise ValueError(f"Invalid pull request listing for {repo}")
    for pr in rows:
        if not isinstance(pr, dict):
            raise ValueError(f"Invalid pull request row in {repo}")
        merged = _parse_timestamp(pr.get("merged_at"))
        if merged is not None and merged >= since:
            return True
    return False


def drop_dormant_sources(config, fetch=get_json, *, now=None,
                         max_age_days=ACTIVITY_WINDOW_DAYS):
    """Split the registry into repositories kept and dropped for the weekly check.

    A repository is dropped when no recent closed pull request was merged within
    `max_age_days` (default 12 months). A failed check keeps the repository and
    is reported in `errors`. Returns (kept, dropped, errors).
    """
    now = now or dt.datetime.now(dt.timezone.utc)
    if now.tzinfo is None:
        raise ValueError("Current date must be timezone-aware")
    since = now - dt.timedelta(days=max_age_days)
    kept, dropped, errors = [], [], []
    for source in config["repositories"]:
        repo = source["repo"]
        try:
            active = merged_within(fetch, repo, since)
        except (ValueError, TypeError, KeyError, urllib.error.URLError, TimeoutError) as exc:
            errors.append({"repository": repo, "stage": "activity_check",
                           "error": type(exc).__name__})
            kept.append(source)
            continue
        if active:
            kept.append(source)
        else:
            dropped.append({"repository": repo,
                            "reason": "no_merged_pull_request_within_12_months",
                            "checked_on": now.date().isoformat()})
    return kept, dropped, errors


def preliminary_score(item, *, now=None):
    """Transparent, non-scientific triage. Not a proof of an actionable task."""
    text = item["title"] + "\n" + (item.get("body") or "")
    labels = {v.get("name", "").casefold() for v in item.get("labels", [])
              if isinstance(v, dict) and isinstance(v.get("name"), str)}
    score = min(3, len(set(v.group(0).casefold() for v in TERMS.finditer(text))))
    if labels & VOLUNTEER_LABELS:
        score += 3
    if EVIDENCE_TERMS.search(text):
        score += 2
    if item.get("assignees"):
        score -= 2
    if labels & QUESTION_LABELS:
        score -= 4
    try:
        if is_stale(item["updated_at"], now=now):
            score -= 3
    except (ValueError, TypeError):
        score -= 3
    return score


def is_stale(updated_at, *, now=None):
    """Reject old or invalid dates as fresh opportunity evidence."""
    if not isinstance(updated_at, str):
        raise ValueError("Invalid issue update date")
    stamp = dt.datetime.fromisoformat(updated_at.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("Missing timezone on issue update")
    current = now or dt.datetime.now(dt.timezone.utc)
    if current.tzinfo is None:
        raise ValueError("Missing timezone for current time")
    if stamp > current + dt.timedelta(days=1):
        raise ValueError("Issue update date in future")
    return current - stamp > dt.timedelta(days=FRESHNESS_DAYS)


def _literals(matches):
    """Deduplicate matched strings case-insensitively, keeping the literals."""
    unique = {}
    for text in matches:
        unique.setdefault(text.casefold(), text)
    return sorted(unique.values(), key=str.casefold)


def assess_solvability(title, body, labels=()):
    """Rule-based triage: solvable on an ordinary CPU machine without special access?

    Conservative: any exclusion reason makes the candidate 'excluded'; without
    both a described problem and a visible expected result, or a shown Python
    crash, it stays 'unclear', never counted as solvable. Reasons are machine-readable codes with literal
    evidence.
    """
    title = title if isinstance(title, str) else ""
    text = title + "\n" + (body if isinstance(body, str) else "")
    stripped = text.strip()
    label_names = {str(name).casefold() for name in labels}
    reasons, evidence = [], []
    if len(stripped) < MIN_SOLVABLE_TEXT_CHARS:
        reasons.append("too_little_text")
    discussion = (DESIGN_DISCUSSION_RE.search(text)
                  or QUESTION_HEADING_RE.search(text))
    if (label_names & QUESTION_LABELS or discussion
            or title.strip().endswith("?")):
        reasons.append("question_or_design_discussion")
        if discussion:
            evidence.append(discussion.group(0))
        elif title.strip().endswith("?"):
            evidence.append(title.strip())
    hardware = [m.group(0) for m in SPECIAL_ACCESS_RE.finditer(text)]
    hardware += [m.group(0) for m in HARDWARE_TITLE_RE.finditer(title)]
    if hardware:
        reasons.append("special_hardware_or_access")
        evidence.extend(hardware)
    assessment = {"status": "excluded" if reasons else "unclear",
                  "reasons": reasons, "evidence": _literals(evidence),
                  "text_chars": len(stripped)}
    if reasons:
        return assessment
    problem = [m.group(0) for m in PROBLEM_EVIDENCE_RE.finditer(text)]
    expected = [m.group(0) for m in EXPECTED_RESULT_RE.finditer(text)]
    crash = [m.group(0).strip() for m in CRASH_RE.finditer(text)][:3]
    if not crash and (not problem or not expected):
        assessment["reasons"] = ["no_actionable_evidence" if not problem
                                 else "no_visible_expected_result"]
        assessment["evidence"] = _literals(problem)
        return assessment
    assessment["status"] = "solvable"
    assessment["evidence"] = _literals(problem + expected + crash)
    return assessment


def solvable_why(assessment):
    """One human-readable line on why a candidate was judged solvable."""
    evidence = " ".join(assessment["evidence"]).casefold()
    kinds = [label for pattern, label in (
        (r"reproduc|steps? to reproduce", "reproduction steps"),
        (r"traceback|stack trace|error message|exception|crash|error:", "an error message"),
        (r"acceptance criteria|expected behaviou?r|test cases?|failing tests?",
         "acceptance criteria"),
    ) if re.search(pattern, evidence)]
    detail = ", ".join(kinds) if kinds else "actionable detail"
    return ("Solvable on an ordinary CPU machine without special hardware or access; "
            f"the issue text includes {detail}.")


def missing_evidence(title, body):
    """What the solvable rule's checks did not find in this text (#1329): the same
    regexes assess_solvability uses, never a second set of rules. When its
    problem-evidence check fails, both groups are missing (reproduction,
    error_message); when its expected-result check fails, expected_result is.
    An unclear candidate never 'lacks' an item its problem evidence satisfied.
    """
    text = (title if isinstance(title, str) else "") + "\n" + (
        body if isinstance(body, str) else "")
    if CRASH_RE.search(text):
        return []
    missing = []
    if not PROBLEM_EVIDENCE_RE.search(text):
        missing += ["reproduction", "error_message"]
    if not EXPECTED_RESULT_RE.search(text):
        missing.append("expected_result")
    return missing


# Count-line categories for the hold-up pre-filter, in report order. Each
# pre-filtered candidate is counted once per category its reasons hit.
PREFILTER_CATEGORIES = (
    ("stale", ("stale_label", "bot_stale_comment", "stale_comment",
               "bot_close_label", "bot_close_comment")),
    ("claimed", ("assigned", "work_claim")),
    ("fix offered", ("fix_offered_in_comment", "fix_offered_in_issue_body", "fixed_in_comment")),
    ("linked PR", ("cross_referenced_open_pr", "cross_referenced_merged_pr",
                   "cross_referenced_pr_state_unknown")),
    ("maintainer asked to wait", ("maintainer_wontfix", "maintainer_needs_discussion",
                                  "maintainer_duplicate")),
    ("recent agent activity", ("agent_activity_recent",)),
    ("project bot working", ("project_bot_working",)),
)
PREFILTER_CATEGORY_BY_REASON = {reason: category
                                for category, reasons in PREFILTER_CATEGORIES
                                for reason in reasons}


def prefilter_counts(records):
    """Count pre-filtered candidates and their reason categories, in report order."""
    prefiltered = [c for c in records if c.get("prefilter_reasons")]
    categories = Counter()
    for card in prefiltered:
        for category in {PREFILTER_CATEGORY_BY_REASON[r]
                         for r in card["prefilter_reasons"]
                         if r in PREFILTER_CATEGORY_BY_REASON}:
            categories[category] += 1
    return len(prefiltered), {category: categories[category]
                             for category, _ in PREFILTER_CATEGORIES
                             if categories[category]}


def prefilter_count_line(counts):
    """'Pre-filtered: N (stale: a, claimed: b, ...)' from solvability_counts."""
    total = counts.get("prefiltered") or 0
    if not total:
        return None
    parts = ", ".join(f"{category}: {n}"
                      for category, n in (counts.get("prefiltered_reasons") or {}).items())
    return f"Pre-filtered: {total} ({parts})." if parts else f"Pre-filtered: {total}."


# Triage reasons for 'unclear' candidates, in report order (#1315, #1329, #1354).
TRIAGE_REASONS = ("needs_hardware", "status_report", "author_says_no_bug", "scan_report",
                  "model_quality", "feedback_only", "question_or_design_discussion",
                  "maintainer_redirected", "maintainer_says_limited", "handed_over",
                  "approach_undecided", "fixed_awaiting_release")


def triage_count_line(triaged):
    """'Unclear triaged: N (needs_hardware: a, ...)' for the triaged entries."""
    if not triaged:
        return None
    counts = Counter(card.get("reason") for card in triaged)
    order = [r for r in TRIAGE_REASONS if counts[r]] + sorted(
        r for r in counts if r not in TRIAGE_REASONS)
    parts = ", ".join(f"{r}: {counts[r]}" for r in order)
    return f"Unclear triaged: {len(triaged)} ({parts})." if parts else \
        f"Unclear triaged: {len(triaged)}."


# Patch-check statuses whose issues the Nexus patch check cannot test (#1353,
# #1408): left out of 'Solvable tasks' without using up a place, listed as
# not_testable with the stored evidence, and counted as dropped in the yield.
NOT_TESTABLE_STATUSES = {"needs_system_runtime", "python_version"}


def pick_solvable(records, *, limit=MAX_SOLVABLE_TASKS, patch_checks=None):
    """Select solvable 'new' candidates: at most `limit`, at most one per project.

    The rule-based hold-up pre-filter runs first: candidates carrying
    `prefilter_reasons` (set by build) are never ranked, so taken issues do not
    use up the few places on the list; the survivors fill the list going down
    the ranked order until `limit` places are filled or the list runs out. A
    project is one registry repository; ranking prefers more literal actionable
    evidence. Projects whose patch check says needs_system_runtime (#1353) or
    python_version (#1408) are left out (no place used) and returned as
    `not_testable` with the stored evidence. Also returns counts of what was
    excluded and why, including the pre-filtered candidates.
    """
    assessed = [c for c in records
                if c["state"]["status"] == "new" and c.get("solvability")]
    status_counts = Counter(c["solvability"]["status"] for c in assessed)
    reason_counts = Counter(
        reason for c in assessed if c["solvability"]["status"] == "excluded"
        for reason in c["solvability"]["reasons"])
    prefiltered_total, prefiltered_reasons = prefilter_counts(assessed)
    pool = sorted((c for c in assessed if c["solvability"]["status"] == "solvable"
                   and not c.get("prefilter_reasons")),
                  key=lambda c: (-len(c["solvability"]["evidence"]), -c["score"],
                                 c["repository"], c["issue_number"]))

    def check_of(card):
        return _effective_patch(card, patch_checks)
    not_testable = [{k: c[k] for k in ("repository", "issue_number", "issue_url", "title")}
                    | {"evidence": check_of(c)[1]}
                    for c in pool if check_of(c)[0] in NOT_TESTABLE_STATUSES]
    pool = [c for c in pool if check_of(c)[0] not in NOT_TESTABLE_STATUSES]
    chosen, seen = [], set()
    for card in pool:
        if card["repository"] not in seen:
            seen.add(card["repository"])
            chosen.append(card)
            if len(chosen) == limit:
                break
    solvable = [{"repository": c["repository"], "area": c["area"],
                 "issue_number": c["issue_number"], "issue_url": c["issue_url"],
                 "title": c["title"], "why": solvable_why(c["solvability"]),
                 "evidence": c["solvability"]["evidence"]}
                | ({"frame_check": c["solvability"]["frame_check"]} if c["solvability"].get("frame_check") else {})
                for c in chosen]
    counts = {"new_assessed": len(assessed),
              "solvable": status_counts.get("solvable", 0),
              "selected": len(solvable),
              "excluded": status_counts.get("excluded", 0),
              "unclear": status_counts.get("unclear", 0),
              "not_solvable": status_counts.get("not_solvable", 0),
              "not_free": status_counts.get("not_free", 0),
              "excluded_reasons": dict(sorted(reason_counts.items())),
              "prefiltered": prefiltered_total,
              "prefiltered_reasons": prefiltered_reasons,
              "not_testable": len(not_testable),
              "rule": "ordinary CPU machine, no special hardware or access; "
                      "described problem and visible expected result, or a shown Python crash, required"}
    return solvable, counts, not_testable


def age_days(created_at, *, now=None):
    """Whole days since the issue was opened; None when the date is unusable."""
    try:
        stamp = dt.datetime.fromisoformat(str(created_at).replace("Z", "+00:00"))
        current = now or dt.datetime.now(dt.timezone.utc)
        if stamp.tzinfo is None or current.tzinfo is None or stamp > current:
            return None
        return (current - stamp).days
    except ValueError:
        return None


STALE_COMMENT_RE = re.compile(r"\bstale\b", re.I)


def _is_bot_author(user):
    """True when the GitHub author is a bot, not a human."""
    if not isinstance(user, dict):
        return False
    login = user.get("login")
    if isinstance(login, str) and login.casefold().endswith("[bot]"):
        return True
    return user.get("type") == "Bot"


def _parse_timestamp(value):
    """Timezone-aware datetime from a GitHub ISO string; None when unusable."""
    if not isinstance(value, str):
        return None
    try:
        stamp = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp if stamp.tzinfo else None


def judged_entry_active(entry, updated_at):
    """#1439: a dismissed entry with `judged_on` hides its issue until `updated_at`
    has a later date than `judged_on`; the same date or a missing/unusable
    `updated_at` keeps it hidden. No `judged_on`: always active."""
    judged_on = entry.get("judged_on")
    if not judged_on:
        return True
    stamp = _parse_timestamp(updated_at)
    return stamp is None or stamp.date() <= dt.date.fromisoformat(judged_on)


def last_human_activity(issue, comments):
    """Last activity by a human and whether a bot marked the issue stale.

    Returns (timestamp, stale_marked): the ISO timestamp of the most recent
    human activity (issue creation, a human comment, or an issue update not
    explained by a bot comment), or None when no usable human timestamp
    exists; and True when a bot marked the issue stale (a stale label or a
    bot comment mentioning stale) and no human has replied since. Bot
    comments (login ending in [bot] or type Bot) never count as activity.
    """
    human_stamps = []
    created = _parse_timestamp(issue.get("created_at"))
    if created is not None:
        human_stamps.append(created)
    bot_stamps = []
    bot_stale_stamps = []
    human_comment_count = 0
    for comment in comments:
        if not isinstance(comment, dict):
            continue
        stamp = _parse_timestamp(comment.get("created_at"))
        if stamp is None:
            continue
        if _is_bot_author(comment.get("user")):
            bot_stamps.append(stamp)
            body = comment.get("body")
            if isinstance(body, str) and STALE_COMMENT_RE.search(body):
                bot_stale_stamps.append(stamp)
        else:
            human_stamps.append(stamp)
            human_comment_count += 1
    # updated_at counts as human activity unless a bot comment explains it.
    updated = _parse_timestamp(issue.get("updated_at"))
    if updated is not None:
        latest_bot = max(bot_stamps) if bot_stamps else None
        if latest_bot is None or updated > latest_bot:
            human_stamps.append(updated)
    last_human = max(human_stamps) if human_stamps else None
    labels = {str(x.get("name", "")).casefold() for x in issue.get("labels", [])
              if isinstance(x, dict) and isinstance(x.get("name"), str)}
    stale_marked = False
    if bot_stale_stamps:
        last_bot_stale = max(bot_stale_stamps)
        stale_marked = last_human is None or last_human < last_bot_stale
    elif "stale" in labels:
        # No label timestamp in the listing; conservatively treat as stale
        # only when no human comment exists at all.
        stale_marked = human_comment_count == 0
    timestamp = (last_human.isoformat().replace("+00:00", "Z")
                 if last_human is not None else None)
    return timestamp, stale_marked


def pick_free_and_solvable(records, *, now=None, limit=MAX_FREE_AND_SOLVABLE,
                           per_project=MAX_FREE_PER_PROJECT, project_rules=None):
    """At most `limit` free and solvable issues, at most `per_project` per project.

    "Free" reuses the conservative state check (status "new"), "solvable" the
    rule-based triage; candidates the hold-up pre-filter dropped
    (`prefilter_reasons`) are never ranked. Ranking prefers more literal
    evidence. `project_rules` maps repository names to their registry
    contribution rules, shown next to each selected entry.
    """
    pool = sorted((c for c in records if c["state"]["status"] == "new"
                   and (c.get("solvability") or {}).get("status") == "solvable"
                   and not c.get("prefilter_reasons")),
                  key=lambda c: (-len(c["solvability"]["evidence"]), -c["score"],
                                 c["repository"], c["issue_number"]))
    chosen, per_repo = [], Counter()
    for card in pool:
        age = age_days(card.get("created_at"), now=now)
        if age is None or per_repo[card["repository"]] >= per_project:
            continue
        per_repo[card["repository"]] += 1
        entry = {
            "repository": card["repository"], "area": card["area"],
            "issue_number": card["issue_number"], "issue_url": card["issue_url"],
            "title": card["title"], "age_days": age,
            "last_activity_at": (card.get("last_human_activity_at")
                                 or card["updated_at"]),
            "why_free": ("Open, no assignee, no linked open pull request and no comment "
                         "offering to work on it or claiming it (state check: "
                         f"{card['state']['reason']})."),
            "why_solvable": solvable_why(card["solvability"]),
        }
        rules = (project_rules or {}).get(card["repository"])
        if rules is not None:
            entry["project_rules"] = rules
        chosen.append(entry)
        if len(chosen) == limit:
            break
    return chosen


def issue_comments(fetch, repo, item):
    """No partial lists: if comments are too many, abstain, not 'new'."""
    count = item.get("comments")
    if type(count) is not int or count < 0 or count > 100:
        raise ValueError("Incomplete or unknown comment count")
    if not count:
        return []
    url = f"{API}/repos/{repo}/issues/{item['number']}/comments?per_page=100&page=1"
    comments = fetch(url)
    if not isinstance(comments, list) or len(comments) != count:
        raise ValueError("Incomplete comment fetch")
    if any(not isinstance(c, dict) or not isinstance(c.get("user"), dict)
           or not isinstance(c.get("user", {}).get("login"), str) for c in comments):
        raise ValueError("Invalid comment authors")
    return comments


MAINTAINER_VERDICT_RE = re.compile(r"\b(?:wontfix|won['’]t\s+fix|needs?\s+(?:a\s+)?discussion|duplicates?)\b", re.I)
MAINTAINER_AGREEMENT_RE = re.compile(
    r"\b(?:i|we)\s+agree\b|\bagreed\b|\blooks?\s+good\b|\blgtm\b|\bplease\s+go\s+ahead\b|"
    r"\bprs?\s+welcome\b|\bpull\s+requests?\s+welcome\b", re.I)
BOT_CLOSE_RE = re.compile(
    r"\bclos(?:e|es|ed|ing)\b[^.\n]{0,60}\b(?:stale|inactive|inactivity|no\s+(?:recent\s+)?activity)\b"
    r"|\bautomatically\s+clos(?:e|es|ed|ing)\b", re.I)
# Texts offering a fix or test, wider than the #1245/#1278 claim patterns so the
# hold-up re-read matches the full text, not a cut-off preview. A match in a comment
# is fix_offered_in_comment with the comment URL, in the issue body
# fix_offered_in_issue_body (#1380). Case-insensitive; questions that are not
# offers ("has anyone found a fix?") must not match. #1433: a few words or a
# bracket may sit between "I have a" and "fix" ("I have a small (Claude-aided)
# fix ready"), within the same two-group budget so questions stay unmatched.
FIX_OFFER_RE = re.compile(
    r"\bI\s+have\s+a\s+(?:\w+\s+|\([^()\n]{1,40}\)\s*){0,2}fix\b"
    r"|\bfix\w*\s+(?:and|with)\s+(?:a\s+)?tests?\b"
    r"|\bhappy\s+to\s+(?:open|submit)\s+a\s+(?:PR|pull\s+request)\b"
    r"|\bpatch\s+(?:is\s+)?ready\b"
    r"|\bI\s+can\s+send\s+a\s+(?:PR|pull\s+request)\b"
    r"|\bdraft\s+PR\b"
    r"|\b(?:may|can|could)\s+I\s+open\s+(?:a\s+)?(?:PR|pull\s+request)\b"
    r"|\bproposed\s+(?:change|fix|patch|update)s?\s+in\s+my\s+fork\b",
    re.I)
# A comment declaring itself AI-written. Deliberately narrow: disclosure by a human
# account ("Written by Codex on behalf of ...", "ChatGPT assisted with ...") does not
# match, and neither do questions about AI tools.
AI_WRITTEN_RE = re.compile(
    r"\bLLM[ -]generated\b"
    r"|\bAI[ -]assisted\b"
    r"|\bgenerated\s+by\s+(?:Claude|GPT|Codex)\b"
    r"|\bproduced\s+by\s+AI\s+systems?\b",
    re.I)
# The comment reproduces or confirms the reported bug.
REPRODUCES_BUG_RE = re.compile(
    r"\b(?:reproduc\w*|still\s+happens?|happens\s+on\s+main|persists?\b|"
    r"confirm\w*|can\s+confirm|tracebacks?|stack\s+traces?|"
    r"raises?\s+\S*(?:error|exception))\b",
    re.I)
CODE_BLOCK_RE = re.compile(r"```")
AGENT_ACTIVITY_DAYS = 14


# "Fixed now in d3e863c": already repaired, only not closed yet.
FIXED_IN_COMMIT_RE = re.compile(
    r"(?<!not )\b(?:fixed|resolved)\b[^.\n]{0,30}?\b(?:in|by|with)\s+(?:commit\s+)?"
    r"(?:https?://\S+/commit/)?`?(?=[a-f]*\d)[0-9a-f]{7,40}\b", re.I)
# An explicit automation marker (e.g. <!-- bot-autofix -->) plus a plan or fix
# announcement; welcome, stale and CI comments announce neither (#1345).
BOT_MARKER_RE = re.compile(r"<!--[^>]*\b(?:bot|autofix|auto-fix|automation)\b[^>]*-->", re.I)
BOT_PLAN_RE = re.compile(
    r"\b(?:here['’]?s\s+the\s+plan|here\s+is\s+the\s+plan|the\s+plan\s+is\b|plan\s*:)"
    r"|\b(?:i['’]?ll|i\s+will|we['’]?ll|we\s+will|will|going\s+to)\s+"
    r"(?:fix|open|submit|send|handle|patch|work\s+on)\b"
    r"|\bworking\s+on\s+(?:a\s+|the\s+)?(?:fix|patch|pr|pull\s+request)\b"
    r"|\b(?:fix|patch)\s+(?:is\s+)?(?:on\s+the\s+way|coming|in\s+progress|underway)\b", re.I)
# #1408: a named version, commit or pull request already has the fix ...
FIX_NAMED_RE = re.compile(
    r"\b(?:fix(?:ed|es)?|resolved?|patch(?:ed)?)\b[^.\n]{0,40}?\b(?:in|by|with|since|from)\b"
    r"[^.\n]{0,25}?\b(?:v?\d+\.\d+(?:\.\d+)?|#[0-9]+|[0-9a-f]{7,40})\b"
    r"|\bv?\d+\.\d+(?:\.\d+)?\b[^.\n]{0,40}?\b(?:has|have|contains?|includes?|carries|ships?)\b"
    r"[^.\n]{0,30}?\bfix(?:es)?\b"
    r"|\bfix(?:es)?\b[^.\n]{0,30}?\b(?:is|was|lands?|merged|shipped)\b[^.\n]{0,30}?"
    r"\b(?:in|by|with|since)\b[^.\n]{0,25}?\b(?:v?\d+\.\d+(?:\.\d+)?|#[0-9]+|[0-9a-f]{7,40})\b",
    re.I)
# ... but that version is not published yet, so only a maintainer can finish it.
NOT_PUBLISHED_RE = re.compile(
    r"\bnot\s+(?:yet\s+)?(?:on|to|in)\s+PyPI\b"
    r"|\bnot\s+yet\s+(?:released|published|uploaded|out|available)\b"
    r"|\b(?:is|are|was|were|has|have|had)\s+not\s+(?:yet\s+)?(?:been\s+)?"
    r"(?:released|published|uploaded|pushed|out|available)\b"
    r"|\bnot\s+(?:yet\s+)?published\b"
    r"|\bawaiting\s+(?:a\s+)?release\b|\brelease\s+(?:is\s+)?pending\b|\bunreleased\b",
    re.I)


def holdup(entry, issue_json, comments_json, timeline_json, *, now=None):
    """Pure re-read of one 'Free and solvable' entry; returns (ok, reasons, evidence).

    Fails on an assignee, a cross-referenced open or merged PR, a #1245 work claim, a
    stale or bot-close label or comment, a last maintainer comment saying wontfix /
    needs discussion / duplicate, an unmet maintainer-agreement-before-PR project rule,
    a comment offering a fix or test (fix_offered_in_comment) or the issue body
    offering one (fix_offered_in_issue_body), or a text naming the commit that
    already fixed it (fixed_in_comment), or a comment from the
    last AGENT_ACTIVITY_DAYS days that declares itself AI-written and reproduces the bug
    or contains a code block (agent_activity_recent). `evidence` lists the comment URLs
    behind the two comment reasons, quoted in the report."""
    reasons = []
    evidence = []
    if issue_json.get("assignees"):
        reasons.append("assigned")
    for event in timeline_json:
        if not isinstance(event, dict) or event.get("event") != "cross-referenced":
            continue
        source = event.get("source")
        item = source.get("issue") if isinstance(source, dict) else {}
        pr = item.get("pull_request") if isinstance(item, dict) else None
        if not isinstance(pr, dict):
            continue
        if pr.get("merged_at"):
            reasons.append("cross_referenced_merged_pr")
        elif item.get("state") == "open":
            reasons.append("cross_referenced_open_pr")
        elif item.get("state") != "closed":
            reasons.append("cross_referenced_pr_state_unknown")
    texts = [issue_json.get("body")] + [c.get("body") for c in comments_json if isinstance(c, dict)]
    if any(isinstance(t, str) and WORK_CLAIM.search(t) for t in texts):
        reasons.append("work_claim")
    # #1380: an offer in the issue body counts too (flower#8763, clinica#1779);
    # the report line already links the issue, so no comment URL is added.
    body = issue_json.get("body")
    if isinstance(body, str) and FIX_OFFER_RE.search(body):
        reasons.append("fix_offered_in_issue_body")
    labels = {str(x.get("name", "")).casefold() for x in issue_json.get("labels", []) if isinstance(x, dict)}
    for word, code in (("stale", "stale_label"), ("close", "bot_close_label")):
        if any(word in n for n in labels):
            reasons.append(code)
    maintainers = []
    for comment in comments_json:
        if not isinstance(comment, dict):
            continue
        body = comment.get("body")
        if isinstance(body, str):
            bot = _is_bot_author(comment.get("user"))
            if STALE_COMMENT_RE.search(body):
                reasons.append("bot_stale_comment" if bot else "stale_comment")
            if bot and BOT_CLOSE_RE.search(body):
                reasons.append("bot_close_comment")
        if comment.get("author_association") in MAINTAINER_ASSOCIATIONS:
            maintainers.append(comment)
    if maintainers:
        last = max(maintainers, key=lambda c: c.get("created_at") or "")  # ISO-Z strings order
        verdict = MAINTAINER_VERDICT_RE.search(last.get("body") or "")
        if verdict:
            word = verdict.group(0).casefold()
            reasons.append("maintainer_wontfix" if word.startswith(("wontfix", "won")) else
                           "maintainer_needs_discussion" if "discussion" in word else "maintainer_duplicate")
    rules = entry.get("project_rules") if isinstance(entry, dict) else {}
    agreement = rules.get("maintainer_agreement_before_pr") if isinstance(rules, dict) else {}
    if agreement.get("required") is True and not any(MAINTAINER_AGREEMENT_RE.search(c.get("body") or "") for c in maintainers):
        reasons.append("maintainer_agreement_required")
    current = now or dt.datetime.now(dt.timezone.utc)
    if current.tzinfo is None:
        raise ValueError("Current date must be timezone-aware")
    for comment in comments_json:
        if not isinstance(comment, dict):
            continue
        body = comment.get("body")
        if not isinstance(body, str):
            continue
        url = comment.get("html_url")
        link = url if isinstance(url, str) else None
        fixed = FIXED_IN_COMMIT_RE.search(body)
        if fixed or FIX_OFFER_RE.search(body):
            reasons.append("fixed_in_comment" if fixed else "fix_offered_in_comment")
            if link is not None:
                evidence.append(link)
        plan = BOT_PLAN_RE.search(body) if BOT_MARKER_RE.search(body) else None
        if plan:
            reasons.append("project_bot_working")
            evidence.append(json.dumps(plan.group(0), ensure_ascii=False))
            if link is not None:
                evidence.append(link)
        stamp = _parse_timestamp(comment.get("created_at"))
        if (stamp is not None
                and dt.timedelta(0) <= current - stamp <= dt.timedelta(days=AGENT_ACTIVITY_DAYS)
                and AI_WRITTEN_RE.search(body)
                and (REPRODUCES_BUG_RE.search(body) or CODE_BLOCK_RE.search(body))):
            reasons.append("agent_activity_recent")
            if link is not None:
                evidence.append(link)
    return (not reasons, list(dict.fromkeys(reasons)), list(dict.fromkeys(evidence)))


# Rule-based triage of the candidates assess_solvability left 'unclear' (#1315).
# Narrow patterns that return the literal matched quote, so a wrong exclusion is
# easy to spot in the report. A named quantum backend or device is an identifier
# with a digit (Tuna-9, Tuna-17); plain hardware nouns are already excluded by
# assess_solvability as special_hardware_or_access.
NAMED_QUANTUM_DEVICE_RE = re.compile(
    r"\b[\w.+-]*\d[\w.+-]*\b[^.\n]{0,30}?\bquantum\s+(?:backends?|devices?)\b"
    r"|\bquantum\s+(?:backends?|devices?)\b[^.\n]{0,30}?\b[\w.+-]*\d[\w.+-]*\b", re.I)
RUN_DEVICE_WORDS = (r"run|ran|runs|running|jobs?|shots?|measurements?|measured|tests?|tested|"
                    r"testing|benchmarks?|benchmarked|experiments?|executed|execution")
RUNS_ON_DEVICE_RE = re.compile(r"\b(?:" + RUN_DEVICE_WORDS + r")\b", re.I)
# #1329: a digit-named device reported as run on also counts when the text shows
# quantum-computing vocabulary (the issue may not say "quantum backend"), and
# Apple Silicon or mlx count when a failure is reported on them (a plain macOS
# version in an environment block is not enough).
QUANTUM_CONTEXT_RE = re.compile(r"\b(?:quantum|qubits?|cqasm|mid-circuit)\b", re.I)
NAMED_DEVICE_RUN_RE = re.compile(
    r"\b[A-Za-z][\w.+-]*\d[\w.+-]*\b[^.\n]{0,60}?\b(?:" + RUN_DEVICE_WORDS + r")\b"
    r"|\b(?:" + RUN_DEVICE_WORDS + r")\b[^.\n]{0,60}?\b[A-Za-z][\w.+-]*\d[\w.+-]*\b", re.I)
APPLE_TERM = r"(?:Apple\s+Silicon|Apple\s+M\d[\w-]*|mlx(?:-metal)?)"
FAILURE_WORDS = (r"fail\w*|cannot|can't|could\s+not|does\s+not|doesn't|broken|errors?|"
                 r"rais\w*|crash\w*|hang\w*|wrong|missing|not\s+work\w*")
APPLE_FAILURE_RE = re.compile(
    r"\b" + APPLE_TERM + r"\b[^.\n]{0,60}?\b(?:" + FAILURE_WORDS + r")\b"
    r"|\b(?:" + FAILURE_WORDS + r")\b[^.\n]{0,60}?\b" + APPLE_TERM + r"\b", re.I)
FEEDBACK_SELF_RE = re.compile(
    r"\b(?:my|our|some|general|brief|quick|just|only|pure)\s+feedback\b"
    r"|\bthis\s+is\s+(?:just\s+)?feedback\b|\bfeedback\s*(?::|on|about|for)\b", re.I)
TRACEBACK_RE = re.compile(r"\b(?:tracebacks?|stack\s+traces?)\b", re.I)
# #1329: a question addressed to the team, or feedback asked on a design.
QUESTION_TO_TEAM_RE = re.compile(
    r"\bquestions?\s+to\s+(?:the\s+)?(?:[\w.-]+\s+)?team\b", re.I)
ASK_FEEDBACK_WORDS = r"(?:ask\w*\s+for|get|receiv\w*|hear|welcome\w*|appreciat\w*)"
DESIGN_WORDS = r"(?:design|walk\s*through|walkthrough|proposal|approach)"
ASK_FEEDBACK_DESIGN_RE = re.compile(
    r"\b" + DESIGN_WORDS + r"\b[^.\n]{0,80}?\b" + ASK_FEEDBACK_WORDS + r"\s+feedback\b"
    r"|\b" + ASK_FEEDBACK_WORDS + r"\s+feedback\b[^.\n]{0,80}?\b" + DESIGN_WORDS + r"\b", re.I)
REPRO_STEPS_RE = re.compile(r"\b(?:reproduc\w*|steps?\s+to\s+reproduce)\b", re.I)
# Handing the issue to another user. The imperative forms address the reader
# directly; a first-person step-back remark counts only when the comment
# @-mentions a user other than its author.
HANDOVER_IMPERATIVE_RE = re.compile(
    r"\bfeel\s+free\s+to\s+(?:take|pick|grab)\s+(?:it|this|the\s+issue)\s+over\b"
    r"|\b(?:all\s+yours|over\s+to\s+you)\b"
    r"|\b(?:please|you\s+can|happy\s+for\s+you\s+to)\s+(?:take|pick|grab)\s+"
    r"(?:it|this|the\s+issue)\s+over\b", re.I)
HANDOVER_STEPBACK_RE = re.compile(
    r"\bI['’]?m\s+going\s+to\s+step\s+back\b|\bI['’]?ll\s+step\s+back\b"
    r"|\bI\s+am\s+stepping\s+back\b|\bstep(?:ping)?\s+back\s+from\s+"
    r"(?:this|it|the\s+issue)\b", re.I)
MENTION_RE = re.compile(r"(?<![\w.+-])@([A-Za-z\d](?:[A-Za-z\d-]{0,37}[A-Za-z\d])?)")
# A MEMBER, OWNER or COLLABORATOR redirecting the work: a new issue, evidence
# before a pull request, or agreement on the design first.
REDIRECT_NEW_ISSUE_RE = re.compile(
    r"\b(?:could|can|would)\s+you\s+(?:please\s+)?(?:open|file|create)\s+"
    r"(?:a\s+)?(?:new|separate|fresh)\s+issue\b"
    r"|\bplease\s+(?:open|file|create)\s+(?:a\s+)?(?:new|separate)\s+issue\b", re.I)
REDIRECT_AGREE_RE = re.compile(
    r"\bagree\w*\b[^.\n]{0,80}?\bbefore\b[^.\n]{0,40}?\b(?:adding|merg\w*|opening|"
    r"submitting|implement\w*|a\s+pr|pull\s+request)\b", re.I)
EVIDENCE_RE = re.compile(r"\b(?:evidence|proof)\b", re.I)
BEFORE_PR_RE = re.compile(
    r"\b(?:before|prior\s+to)\b[^.\n]{0,60}?\b(?:prs?|pull\s+requests?)\b", re.I)
# #1329: a maintainer saying the maintainers are handling it themselves; a doing
# word is required, "we will consider it" alone does not count.
MAINTAINER_HANDLING_RE = re.compile(
    r"\bwe\s+(?:will|would|['’]ll|are|['’]re|can|could|shall)\b[^.\n]{0,60}?"
    r"\b(?:updat\w+|work\w*\s+on|handl\w+|fix\w*|implement\w+|add\w+|tak\w+\s+care|"
    r"cover\w*|includ\w+|address\w+|publish\w*|release\w*|look\w*\s+into)\b", re.I)

# #1354: five more ways an 'unclear' candidate's own text shows there is no
# patch to write. Narrow patterns that return the literal matched quote, like
# the #1315/#1329 reasons above.
# A title that starts with a digest, changelog or release-notes label followed
# by a date or version; a bug that only mentions such a label ("Weekly digest
# crashes on empty input") does not match.
STATUS_REPORT_TITLE_RE = re.compile(
    r"^\s*(?:(?:weekly|biweekly|monthly|daily)\s+)?"
    r"(?:digests?|changelogs?|change\s*logs?|release\s*notes?)\b"
    r"\s*(?:[-—–:|]+\s*|\s+(?:for|of)\s+)?[vV]?\d[\w.+-]*", re.I)
# The author stating it is not a bug in this project; "not sure if this is a
# bug" matches none of these forms.
NO_BUG_RE = re.compile(
    r"\bnot\s+an?\s+(?:sdk|api|library|framework|package|project|repo|repository|"
    r"code|software|tool|backend|platform|hardware|driver|firmware)\s+bug\b"
    r"|\bnot\s+a\s+bug\b"
    r"|\b(?:is|was|seems?|appears?|looks?)\s+not\s+a\s+bug\b"
    r"|\bisn['’]t\s+a\s+bug\b", re.I)
# Aggregated scanner findings: a scanner term and an aggregation word, and no
# file-and-line reference anywhere in the text (a finding that names one file
# and line is a patchable defect, not a scan report).
SCAN_TERM_RE = re.compile(
    r"\b(?:automated\s+)?static\s+analysis\b"
    r"|\b(?:codeql|semgrep|dependabot|bandit|sonarqube?|sast|code\s+scanning)\b"
    r"|\b(?:security|vulnerability|dependency)\s+scan\w*\b"
    r"|\bscanner\s+findings?\b", re.I)
SCAN_AGGREGATE_RE = re.compile(
    r"\b(?:aggregated?|findings?|totals?|counts?|summary|results?)\b", re.I)
FILE_LINE_RE = re.compile(
    r"\b[\w.+-]+(?:/[\w.+-]+)*\.[A-Za-z]{1,6}\s*:\s*\d+\b|\blines?\s+\d+\b", re.I)
# A complaint about a trained model's output (pronunciation, homographs,
# hallucinations), not about code crashing.
MODEL_QUALITY_RE = re.compile(
    r"\b(?:models?|tts|voices?|checkpoints?|weights?)\b[^.\n]{0,60}?"
    r"\b(?:pronounc\w*|homograph\w*|hallucinat\w*|mispronounc\w*)\b"
    r"|\b(?:pronounc\w*|homograph\w*|hallucinat\w*|mispronounc\w*)\b[^.\n]{0,60}?"
    r"\b(?:models?|tts|voices?|checkpoints?|weights?)\b", re.I)
# A MEMBER, OWNER or COLLABORATOR saying the project can do little about it;
# the same words from other users do not count (association gate below).
MAINTAINER_LIMITED_RE = re.compile(
    r"\bonly\s+so\s+much\s+(?:we|you|they)\s+(?:can|could)\s+do\b"
    r"|\b(?:not\s+much|little|nothing|so\s+little)\s+(?:we|you)\s+(?:can|could)\s+(?:do|help)\b"
    r"|\b(?:we|you)\s+(?:can|could)\s+(?:do|help)\s+(?:only\s+so\s+much|not\s+much|little|nothing)\b"
    r"|\b(?:out\s+of\s+our\s+hands|beyond\s+our\s+control|nothing\s+we\s+can\s+do)\b", re.I)
# #1365: alternative fixes named as open ('either we should ... or we should ...'), no maintainer choice.
APPROACH_UNDECIDED_RE = re.compile(
    r"\beither\b[^.\n]{0,100}?\b(?:should|could|would)\b[^.\n]{0,140}?\bor\b"
    r"[^.\n]{0,100}?\b(?:should|could|would)\b[^.\n]{0,80}", re.I)
APPROACH_CHOSEN_RE = re.compile(
    r"\b(?:let['’]?s|we['’]?ll|we\s+(?:will|should|can|shall))\s+(?:fix|implement|add|"
    r"update|change|go|do|choose|pick|work)\b|\bgo(?:ing)?\s+with\b"
    r"|\bwe\s+(?:choose|chose|pick|picked|decided|agree|agreed)\b", re.I)


def _addressed_to_other(comment, body):
    """True when the comment @-mentions a user other than its author."""
    author = (comment.get("user") or {}).get("login")
    mentions = MENTION_RE.findall(body)
    return bool(mentions) and (not isinstance(author, str)
                               or any(m.casefold() != author.casefold() for m in mentions))


def triage_unclear(issue, comments):
    """Rule-based triage of one candidate assess_solvability left 'unclear' (#1315).

    Pure function of the issue JSON and its comments; returns {"reason": code,
    "quote": literal matched text} for the first matching reason, or None.
    Precedence: needs_hardware (runs on a named quantum backend or device, on a
    digit-named device in quantum-computing text, or a failure on Apple Silicon
    or mlx), status_report (the title starts with a digest, changelog or
    release-notes label followed by a date or version), author_says_no_bug (the
    author states it is not a bug in this project), scan_report (aggregated
    scanner findings that name no file and line), model_quality (a complaint
    about a trained model's output, no traceback and no code block),
    feedback_only (text calls itself feedback, no code block, traceback
    or expected result), question_or_design_discussion (a question to the team or
    feedback asked on a design, no traceback or steps to reproduce), handed_over
    (a comment hands the issue over; wins over maintainer_redirected), then
    maintainer_redirected (a MEMBER/OWNER/COLLABORATOR comment asks for a new
    issue, evidence before a PR, design agreement first, or says the maintainers
    are handling it themselves), then maintainer_says_limited (a
    MEMBER/OWNER/COLLABORATOR comment says the project can do little about it).
    """
    if not isinstance(issue, dict):
        return None
    title, body = issue.get("title"), issue.get("body")
    text = (title if isinstance(title, str) else "") + "\n" + (
        body if isinstance(body, str) else "")
    hardware = NAMED_QUANTUM_DEVICE_RE.search(text)
    if hardware is None and QUANTUM_CONTEXT_RE.search(text):
        hardware = NAMED_DEVICE_RUN_RE.search(text)
    if hardware and RUNS_ON_DEVICE_RE.search(text):
        return {"reason": "needs_hardware", "quote": hardware.group(0)}
    apple = APPLE_FAILURE_RE.search(text)
    if apple is not None:
        return {"reason": "needs_hardware", "quote": apple.group(0)}
    status = STATUS_REPORT_TITLE_RE.search(title if isinstance(title, str) else "")
    if status is not None:
        return {"reason": "status_report", "quote": status.group(0)}
    no_bug = NO_BUG_RE.search(text)
    if no_bug is not None:
        return {"reason": "author_says_no_bug", "quote": no_bug.group(0)}
    scan = SCAN_TERM_RE.search(text)
    if (scan is not None and SCAN_AGGREGATE_RE.search(text)
            and not FILE_LINE_RE.search(text)):
        return {"reason": "scan_report", "quote": scan.group(0)}
    quality = MODEL_QUALITY_RE.search(text)
    if (quality is not None and not TRACEBACK_RE.search(text)
            and not CODE_BLOCK_RE.search(text)):
        return {"reason": "model_quality", "quote": quality.group(0)}
    feedback = FEEDBACK_SELF_RE.search(text)
    if (feedback and not CODE_BLOCK_RE.search(text) and not TRACEBACK_RE.search(text)
            and not EXPECTED_RESULT_RE.search(text)):
        return {"reason": "feedback_only", "quote": feedback.group(0)}
    question = QUESTION_TO_TEAM_RE.search(text) or ASK_FEEDBACK_DESIGN_RE.search(text)
    if question and not TRACEBACK_RE.search(text) and not REPRO_STEPS_RE.search(text):
        return {"reason": "question_or_design_discussion", "quote": question.group(0)}
    return triage_comment_reasons(issue, comments)


def triage_comment_reasons(issue, comments):
    """Triage reasons (fixed_awaiting_release #1408, approach_undecided #1365,
    handed_over, maintainer_redirected, maintainer_says_limited); build() also
    applies them to candidates first judged solvable (#1345). Precedence:
    fixed_awaiting_release, approach_undecided, handed_over,
    maintainer_redirected, maintainer_says_limited. fixed_awaiting_release needs
    both statements in the issue text or in one maintainer comment: a named
    version, commit or pull request has the fix, and that version is not
    published yet."""
    issue = issue if isinstance(issue, dict) else {}
    rows = [c for c in (comments if isinstance(comments, list) else [])
            if isinstance(c, dict)]

    def bodies():
        for c in rows:
            body = c.get("body")
            if isinstance(body, str) and not _is_bot_author(c.get("user")):
                yield c, body
    text = "\n".join(v for v in (issue.get("title"), issue.get("body"))
                     if isinstance(v, str))
    for body in [text] + [b for c, b in bodies()
                          if c.get("author_association") in MAINTAINER_ASSOCIATIONS]:
        fix = FIX_NAMED_RE.search(body)
        pending = NOT_PUBLISHED_RE.search(body) if fix else None
        if fix and pending:
            return {"reason": "fixed_awaiting_release", "quote": pending.group(0)}
    open_choice = APPROACH_UNDECIDED_RE.search(text)
    if open_choice is not None and not any(
            c.get("author_association") in MAINTAINER_ASSOCIATIONS
            and APPROACH_CHOSEN_RE.search(b) for c, b in bodies()):
        return {"reason": "approach_undecided", "quote": open_choice.group(0)}
    for comment, body in bodies():  # handed_over is checked before maintainer_redirected
        handover = HANDOVER_IMPERATIVE_RE.search(body)
        if handover is None and _addressed_to_other(comment, body):
            handover = HANDOVER_STEPBACK_RE.search(body)
        if handover:
            return {"reason": "handed_over", "quote": handover.group(0)}
    for comment, body in bodies():
        if comment.get("author_association") not in MAINTAINER_ASSOCIATIONS:
            continue
        redirect = (REDIRECT_NEW_ISSUE_RE.search(body) or REDIRECT_AGREE_RE.search(body)
                    or MAINTAINER_HANDLING_RE.search(body))
        if redirect is None and EVIDENCE_RE.search(body) and BEFORE_PR_RE.search(body):
            redirect = BEFORE_PR_RE.search(body)
        if redirect:
            return {"reason": "maintainer_redirected", "quote": redirect.group(0)}
    for comment, body in bodies():
        if comment.get("author_association") not in MAINTAINER_ASSOCIATIONS:
            continue
        limited = MAINTAINER_LIMITED_RE.search(body)
        if limited:
            return {"reason": "maintainer_says_limited", "quote": limited.group(0)}
    return None


def unclear_group(title, body):
    """0 when the text has both a code block and a stated expected result, else 1."""
    text = (title if isinstance(title, str) else "") + "\n" + (
        body if isinstance(body, str) else "")
    return 0 if CODE_BLOCK_RE.search(text) and EXPECTED_RESULT_RE.search(text) else 1


def order_unclear_entries(records, groups, patch_ranks=None):
    """Reorder the remaining 'unclear' entries of all_reviewed (#1315): group 0
    (both a code block and a stated expected result) first, then group 1; within
    each group one entry per project in turn, projects in the order their first
    entry appears. `groups` maps issue_url to 0 or 1; `patch_ranks` maps issue_url
    to 0 (patch-checkable), 1 (unknown), 2 (not) and stably partitions the unclear
    entries by rank, order kept inside each rank (#1331). Other statuses keep
    their positions. Returns a new list.
    """
    def unclear(card):
        return (card.get("solvability") or {}).get("status") == "unclear"
    pending = [c for c in records if unclear(c)]
    position = {id(c): i for i, c in enumerate(records)}
    ordered = []
    for group in (0, 1):
        by_project = {}
        for card in pending:
            if groups.get(card.get("issue_url"), 1) == group:
                by_project.setdefault(card["repository"], []).append(card)
        projects = sorted(by_project, key=lambda r: position[id(by_project[r][0])])
        for round_no in range(max((len(v) for v in by_project.values()), default=0)):
            ordered.extend(by_project[r][round_no] for r in projects
                           if round_no < len(by_project[r]))
    if patch_ranks:
        ranks = ([], [], [])
        for card in ordered:
            ranks[patch_ranks.get(card.get("issue_url"), 2)].append(card)
        ordered = ranks[0] + ranks[1] + ranks[2]
    deal = iter(ordered)
    return [next(deal) if unclear(c) else c for c in records]


# #1364: spend the full-check budget on fresh bugs in testable projects.
FRESH_ISSUE_DAYS = 90
BUG_LABEL_RE = re.compile(r"\bbugs?\b", re.I)
MIN_CHECKS_PER_PROJECT = 2
YIELD_CHECKS_BEFORE_MINIMUM = 15
YIELD_HISTORY_DAYS = 14
CHECK_FAILED_REASONS = {"source_or_pr_check_failed", "linked_pr_review_budget_exceeded"}
# #1433/#1439: issues skipped before the full check (an open pull request names
# them, or a judged_unusable_until_change feedback entry still hides them) are
# not full checks either, so the yield table never counts them.
UNCHECKED_REASONS = CHECK_FAILED_REASONS | {"open_pr_mentions_issue", "judged_unusable_until_change"}


def fresh_bug_rank(item, *, now=None):
    """Check order inside one project (#1364): 0 = fresh (90 days) with a bug
    label, traceback or code block; 1 = other fresh; 2 = older or undated.
    Old issues move back, not out."""
    created = _parse_timestamp(item.get("created_at"))
    current = now or dt.datetime.now(dt.timezone.utc)
    if (created is None or created.tzinfo is None or current.tzinfo is None
            or not current - dt.timedelta(days=FRESH_ISSUE_DAYS) <= created <= current):
        return 2
    labels = " ".join(str(x.get("name", "")) for x in item.get("labels") or [] if isinstance(x, dict))
    body = item.get("body")
    text = str(item.get("title") or "") + "\n" + (body if isinstance(body, str) else "")
    return 0 if (BUG_LABEL_RE.search(labels) or TRACEBACK_RE.search(text)
                 or CODE_BLOCK_RE.search(text)) else 1


def source_yield(records, patch_checks=None):
    """Per-project yield of the full check, from stored records only (#1364):
    {repo: {"checked", "solvable", "dropped": {reason: n}, "patch_checkable"}}.
    Only fully checked records count; the rest are dropped once per reason
    carried. Missing data stays "unknown", never zero; no records means absent.
    "Solvable" applies the same patch-check filter as pick_solvable (#1380): a
    needs_system_runtime or python_version issue is dropped as "not_testable",
    so the table agrees with 'Solvable tasks' (rai#906, taranis-ai#1476)."""
    stats = {}
    for card in records:
        repo = card.get("repository") if isinstance(card, dict) else None
        if not isinstance(repo, str):
            continue
        state = card.get("state") or {}
        if state.get("reason") in UNCHECKED_REASONS:
            continue
        entry = stats.setdefault(repo, {"checked": 0, "solvable": 0, "dropped": {}})
        entry["checked"] += 1
        solvability = card.get("solvability") or {}
        status = solvability.get("status")
        if (state.get("status") == "new" and status == "solvable"
                and not card.get("prefilter_reasons")):
            if _effective_patch(card, patch_checks)[0] in NOT_TESTABLE_STATUSES:
                # #1380: count what 'Solvable tasks' leaves out as dropped, not solvable.
                entry["dropped"]["not_testable"] = entry["dropped"].get("not_testable", 0) + 1
                continue
            entry["solvable"] += 1
            continue
        reasons = [state.get("reason") or "unknown"] if state.get("status") != "new" else []
        reasons.extend(card.get("prefilter_reasons") or [])
        if status in {"excluded", "not_solvable", "not_free"}:
            reasons.extend(solvability.get("reasons") or ["unknown"])
        elif status == "unclear" and state.get("status") == "new":
            reasons.append("unclear")
        for reason in dict.fromkeys(map(str, reasons)) or ("unknown",):
            entry["dropped"][reason] = entry["dropped"].get(reason, 0) + 1
    for repo, entry in stats.items():
        entry["patch_checkable"] = ((patch_checks or {}).get(repo) or {}).get("status") or "unknown"
    return stats


def supply_query(repo, today):
    """Search query for a project's free fresh bugs (#1390): open, unassigned, not linked
    to a pull request, created in the last FRESH_ISSUE_DAYS days. An upper bound:
    -linked:pr misses pull requests that only mention an issue."""
    if not isinstance(repo, str) or not REPO_RE.fullmatch(repo) or type(today) is not dt.date:
        raise ValueError("Invalid repository or date")
    since = (today - dt.timedelta(days=FRESH_ISSUE_DAYS)).isoformat()
    return f"repo:{repo} is:issue is:open no:assignee -linked:pr created:>={since}"


def fetch_supply(fetch, repo, *, today):
    """One search request reading only total_count (#1390); per_page=1 stays within
    the search rate limit. A failed request, an invalid response or
    incomplete_results gives "unknown", never 0, and never fails the run."""
    try:
        query = urllib.parse.urlencode({"q": supply_query(repo, today), "per_page": 1})
        data = fetch(f"{API}/search/issues?{query}")
        if (not isinstance(data, dict) or type(data.get("total_count")) is not int
                or data.get("incomplete_results")):
            raise ValueError(f"Invalid search response for {repo}")
        return data["total_count"]
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, urllib.error.URLError, TimeoutError):
        return "unknown"


# #1433: issue references an open pull request title or body can make. HTML
# comments (pull request templates) and fenced code blocks are removed first.
HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
CODE_FENCE_RE = re.compile(r"```.*?```|~~~.*?~~~", re.S)
ISSUE_URL_REF_RE = re.compile(r"https://github\.com/([\w.-]+)/([\w.-]+)/issues/([1-9]\d*)")
REPO_ISSUE_REF_RE = re.compile(r"(?<![\w.-])([\w.-]+)/([\w.-]+)#([1-9]\d*)\b")
BARE_ISSUE_REF_RE = re.compile(r"(?<![\w./#-])#([1-9]\d*)\b")
OPEN_PR_LISTING_PAGES = 2  # open-PR listing pages per project and run (#1433)


def issues_named_by_open_prs(repo, pulls):
    """Map issue number -> pull request number (#1433): the issues the open
    pull requests name in their title or body. Accepts `#123`, `owner/repo#123`
    for the same repository (case-insensitive) and the full issue URL; ignores
    references to other repositories, numbers inside code blocks and HTML
    comments. When several pull requests name the same issue, the first row in
    `pulls` wins (the listing is newest first). Pure function; unusable rows
    are skipped.
    """
    if not isinstance(repo, str) or not REPO_RE.fullmatch(repo):
        raise ValueError("Invalid repository")
    target = tuple(part.casefold() for part in repo.split("/"))
    named = {}
    for pr in pulls if isinstance(pulls, list) else []:
        if (not isinstance(pr, dict) or type(pr.get("number")) is not int
                or pr.get("state") not in (None, "open")):
            continue
        text = "\n".join(v for v in (pr.get("title"), pr.get("body"))
                         if isinstance(v, str))
        text = CODE_FENCE_RE.sub(" ", HTML_COMMENT_RE.sub(" ", text))
        found = {int(m.group(3)) for m in ISSUE_URL_REF_RE.finditer(text)
                 if tuple(p.casefold() for p in m.groups()[:2]) == target}
        found |= {int(m.group(3)) for m in REPO_ISSUE_REF_RE.finditer(text)
                  if tuple(p.casefold() for p in m.groups()[:2]) == target}
        found |= {int(m.group(1)) for m in BARE_ISSUE_REF_RE.finditer(text)}
        for issue in found:
            named.setdefault(issue, pr["number"])
    return named


def fetch_open_pr_issue_map(fetch, repo):
    """Issues named by the project's open pull requests (#1433), listed newest
    first, 100 per page, at most OPEN_PR_LISTING_PAGES pages per project and
    run. Returns ({issue number: PR number}, status): "ok", "partial" when the
    last page read was full (more pages may exist; what was read is used), or
    "unknown" when a request failed or a row was invalid — the caller then
    skips no issue for this project. Never raises.
    """
    rows, status = [], "ok"
    try:
        for page in range(1, OPEN_PR_LISTING_PAGES + 1):
            query = urllib.parse.urlencode({"state": "open", "sort": "created",
                                            "direction": "desc", "per_page": 100,
                                            "page": page})
            batch = fetch(f"{API}/repos/{repo}/pulls?{query}")
            if not isinstance(batch, list):
                raise ValueError(f"Invalid open pull request listing for {repo}")
            for row in batch:
                if (not isinstance(row, dict) or type(row.get("number")) is not int
                        or not isinstance(row.get("title"), str)
                        or not isinstance(row.get("body"), (str, type(None)))
                        or row.get("state") != "open"
                        or row.get("html_url") != (f"https://github.com/{repo}"
                                                   f"/pull/{row['number']}")):
                    raise ValueError(f"Bad open pull request row in {repo}")
            rows.extend(batch)
            if len(batch) < 100:
                break
        else:
            status = "partial"
    except (ValueError, TypeError, KeyError, IndexError, AttributeError,
            urllib.error.URLError, TimeoutError):
        return {}, "unknown"
    return issues_named_by_open_prs(repo, rows), status


def issue_yield_statuses(records, patch_checks=None):
    """Per-issue outcome of one run (#1390): {repo: {"<repo>#<n>": "solvable" | "dropped"}},
    with source_yield's filters (failed checks left out, a needs_system_runtime
    or python_version project's solvable issue counts as dropped)."""
    statuses = {}
    for card in records:
        repo = card.get("repository") if isinstance(card, dict) else None
        number = card.get("issue_number")
        if not isinstance(repo, str) or type(number) is not int:
            continue
        state = card.get("state") or {}
        if state.get("reason") in UNCHECKED_REASONS:
            continue
        solvable = (state.get("status") == "new"
                    and (card.get("solvability") or {}).get("status") == "solvable"
                    and not card.get("prefilter_reasons")
                    and _effective_patch(card, patch_checks)[0] not in NOT_TESTABLE_STATUSES)
        statuses.setdefault(repo, {})[f"{repo}#{number}"] = "solvable" if solvable else "dropped"
    return statuses


def sum_yield(history, current, *, today):
    """Yield per project over the stored runs of the last YIELD_HISTORY_DAYS days plus the
    current run (#1390), each issue once with its newest status: {repo: {"checked": n,
    "solvable": m}}; `history` is {repo: [{"on": date, "issues": {key: status}}]}.
    Projects without a check in the window are absent."""
    runs = []
    for repo, entries in (history or {}).items():
        for entry in entries if isinstance(entries, list) else []:
            try:
                day = dt.date.fromisoformat(str(entry.get("on")))
                issues = entry.get("issues")
            except (ValueError, AttributeError):
                continue
            if isinstance(issues, dict) and 0 <= (today - day).days < YIELD_HISTORY_DAYS:
                runs.append((day, repo, issues))
    runs.extend((today, repo, issues) for repo, issues in (current or {}).items()
                if isinstance(issues, dict))
    merged = {}
    for _, repo, issues in sorted(runs, key=lambda run: run[0]):  # newest check wins
        for key, status in issues.items():
            if isinstance(key, str) and status in ("solvable", "dropped"):
                merged.setdefault(repo, {})[key] = status
    return {repo: {"checked": len(slot),
                   "solvable": sum(1 for s in slot.values() if s == "solvable")}
            for repo, slot in merged.items()}


def allocate_checks(projects, budget):
    """Split the full-check budget by measured yield (#1364); `projects` holds
    dicts with "repository", "checked", "solvable", "patch_checkable" and optional
    "supply" (#1390). Every
    project keeps MIN_CHECKS_PER_PROJECT checks; the rest is shared per round,
    "yes" first, then "unknown", by solvable count then name. A project with
    YIELD_CHECKS_BEFORE_MINIMUM checks and no solvable issue, or with supply 0,
    stays at the minimum; "unknown" or missing supply changes nothing.
    Deterministic, never exceeds `budget`; too small for all minimums:
    least-checked first, rotating between runs. Returns {repository: checks}."""
    projects = sorted((p for p in projects if isinstance(p, dict)
                       and isinstance(p.get("repository"), str)), key=lambda p: p["repository"])
    if not projects or type(budget) is not int or budget <= 0:
        return {}
    if budget < MIN_CHECKS_PER_PROJECT * len(projects):
        allocation, left = {}, budget
        for p in sorted(projects, key=lambda p: (p.get("checked") or 0, p["repository"])):
            give = min(MIN_CHECKS_PER_PROJECT, left)
            if give <= 0:
                break
            allocation[p["repository"]] = give
            left -= give
        return allocation
    allocation = {p["repository"]: MIN_CHECKS_PER_PROJECT for p in projects}
    rest = budget - MIN_CHECKS_PER_PROJECT * len(projects)
    rounds = [sorted((p for p in projects if p.get("patch_checkable") == tier
                      and not ((p.get("checked") or 0) >= YIELD_CHECKS_BEFORE_MINIMUM
                               and not (p.get("solvable") or 0))
                      and p.get("supply") != 0),
                     key=lambda p: (-(p.get("solvable") or 0), p["repository"]))
              for tier in ("yes", "unknown")]
    pool = [p for tier in rounds for p in tier]
    while rest > 0 and pool:
        for p in pool:
            if rest <= 0:
                break
            allocation[p["repository"]] += 1
            rest -= 1
    return allocation


PATCH_TEST_FILE_RE = re.compile(r"(?:^|/)(?:test_[^/]*\.py|[^/]*_test\.py)$")
INSTALL_FILE_NAMES = ("pyproject.toml", "setup.py")
NOT_SOURCE_NAMES = ("setup.py", "conftest.py", "__init__.py")
# ROS system runtime evidence (#1353) the plain Python patch check cannot
# install: a package.xml manifest in the file list, or a ROS dependency /
# documented ROS 2 install step in the root pyproject.toml; a bare mention is not
# enough. ROS only, for now.
ROS_MANIFEST_NAME = "package.xml"
ROS_RUNTIME_RE = re.compile(
    r"\b(?:rclpy|rospy|rosdep|ros2|ament_[a-z_]+)\b"
    r"|\binstall\w*\b[^.\n]{0,60}\bROS[ -]?2\b|\bROS[ -]?2\b[^.\n]{0,60}\binstall\w*\b",
    re.I)
REQUIRES_PYTHON_RE = re.compile(r"requires-python\s*=\s*[\"']([^\"']+)[\"']")
SPECIFIER_RE = re.compile(r"(===|==|!=|<=|>=|~=|<|>)\s*(\d+(?:\.\d+)*)(\.\*)?")


# Python 3.<minor> versions the Nexus patch check can run
# (agent-lab scripts/external_check.py, same list).
PATCH_CHECK_MINORS = (12, 13, 14, 11, 10)


def _specifier_allows(op, version, star, target):
    """Whether target satisfies one requires-python clause; None if unparseable."""
    if star and op not in ("==", "!="):
        return None
    n = max(len(target), len(version))
    a, b = target + (0,) * (n - len(target)), version + (0,) * (n - len(version))
    cmp = (a > b) - (a < b)
    if op == "~=":
        return None if len(version) < 2 else cmp >= 0 and a[:len(version) - 1] == version[:-1]
    equal = a[:len(version)] == version if star else cmp == 0
    return {"==": equal, "===": equal, "!=": not equal, ">=": cmp >= 0,
            "<=": cmp <= 0, ">": cmp > 0, "<": cmp < 0}.get(op)


def _python_allowed(pyproject_text):
    """True when requires-python allows a Python the patch check can run
    (PATCH_CHECK_MINORS); unparseable passes."""
    match = REQUIRES_PYTHON_RE.search(pyproject_text if isinstance(pyproject_text, str) else "")
    if not match:
        return True
    clauses = [found for clause in match.group(1).split(",")
               if (found := SPECIFIER_RE.fullmatch(clause.strip()))]

    def allows(found, minor):
        version = tuple(map(int, found.group(2).split(".")))
        # x.y stands for its newest patch release, so ">=3.13.2" allows 3.13.
        return any(_specifier_allows(found.group(1), version, bool(found.group(3)), target) is not False
                   for target in ((3, minor), (3, minor, 99)))
    return any(all(allows(found, minor) for found in clauses) for minor in PATCH_CHECK_MINORS)


MAX_NESTED_PYPROJECTS = 5  # #1408: nested pyproject.toml reads per project and run


def _dirname(path):
    return path.rsplit("/", 1)[0] if "/" in path else ""


def _nearest_installable(test, installable):
    """Nearest folder above a test file that has a pyproject.toml or setup.py."""
    folder = _dirname(test)
    while folder and folder not in installable:
        folder = _dirname(folder)
    return folder if folder in installable else None


def _test_folders(paths):
    """Installable folders that are the nearest one above a Python test file (#1408)."""
    installable = {_dirname(p) for p in paths if p.rsplit("/", 1)[-1] in INSTALL_FILE_NAMES}
    return sorted({f for f in (_nearest_installable(p, installable) for p in paths
                               if PATCH_TEST_FILE_RE.search(p)) if f is not None})


def _folder_verdicts(paths, root_text, nested):
    """requires-python verdict per installable folder with tests (#1408):
    {"folder", "pyproject", "excludes"} — excludes is True only when that
    folder's own pyproject.toml has a readable requires-python excluding
    every PATCH_CHECK_MINORS version; a missing, unreadable or unparseable one never excludes."""
    paths = {p for p in paths if isinstance(p, str)}
    verdicts = []
    for folder in _test_folders(paths):
        pyproject = f"{folder}/pyproject.toml" if folder else "pyproject.toml"
        text = root_text if not folder else (nested or {}).get(folder)
        present = pyproject in paths
        verdicts.append({"folder": folder, "pyproject": pyproject if present else None,
                         "excludes": bool(present and isinstance(text, str)
                                          and not _python_allowed(text))})
    return verdicts


def patch_checkable(paths, pyproject_text, nested_pyprojects=None):
    """Whether the Nexus patch check can test a patch in one project (#1331).

    Pure function of the file list, the root pyproject.toml text (None when
    absent) and `nested_pyprojects` — a mapping of nested installable folder to
    its pyproject.toml text (None when absent or unreadable) (#1408); returns
    (status, paths) — the status and the paths that led to it:
    "unknown" (paths is None: request failed or tree truncated),
    "needs_system_runtime" (#1353: a ROS package.xml manifest in the file list
    or a ROS dependency / install step in the root pyproject.toml; the path or
    quote is stored; checked first, a bare ROS mention is not enough),
    "no_python_tests" (no test_*.py or *_test.py), "python_version" (#1408:
    every installable folder with tests excludes every PATCH_CHECK_MINORS version;
    their pyproject.toml paths are stored), "mixed" (#1408: the folders with
    tests differ — some exclude them all, some do not; the excluding folders'
    pyproject.toml paths are stored and issue_patch_status refines per issue),
    "yes" (every test file has a nearest installable folder — pyproject.toml or
    setup.py — above it that also holds package source: a non-test .py file, not
    setup.py/conftest.py/__init__.py, in a directory with __init__.py, outside
    any nested installable folder), else "tests_outside_package" with the
    offending test files in paths.
    """
    if paths is None:
        return "unknown", []
    paths = {p for p in paths if isinstance(p, str)}
    manifests = sorted(p for p in paths if p.rsplit("/", 1)[-1] == ROS_MANIFEST_NAME)
    if manifests:
        return "needs_system_runtime", manifests[:3]
    runtime = ROS_RUNTIME_RE.search(pyproject_text if isinstance(pyproject_text, str) else "")
    if runtime:
        return "needs_system_runtime", [runtime.group(0)]

    installable = {_dirname(p) for p in paths
                   if p.rsplit("/", 1)[-1] in INSTALL_FILE_NAMES}
    tests = sorted(p for p in paths if PATCH_TEST_FILE_RE.search(p))
    if not tests:
        return "no_python_tests", []
    # #1408: requires-python is read per installable folder with tests, not
    # only at the root; a folder without a readable requires-python (setup.py
    # only, failed request, unparseable text) never excludes.
    verdicts = _folder_verdicts(paths, pyproject_text, nested_pyprojects)
    excluding = [v for v in verdicts if v["excludes"]]
    if excluding and len(excluding) == len(verdicts):
        return "python_version", sorted(v["pyproject"] for v in excluding)
    if excluding:
        return "mixed", sorted(v["pyproject"] for v in excluding)

    def has_source(folder):
        for path in paths:
            if (not path.endswith(".py") or PATCH_TEST_FILE_RE.search(path)
                    or path.rsplit("/", 1)[-1] in NOT_SOURCE_NAMES
                    or folder and not path.startswith(folder + "/")):
                continue
            inner = _dirname(path)
            while inner and inner != folder:
                if inner in installable:
                    break
                inner = _dirname(inner)
            parent = _dirname(path)
            if inner == folder and (f"{parent}/__init__.py" if parent
                                    else "__init__.py") in paths:
                return True
        return False

    def checkable(test):
        folder = _nearest_installable(test, installable)
        return folder is not None and has_source(folder)

    outside = [t for t in tests if not checkable(t)]
    return ("tests_outside_package", outside) if outside else ("yes", tests)


def fetch_patch_check(fetch, repo):
    """Patch-check status for one project from one git-tree request (#1331);
    a failed or truncated request, or an undecodable root pyproject.toml, marks
    the project "unknown" in patch_checks; the run never fails. #1408: the
    requires-python of each installable folder with tests is read too — at most
    MAX_NESTED_PYPROJECTS nested pyproject.toml files per project and run, each
    fetched at most once and reused from the run's cache; a failed nested read
    never excludes (the folder counts as testable). A "mixed" result also
    stores the per-folder verdicts for issue_patch_status.
    """
    try:
        tree = fetch(f"{API}/repos/{repo}/git/trees/HEAD?recursive=1")
        if (not isinstance(tree, dict) or not isinstance(tree.get("tree"), list)
                or tree.get("truncated")):
            raise ValueError(f"Invalid or truncated git tree for {repo}")
        paths = [row["path"] for row in tree["tree"] if isinstance(row, dict)
                 and row.get("type") == "blob" and isinstance(row.get("path"), str)]
        cache = {}

        def file_text(path):
            if path not in cache:  # each file is fetched at most once per run
                cache[path] = _file_text(fetch(f"{API}/repos/{repo}/contents/{path}"))
            return cache[path]

        pyproject_text = None
        if "pyproject.toml" in paths:
            pyproject_text = file_text("pyproject.toml")
            if pyproject_text is None:
                raise ValueError(f"Undecodable pyproject.toml for {repo}")
        nested, fetched = {}, 0
        for folder in _test_folders(paths):
            path = f"{folder}/pyproject.toml"
            if not folder or path not in paths or fetched >= MAX_NESTED_PYPROJECTS:
                continue
            fetched += 1
            try:
                text = file_text(path)
            except (ValueError, TypeError, KeyError, AttributeError,
                    urllib.error.URLError, TimeoutError):
                text = None  # a failed request never excludes
            if text is not None:
                nested[folder] = text
        status, led = patch_checkable(paths, pyproject_text, nested)
        entry = {"status": status, "paths": led}
        if status == "mixed":  # the per-issue refinement needs the folder verdicts
            entry["folders"] = _folder_verdicts(paths, pyproject_text, nested)
        return entry
    except (ValueError, TypeError, KeyError, AttributeError,
            urllib.error.URLError, TimeoutError):
        return {"status": "unknown", "paths": []}


def issue_patch_status(check, text):
    """Effective patch-check status for one issue (#1408): when the project's
    folders with tests differ ("mixed"), the verdict of the one nested folder
    whose path the issue text names — "python_version" when that folder's
    requires-python allows none of PATCH_CHECK_MINORS, "yes" when it does not; an issue naming no
    folder or several keeps "mixed" and ranks after "yes". Any other project
    status applies to every issue unchanged. Returns (status, evidence paths).
    """
    if not isinstance(check, dict):
        return None, []
    status = check.get("status")
    folders = check.get("folders")
    if status != "mixed" or not isinstance(folders, list) or not isinstance(text, str):
        return status, check.get("paths") or []
    named = [f for f in folders if isinstance(f, dict) and f.get("folder")
             and f["folder"] + "/" in text]
    if len(named) == 1:
        folder = named[0]
        if folder.get("excludes"):
            return "python_version", [folder.get("pyproject") or folder["folder"]]
        return "yes", []
    return "mixed", check.get("paths") or []


def _effective_patch(card, patch_checks):
    """(status, paths) of the patch check for one card: the per-issue refinement
    build stored (#1408) fully overrides, else the project result."""
    check = (patch_checks or {}).get(card.get("repository")) or {}
    if card.get("patch_status"):
        return card["patch_status"], card.get("patch_paths") or []
    return check.get("status"), check.get("paths") or []


# #1365: a traceback alone must not make an issue 'solvable' — the failing line
# is checked on the default branch for the selected candidates only.
FRAME_RE = re.compile(r'File "([^"]+)", line (\d+), in (\S+)')
EXC_LINE_RE = re.compile(r"\b(?:[A-Za-z_][\w.]*\.)*[A-Za-z_]\w*(?:Error|Exception|Warning|Exit|Interrupt|Iteration)\s*:")


def _frame_source(tail):
    """Source line of one frame: the indented next line, or the inline text up to the exception line."""
    lines = tail.split("\n")
    if lines[0].strip():
        return EXC_LINE_RE.split(lines[0], maxsplit=1)[0].strip() or None
    for line in lines[1:]:
        if line.strip():
            return line.strip() if line[0] in " \t" else None
    return None


def last_project_frame(text, package):
    """Deepest in-package traceback frame (#1365): {"path", "line", "source"}
    with the repo-relative path (site-packages/<package>/... reduces to
    <package>/...), or None."""
    if not isinstance(text, str) or not isinstance(package, str) or not package:
        return None
    frames = list(FRAME_RE.finditer(text))
    for index in range(len(frames) - 1, -1, -1):
        match = frames[index]
        parts = [p for p in match.group(1).replace("\\", "/").split("/") if p not in ("", ".", "..")]
        start = max((i for i, p in enumerate(parts) if p == package), default=-1)
        if start < 0:
            continue
        end = frames[index + 1].start() if index + 1 < len(frames) else len(text)
        source = _frame_source(text[match.end():end])
        if source is None:
            return None
        return {"path": "/".join(parts[start:]), "line": int(match.group(2)), "source": source}
    return None


def fetch_frame_line(fetch, repo, frame):
    """#1365: line_present (line still matches on the default branch, whitespace
    normalised), line_gone (file or line missing or changed), unknown (request
    failed, file undecodable)."""
    result = {"status": "unknown", "path": frame["path"], "line": frame["line"],
              "url": f"https://github.com/{repo}/blob/HEAD/{frame['path']}"}
    try:
        response = fetch(f"{API}/repos/{repo}/contents/{urllib.parse.quote(frame['path'])}")
        text = _file_text(response) if isinstance(response, dict) else None
        lines = text.splitlines() if text else []
        shown = lines[frame["line"] - 1] if 1 <= frame["line"] <= len(lines) else None
        if not isinstance(response, dict) or response.get("type") != "file":
            result["status"] = "line_gone"
        elif text is None:
            pass                                # undecodable: unknown
        elif shown is None or " ".join(shown.split()) != " ".join(frame["source"].split()):
            result["status"] = "line_gone"
        else:
            result["status"] = "line_present"
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            result["status"] = "line_gone"
    except (ValueError, TypeError, KeyError, AttributeError,
            urllib.error.URLError, TimeoutError):
        pass
    return result


def check_selected_frames(records, solvable, texts, fetch):
    """#1365: check the selected failing lines only (one request each, five per run); stores "frame_check"."""
    by_url = {c.get("issue_url"): c for c in records if isinstance(c, dict)}
    for entry in solvable[:MAX_SOLVABLE_TASKS]:
        card = by_url.get(entry.get("issue_url"))
        repo = (card or {}).get("repository")
        if card is None or not isinstance(repo, str) or "/" not in repo:
            continue
        frame = last_project_frame(texts.get(card.get("issue_url"), ""),
                                   repo.split("/", 1)[1].lower().replace("-", "_"))
        result = fetch_frame_line(fetch, repo, frame) if frame is not None else {"status": "unknown"}
        card["solvability"] = {**(card.get("solvability") or {}), "frame_check": result}
        if result["status"] == "line_gone":
            card["solvability"] = {**card["solvability"], "status": "unclear"}


RULE_FILE_RE = re.compile(
    r"(?i)^(?:(?:ai|llm|genai)[-_ ].*|contributing.*|pull_request_template)\.(?:md|rst|txt)$")
RULE_DIRS = ("", ".github", "docs")
# Rules an AI-written patch cannot meet. Asking for disclosure, a review by a
# person or texts in one's own words is no obstacle and does not match.
AI_BLOCK_RES = tuple(re.compile(p, re.I) for p in (
    r"\bonly reviewed live\b",
    r"\bnot accept\b[^.]{0,80}\b(?:AI|LLM|agent)s?\b",
    r"\bno (?:AI|LLM)[- ](?:generated |written |assisted )?(?:code|contributions?|PRs?|pull requests?|patches)\b",
    r"\b(?:AI|LLM)s?[- ](?:generated|written|assisted)\b[^.]{0,60}\b(?:not (?:allowed|accepted|permitted|welcome)|"
    r"prohibited|forbidden|banned|will be (?:closed|rejected))\b",
    r"\b(?:AI|LLM)s?\b[^.]{0,120}\bwill result in a ban\b"))
NO_AI_ON_STARTER_RE = re.compile(r"\bno (?:AI|LLMs?) on good first issues?\b", re.I)


def read_ai_rules(fetch, repo):
    """(quote of a rule that rules out AI-written patches or None, starter issues closed to AI)."""
    texts = []
    root = fetch(f"{API}/repos/{repo}/contents")
    folders = {x["name"] for x in root if x.get("type") == "dir"}
    for folder in RULE_DIRS:
        if folder and folder not in folders:
            continue
        rows = root if not folder else fetch(f"{API}/repos/{repo}/contents/{folder}")
        for row in rows:
            if row.get("type") == "file" and RULE_FILE_RE.match(row["name"]):
                text = _file_text(fetch(f"{API}/repos/{repo}/contents/{urllib.parse.quote(row['path'])}"))
                if text is None:
                    raise ValueError(f"Undecodable rules file in {repo}")
                texts.append(re.sub(r"\s+", " ", re.sub(r"[*`]", "", text)))
    quote = next((s[:300] for text in texts for s in re.split(r"(?<=[.!?]) ", text)
                  if any(rule.search(s) for rule in AI_BLOCK_RES)), None)
    return quote, any(NO_AI_ON_STARTER_RE.search(text) for text in texts)


def drop_ai_restricted_sources(config, fetch=get_json, *, now=None):
    """Drop projects whose rules rule out AI-written patches, before any work is
    spent on them. A failed check keeps the project and is listed under errors."""
    today = (now or dt.datetime.now(dt.timezone.utc)).date().isoformat()
    kept, dropped, errors = [], [], []
    for source in config["repositories"]:
        repo = source["repo"]
        try:
            quote, no_starter = read_ai_rules(fetch, repo)
        except (ValueError, TypeError, KeyError, AttributeError, urllib.error.URLError, TimeoutError) as exc:
            errors.append({"repository": repo, "stage": "ai_rules", "error": type(exc).__name__})
            kept.append(source)
            continue
        if quote:
            dropped.append({"repository": repo, "reason": "ai_rules", "quote": quote, "checked_on": today})
        else:
            kept.append({**source, "no_ai_on_starter_issues": True} if no_starter else source)
    return kept, dropped, errors


def build(config, fetch=get_json, *, now=None, allow_single_owner=False, feedback_path=DEFAULT_LOG, yield_history=None):
    validate(config, allow_single_owner=allow_single_owner)
    feedback = read_feedback_entries(feedback_path)
    handled = []
    actor = config["actor"]
    now = now or dt.datetime.now(dt.timezone.utc)
    if now.tzinfo is None:
        raise ValueError("Current date must be timezone-aware")
    today = now.date()
    records, errors, examined, fully_checked = [], [], 0, 0
    judged_skipped = judged_returned = 0
    unclear_groups = {}
    patch_checks = {}
    supply = {}
    open_pr_report = {}  # #1433: per-project open-PR listing outcome
    texts = {}
    pr_outcome_budget = MAX_CLOSED_PR_OUTCOME_CHECKS  # #1388: comment requests per run
    project_rules = {s["repo"]: s["contribution_rules"] for s in config["repositories"]
                     if isinstance(s.get("contribution_rules"), dict)}
    for source in config["repositories"]:
        repo = source["repo"]
        patch_checks[repo] = fetch_patch_check(fetch, repo)
        supply[repo] = fetch_supply(fetch, repo, today=today)  # #1390: one search request
        # Fail per source rather than erase other verified results.
        try:
            issues = list_recent(fetch, repo, config["max_issues_per_repo"])
        except (ValueError, TypeError, KeyError, urllib.error.URLError, TimeoutError) as exc:
            errors.append({"repository": repo, "stage": "list", "error": type(exc).__name__})
            continue
        try:
            for item in list_labelled(fetch, repo,
                                      config.get("max_labelled_issues_per_repo", 0)):
                if all(row["number"] != item["number"] for row in issues):
                    issues.append(item)
        except (ValueError, TypeError, KeyError, urllib.error.URLError, TimeoutError) as exc:
            errors.append({"repository": repo, "stage": "list_labelled",
                           "error": type(exc).__name__})
        if source.get("no_ai_on_starter_issues"):
            issues = [i for i in issues if not any(
                isinstance(x, dict) and str(x.get("name")).casefold() == "good first issue"
                for x in i.get("labels", []))]
        examined += len(issues)
        pool = []
        for item in issues:
            number = item["number"]
            entry = feedback.get(f"github:{repo}#{number}:contribution")
            status = entry["status"] if entry else None
            if status == "dismissed" and entry.get("judged_on"):
                # #1439: Nexus judged the issue unusable until it changes.
                if judged_entry_active(entry, item.get("updated_at")):
                    judged_skipped += 1  # skipped before the full check
                    records.append({
                        "repository": repo, "issue_number": number,
                        "issue_url": item["html_url"], "title": item["title"],
                        "updated_at": item["updated_at"],
                        "score": preliminary_score(item, now=now),
                        "state": {"status": "dismissed", "reason": "judged_unusable_until_change",
                                  "evidence_urls": [item["html_url"]]},
                        "review_only": True,
                        "solvability": {"status": "not_free", "reasons": ["judged_unusable_until_change"]},
                        "judged_on": entry["judged_on"],
                        **({"judged_reason": entry["reason"]} if entry.get("reason") else {})})
                else:
                    judged_returned += 1  # changed after judged_on: assessed again
                    pool.append(item)
                continue
            if status in {"dismissed", "proposal_prepared", "published", "response_received", "resolved"}:
                handled.append({"issue": f"{repo}#{number}", "issue_url": item["html_url"],
                                "status": status})
            else:
                pool.append(item)
                if status == "already_tried":  # #1345: also under 'Already handled'
                    handled.append({"issue": f"{repo}#{number}", "issue_url": item["html_url"],
                                    "status": status})
        # #1364: fresh bugs first, then other fresh issues, then older ones.
        pool.sort(key=lambda i: (fresh_bug_rank(i, now=now),
                                 -preliminary_score(i, now=now), i["number"]))
        # #1433: list the open pull requests first, so full checks are not spent
        # on issues one of them already names; the next candidate of the same
        # project takes the freed place. A failed listing skips nothing.
        named, listing = fetch_open_pr_issue_map(fetch, repo)
        open_pr_report[repo] = {"status": listing, "skipped": 0, "lost": 0}
        spent_checks = 0
        for item in pool:
            if spent_checks >= config["candidate_checks_per_repo"]:
                break
            url = item["html_url"]
            if item["number"] in named:
                open_pr_report[repo]["skipped"] += 1
                text = item["title"] + "\n" + (item.get("body") or "")
                records.append({
                    "repository": repo, "area": source["area"],
                    "issue_number": item["number"], "issue_url": url,
                    "title": item["title"], "updated_at": item["updated_at"],
                    "comment_count": item.get("comments"),
                    "evidence_terms": sorted({m.group(0).casefold()
                                              for m in EVIDENCE_TERMS.finditer(text)}),
                    "score": preliminary_score(item, now=now),
                    "score_meaning": "rule_based_triage_not_impact",
                    "labels": [x.get("name") for x in item.get("labels", [])
                               if isinstance(x, dict) and isinstance(x.get("name"), str)],
                    "state": {"status": "in_progress", "reason": "open_pr_mentions_issue",
                              "evidence_urls": [f"https://github.com/{repo}"
                                                f"/pull/{named[item['number']]}"]},
                    "review_only": True, "solvability": None})
                continue
            spent_checks += 1
            outcomes = None
            try:
                # Re-read the original before presenting any recommendation.
                fresh = fetch(f"{API}/repos/{repo}/issues/{item['number']}")
                if (not isinstance(fresh, dict) or fresh.get("html_url") != url or
                        fresh.get("state") != "open" or
                        fresh.get("updated_at") != item.get("updated_at") or
                        fresh.get("body") != item.get("body") or
                        fresh.get("comments") != item.get("comments")):
                    raise ValueError("Source changed or identity mismatch")
                comments = issue_comments(fetch, repo, fresh)
                related = related_pull_requests(fetch, url, with_events=True)
                disposition = classify(fresh, comments, related, actor=actor)
                if disposition["reason"] == "closed_cross_referenced_pr_not_proof_of_fix":
                    # #1388: only issues blocked solely by closed PRs spend the
                    # run's budget, only on unmerged PRs; the rest stay unknown.
                    outcomes, spent = fetch_closed_pr_outcomes(
                        fetch, url, related, limit=pr_outcome_budget)
                    pr_outcome_budget -= spent
                    disposition = classify(fresh, comments, related, actor=actor,
                                           closed_pr_outcomes=outcomes)
                if disposition["status"] == "new":
                    labels = {x.get("name", "").casefold() for x in fresh.get("labels", [])
                              if isinstance(x, dict) and isinstance(x.get("name"), str)}
                    if labels & QUESTION_LABELS:
                        disposition = {"status": "needs_review",
                                       "reason": "question_not_confirmed_implementation_task",
                                       "evidence_urls": [url]}
                    elif is_stale(fresh["updated_at"], now=now):
                        disposition = {"status": "needs_review",
                                       "reason": "stale_issue_requires_maintainer_reconfirmation",
                                       "evidence_urls": [url]}
                fully_checked += 1
            except LinkedPullRequestLimitExceeded:
                disposition = {"status": "needs_review", "reason": "linked_pr_review_budget_exceeded",
                               "evidence_urls": [url]}
                related = []
            except (ValueError, TypeError, KeyError, urllib.error.URLError, TimeoutError) as exc:
                # Show an unverified candidate only if its GitHub identity is sound.
                errors.append({"repository": repo, "issue_url": url, "stage": "verify",
                               "error": type(exc).__name__})
                disposition = {"status": "needs_review", "reason": "source_or_pr_check_failed",
                               "evidence_urls": [url]}
                related = []
            if disposition["reason"] == "open_cross_referenced_pr_not_proof_of_fix":
                # #1433: the full check still lost this one to an open pull request.
                open_pr_report[repo]["lost"] += 1
            labels = [x.get("name") for x in item.get("labels", [])
                      if isinstance(x, dict) and isinstance(x.get("name"), str)]
            solvability = (assess_solvability(item["title"], item.get("body"), labels)
                           if disposition["status"] == "new" else None)
            if solvability is not None:
                texts[url] = item["title"] + "\n" + (item.get("body") or "")
            human_activity_at = None
            if disposition["status"] == "new" and solvability is not None:
                human_activity_at, stale_marked = last_human_activity(fresh, comments)
                if stale_marked:
                    reasons = list(solvability["reasons"])
                    if "stale_needs_reconfirmation" not in reasons:
                        reasons.append("stale_needs_reconfirmation")
                    solvability = {**solvability, "status": "excluded",
                                   "reasons": reasons}
            prefilter_reasons, prefilter_evidence = [], []
            if disposition["status"] == "new":
                # Rule-based hold-up filters run on every candidate before
                # ranking and capping, using the issue, comments and linked
                # pull requests already read above (no extra requests), so
                # taken issues never use up a place on the list. Registry
                # project rules stay part of the post-selection hold-up
                # re-read, so the entry passed here carries none.
                timeline = [{"event": "cross-referenced", "source": {"issue": {
                    "state": pr.get("state"),
                    "pull_request": {"merged_at": (pr.get("created_at")
                                                   if pr.get("merged") else None)}}}}
                    for pr in related]
                _, prefilter_reasons, prefilter_evidence = holdup(
                    {}, fresh, comments, timeline, now=now)
            if disposition["status"] == "new" and solvability is not None:
                # #1315/#1345: one final status per candidate, after the decision
                # memory, the hold-up pre-filter and the triage; both lists are
                # filled from it. Comment-based triage reasons apply to candidates
                # first judged solvable too (darts#2489, #1315).
                if (feedback.get(f"github:{repo}#{item['number']}:contribution") or {}).get(
                        "status") == "already_tried":
                    solvability = {**solvability, "status": "not_free"}
                elif prefilter_reasons and solvability["status"] in {"solvable", "unclear"}:
                    solvability = {**solvability, "status": "not_free"}
                elif solvability["status"] in {"solvable", "unclear"}:
                    triage = (triage_unclear(fresh, comments)
                              if solvability["status"] == "unclear"
                              else triage_comment_reasons(fresh, comments))
                    if triage is not None:
                        solvability = {**solvability, "status": "not_solvable",
                                       "reasons": [triage["reason"]], "evidence": [triage["quote"]]}
                if solvability["status"] == "unclear":
                    unclear_groups[url] = unclear_group(item["title"], item.get("body"))
                    # #1329: record what the solvable rule's checks did not find.
                    solvability = {**solvability, "missing": missing_evidence(
                        item["title"], item.get("body"))}
            record = {
                "repository": repo, "area": source["area"], "issue_number": item["number"],
                "issue_url": url, "title": item["title"], "updated_at": item["updated_at"],
                "created_at": item.get("created_at"),
                "comment_count": item.get("comments"),
                "body_sha256": hashlib.sha256((item.get("body") or "").encode("utf-8")).hexdigest(),
                "evidence_terms": sorted({m.group(0).casefold() for m in EVIDENCE_TERMS.finditer(item["title"] + "\n" + (item.get("body") or ""))}),
                "technical_terms": sorted({m.group(0).casefold() for m in TERMS.finditer(item["title"] + "\n" + (item.get("body") or ""))}),
                "score": preliminary_score(item, now=now), "score_meaning": "rule_based_triage_not_impact",
                "labels": labels, "assignees": [v.get("login") for v in item.get("assignees", [])
                                                 if isinstance(v, dict)],
                "state": disposition, "related_prs": [
                    {k: v for k, v in pr.items() if k != "event"} for pr in related],
                "review_only": True,
                "solvability": solvability,
                "last_human_activity_at": human_activity_at,
            }
            if prefilter_reasons:
                record["prefilter_reasons"] = prefilter_reasons
                record["prefilter_evidence"] = prefilter_evidence
            # #1408: per-issue patch-check refinement for mixed projects
            effective, led = issue_patch_status(patch_checks.get(repo), texts.get(url))
            if effective and effective != (patch_checks.get(repo) or {}).get("status"):
                record["patch_status"], record["patch_paths"] = effective, led
            if outcomes is not None:
                record["closed_pr_outcomes"] = outcomes
            records.append(record)
    records.sort(key=lambda c: (-c["score"], c["repository"], c["issue_number"]))
    solvable, solvability_counts, not_testable = pick_solvable(records, patch_checks=patch_checks)
    # #1365: check the selected failing lines on the default branch, then refill (#1345).
    check_selected_frames(records, solvable, texts, fetch)
    solvable, solvability_counts, not_testable = pick_solvable(records, patch_checks=patch_checks)
    free_and_solvable = pick_free_and_solvable(records, now=now, project_rules=project_rules)
    prefiltered = [{"repository": c["repository"], "area": c["area"],
                    "issue_number": c["issue_number"], "issue_url": c["issue_url"],
                    "title": c["title"], "holdup_reasons": c["prefilter_reasons"],
                    "holdup_evidence": c.get("prefilter_evidence") or []}
                   for c in records if c.get("prefilter_reasons")]
    # Unclear survivors go to the front of the queue for the local solvability
    # judge, best ranked first (same ranking as the solvable selection).
    judge_queue = sorted((c for c in records if c["state"]["status"] == "new"
                          and (c.get("solvability") or {}).get("status") == "unclear"
                          and not c.get("prefilter_reasons")),
                         key=lambda c: (-len(c["solvability"]["evidence"]), -c["score"],
                                        c["repository"], c["issue_number"]))
    suggestions = [c for c in records if c["state"]["status"] == "new"][
        :config["max_new_suggestions"]]
    # Transparent baseline: identical items, title-only keyword score, no graph.
    baseline = sorted(records, key=lambda c: (
        -len(set(v.group(0).lower() for v in TERMS.finditer(c["title"]))),
        c["repository"], c["issue_number"]))
    baseline_new = [c["issue_url"] for c in baseline if c["state"]["status"] == "new"][
        :config["max_new_suggestions"]]
    # #1331: unclear candidates of patch-checkable projects first, then unknown,
    # then the rest; existing order kept inside each group. #1408: a mixed
    # project's issues rank after "yes" (per-issue refinement included).
    patch_ranks = {c["issue_url"]: {"yes": 0, "mixed": 1, "unknown": 1}.get(
        _effective_patch(c, patch_checks)[0], 2)
        for c in records if (c.get("solvability") or {}).get("status") == "unclear"}
    # #1364: measure each project's yield and publish the next run's budget split.
    yield_stats = source_yield(records, patch_checks)
    projects = [{"repository": s["repo"], "checked": 0, "solvable": 0, "dropped": {},
                 "patch_checkable": (patch_checks.get(s["repo"]) or {}).get("status") or "unknown"}
                | (yield_stats.get(s["repo"]) or {}) for s in config["repositories"]]
    # #1390: the allocation sums the stored runs of the last 14 days, each issue once.
    run_issues = issue_yield_statuses(records, patch_checks)
    window_yield = sum_yield(yield_history, run_issues, today=today)
    for p in projects:
        p["supply"] = supply.get(p["repository"], "unknown")
        p.update(window_yield.get(p["repository"]) or {})
    check_allocation = allocate_checks(projects, config["candidate_checks_per_repo"] * len(projects))
    return {
        "schema": 1, "created_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "actor": actor, "sources": len(config["repositories"]), "sampled_issues": examined,
        "fully_checked": fully_checked,
        "candidate_count": len(records), "state_counts": dict(Counter(
            c["state"]["status"] for c in records)),
        "new_top5": suggestions, "same_source_title_baseline_urls": baseline_new,
        "solvable": solvable, "solvability_counts": solvability_counts,
        "not_testable": not_testable,
        "free_and_solvable": free_and_solvable,
        "prefiltered": prefiltered,
        "solvability_judge_queue": [
            {"repository": c["repository"], "issue_number": c["issue_number"],
             "issue_url": c["issue_url"], "title": c["title"], "score": c["score"]}
            for c in judge_queue],
        "already_handled": handled,
        "judged_memory": {"skipped": judged_skipped, "returned": judged_returned},
        "all_reviewed": order_unclear_entries(records, unclear_groups, patch_ranks),
        "patch_checks": patch_checks,
        "source_yield": yield_stats,
        "source_supply": supply,
        "open_pr_report": open_pr_report,
        "yield_window": window_yield,
        "yield_issues": run_issues,
        "check_allocation": check_allocation,
        "unclear_triaged": [
            {"repository": c["repository"], "issue_number": c["issue_number"],
             "issue_url": c["issue_url"], "title": c["title"],
             "reason": (c["solvability"].get("reasons") or [""])[0],
             "quote": (c["solvability"].get("evidence") or [""])[0]}
            for c in records
            if (c.get("solvability") or {}).get("status") == "not_solvable"],
        "errors": errors,
        "limitations": [
            "Curated, latest-updated issue sampling, not an exhaustive EU AI index.",
            "Scores are lexical heuristics, not demonstrated impact or graph advantage.",
            "Both rankings use exactly the same collected issue pool and state checks.",
            "A cross-referenced PR or assignment does not prove work is complete.",
            "Support questions and issues unchanged for over a year require maintainer reconfirmation.",
            "Solvability triage is rule-based text matching for ordinary CPU machines, not a guarantee; unclear is never counted as solvable, and the solvable list holds at most five tasks, at most one per repository (existing lists and baseline unchanged).",
            "The free-and-solvable section holds at most ten entries, at most two per project; it reuses the same state check and solvability triage, and age and last activity come from the issue listing. Last activity counts human comments only; issues a bot marked stale without a later human reply are excluded as stale_needs_reconfirmation. Comments claiming the work (a fix already written, an assignment request, a slash command, or since #1353 a reply confirming another person's offer) also make an issue not free, including when the issue author wrote them. Registry contribution rules (maintainer agreement before a pull request, AI-use disclosure) are shown next to each entry when the registry stores them.",
            "No maintainer approval, duplicate-work prevention, time saved, or outreach is claimed.",
            "The rule-based hold-up filters (stale label or bot stale comment, assignee or work claim, linked open pull request, last maintainer verdict, fix offered in the issue text or a comment, recent AI-written agent activity, a comment with an explicit automation marker that announces a plan or fix (project_bot_working)) run on every new candidate before ranking and capping, using the issue, comments and linked pull requests already read; dropped candidates are listed under 'Did not hold up' with a pre-filtered count, and unclear survivors are queued best ranked first for the local solvability judge (solvability_judge_queue). Registry contribution rules still apply only in the post-selection hold-up re-read.",
            "Unclear candidates are also triaged by rule (#1315, #1329, #1354): runs on a named quantum backend or device, on a digit-named device in text with quantum-computing vocabulary, or a failure reported on Apple Silicon or mlx (needs_hardware), a title that starts with a digest, changelog or release-notes label followed by a date or version (status_report), the author stating it is not a bug in this project (author_says_no_bug), aggregated scanner findings that name no file and line (scan_report), a complaint about a trained model's output with no traceback and no code block (model_quality), text that calls itself feedback with no code block, traceback or expected result (feedback_only), a question addressed to the team or feedback asked on a design with no traceback and no steps to reproduce (question_or_design_discussion), the issue text naming alternative fixes as open with no later OWNER, MEMBER or COLLABORATOR comment choosing one (approach_undecided), a comment handing the issue to another user (handed_over), or a MEMBER/OWNER/COLLABORATOR comment asking for a new issue, for evidence before a PR, for agreement on the design first, saying the maintainers are handling it themselves (maintainer_redirected), or saying the project can do little about it (maintainer_says_limited), or the issue text or a maintainer comment naming a version, commit or pull request that has the fix while that version is not published yet (fixed_awaiting_release, #1408) get status not_solvable with the matched quote listed in the report; candidates the hold-up filters dropped get status not_free, as do decision-memory already_tried entries, and the comment-based triage reasons (fixed_awaiting_release, approach_undecided, handed_over, maintainer_redirected, maintainer_says_limited) apply to candidates first judged solvable too (#1345). Neither status is quoted as solvable or unclear, and the remaining unclear entries in all_reviewed are ordered with the entries that have both a code block and a stated expected result first, one per project in turn. Every remaining unclear candidate also carries a machine-readable missing list (reproduction, error_message, expected_result) naming what the solvable rule's own checks did not find in its text, summarized in the report as 'Unclear because of' with up to five candidates that lack exactly one item listed as nearly solvable.",
            "Each project also gets one git-tree request per run for the Nexus patch check (patch_checks, #1331): patch_checkable judges the file list — yes when every Python test file (test_*.py or *_test.py) sits under a nearest installable folder (pyproject.toml or setup.py) that also holds package source, no_python_tests when there is none, python_version when every installable folder with tests has a requires-python excluding every Python the patch check can run (3.10 to 3.14), mixed when those folders differ, tests_outside_package when a test file's nearest installable folder is missing or holds no package source, unknown when the request failed or the tree was truncated, needs_system_runtime when the file list holds a ROS package.xml manifest or the root pyproject.toml names a ROS dependency or a documented ROS 2 install step (#1353; the manifest path or matched quote is stored, a bare ROS mention is not enough). #1408: requires-python is read per installable folder with tests, not only at the root — at most five nested pyproject.toml files per project and run, each fetched once; a missing, unreadable or unparseable requires-python and a failed request never exclude. In all_reviewed the unclear candidates of yes projects come first, then mixed and unknown, then the rest, keeping the existing order inside each group; for a mixed project an issue whose text names a path in one folder gets that folder's verdict, otherwise it keeps mixed. Issues of needs_system_runtime or python_version projects (or naming an excluding folder of a mixed one) are left out of 'Solvable tasks' without using up a place and are listed one per line as clear but not testable by the patch check; no solvability status changes. The check never reads setup.py, so it is a structural heuristic, not a guarantee.",
            "The per-project source yield table and the next-run check allocation (#1364, #1390): the table lists this run's stored records only, while the allocation sums the stored runs of the last 14 days and counts each issue once with the status of its most recent check (per-issue outcomes are kept in the project state from this change on; earlier runs were not stored anywhere, so the sum starts empty and grows run by run). Within a project, issues opened in the last 90 days with a bug label or a traceback or code block are checked first, then other issues from the last 90 days, then older ones (old issues move back, not out); every project keeps at least two checks in the published allocation, projects whose patch check says yes share the rest first, then unknown, a project with 15 or more summed checks and no solvable issue stays at the minimum, a project whose measured supply is 0 also stays at the minimum, and when the budget is too small for all minimums the least-checked projects are served first so the order rotates between runs. A project with no fully checked record shows unknown yield (missing data is never counted as zero), and the allocation is published in the report. The supply of free fresh bugs (#1390) is one issue-search request per project reading only total_count — repo:<repo> is:issue is:open no:assignee -linked:pr created:>=<today minus 90 days> — an upper bound, because -linked:pr misses pull requests that only mention an issue; a failed request or incomplete_results gives unknown, never 0, and unknown changes nothing. An issue of a needs_system_runtime or python_version project is counted as dropped (not_testable), never as solvable, so the yield table agrees with 'Solvable tasks' (#1380, #1408).",
            "A traceback alone does not make an issue solvable (#1365): for the candidates selected into 'Solvable tasks' — at most one file request per candidate, five per run — the deepest traceback frame inside the project's own package is read on the default branch and its source line compared with whitespace normalised. line_present means the code is still there, not that the bug still occurs; line_gone (the file or line is missing or changed) moves the candidate to unclear because the code may have moved; unknown (no usable frame, or a failed request) changes nothing. The package name is derived from the repository name (hyphens as underscores), so an import package named differently than the repository yields no frame, and tracebacks whose line breaks were lost are parsed heuristically; an entry that takes a freed place later in the run is listed without a check result.",
            "Closed cross-referenced pull requests are told apart (#1388): merged (merged_at set in the timeline event already fetched), rejected (an OWNER, MEMBER or COLLABORATOR conversation comment on the pull request declining the change, quoted literally), abandoned (the pull request author announcing withdrawal, a bot comment naming inactivity, or a maintainer comment naming inactivity next to the closure) or unknown (a missing field, a failed or incomplete comment read, no decisive comment, or over the run budget). A comment naming the work as done elsewhere (superseded, duplicate, already fixed) is never abandonment, and only authors, bots and maintainers can evidence a close. Comment requests are spent only on issues whose sole observed blocker is closed cross-referenced PRs, only on their unmerged same-repository PRs, at most ten per run; merged PRs need no request. Only when every closed pull request of an issue is abandoned does closed_cross_referenced_pr_not_proof_of_fix stop dropping it — the issue then faces the remaining checks and can surface as new with reason closed_cross_referenced_prs_abandoned, with the per-PR outcomes and quotes stored on the record (closed_pr_outcomes) so the size of the abandoned group is measurable in the yield table. Review comments on the diff and who clicked close are not read, so an author who closed silently stays unknown, and a rejection worded outside the narrow decline pattern also stays unknown, which keeps the drop.",
            "Open pull requests are listed before the full checks (#1433): each project's open pull requests, newest first, 100 per page, at most two pages per project and run, and an issue named in a title or body (`#123`, `owner/repo#123` for the same repository, or the full issue URL; other repositories, numbers inside code blocks and HTML comments ignored) is skipped before its full check with reason open_pr_mentions_issue and the pull request link, and the next candidate of the same project takes the freed place. Skipped issues are not counted as full checks in the yield table, and one report line per project counts them next to the full checks still lost to an open pull request. A failed listing shows unknown and skips nothing for that project; a full second page marks the result partial and what was read is used. The timeline check still runs for every fully checked candidate, because it also sees mentions in comments and commits, so the two filters complement each other. An offer worded 'I have a small (Claude-aided) fix ready' — a few words or a bracket between 'I have a' and 'fix' — counts as fix_offered_in_comment or fix_offered_in_issue_body like the other offer phrases.",
            "Dismissed feedback entries may carry `judged_on` (a YYYY-MM-DD date) and a `reason` (#1439): while the issue's `updated_at` date is not later than `judged_on` the issue is skipped before the full check — no check budget is spent, so the next candidate of the project takes the place — and appears in all_reviewed with solvability status not_free (never quoted as solvable or unclear, kept out of 'Solvable tasks' and of the yield table); once `updated_at` has a later date the entry no longer counts and the issue is assessed again. Entries without `judged_on` behave as before, and the report line 'Judged unusable until they change' counts the skipped issues and the ones that came back after a change.",
        ],
    }


MAX_FACT_PROJECTS = 5
MAX_CI_FILES = 2
MAX_DOC_CHARS = 20000
CONTRIBUTING_NAME_RE = re.compile(r"(?i)^contributing(?:\.[a-z0-9]+)?$")
README_NAME_RE = re.compile(r"(?i)^readme(?:\.[a-z0-9]+)?$")
TEST_DIR_NAME_RE = re.compile(r"(?i)^(?:tests?|testing|specs?)$")
TEST_FILE_NAME_RE = re.compile(r"(?i)^(?:test_[^/]+|[^/]+[._](?:tests?|specs?)\.[a-z0-9]+)$")
CI_ROOT_NAME_RE = re.compile(r"(?i)^(?:\.gitlab-ci\.yml|\.travis\.yml|azure-pipelines\.yml|"
                             r"jenkinsfile|bitbucket-pipelines\.yml)$")
WORKFLOW_NAME_RE = re.compile(r"(?i)\.ya?ml$")
GENERATIVE_AI_RE = re.compile(
    r"(?i)\b(?:AI[ -]?(?:generated|assisted|written|produced|created|tools?|assistants?)|"
    r"LLM[ -]?(?:generated|written|produced|created)|"
    r"generated (?:by|with|using) (?:an? )?(?:AI|LLMs?|chatbots?|large language models?|"
    r"ChatGPT|Claude|Copilot)|"
    r"(?:AI|LLMs?|ChatGPT|Claude|Copilot|large language models?)[ -]?"
    r"(?:code|content|contributions?|pull requests?|patches?|commits?))\b")
CONTRIBUTION_CONTEXT_RE = re.compile(
    r"(?i)\b(?:contribut\w*|pull requests?|PRs?|patches?|commits?|code)\b")
AI_FORBID_RE = re.compile(
    r"(?i)\b(?:do not|don't|not accept\w*|not allowed|prohibited|forbidden|must not|"
    r"will be rejected|rejected|not permit\w*|no AI)\b")
CLA_DCO_RE = re.compile(r"(?i)\b(?:contributor license agreement|CLA|DCO|"
                        r"developer certificate of origin|signed-off-by|sign[- ]off)\b")
TEST_TOOL_PATTERNS = [(re.compile(p, re.I), n) for p, n in (
    (r"\bpytest\b", "pytest"), (r"\bunittest\b", "unittest"), (r"\btox\b", "tox"),
    (r"\bnox\b", "nox"), (r"\b(?:npm|yarn|pnpm)\b[^.\n]{0,20}\btest\b", "npm"),
    (r"\bcargo test\b", "cargo"), (r"\bgo test\b", "go"), (r"\bphpunit\b", "phpunit"),
    (r"\b(?:mvn|mvnw|maven)\b[^.\n]{0,20}\btest\b", "maven"),
    (r"\bgradle\w*\b[^.\n]{0,20}\btest\b", "gradle"))]
FACT_ERROR_TYPES = (ValueError, TypeError, KeyError, urllib.error.URLError, TimeoutError)


def _unknown_facts(repo):
    """All-unknown fact sheet, used when a request fails."""
    facts = dict.fromkeys(("license", "language", "archived", "last_push_at", "tests",
                           "ci", "test_tool", "contributing", "cla_or_dco",
                           "ai_contributions"), "unknown")
    facts.update(repository=repo, contributing_url=None, ai_passage=None)
    return facts


def _file_text(response):
    """Decode a GitHub contents-API file response; None when undecodable."""
    if (not isinstance(response, dict) or response.get("type") != "file"
            or response.get("encoding") != "base64"
            or not isinstance(response.get("content"), str)):
        return None
    try:
        return base64.b64decode(response["content"]).decode("utf-8", "replace")
    except ValueError:
        return None


def find_ai_passage(texts):
    """First literal sentence about AI-generated contributions, if any."""
    for text in texts:
        if not isinstance(text, str):
            continue
        for sentence in re.split(r"(?<=[.!?])\s+|[\r\n]+", text[:MAX_DOC_CHARS]):
            sentence = sentence.strip(" \t-*#")
            if (GENERATIVE_AI_RE.search(sentence)
                    and CONTRIBUTION_CONTEXT_RE.search(sentence)):
                return sentence[:400]
    return None


def fetch_project_facts(fetch, repo, errors):
    """Read-only contribution facts for one project from the public GitHub API.

    Every request is motivated by a listing already read; a failed request marks
    only its own facts "unknown" and appends an errors entry, never failing the
    whole report.
    """
    facts = _unknown_facts(repo)

    def fail(stage, exc):
        errors.append({"repository": repo, "stage": f"project_facts:{stage}",
                       "error": type(exc).__name__})

    def listing(url):
        rows = fetch(url)
        if not isinstance(rows, list) or any(
                not isinstance(x, dict) or not isinstance(x.get("name"), str)
                or not isinstance(x.get("path"), str) for x in rows):
            raise ValueError(f"Invalid contents listing for {repo}")
        return rows

    def file_text(url):
        text = _file_text(fetch(url))
        if text is None:
            raise ValueError(f"Undecodable file for {repo}")
        return text[:MAX_DOC_CHARS]

    try:
        meta = fetch(f"{API}/repos/{repo}")
        if not isinstance(meta, dict):
            raise ValueError("Invalid repository metadata")
        info = meta.get("license")
        if info is None:
            facts["license"] = "none"
        elif isinstance(info, dict):
            spdx = info.get("spdx_id")
            facts["license"] = (info.get("name") if spdx == "NOASSERTION"
                                else spdx or info.get("name") or "unknown")
        else:
            raise ValueError("Invalid license field")
        facts["language"] = meta.get("language") or "none"
        if type(meta.get("archived")) is bool:
            facts["archived"] = meta["archived"]
        if isinstance(meta.get("pushed_at"), str):
            facts["last_push_at"] = meta["pushed_at"]
    except FACT_ERROR_TYPES as exc:
        fail("repo", exc)

    root = None
    try:
        root = listing(f"{API}/repos/{repo}/contents")
    except FACT_ERROR_TYPES as exc:
        fail("contents", exc)
    gh_rows, gh_known = [], False
    if root is not None:
        facts["tests"] = "present" if any(
            (x.get("type") == "dir" and TEST_DIR_NAME_RE.match(x["name"]))
            or (x.get("type") == "file" and TEST_FILE_NAME_RE.match(x["name"]))
            for x in root) else "absent"
        if any(x.get("type") == "dir" and x["name"] == ".github" for x in root):
            try:
                gh_rows = listing(f"{API}/repos/{repo}/contents/.github")
                gh_known = True
            except FACT_ERROR_TYPES as exc:
                fail("dotgithub", exc)
        else:
            gh_known = True
    ci_root = [x for x in root or [] if x.get("type") == "file"
               and CI_ROOT_NAME_RE.match(x["name"])]
    ci_seen = bool(ci_root) or any(
        x.get("type") == "dir" and x["name"] == ".circleci" for x in root or []) \
        or any(x.get("type") == "dir" and x["name"] == "workflows" for x in gh_rows)
    if root is None or (not ci_seen and not gh_known):
        facts["ci"] = "unknown"
    else:
        facts["ci"] = "present" if ci_seen else "absent"

    ci_failed, ci_texts, ci_entries = False, [], list(ci_root)
    if any(x.get("type") == "dir" and x["name"] == "workflows" for x in gh_rows):
        try:
            ci_entries = [x for x in listing(
                f"{API}/repos/{repo}/contents/.github/workflows")
                if x.get("type") == "file" and WORKFLOW_NAME_RE.search(x["name"])] + ci_root
        except FACT_ERROR_TYPES as exc:
            fail("workflows", exc)
            ci_failed = True
    for entry in ci_entries[:MAX_CI_FILES]:
        try:
            ci_texts.append(file_text(f"{API}/repos/{repo}/contents/{entry['path']}"))
        except FACT_ERROR_TYPES as exc:
            fail("ci_file", exc)
            ci_failed = True
    tools = sorted({n for t in ci_texts for p, n in TEST_TOOL_PATTERNS if p.search(t)})
    facts["test_tool"] = (", ".join(tools) if tools else "unknown"
                          if facts["ci"] == "unknown" or ci_failed else "none_named")

    doc_texts = []
    docs_complete = root is not None and gh_known
    if root is not None:
        contributing = next((x for rows in (root, gh_rows) for x in rows
                             if x.get("type") == "file"
                             and CONTRIBUTING_NAME_RE.match(x["name"])), None)
        if contributing is not None:
            try:
                response = fetch(f"{API}/repos/{repo}/contents/{contributing['path']}")
                text = _file_text(response)
                if text is None:
                    raise ValueError("Undecodable CONTRIBUTING file")
                facts["contributing"] = "present"
                facts["contributing_url"] = (
                    (response.get("html_url") if isinstance(response, dict) else None)
                    or contributing.get("html_url")
                    or f"https://github.com/{repo}/blob/HEAD/{contributing['path']}")
                doc_texts.append(text[:MAX_DOC_CHARS])
            except FACT_ERROR_TYPES as exc:
                fail("contributing", exc)
                docs_complete = False
        elif gh_known:
            facts["contributing"] = "absent"
        readme = next((x for x in root if x.get("type") == "file"
                       and README_NAME_RE.match(x["name"])), None)
        if readme is not None:
            try:
                doc_texts.append(file_text(
                    f"{API}/repos/{repo}/contents/{readme['path']}"))
            except FACT_ERROR_TYPES as exc:
                fail("readme", exc)
                docs_complete = False
    if CLA_DCO_RE.search("\n".join(doc_texts)):
        facts["cla_or_dco"] = "required"
    elif docs_complete:
        facts["cla_or_dco"] = "not_stated"
    passage = find_ai_passage(doc_texts)
    if passage:
        facts["ai_passage"] = passage
        facts["ai_contributions"] = ("not_allowed" if AI_FORBID_RE.search(passage)
                                     else "stated")
    elif docs_complete:
        facts["ai_contributions"] = "not_stated"
    return facts


def add_project_facts(result, fetch=get_json, *, limit=MAX_FACT_PROJECTS):
    """Add read-only contribution facts for the projects of the top candidates.

    At most `limit` projects from the free-and-solvable, solvable and new top
    lists. A failed request marks its facts "unknown" and adds an errors entry,
    never failing the whole report. AI-generated contributions are marked
    not_allowed, not_stated or stated, never allowed.
    """
    repos = []
    for key in ("free_and_solvable", "solvable", "new_top5"):
        for card in result.get(key) or []:
            repo = card.get("repository") if isinstance(card, dict) else None
            if (isinstance(repo, str) and REPO_RE.fullmatch(repo)
                    and repo not in repos):
                repos.append(repo)
            if len(repos) == limit:
                break
        if len(repos) == limit:
            break
    errors, facts = [], []
    for repo in repos:
        try:
            facts.append(fetch_project_facts(fetch, repo, errors))
        except FACT_ERROR_TYPES as exc:
            errors.append({"repository": repo, "stage": "project_facts",
                           "error": type(exc).__name__})
            facts.append(_unknown_facts(repo))
    result["project_facts"] = facts
    result.setdefault("errors", []).extend(errors)
    result.setdefault("limitations", []).append(
        "Project contribution facts cover at most five top-candidate projects, read from "
        "the public GitHub API; 'unknown' means a request failed, 'none'/'absent' means "
        "confirmed not present, the named test tool comes from fetched CI files only, and "
        "AI-generated contributions are marked not_allowed, not_stated or stated, never "
        "allowed.")
    return result


def add_holdup_check(result, fetch=get_json, *, now=None):
    """Re-read each 'Free and solvable' entry (issue, comments, timeline; network only at
    runtime). Failures move to did_not_hold_up with reasons and the comment links behind
    them; holdup records the N of M count. Unreadable entries are listed under errors
    (stage holdup_check), never failing the run."""
    entries = result.get("free_and_solvable") or []
    survivors, failed = [], []
    for entry in entries:
        repo, number, url = entry["repository"], entry["issue_number"], entry["issue_url"]
        try:
            issue = fetch(f"{API}/repos/{repo}/issues/{number}")
            if not isinstance(issue, dict):
                raise ValueError("Invalid hold-up issue re-read")
            comments = issue_comments(fetch, repo, issue)
            timeline = []
            for page in (1, 2, 3):
                batch = fetch(f"{API}/repos/{repo}/issues/{number}/timeline?per_page=100&page={page}")
                if not isinstance(batch, list):
                    raise ValueError("Invalid hold-up timeline re-read")
                timeline += batch
                if len(batch) < 100:
                    break
            else:
                raise ValueError("Hold-up timeline re-read exceeds its page budget")
        except FACT_ERROR_TYPES as exc:
            result.setdefault("errors", []).append({"repository": repo, "issue_url": url, "stage": "holdup_check", "error": type(exc).__name__})
            failed.append({**entry, "holdup_reasons": ["unreadable_during_holdup_check"]})
            continue
        ok, reasons, evidence = holdup(entry, issue, comments, timeline, now=now)
        (survivors if ok else failed).append(
            entry if ok else {**entry, "holdup_reasons": reasons,
                              "holdup_evidence": evidence})
    result["free_and_solvable"] = survivors
    result["did_not_hold_up"] = failed
    # #1315: an entry this re-read dropped must not keep a quotable status in
    # all_reviewed (the agent-lab reader quotes 'solvable' and 'unclear').
    by_url = {c.get("issue_url"): c for c in result.get("all_reviewed") or []
              if isinstance(c, dict)}
    for entry in failed:
        card = by_url.get(entry.get("issue_url"))
        current = (card or {}).get("solvability")
        if isinstance(current, dict) and current.get("status") in {"solvable", "unclear"}:
            card["solvability"] = {**current, "status": "not_free"}
    # #1345: refill 'Solvable tasks' and its counts from the same final statuses
    # as all_reviewed, so a dropped entry leaves the list and the next clean
    # candidate takes its place.
    if failed and result.get("all_reviewed"):
        (result["solvable"], result["solvability_counts"], result["not_testable"]
         ) = pick_solvable(result["all_reviewed"], patch_checks=result.get("patch_checks"))
    result["holdup"] = {"checked": len(entries), "holding_up": len(survivors)}
    result.setdefault("limitations", []).append(
        "Hold-up re-read of each entry (issue, comments, timeline); failures move to 'Did "
        "not hold up' with the comment links quoted; unreadable entries are listed under "
        "errors, never failing the run. A comment offering a fix or test "
        "(fix_offered_in_comment), a marked project-bot plan (project_bot_working) or an "
        "AI-written comment from the last 14 days that reproduces the bug or contains a "
        "code block (agent_activity_recent) also moves the entry out of 'Free and "
        "solvable' and 'Solvable tasks' (#1345).")
    return result


def markdown(result):
    lines = [
        "# European open AI contributor opportunities — read-only pilot", "",
        f"Sources: **{result['sources']} repositories**, sampled **{result['sampled_issues']}** "
        f"open issues; **{result['fully_checked']}** candidates fully checked.",
        f"Contributor: {result['actor']}. Errors: **{len(result['errors'])}**.", "",
    ]
    yield_stats = result.get("source_yield") or {}
    allocation = result.get("check_allocation") or {}
    if yield_stats or allocation:
        lines += ["## Source yield and next-run checks", "",
                  "Checked issues per project, what they yielded, and the next run's budget split: "
                  "two checks minimum each, patch-checkable first; missing data is `unknown`.", "",
                  "| Project | Checked | Solvable | Most frequent drop reason | Checks next run |",
                  "| --- | --- | --- | --- | --- |"]
        for repo in sorted(set(yield_stats) | set(allocation)):
            entry = yield_stats.get(repo) or {}
            top = sorted((entry.get("dropped") or {}).items(), key=lambda kv: (-kv[1], kv[0]))
            cells = ([str(entry.get("checked")), str(entry.get("solvable")),
                      f"{top[0][0]} ({top[0][1]})" if top else "none"] if entry
                     else ["unknown"] * 3)
            lines.append(f"| {repo} | " + " | ".join(cells) + f" | {allocation.get(repo, 0)} |")
        lines.append("")
    open_pr = result.get("open_pr_report") or {}
    if open_pr:
        lines += ["Open pull requests read before the full checks (newest first, at most "
                  "two pages per project):", ""]
        for repo in sorted(open_pr):
            entry = open_pr[repo]
            note = {"ok": "", "partial": " (listing partial: more pages may exist)",
                    "unknown": " (listing unknown: this filter skipped nothing)"}.get(
                entry.get("status"), "")
            lines.append(f"- {repo}: skipped before the check: {entry.get('skipped', 0)} "
                         f"(open_pr_mentions_issue), full checks still lost to an open pull "
                         f"request: {entry.get('lost', 0)}{note}.")
        lines.append("")
    judged = result.get("judged_memory")
    if judged is not None:
        lines += [f"Judged unusable until they change (dismissed feedback with `judged_on`): "
                  f"**{judged['skipped']}** skipped before the full check, "
                  f"**{judged['returned']}** came back after a change and were assessed again.", ""]
    counts = result["solvability_counts"]
    not_testable = result.get("not_testable") or []
    lines += ["## Solvable tasks", ""]
    if not result["solvable"] and not not_testable:
        lines.append("No new candidate in this sample was judged solvable on an ordinary "
                     "CPU machine under these rules; this does not mean none exist.")
    for card in result["solvable"]:
        lines += [f"- [{card['repository']}#{card['issue_number']}: {card['title']}]"
                  f"({card['issue_url']})",
                  f"  - Why: {card['why']}",
                  "  - Evidence: " + ", ".join(json.dumps(v, ensure_ascii=False)
                                               for v in card["evidence"])]
        check = card.get("frame_check")  # #1365
        if isinstance(check, dict):
            lines.append(f"  - Traceback line check: {check.get('status')}"
                         + (f" — {check.get('path')}:{check.get('line')} ({check.get('url')})"
                            if check.get("path") else ""))
    for card in not_testable:
        lines.append(f"- [{card['repository']}#{card['issue_number']}: {card['title']}]"
                     f"({card['issue_url']}) — clear, but not testable by the patch check: "
                     + ", ".join(json.dumps(v, ensure_ascii=False) for v in card["evidence"]))
    reasons = ", ".join(f"{k}: {v}" for k, v in counts["excluded_reasons"].items()) or "none"
    lines += ["",
              f"New candidates assessed: {counts['new_assessed']}; judged solvable: "
              f"{counts['solvable']}; selected: {counts['selected']} "
              "(at most five, at most one per project).",
              f"Excluded as not solvable: {counts['excluded']} ({reasons}). "
              f"Unclear: {counts['unclear']} (never counted as solvable)."]
    triaged = result.get("unclear_triaged") or []
    count_line = triage_count_line(triaged)
    if count_line:
        lines.append(count_line)
        for card in triaged:
            lines.append(f"- [{card['repository']}#{card['issue_number']}: {card['title']}]"
                         f"({card['issue_url']}) — not solvable ({card['reason']}): "
                         f"{json.dumps(card['quote'], ensure_ascii=False)}")
    # #1329: what the remaining unclear candidates lack, and the near-misses.
    unclear = [c for c in result.get("all_reviewed") or []
               if (c.get("solvability") or {}).get("status") == "unclear"]
    missing_counts = Counter(item for c in unclear
                             for item in (c["solvability"].get("missing") or []))
    if missing_counts:
        parts = ", ".join(f"{name} {n}" for name, n in sorted(
            missing_counts.items(), key=lambda kv: (-kv[1], kv[0])))
        lines.append(f"Unclear because of: {parts}.")
        nearly = [c for c in unclear
                  if len(c["solvability"].get("missing") or []) == 1][:5]
        if nearly:
            lines.append("Nearly solvable (unclear candidates that lack exactly one item):")
            for c in nearly:
                lines.append(f"- [{c['repository']}#{c['issue_number']}: {c['title']}]"
                             f"({c['issue_url']}) — missing: "
                             f"{c['solvability']['missing'][0]}")
    queue = result.get("solvability_judge_queue") or []
    if queue:
        lines.append(f"Unclear candidates that passed the pre-filter are queued for the "
                     f"local solvability judge, best ranked first: {len(queue)}.")
    lines += ["",
              "## Free and solvable", "",
              "At most ten entries, at most two per project; each was re-checked against "
              "the live issue, its comments and its linked pull requests.", ""]
    summary = result.get("holdup")
    if summary:
        lines += [f"Hold-up: {summary['holding_up']} of {summary['checked']} entries still hold up when the full issue text, all comments and timeline are re-read.", ""]
    for card in result["free_and_solvable"]:
        lines.append(f"- [{card['repository']}#{card['issue_number']}: {card['title']}]"
                     f"({card['issue_url']}) — age {card['age_days']} days, last activity "
                     f"{card['last_activity_at']}; why free and solvable: {card['why_free']} "
                     f"{card['why_solvable']}")
        rules = card.get("project_rules")
        if isinstance(rules, dict):
            for key, label in (("maintainer_agreement_before_pr",
                                "maintainer agreement before a pull request"),
                               ("ai_disclosure_or_human_written_texts",
                                "AI use disclosed or texts written by a person")):
                rule = rules.get(key)
                if not isinstance(rule, dict):
                    continue
                state = {True: "required", False: "not required"}.get(
                    rule.get("required"), "no hard rule stated")
                quote = (f"; docs: {json.dumps(rule['quote'], ensure_ascii=False)}"
                         if rule.get("quote") else "")
                lines.append(f"  - Project rule, {label}: {state}{quote} "
                             f"({rule.get('source_url')})")
    if not result["free_and_solvable"]:
        lines.append("No checked issue was both free and solvable under these rules; "
                     "this does not mean none exist.")
    prefiltered = result.get("prefiltered") or []
    failed = result.get("did_not_hold_up") or []
    if prefiltered or failed:
        lines += ["", "### Did not hold up", ""]
    count_line = prefilter_count_line(result.get("solvability_counts") or {})
    if prefiltered and count_line:
        lines += [count_line, ""]
    for card in prefiltered:
        line = (f"- [{card['repository']}#{card['issue_number']}: {card['title']}]"
                f"({card['issue_url']}) — did not hold up (pre-filtered before "
                "selection): " + ", ".join(card.get("holdup_reasons") or []))
        links = card.get("holdup_evidence") or []
        if links:
            line += " (comment: " + ", ".join(links) + ")"
        lines.append(line)
    for card in failed:
        line = (f"- [{card['repository']}#{card['issue_number']}: {card['title']}]({card['issue_url']})"
                f" — did not hold up: " + ", ".join(card.get("holdup_reasons") or []))
        links = card.get("holdup_evidence") or []
        if links:
            line += " (comment: " + ", ".join(links) + ")"
        lines.append(line)
    dropped = result.get("dropped_sources") or []
    if dropped:
        lines += ["", "## Dropped from this week's check", "",
                  "No merged pull request within the last 12 months, or project rules "
                  "(`ai_rules`) that rule out AI-written patches; checked again later.", ""]
        for item in dropped:
            lines.append(f"- {item['repository']} — {item['reason']} "
                         f"(checked {item['checked_on']})"
                         + (f": `{item['quote'].replace('`', '')}`" if item.get("quote") else ""))
    if "project_facts" in result:
        lines += ["", "## Project contribution facts", ""]
        facts = result["project_facts"]
        if not facts:
            lines.append("No top-candidate project was checked in this run; this does not "
                         "mean the facts are the same for every project.")
        for f in facts:
            archived = {True: "yes", False: "no"}.get(f["archived"], f["archived"])
            url = f" ({f['contributing_url']})" if f.get("contributing_url") else ""
            passage = (f"; passage: {json.dumps(f['ai_passage'], ensure_ascii=False)}"
                       if f.get("ai_passage") else "")
            lines += [f"- **{f['repository']}** — license: {f['license']}; language: "
                      f"{f['language']}; archived: {archived}; last push: "
                      f"{f['last_push_at']}; tests: {f['tests']}; CI: {f['ci']}; test tool: "
                      f"{f['test_tool']}",
                      f"  - CONTRIBUTING: {f['contributing']}{url}; CLA or DCO: "
                      f"{f['cla_or_dco']}; AI-generated contributions: "
                      f"{f['ai_contributions']}{passage}"]
    lines += ["", "## Up to five new tasks for human review", ""]
    if not result["new_top5"]:
        lines.append("No verified new tasks in the bounded sample; this does not mean none exist.")
    for c in result["new_top5"]:
        lines.extend([f"- [{c['repository']}#{c['issue_number']}: {c['title']}]({c['issue_url']})",
                      f"  - Area: {c['area']}; reason: {c['state']['reason']}; "
                      "confirm maintainer needs before contributing"])
    lines += ["", "## Already handled", ""]
    for item in result.get("already_handled", []):
        lines.append(f"- [{item['issue']}]({item['issue_url']}) — {item['status']}")
    if not result.get("already_handled"):
        lines.append("None in this sample.")
    lines += ["", "## Same-source plain-title baseline", ""]
    lines += [f"- {url}" for url in result["same_source_title_baseline_urls"]]
    lines += ["", "## Status counts", ""]
    lines += [f"- {key}: {value}" for key, value in sorted(result["state_counts"].items())]
    over_budget = [c["issue_url"] for c in result["all_reviewed"]
                   if c["state"]["reason"] == "linked_pr_review_budget_exceeded"]
    if over_budget:
        lines += ["", "## Issues exceeding the linked pull request review budget", ""]
        lines += [f"- {url}" for url in over_budget]
    lines += ["", "## Limitations", ""]
    lines += [f"- {v}" for v in result["limitations"]]
    if result["errors"]:
        lines += ["", "## Incomplete source checks", ""]
        lines += [f"- {v['repository']}: {v['stage']} ({v['error']})"
                  for v in result["errors"]]
    return "\n".join(lines) + "\n"


def source_discovery_usable(expansion):
    """Require fresh successful retrieval, not merely retained historical state."""
    return bool(expansion["listings"] or any(
        item["status"] == "confirmed_public_metadata"
        for item in expansion["detail_checks"]))


def report_errors(result):
    """Errors that fail the run (exit 2); supplementary check errors never do.

    A few unreadable sources or issues are only listed: one of them used to stop
    the saving of everything else found. Most of them unreadable (GitHub down,
    request limit reached) still fails the run.
    """
    fatal = []
    for stage, total in (("list", result.get("sources", 0)), ("verify", result.get("candidate_count", 0))):
        failed = [e for e in result["errors"] if e.get("stage") == stage]
        if failed and 2 * len(failed) > total:
            fatal += failed
    return fatal


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", default="eu_opportunity_sources.json")
    parser.add_argument("--output", default="results/european_ai")
    parser.add_argument("--review-ledger", default=None,
                        help="Optional source-pinned manual actionability review JSON")
    parser.add_argument("--discover-sources", action="store_true")
    parser.add_argument("--previous-candidates", default=None)
    parser.add_argument("--project-state", default=None,
                        help="Optional eu_project_scout state: added and paused projects")
    args = parser.parse_args(argv)
    try:
        config = json.loads(Path(args.sources).read_text(encoding="utf-8"))
        core_registry = core = config
        state = None
        if args.project_state:
            import eu_project_scout as scout
            state = scout.load_state(args.project_state)
            config = {**config, "repositories": scout.active_sources(config, state)}
        kept, dropped, activity_errors = drop_dormant_sources(config)
        kept, restricted, rule_errors = drop_ai_restricted_sources({**config, "repositories": kept})
        dropped += restricted
        activity_errors += rule_errors
        config = {**config, "repositories": kept}
        # The broader source discovery keeps following the reviewed core only.
        gone = {x["repository"] for x in dropped}
        core = {**core, "repositories": [s for s in core["repositories"] if s["repo"] not in gone]}
        source_errors = []
        source_usable = True
        if args.discover_sources:
            from eu_source_discovery import discover, write_report
            previous = json.loads(Path(args.previous_candidates).read_text(encoding="utf-8")) if args.previous_candidates and Path(args.previous_candidates).exists() else None
            expansion = discover(core, previous=previous)
            write_report(expansion, args.output)
            source_errors = expansion["errors"]
            source_usable = source_discovery_usable(expansion)
            for error in source_errors:
                print(f"Source discovery diagnostic: {json.dumps(error)}", file=sys.stderr)
            if source_errors and source_usable:
                print("::warning::Partial source discovery; successful observations retained, see SOURCE_DISCOVERY.md")
            if not source_usable:
                print("Source discovery has no fresh successful retrieval", file=sys.stderr)
        result = build(config, yield_history=(state or {}).get("yield_runs"))
        result["dropped_sources"] = dropped
        result["errors"].extend(activity_errors)
        result.setdefault("limitations", []).append(
            "Repositories with no merged pull request within the last 12 months are "
            "dropped from this run (bounded check of the 100 most recently updated closed "
            "pull requests per repository); a failed activity check keeps the repository "
            "and is listed under errors.")
        add_holdup_check(result)
        add_project_facts(result)
        out = Path(args.output)
        out.mkdir(parents=True, exist_ok=True)
        (out / "opportunities.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        (out / "OPPORTUNITIES.md").write_text(markdown(result), encoding="utf-8")
        if args.review_ledger:
            ledger = json.loads(Path(args.review_ledger).read_text(encoding="utf-8"))
            reviewed = annotate_quality(result, ledger,
                                        code_heads=fetch_code_heads(ledger, get_json))
            (out / "quality_review.json").write_text(
                json.dumps(reviewed, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            (out / "QUALITY_REVIEW.md").write_text(quality_markdown(reviewed), encoding="utf-8")
        if state is not None and not report_errors(result):
            scout.save_state(args.project_state, scout.update_usefulness(
                core_registry, state, result, today=dt.datetime.now(dt.timezone.utc).date()))
        print(f"::notice title=EU AI::{result['sources']} sources, {result['sampled_issues']} sampled, {result['candidate_count']} "
              f"triaged, {len(result['new_top5'])} new, {len(result['solvable'])} solvable, "
              f"{len(result['free_and_solvable'])} free and solvable, "
              f"{len(result['prefiltered'])} pre-filtered, "
              f"{len(result['project_facts'])} project fact sheets, "
              f"{len(dropped) - len(restricted)} dropped (no merge in 12 months), "
              f"{len(restricted)} dropped (AI rules: {', '.join(x['repository'] for x in restricted) or 'none'}), "
              f"{len(result['errors'])} errors")
        # Supplementary checks (project facts, activity check, hold-up re-read)
        # list errors in the report but never fail the whole run.
        return 0 if not report_errors(result) and source_usable else 2
    except (ValueError, OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
        print(f"EU discovery failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
