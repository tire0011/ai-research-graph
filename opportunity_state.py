"""Conservative state checks for opportunities discovered from public GitHub tasks.

A cross-referenced PR is evidence of activity, not proof a task was fixed.
This module never posts, claims a task, or infers scientific benefit.
"""

from __future__ import annotations

import datetime as dt
import re
import urllib.error
from urllib.parse import urlencode

ISSUE_URL = re.compile(r"https://github\.com/([\w.-]+)/([\w.-]+)/issues/([1-9]\d*)")
PR_API = re.compile(r"https://api\.github\.com/repos/([\w.-]+)/([\w.-]+)/pulls/([1-9]\d*)")
PR_URL = re.compile(r"https://github\.com/([\w.-]+)/([\w.-]+)/pull/([1-9]\d*)")
PAGE_SIZE = 100
MAX_TIMELINE_PAGES = 3
MAX_LINKED_PRS = 5
MAX_CLOSED_PR_OUTCOME_CHECKS = 10  # #1388: PR comment requests per run

FOLLOW_UP_FEEDBACK = {"reviewed", "proposal_prepared", "published", "response_received"}
MAINTAINER_ASSOCIATIONS = {"OWNER", "MEMBER", "COLLABORATOR"}
# Deliberately narrow: no keyword-only "wontfix" inference from arbitrary users.
MAINTAINER_DECLINE = re.compile(
    r"\b(?:i\s+don['’]t\s+think\s+we['’]ll|"
    r"we\s+(?:won['’]t|will\s+not|don['’]t\s+plan\s+to|do\s+not\s+plan\s+to))"
    r"\s+(?:address|fix|implement|support|accept|merge|add)\b", re.I
)


# Narrow first-person implementation offers; ambiguity means ask first,
# not a claim that someone has actually started coding.
IMPLEMENTATION_OFFER = re.compile(
    r"\b(?:I\s+(?:can|will|plan\s+to|would\s+like\s+to|am\s+happy\s+to)|"
    r"I['’](?:ll|d\s+be\s+happy\s+to)|(?:happy\s+to|can)\s+)"
    r"\s*(?:put\s+up|open|submit|create|send|prepare|implement|work\s+on|fix)"
    r"\b[^\n.!?]{0,80}\b(?:PR|pull\s+request|patch|this|it|fix)\b", re.I
)

# Offers the narrow pattern above misses: contractions ("I'd like to work on
# this"), questions ("can I take this"), progressive forms ("working on a fix")
# and assignment requests ("please assign this issue to me"). Same verdict.
CLAIMING_OFFER = re.compile(
    r"\b(?:I['’]d\s+like\s+to|(?:can|could|may)\s+I)\s+"
    r"(?:take|work\s+on|handle|fix|implement|pick\s+up|look\s+into)"
    r"\b[^\n.!?]{0,80}\b(?:PR|pull\s+request|patch|this|it|fix|issue)\b"
    r"|\bworking\s+on\s+(?:a\s+|the\s+)?"
    r"(?:fix|patch|PR|pull\s+request|this|it|issue)\b"
    r"|\b(?:please\s+)?assign\s+(?:this\s+issue|the\s+issue|this|it)\s+to\s+me\b"
    r"|\bassign\s+me\s+to\s+(?:this|it|the\s+issue)\b", re.I
)

