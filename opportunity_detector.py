"""Convert verified impact evidence into review-only human collaboration proposals.

This is deliberately a bounded triage, not a general impact ranking or a bot.
It never sends messages, creates issues, or infers a measured acceleration.
Declared upstream dependencies are re-read read-only on each run so the report
shows their current state; a failed read is reported as unknown, never resolved.
"""

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlencode

from http_util import get_json
from opportunity_state import ISSUE_URL, PR_URL, related_pull_requests


TRIGGERS = {
    "reported_speedup_pending_validation": ("validate_reported_speedup", "reported, not reproduced"),
    "explicit_upstream_dependency": ("unblock_declared_dependency", "author-declared, not proven blocking"),
    "reported_memory_blocker": ("verify_reported_failure", "commenter-reported, not reproduced"),
}
LOGIN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
DEPENDENCY_ACTIVITY_DAYS = 14
# `owner/repo#N` or same-repository `#N`. A bare number cannot distinguish an
# issue from a pull request, so pull-request reference forms are stripped first.
ISSUE_REF = re.compile(r"(?<![\w/.-])(?:([\w.-]+)/([\w.-]+))?#([1-9]\d*)\b")
PR_REF = re.compile(r"[\w.-]+/[\w.-]+/pull/[1-9]\d*|(?<![\w/.-])/pull/[1-9]\d*|\bPR\s*#[1-9]\d*", re.I)
DEPENDENCY_REASON_TEXT = {
    "issue_closed_completed": "issue closed as completed",
    "linked_pull_request_merged": "linked pull request merged",
    "issue_closed_not_completed": "issue closed without completion (for example not planned)",
    "open_recent_activity": f"open with activity in the last {DEPENDENCY_ACTIVITY_DAYS} days",
    "open_no_recent_activity": f"open with no activity in the last {DEPENDENCY_ACTIVITY_DAYS} days",
    "read_failed": "live read failed",
    "no_parseable_reference": "no parseable issue reference in the finding",
}


def build(impact, fetch=None, now=None):
    """Fail closed on partial or stale source evidence; never silently rank gaps."""
    cases = impact.get("cases")
    if (impact.get("status") != "completed" or impact.get("verified") != 10 or
            impact.get("selected") != 10 or not isinstance(cases, list) or len(cases) != 10 or
            impact.get("graph_comments_exact") != impact.get("graph_comments_selected")):
        raise ValueError("Impact audit is incomplete or comment evidence differs from sources")
    records = []
    for case in cases:
        if case.get("status") != "evidence_verified" or case.get("graph_status") != "exact_parity":
            raise ValueError(f"Stale or unverified source: {case.get('anchor_id')}")
        kind = case.get("evidence_class")
        if kind not in TRIGGERS or case.get("live_state") != "open":
            continue
        if kind == "explicit_upstream_dependency" and not case.get("declared_dependency", {}).get(
                "graph_contains_author_declared_dependency"):
            continue
        if kind == "reported_memory_blocker" and not case.get("graph_reported_blockers"):
            continue
        if (not SHA256.fullmatch(case.get("source_sha256", "")) or
                not case.get("source_url", "").startswith("https://github.com/")):
            raise ValueError(f"Invalid issue provenance for {case.get('anchor_id')}")
        proof = case.get("evidence") or []
        if not proof or any(not SHA256.fullmatch(e.get("sha256", "")) or
                            not e.get("url", "").startswith("https://github.com/") or
                            not e.get("matched_text") for e in proof):
            raise ValueError(f"Missing source-backed proof for {case.get('anchor_id')}")

        assignees = [login for login in case.get("assignees") or []
                     if isinstance(login, str) and LOGIN.fullmatch(login)]
        author = case.get("issue_author")
        if not assignees and isinstance(author, str) and LOGIN.fullmatch(author):
            contacts, contact_basis = [author], "issue_author_fallback"
        elif assignees:
            contacts, contact_basis = list(dict.fromkeys(assignees)), "github_issue_assignee"
        else:
            contacts, contact_basis = [], "no_public_contact"

        action, claim_scope = TRIGGERS[kind]
        records.append({
            "issue_id": case["anchor_id"], "title": case.get("title") or case["anchor_id"],
            "source_url": case["source_url"], "source_sha256": case["source_sha256"],
            "evidence_class": kind, "opportunity_type": action, "claim_scope": claim_scope,
            "candidate": case["candidate"], "validation_needed": case["next_check"],
            "evidence": [{"url": p["url"], "sha256": p["sha256"],
                          "quoted_phrase": p["matched_text"], "meaning": p["meaning"]} for p in proof],
            "related_dependency": case.get("declared_dependency", {}).get("task_id"),
            "contacts": contacts, "contact_basis": contact_basis,
            "suggested_channel": "existing_github_issue_comment",
            "suggested_question": f"Would a reproducible check help? {case['next_check']}",
            "communication_status": "human_review_required", "sent": False,
        })
    if fetch is not None:
        for record in records:
            if record["evidence_class"] == "explicit_upstream_dependency":
                record["dependency_state"] = recheck_dependency(record, fetch, now=now)
    # A resolved dependency is the most actionable lead; all other order is kept.
    records.sort(key=lambda record: 0 if (record.get("dependency_state") or {}).get("state") == "resolved" else 1)
    return {"status": "review_only", "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            "evidence_snapshot_utc": impact.get("snapshot_utc"),
            "scope": "Three explicit evidence categories within ten purposefully selected Taskboard issues",
            "examined": len(cases), "opportunities": records,
            "limitations": "Not project-wide, not independently measured speedups; no automated outreach. "
                           "Declared-dependency states are point-in-time read-only re-checks with a "
                           f"{DEPENDENCY_ACTIVITY_DAYS}-day activity window; a failed read is reported as "
                           "unknown and nothing is posted"}