# Claims that work is already done or reserved, which the offer patterns above
# miss: readiness claims ("I already have a fix and a test ready"), bare
# assignment requests ("please assign me", "asking it to be assigned"), slash
# commands ("/take"), announced pull requests ("I'll open a PR") and offered or
# ready fixes ("I prepared a focused fix", "I'd be happy to take it", "I'd like
# to work on this", "can I take this", "I'd like to investigate this"). The
# issue body and every comment are scanned below, whoever wrote them. Questions
# that are not claims ("has anyone found a fix?") must not match.
WORK_CLAIM = re.compile(
    r"(?:^|[\s(>])/take\b"
    r"|\b(?:please\s+)?assign\s+me\b"
    r"|\b(?:asking|requesting|waiting)\s+(?:this\s+|it\s+|the\s+issue\s+)?to\s+be\s+assigned\b"
    r"|\bI\s+already\s+(?:have|got|'ve\s+got)\b[^\n.!?]{0,60}"
    r"\b(?:fix|patch|PR|pull\s+request|solution|tests?)\w*\b"
    r"|\b(?:fix|patch|PR|pull\s+request)\w*\s+and\s+(?:a\s+)?tests?\b[^\n.!?]{0,20}\bready\b"
    r"|\bI['’]ll\s+open\s+(?:a\s+)?(?:PR|pull\s+request)\b"
    r"|\bI\s+(?:have\s+)?(?:prepared|wrote|made|drafted)\s+(?:a\s+)?"
    r"(?:focused\s+|small\s+)?(?:fix|patch|PR|pull\s+request)\b"
    r"|\bhappy\s+to\s+(?:take|work\s+on|pick\s+up)\s+(?:it|this)\b"
    r"|\bI['’]d\s+like\s+to\s+(?:work\s+on|investigate|look\s+into)\s+(?:this|it|the\s+issue)\b"
    r"|\bI\s+would\s+like\s+to\s+(?:work\s+on|investigate|look\s+into)\s+(?:this|it|the\s+issue)\b"
    r"|\bI['’]ll\s+start\s+with\s+(?:an?\s+)?[\w-]*\s*reproduction\b"
    r"|\bcan\s+I\s+take\s+(?:this|it)\b",
    re.I
)

# A reply confirming another person's offer (#1353); counted only by confirmed_claim.
CLAIM_CONFIRMATION_RE = re.compile(
    r"\bplease\s+go\s+ahead\b"
    r"|\bthanks?\s+for\s+(?:picking|taking|grabbing)\s+(?:this|it|the\s+issue)\b(?:\s+up\b)?",
    re.I)


def confirmed_claim(texts):
    """(quote, url) when a later reply by a different author confirms an earlier
    offer in the chronological (body, author, url) `texts`; else None (#1353)."""
    offered_by = None
    for body, author, link in texts:
        if not isinstance(body, str):
            continue
        if offered_by is None:
            if isinstance(author, str) and any(rx.search(body) for rx in
                                               (IMPLEMENTATION_OFFER, CLAIMING_OFFER, WORK_CLAIM)):
                offered_by = author.casefold()
        elif isinstance(author, str) and author.casefold() != offered_by:
            found = CLAIM_CONFIRMATION_RE.search(body)
            if found:
                return claim_quote(body, found), link
    return None


class TimelineTruncated(ValueError):
    """The bounded timeline may omit more recent events."""

    def __init__(self, pulls):
        super().__init__("Issue timeline pagination cap reached")
        self.pulls = pulls


class LinkedPullRequestLimitExceeded(ValueError):
    """The timeline contains more linked PRs than the review budget allows."""


def related_pull_requests(fetch, issue_url: str, *, with_events: bool = False) -> list[dict]:
    """Read the bounded timeline and verify cross-referenced PRs live.

    Failure or incomplete pagination must become needs_review at the caller,
    never a new recommendation. Cross-references may be merely textual.
    With with_events=True each record also carries its raw timeline event
    under "event" (#1388), which closed_pr_outcome reads.
    """
    match = ISSUE_URL.fullmatch(issue_url)
    if match is None:
        raise ValueError("Invalid GitHub issue URL")
    owner, repo, number = match.groups()
    api = f"https://api.github.com/repos/{owner}/{repo}/issues/{number}/timeline"
    links: dict[str, dict] = {}
    truncated = False
    for page in range(1, MAX_TIMELINE_PAGES + 1):
        query = urlencode({"per_page": PAGE_SIZE, "page": page})
        events = fetch(f"{api}?{query}")
        if not isinstance(events, list):
            raise ValueError("Invalid GitHub issue timeline response")
        for event in events:
            if not isinstance(event, dict):
                raise ValueError("Invalid GitHub timeline event")
            if event.get("event") != "cross-referenced":
                continue
            source = event.get("source") or {}
            if not isinstance(source, dict):
                raise ValueError("Invalid cross-reference source")
            item = source.get("issue") or {}
            if not isinstance(item, dict):
                raise ValueError("Invalid cross-reference issue")
            pr = item.get("pull_request")
            if pr is None:
                continue
            url = pr.get("url") if isinstance(pr, dict) else None
            if not isinstance(url, str) or not PR_API.fullmatch(url):
                raise ValueError("Invalid cross-referenced PR URL")
            links.setdefault(url, event)
            if len(links) > MAX_LINKED_PRS:
                raise LinkedPullRequestLimitExceeded("Too many linked PRs to verify")
        if len(events) < PAGE_SIZE:
            break
    else:
        truncated = True

    result = []
    for url in sorted(links):
        pull = fetch(url)
        if not isinstance(pull, dict):
            raise ValueError("Invalid linked PR response")
        match = PR_API.fullmatch(url)
        assert match is not None
        owner, repo, number = match.groups()
        expected_url = f"https://github.com/{owner}/{repo}/pull/{number}"
        if pull.get("html_url") != expected_url or pull.get("state") not in {"open", "closed"}:
            raise ValueError("Linked PR identity or state mismatch")
        author = (pull.get("user") or {}).get("login")
        if author is not None and not isinstance(author, str):
            raise ValueError("Invalid linked PR author")
        record = {
            "url": expected_url,
            "state": pull["state"],
            "merged": bool(pull.get("merged_at")),
            "author": author,
            "created_at": pull.get("created_at"),
        }
        if with_events:
            record["event"] = links[url]
        result.append(record)
    if truncated:
        raise TimelineTruncated(result)
    return result


TARGET_RE = re.compile(r"^([\w.-]+)/([\w.-]+)#([1-9]\d*)$")


def claim_quote(text: str, match: re.Match, limit: int = 200) -> str:
    """Sentence-level quote around a claim match, for human review."""
    start = match.start()
    while start > 0 and text[start - 1] not in ".!?\n":
        start -= 1
    end = match.end()
    while end < len(text) and text[end] not in ".!?\n":
        end += 1
    if end < len(text) and text[end] in ".!?":
        end += 1
    return " ".join(text[start:end].split())[:limit]


# #1388: what happened to a closed cross-referenced pull request. Rejection
# reuses the narrow maintainer-decline pattern; abandonment needs the author
# announcing withdrawal, a bot naming inactivity, or a maintainer naming
# inactivity next to the closure.
PR_AUTHOR_WITHDRAWAL = re.compile(
    r"\b(?:i['’]?m\s+closing|i\s+am\s+closing|closing\s+this|i['’]?ll\s+close|"
    r"i\s+will\s+close|abandon\w*|withdraw\w*|no\s+longer\s+(?:working|able|maintain\w*)|"
    r"(?:don['’]?t|do\s+not|haven['’]?t|hasn['’]?t)\s+(?:have|had|has)\s+time|"
    r"stepping\s+(?:away|back)|giv(?:e|ing)\s+up|gave\s+up)\b", re.I)
_INACTIVE = r"(?:stale|inactiv\w+|no\s+(?:recent\s+)?activity|lack\s+of\s+activity)"
PR_INACTIVITY_WORD = re.compile(rf"\b{_INACTIVE}\b", re.I)
PR_INACTIVITY_CLOSE = re.compile(
    rf"\bclos\w*\b[^.\n]{{0,80}}\b{_INACTIVE}\b|\b{_INACTIVE}\b[^.\n]{{0,80}}\bclos\w*\b", re.I)
# A close naming the work as done elsewhere is not an abandonment.
PR_DONE_ELSEWHERE = re.compile(
    r"\b(?:superseded|duplicat\w+|already\s+(?:fixed|merged|done|addressed)|fixed\s+in)\b", re.I)
PR_OUTCOMES = {"merged", "rejected", "abandoned", "unknown"}