def parse_dependency_reference(text, source_url):
    """Return the canonical issue URL for an `owner/repo#N` or same-repo `#N` mention.

    Pull-request references (`owner/repo/pull/N`, `/pull/N`, `PR #N`) are ignored:
    without a live read a bare number cannot tell an issue from a PR.
    """
    if not isinstance(text, str):
        return None
    source = ISSUE_URL.fullmatch(source_url) if isinstance(source_url, str) else None
    if source is None:
        return None
    owner, repo = source.group(1), source.group(2)
    for ref in ISSUE_REF.finditer(PR_REF.sub(" ", text)):
        ref_owner, ref_repo, number = ref.groups()
        return f"https://github.com/{ref_owner or owner}/{ref_repo or repo}/issues/{number}"
    return None


def check_dependency(fetch, issue_url, *, now=None, activity_days=DEPENDENCY_ACTIVITY_DAYS):
    """Re-read one declared dependency through the bounded opportunity-state path.

    Read-only: the issue (state, closed date), the first comment page and the
    bounded cross-reference timeline with each linked PR's merge status. Any
    failure raises; the caller records `unknown`, never `resolved`.
    """
    match = ISSUE_URL.fullmatch(issue_url)
    if match is None:
        raise ValueError("Invalid dependency issue URL")
    owner, repo, number = match.groups()
    api = f"https://api.github.com/repos/{owner}/{repo}/issues/{number}"
    issue = fetch(api)
    if not isinstance(issue, dict) or issue.get("html_url") != issue_url:
        raise ValueError("Dependency issue identity mismatch")
    if issue.get("state") not in {"open", "closed"}:
        raise ValueError("Unknown dependency issue state")
    query = urlencode({"per_page": 100, "page": 1})
    comments = fetch(f"{api}/comments?{query}")
    if not isinstance(comments, list) or any(not isinstance(c, dict) for c in comments):
        raise ValueError("Invalid dependency comments response")
    pulls = related_pull_requests(fetch, issue_url)

    def when(value):
        if not isinstance(value, str):
            return None
        try:
            stamp = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        return stamp if stamp.tzinfo else None

    now = now or dt.datetime.now(dt.timezone.utc)
    stamps = [when(issue.get("updated_at"))]
    stamps.extend(when(comment.get("created_at")) for comment in comments)
    stamps.extend(when(pull.get("created_at")) for pull in pulls)
    activity = [stamp for stamp in stamps if stamp is not None and stamp <= now]
    last = max(activity) if activity else None
    merged = [pull["url"] for pull in pulls if pull.get("merged")]
    result = {"issue_url": issue_url, "issue_state": issue["state"],
              "closed_at": issue.get("closed_at"),
              "last_activity_at": last.isoformat() if last else None,
              "activity_days": activity_days,
              "linked_pull_requests": [{"url": pull["url"], "state": pull["state"],
                                        "merged": bool(pull.get("merged"))} for pull in pulls]}
    if issue["state"] == "closed" and issue.get("state_reason") == "completed":
        return result | {"state": "resolved", "reason": "issue_closed_completed",
                         "evidence_urls": [issue_url]}
    if merged:
        return result | {"state": "resolved", "reason": "linked_pull_request_merged",
                         "evidence_urls": [issue_url] + merged}
    if issue["state"] == "closed":
        # Closed as not planned (or without a recorded reason) is a decline,
        # not a resolution; report unknown rather than resolved.
        return result | {"state": "unknown", "reason": "issue_closed_not_completed",
                         "evidence_urls": [issue_url]}
    if last is not None and now - last <= dt.timedelta(days=activity_days):
        return result | {"state": "active", "reason": "open_recent_activity",
                         "evidence_urls": [issue_url]}
    return result | {"state": "stale", "reason": "open_no_recent_activity",
                     "evidence_urls": [issue_url]}