def closed_pr_outcome(event, comments):
    """Classify one cross-referenced PR (#1388): merged, rejected, abandoned, unknown.

    `event` is the raw cross-referenced timeline event (already fetched);
    `comments` are the PR's conversation comments, or None when the request
    failed or was not made. The record carries the outcome, the PR number
    ("pr"), its URL and the evidence (literal quote and comment URL when a
    comment decided). merged needs no request (merged_at is in the event);
    rejected needs a maintainer comment declining the change; abandoned needs
    the author announcing withdrawal, a bot naming inactivity, or a maintainer
    naming inactivity next to the closure, and no rejection. Missing fields,
    failed or incomplete reads, no decisive comment: unknown. Not proof of a fix.
    """
    base = {"pr": None, "url": None}

    def record(outcome, reason, evidence=(), quote=None):
        return {"outcome": outcome, **base, "reason": reason, "evidence": list(evidence),
                **({"quote": quote} if quote is not None else {})}

    source = event.get("source") if isinstance(event, dict) else None
    item = source.get("issue") if isinstance(source, dict) else None
    pull = item.get("pull_request") if isinstance(item, dict) else None
    api_url = pull.get("url") if isinstance(pull, dict) else None
    match = PR_API.fullmatch(api_url) if isinstance(api_url, str) else None
    if (not isinstance(event, dict) or event.get("event") != "cross-referenced"
            or match is None):
        return record("unknown", "invalid_event")
    owner, repo, number = match.groups()
    base = {"pr": int(number), "url": f"https://github.com/{owner}/{repo}/pull/{number}"}
    if pull.get("merged_at"):
        return record("merged", "merged_at_set", [base["url"]])
    if not isinstance(comments, list) or any(not isinstance(c, dict) for c in comments):
        return record("unknown", "comments_unavailable")
    count = item.get("comments")
    if type(count) is not int or count != len(comments):
        return record("unknown", "incomplete_comments")
    for comment in comments:  # a maintainer rejection decides before abandonment
        body = comment.get("body")
        if comment.get("author_association") in MAINTAINER_ASSOCIATIONS and isinstance(body, str):
            found = MAINTAINER_DECLINE.search(body)
            if found:
                proof = comment.get("html_url")
                return record("rejected", "maintainer_declined",
                              [proof] if isinstance(proof, str) else [base["url"]],
                              claim_quote(body, found))
    user = item.get("user")
    author = user.get("login") if isinstance(user, dict) else None
    for comment in comments:
        body = comment.get("body")
        if not isinstance(body, str) or PR_DONE_ELSEWHERE.search(body):
            continue
        user = comment.get("user")
        login = user.get("login") if isinstance(user, dict) else None
        bot = ((isinstance(login, str) and login.casefold().endswith("[bot]"))
               or (isinstance(user, dict) and user.get("type") == "Bot"))
        withdrawn = (isinstance(login, str) and isinstance(author, str)
                     and login.casefold() == author.casefold()
                     and PR_AUTHOR_WITHDRAWAL.search(body))
        # only authors, bots and maintainers can evidence why a PR was closed
        inactivity = ((bot and PR_INACTIVITY_WORD.search(body))
                      or (comment.get("author_association") in MAINTAINER_ASSOCIATIONS
                          and PR_INACTIVITY_CLOSE.search(body)))
        found = withdrawn or inactivity
        if found:
            proof = comment.get("html_url")
            return record("abandoned", "author_withdrew" if withdrawn else "inactivity_close",
                          [proof] if isinstance(proof, str) else [base["url"]],
                          claim_quote(body, found))
    return record("unknown", "no_decisive_comment")


def fetch_closed_pr_outcomes(fetch, issue_url, prs, *, limit=MAX_CLOSED_PR_OUTCOME_CHECKS):
    """Classify each closed same-repository PR of an issue (#1388).

    `prs` are related_pull_requests records read with with_events=True. Merged
    PRs need no request; comments are fetched only for closed, unmerged
    same-repository PRs, at most `limit` per run — the rest and failed requests
    stay "unknown". Returns (outcomes, spent); failures never raise.
    """
    match = ISSUE_URL.fullmatch(issue_url) if isinstance(issue_url, str) else None
    if match is None:
        raise ValueError("Invalid GitHub issue URL")
    target = tuple(part.casefold() for part in match.groups()[:2])
    outcomes, spent = [], 0
    for pr in prs:
        link = (PR_URL.fullmatch(pr["url"]) if isinstance(pr, dict)
                and isinstance(pr.get("url"), str) else None)
        if (link is None or pr.get("state") != "closed"
                or tuple(p.casefold() for p in link.groups()[:2]) != target):
            continue  # open or cross-repository PRs never reach this check
        outcome = closed_pr_outcome(pr.get("event"), None)
        if outcome["outcome"] == "merged" or outcome["url"] is None:
            outcomes.append(outcome)
            continue
        if spent >= limit:
            outcomes.append({**outcome, "reason": "over_limit"})
            continue
        spent += 1
        owner, repo, number = link.groups()
        query = urlencode({"per_page": PAGE_SIZE, "page": 1})
        try:
            comments = fetch(f"https://api.github.com/repos/{owner}/{repo}"
                            f"/issues/{number}/comments?{query}")
        except (ValueError, TypeError, KeyError, urllib.error.URLError, TimeoutError):
            outcomes.append({**outcome, "reason": "fetch_failed"})
            continue
        outcomes.append(closed_pr_outcome(pr.get("event"), comments))
    return outcomes, spent


def recheck_targets(targets, fetch):
    """Re-check proposed targets ("owner/repo#number") for new claims.

    `fetch(url)` returns parsed GitHub JSON; network happens only through it.
    Returns one record per target with state "still_free", "claimed" (with
    quote, author, date and url), "linked_pr" or "closed". Invalid or
    incomplete reads raise ValueError, so a target is never reported still
    free on partial evidence.
    """
    records = []
    for target in targets:
        match = TARGET_RE.fullmatch(target) if isinstance(target, str) else None
        if match is None:
            raise ValueError("Invalid proposal target")
        owner, repo, number = match.groups()
        api = f"https://api.github.com/repos/{owner}/{repo}/issues/{number}"
        issue_url = f"https://github.com/{owner}/{repo}/issues/{number}"
        issue = fetch(api)
        if (not isinstance(issue, dict) or issue.get("html_url") != issue_url
                or issue.get("state") not in {"open", "closed"}):
            raise ValueError("Invalid target issue re-read")
        record = {"target": target, "issue_url": issue_url}
        if issue["state"] == "closed":
            records.append(record | {"state": "closed"})
            continue
        count = issue.get("comments")
        if type(count) is not int or not 0 <= count <= 100:
            raise ValueError("Unknown or excessive target comment count")
        texts = [(issue.get("body"), (issue.get("user") or {}).get("login"),
                  issue.get("created_at"), issue_url)]
        if count:
            comments = fetch(f"{api}/comments?per_page=100&page=1")
            if (not isinstance(comments, list) or len(comments) != count
                    or any(not isinstance(c, dict) for c in comments)):
                raise ValueError("Incomplete target comment fetch")
            texts += [(c.get("body"), (c.get("user") or {}).get("login"),
                       c.get("created_at"), c.get("html_url")) for c in comments]
        claimed = None
        for body, author, date, url in texts:
            if not isinstance(body, str):
                continue
            found = WORK_CLAIM.search(body)
            if found:
                claimed = {
                    "state": "claimed", "quote": claim_quote(body, found),
                    "author": author if isinstance(author, str) else None,
                    "date": date if isinstance(date, str) else None,
                    "url": url if isinstance(url, str) else issue_url,
                }
                break
        if claimed is not None:
            records.append(record | claimed)
            continue
        target_repo = (owner.casefold(), repo.casefold())
        linked = []
        for pr in related_pull_requests(fetch, issue_url):
            parts = PR_URL.fullmatch(pr["url"])
            if parts and tuple(p.casefold() for p in parts.groups()[:2]) == target_repo:
                linked.append({"url": pr["url"], "state": pr["state"],
                               "merged": pr["merged"]})
        if linked:
            records.append(record | {"state": "linked_pr", "prs": linked})
        else:
            records.append(record | {"state": "still_free"})
    return records