def recheck_dependency(record, fetch, *, now=None):
    """Live state of one finding's declared dependency; failures become unknown."""
    texts = [record.get("related_dependency"), record.get("validation_needed")]
    texts.extend(proof.get("quoted_phrase") for proof in record.get("evidence") or [])
    issue_url = None
    for text in texts:
        issue_url = parse_dependency_reference(text, record.get("source_url"))
        if issue_url:
            break
    if issue_url is None:
        return {"state": "unknown", "reason": "no_parseable_reference",
                "issue_url": None, "evidence_urls": [record["source_url"]]}
    try:
        return check_dependency(fetch, issue_url, now=now)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return {"state": "unknown", "reason": "read_failed",
                "detail": f"{type(exc).__name__}: {exc}",
                "issue_url": issue_url, "evidence_urls": [issue_url]}


def dependency_link_label(url):
    """Short evidence-link label: `#N` for issues, `PR #N` for pull requests."""
    for pattern, prefix in ((ISSUE_URL, "#"), (PR_URL, "PR #")):
        match = pattern.fullmatch(url)
        if match:
            return prefix + match.group(3)
    return url


def markdown(result):
    lines = ["# Research opportunities for human review", "",
             "**Read-only pilot.** Every finding is derived from the independent ten-issue impact audit. "
             "No GitHub messages, labels or notifications have been sent. "
             "Selection is not a project-wide ranking or a verified acceleration.", "",
             f"Examined **{result['examined']}** purposefully sampled issues; "
             f"**{len(result['opportunities'])}** evidence-triggered proposals.", ""]
    for record in result["opportunities"]:
        lines.extend([f"## [{record['issue_id']}]({record['source_url']}) — {record['title']}", "",
                      f"- Evidence: `{record['evidence_class']}` ({record['claim_scope']}).",
                      f"- Proposed action: {record['candidate']}",
                      f"- Required verification: {record['validation_needed']}"])
        dependency = record.get("dependency_state")
        if dependency:
            reason = DEPENDENCY_REASON_TEXT.get(dependency.get("reason"), str(dependency.get("reason")))
            if dependency.get("last_activity_at"):
                reason += f"; last activity {dependency['last_activity_at']}"
            evidence = ", ".join(f"[{dependency_link_label(url)}]({url})"
                                 for url in dependency.get("evidence_urls") or [])
            lines.append(f"- Declared dependency state: **{dependency.get('state')}** "
                         f"({reason}); evidence: {evidence}")
        lines.extend([f"- Public contact: {', '.join('@' + login for login in record['contacts']) or 'unavailable'} "
                      f"(`{record['contact_basis']}`; please confirm the appropriate person).",
                      f"- Suggested channel: [existing issue]({record['source_url']}); "
                      "**human approval required before any outreach**.",
                      f"- Draft question for review: {record['suggested_question']}",
                      "- Original-source evidence:"])
        lines.extend(f"  - [{proof['quoted_phrase'].replace(chr(10), ' ')}]({proof['url']}) "
                     f"(SHA256 `{proof['sha256']}`)" for proof in record["evidence"])
        if record["related_dependency"]:
            lines.append(f"- Author-declared upstream task: `{record['related_dependency']}`.")
        lines.append("")
    lines.extend(["## Boundaries", "", result["limitations"],
                  "Source evidence is attributed to issue authors/commenters; its scientific claims remain unverified."])
    return "\n".join(lines) + "\n"


def live_fetch(url):
    """Read-only GitHub JSON fetch, same shared path as the other probes."""
    return get_json(url, user_agent="ai-research-graph-opportunity-detector")[0]


def main(argv=None, fetch=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--impact", default="results/impact_evidence.json")
    parser.add_argument("--output", default="results")
    parser.add_argument("--offline", action="store_true",
                        help="skip the live dependency re-check; no dependency state is reported")
    args = parser.parse_args(argv)
    try:
        study = json.loads(Path(args.impact).read_text(encoding="utf-8"))
        result = build(study, fetch=None if args.offline else (fetch or live_fetch))
    except (OSError, KeyError, ValueError, TypeError) as exc:
        print(f"Opportunity detector: source_error ({type(exc).__name__}: {exc})", file=sys.stderr)
        return 1
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    (out / "opportunities.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (out / "OPPORTUNITIES.md").write_text(markdown(result), encoding="utf-8")
    print(f"Review proposals: {len(result['opportunities'])} / {result['examined']} source-verified issues")
    return 0


if __name__ == "__main__":
    sys.exit(main())