def classify(issue: dict, comments: list[dict], linked_prs: list[dict] | None,
             *, actor: str | None, feedback_state: str = "new",
             now=None, activity_days=30, timeline_truncated=False,
             validation_error: str | None = None,
             closed_pr_outcomes: list[dict] | None = None) -> dict:
    """Give a reason and original evidence links for a conservative state.

    closed_pr_outcomes (#1388) holds one record per closed same-repo PR; only
    when all are "abandoned" does the closed-PR reason stop dropping the issue.
    """
    url = issue.get("html_url")
    if not isinstance(url, str) or not ISSUE_URL.fullmatch(url):
        raise ValueError("Missing canonical issue URL")
    if issue.get("state") not in {"open", "closed"}:
        raise ValueError("Unknown issue state")
    if not isinstance(comments, list):
        raise ValueError("Invalid issue comments")
    if feedback_state not in {"new", "reviewed", "proposal_prepared", "published",
                              "response_received", "resolved", "dismissed"}:
        raise ValueError("Unknown feedback state")
    if actor is not None and not re.fullmatch(r"[A-Za-z\d](?:[A-Za-z\d-]{0,37}[A-Za-z\d])?", actor):
        raise ValueError("Invalid GitHub account")
    if any(not isinstance(comment, dict) for comment in comments):
        raise ValueError("Invalid issue comment")

    def verdict(status: str, reason: str, evidence: list[str] | None = None) -> dict:
        return {"status": status, "reason": reason, "evidence_urls": evidence or [url]}

    if issue["state"] == "closed":
        return verdict("closed_or_resolved", "github_issue_closed_not_proof_of_fix")
    if feedback_state == "resolved":
        return verdict("closed_or_resolved", "human_feedback_resolved_not_github_verified")
    if feedback_state == "dismissed":
        return verdict("dismissed", "human_feedback_dismissed")
    if feedback_state in FOLLOW_UP_FEEDBACK:
        return verdict("follow_up", "prior_human_feedback")

    user = (actor or "").casefold()
    creator = (issue.get("user") or {}).get("login")
    if actor and isinstance(creator, str) and creator.casefold() == user:
        return verdict("follow_up", "actor_created_issue")
    for comment in comments:
        commenter = (comment.get("user") or {}).get("login")
        if actor and isinstance(commenter, str) and commenter.casefold() == user:
            evidence = comment.get("html_url")
            return verdict("follow_up", "actor_commented",
                           [evidence] if isinstance(evidence, str) else [url])

    # An explicit maintainer decision overrides a merely open issue.
    # Do not treat comment text from random users as maintainer intent.
    for comment in comments:
        association = comment.get("author_association")
        statement = comment.get("body")
        if (association in MAINTAINER_ASSOCIATIONS and isinstance(statement, str)
                and MAINTAINER_DECLINE.search(statement)):
            proof = comment.get("html_url")
            return verdict("needs_review", "maintainer_explicitly_declined_requested_work",
                           [proof] if isinstance(proof, str) and proof.startswith(
                               "https://github.com/") else [url])

    assigned = [
        item.get("login") for item in issue.get("assignees", [])
        if isinstance(item, dict) and isinstance(item.get("login"), str)
    ]
    if actor and user in {login.casefold() for login in assigned}:
        return verdict("follow_up", "actor_assigned")

    # GitHub timelines cross-reference ANY PR that mentions an issue URL.
    # An analysis PR in another repository is not a fix or participation in
    # the target repository. Keep such references in source evidence only.
    same_repo_prs = []
    if linked_prs is not None:
        if not isinstance(linked_prs, list):
            raise ValueError("Invalid linked PRs")
        issue_parts = ISSUE_URL.fullmatch(url)
        assert issue_parts is not None
        target_repo = tuple(p.casefold() for p in issue_parts.groups()[:2])
        for pr in linked_prs:
            if not isinstance(pr, dict) or pr.get("state") not in {"open", "closed"}:
                raise ValueError("Invalid linked PR status")
            pr_url = pr.get("url")
            match = PR_URL.fullmatch(pr_url) if isinstance(pr_url, str) else None
            if match is None:
                raise ValueError("Invalid linked PR evidence")
            source_repo = tuple(p.casefold() for p in match.groups()[:2])
            if source_repo != target_repo:
                continue
            same_repo_prs.append(pr)
            if actor and isinstance(pr.get("author"), str) and pr["author"].casefold() == user:
                return verdict("follow_up", "actor_cross_referenced_pr", [pr_url])

    evidence = {}
    if assigned:
        names = {login.casefold() for login in assigned}
        events = [((c.get("user") or {}).get("login"), c.get("created_at"), c.get("html_url"))
                  for c in comments]
        events.extend((p.get("author"), p.get("created_at"), p["url"]) for p in same_repo_prs)
        now = now or dt.datetime.now(dt.timezone.utc)
        activity = []
        for author, timestamp, link in events:
            if not isinstance(author, str) or author.casefold() not in names:
                continue
            try:
                when = dt.datetime.fromisoformat((timestamp or "").replace("Z", "+00:00"))
            except (ValueError, AttributeError):
                return verdict("needs_review", "invalid_assignee_activity")
            if (not when.tzinfo or when > now or not isinstance(link, str)
                    or not (link.startswith(url + "#issuecomment-") or PR_URL.fullmatch(link))):
                return verdict("needs_review", "invalid_assignee_activity")
            activity.append((when, link))
        last, source = max(activity) if activity else (None, url)
        evidence = {"last_activity_at": last.isoformat() if last else None,
                    "activity_days": activity_days}
        if last and now - last <= dt.timedelta(days=activity_days):
            return verdict("in_progress", "assigned_active", [source]) | evidence
        if timeline_truncated and not last:
            return verdict("in_progress", "issue_assigned_activity_unconfirmed")
    if validation_error or linked_prs is None or timeline_truncated:
        return verdict("needs_review", "pr_context_unavailable") | evidence
    open_prs = [pr["url"] for pr in same_repo_prs if pr["state"] == "open"]
    if open_prs:
        return verdict("in_progress", "open_cross_referenced_pr_not_proof_of_fix", open_prs)
    abandoned_prs = []
    if same_repo_prs:
        closed_urls = [pr["url"] for pr in same_repo_prs]
        outcomes = {}
        if closed_pr_outcomes is not None:
            if not isinstance(closed_pr_outcomes, list):
                raise ValueError("Invalid closed PR outcomes")
            for outcome in closed_pr_outcomes:
                if (not isinstance(outcome, dict) or not isinstance(outcome.get("url"), str)
                        or outcome.get("outcome") not in PR_OUTCOMES):
                    raise ValueError("Invalid closed PR outcome")
                outcomes[outcome["url"]] = outcome["outcome"]
        if closed_pr_outcomes is not None and all(
                outcomes.get(u) == "abandoned" for u in closed_urls):
            # #1388: all closed PRs abandoned; the checks below still apply.
            abandoned_prs = closed_urls
        else:
            return verdict("needs_review", "closed_cross_referenced_pr_not_proof_of_fix",
                           closed_urls)
    # An explicit offer still requires coordination on a silent assignment.
    # A work claim (fix already written, assignment requested, "/take") makes
    # the issue not free as well, including when the issue author wrote it.
    offer_sources = [(issue.get("body"), (issue.get("user") or {}).get("login"), url)] + [
        (c.get("body"), (c.get("user") or {}).get("login"), c.get("html_url")) for c in comments]
    confirmed = confirmed_claim(offer_sources)
    if confirmed is not None:
        proof = confirmed[1]
        return verdict("needs_review", "work_claim_confirmed",
                       [proof] if isinstance(proof, str) and proof.startswith("https://github.com/")
                       else [url])
    for statement, _author, proof in offer_sources:
        if not isinstance(statement, str):
            continue
        proof_urls = [proof] if isinstance(proof, str) and proof.startswith(
            "https://github.com/") else [url]
        if IMPLEMENTATION_OFFER.search(statement) or CLAIMING_OFFER.search(statement):
            return verdict("needs_review", "implementation_offer_requires_coordination",
                           proof_urls)
        if WORK_CLAIM.search(statement):
            return verdict("needs_review", "work_claim_requires_coordination", proof_urls)
    if assigned:
        return verdict("in_progress", "assigned_stale", [source]) | evidence
    if abandoned_prs:
        # #1388: all closed cross-referenced PRs abandoned; candidate again.
        return verdict("new", "closed_cross_referenced_prs_abandoned", abandoned_prs)
    return verdict("new", "open_unassigned_no_observed_actor_or_pr_activity")
