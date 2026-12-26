"""Read-only evidence-backed discovery of 50 independently selected open Taskboard issues.

No GitHub writes, notifications, or inferred scientific gains.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from http_util import get_json as fetch_json

from opportunity_feedback import read_feedback
from opportunity_state import (TimelineTruncated, classify, related_pull_requests,
                               recheck_targets)

REPO = "OpenEuroLLM/Taskboard"
LIMIT = 50
MAX_PAGES = 30
MAX_COMMENTS = 100
GITHUB = "https://api.github.com"
LOGIN = re.compile(r"^[A-Za-z\d](?:[A-Za-z\d-]{0,37}[A-Za-z\d])?$")
SIGNALS = {
    "reported_memory_issue": (
        re.compile(r"\b(?:OOM|out[ -]of[ -]memory|memory exhaustion|runs? out of (?:GPU )?memory)\b", re.I),
        "Reported memory difficulty; reproduce it and locate the failure phase.",
    ),
    "performance_mention": (
        re.compile(r"\b(?:speedup|faster|\d+(?:\.\d+)?\s*%\s*(?:improvement|faster)|\d+(?:\.\d+)?\s*[kKmM]?\s*tokens/s)\b", re.I),
        "Reported performance phrase, not an independently reproduced gain; request comparable measurements.",
    ),
    "open_question": (
        re.compile(r"\b(?:does anyone|has anyone|help wanted|not sure how|any idea|"
                   r"we need someone|open question|TODO: figure out)\b", re.I),
        "question may already be answered off-GitHub; confirm before volunteering",
    ),
}
DEPENDENCY = re.compile(
    r"(?im)^\s*(?:#{1,4}\s*)?(?:\*\*|__)?dependenc(?:y|ies)(?:\*\*|__)?\s*:?\s*"
    r"(?:\r?\n\s*)?(?:[-*]\s*)?(?:issue\s*)?#(?P<target>[1-9]\d*)\b"
)


def digest(body: str) -> str:
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def get_json(url: str):
    return fetch_json(url, user_agent="ai-research-graph-discovery")[0]


def list_population(fetch=get_json):
    """Exhaust the open issue listing; selection only sees numeric IDs, never bodies."""
    issues = []
    for page in range(1, MAX_PAGES + 1):
        query = urllib.parse.urlencode({"state": "open", "per_page": 100, "page": page})
        batch = fetch(f"{GITHUB}/repos/{REPO}/issues?{query}")
        if not isinstance(batch, list):
            raise ValueError("Invalid GitHub issue listing")
        issues.extend({"number": row["number"]} for row in batch if "pull_request" not in row)
        if len(batch) < 100:
            break
    else:
        raise ValueError("Open-issue population exceeds page cap; refuse biased partial sample")
    if len({x["number"] for x in issues}) != len(issues):
        raise ValueError("Duplicate issue IDs while paging; population changed")
    return issues


def select(population, excluded: set[int], seed: str, limit=LIMIT):
    """ID-hash sample rotating by ISO week, excluding all ten prior impact case studies."""
    candidates = [i["number"] for i in population if i["number"] not in excluded]
    if len(candidates) < limit:
        raise ValueError(f"Only {len(candidates)} eligible open issues; need {limit}")
    return sorted(candidates, key=lambda n: (digest(f"{seed}:{REPO}#{n}"), n))[:limit]


def excerpt(body: str, match: re.Match) -> str:
    return body[max(0, match.start() - 65):min(len(body), match.end() + 65)]


def question_quote(body, phrase):
    """Keep literal sentences outside fenced and indented Markdown code."""
    fence = None
    for line in body.splitlines():
        if fence:
            if line.strip().startswith(fence) and not line.strip().strip(fence[0]):
                fence = None
            continue
        marker = re.match(r" {0,3}(`{3,}|~{3,})", line)
        if marker:
            fence = marker[1]
        elif not line.startswith(("    ", "\t")):
            for sentence in re.split(r"(?<=[.!?])\s+", line):
                if sentence.endswith("?") and phrase.search(sentence):
                    return sentence.strip()


def last_possible_answer(issue, comments):
    """GitHub lists oldest first. Conservatively treat an author or assignee statement as a possible answer."""
    people = [issue.get("user"), *(issue.get("assignees") or [])]
    logins = {((p or {}).get("login") or "").lower() for p in people}
    for index in range(len(comments) - 1, -1, -1):
        comment = comments[index]
        login = (comment.get("user") or {}).get("login")
        body = (comment.get("body") or "").strip()
        if login and login.lower() in logins and body and not body.endswith("?"):
            return index + 1
    return 0


def identify(issue: dict, comments: list[dict]):
    """Literal source phrases only, never measured improvements or inferred blockers."""
    sources = [("issue_body", issue, issue["html_url"])]
    sources += [("issue_comment", c, c["html_url"]) for c in comments]
    found: dict[str, list[dict]] = {}
    cutoff = last_possible_answer(issue, comments)
    for index, (origin, item, url) in enumerate(sources):
        body = item.get("body") or ""
        for kind, (pattern, _) in SIGNALS.items():
            if kind == "open_question":
                quote = question_quote(body, pattern) if index >= cutoff else None
            else:
                hit = pattern.search(body)
                quote = excerpt(body, hit) if hit else None
            if quote:
                found.setdefault(kind, []).append({
                    "origin": origin, "source_url": url, "sha256": digest(body),
                    "quote": quote, "updated_at": item.get("updated_at"),
                    "comment_id": item.get("id") if origin == "issue_comment" else None,
                })
        if origin == "issue_body":
            match = DEPENDENCY.search(body)
            if match and int(match.group("target")) != issue["number"]:
                found.setdefault("declared_dependency", []).append({
                    "origin": origin, "source_url": url, "sha256": digest(body),
                    "quote": body[match.start():match.end()],
                    "updated_at": item.get("updated_at"),
                    "target_issue": int(match.group("target")), "comment_id": None,
                })
    return {kind: proofs[:3] for kind, proofs in found.items()}


def verify_source(issue: dict, proof: dict, fetch=get_json):
    """Independently re-fetch supporting comments and verify exact source SHA and text."""
    if proof["origin"] == "issue_comment":
        record = fetch(f"{GITHUB}/repos/{REPO}/issues/comments/{proof['comment_id']}")
        if record.get("id") != proof["comment_id"]:
            raise ValueError("Comment ID drift")
    else:
        record = issue
    if (digest(record.get("body") or "") != proof["sha256"]
            or record.get("updated_at") != proof["updated_at"]
            or proof["quote"] not in (record.get("body") or "")
            or record.get("html_url") != proof["source_url"]):
        raise ValueError(f"Changed or invalid supporting text at {proof['source_url']}")

    return record.get("body") or ""


def build(fetch=get_json, *, excluded=None, seed=None, feedback=None, actor=None, now=None,
          activity_days=30, ledger=None, targets=None):
    """Fail closed on stale or incomplete sources before writing reports."""
    if activity_days < 1:
        raise ValueError("Activity window must be positive")
    excluded = set() if excluded is None else set(excluded)
    seed = seed or dt.datetime.now(dt.timezone.utc).strftime("%G-W%V")
    population = list_population(fetch)
    selected = select(population, excluded, seed)
    feedback = {} if feedback is None else feedback
    if actor is not None and not LOGIN.fullmatch(actor):
        raise ValueError("Invalid GitHub actor")
    cards, verified = [], 0
    for number in selected:
        url = f"{GITHUB}/repos/{REPO}/issues/{number}"
        original = fetch(url)
        if (original.get("number") != number or original.get("state") != "open"
                or "pull_request" in original
                or not isinstance(original.get("body"), (str, type(None)))
                or original.get("html_url") != f"https://github.com/{REPO}/issues/{number}"):
            raise ValueError(f"Invalid or stale selected issue #{number}")
        comments = []
        count = original.get("comments", 0)
        if not isinstance(count, int) or count < 0 or count > MAX_COMMENTS:
            raise ValueError(f"Issue #{number}: unknown or excessive comment count")
        if count:
            comments = fetch(f"{url}/comments?per_page=100&page=1")
            if (not isinstance(comments, list) or len(comments) != count
                    or any(not isinstance(c.get("body"), (str, type(None)))
                           or not isinstance(c.get("id"), int) for c in comments)):
                raise ValueError(f"Issue #{number}: partial comment listing")
        signals = identify(original, comments)
        reread = fetch(url)
        if (reread.get("number") != number or reread.get("state") != "open"
                or reread.get("updated_at") != original.get("updated_at")
                or reread.get("comments") != original.get("comments")
                or digest(reread.get("body") or "") != digest(original.get("body") or "")):
            raise ValueError(f"Issue #{number} changed during source verification")
        verified += 1
        assignees = [a.get("login") for a in reread.get("assignees", [])
                     if isinstance(a, dict) and isinstance(a.get("login"), str)
                     and LOGIN.fullmatch(a["login"])]
        author = (reread.get("user") or {}).get("login")
        contacts = list(dict.fromkeys(assignees))
        basis = "github_assignee"
        if not contacts:
            contacts = [author] if isinstance(author, str) and LOGIN.fullmatch(author) else []
            basis = "issue_author_fallback" if contacts else "unavailable"
        # One bounded live PR-context check per issue with an actual signal.
        # Failed/incomplete checks quarantine the candidate, never mark it new.
        pr_context, pr_error = None, None
        truncated = False
        if signals and (actor or assignees):
            try:
                pr_context = related_pull_requests(fetch, reread["html_url"])
            except TimelineTruncated as exc:
                pr_context = exc.pulls
                truncated = True
                pr_error = str(exc)
            except (ValueError, TypeError, KeyError, urllib.error.URLError, TimeoutError) as exc:
                pr_error = f"{type(exc).__name__}: {exc}"
        # Feedback was originally signal-level. Any prior intervention on the
        # same issue must suppress all its other signal cards from the new queue.
        issue_prefix = f"github:{REPO}#{number}:"
        issue_feedback = {value for key, value in feedback.items()
                          if key.startswith(issue_prefix)}
        if "resolved" in issue_feedback:
            issue_feedback_state = "resolved"
        elif issue_feedback.intersection({"reviewed", "proposal_prepared", "published", "response_received"}):
            issue_feedback_state = "reviewed"
        elif "dismissed" in issue_feedback:
            issue_feedback_state = "dismissed"
        else:
            issue_feedback_state = "new"
        for kind, proofs in sorted(signals.items()):
            for proof in proofs:
                body = verify_source(reread, proof, fetch)
                if kind == "performance_mention" and proof["origin"] == "issue_comment":
                    quote = proof["quote"]
                    metrics = extract_reported_metrics(quote, proof["source_url"], body)
                    if any(m.baseline_source == "full_comment" for m in metrics):
                        end = body.index(quote) + len(quote)
                        proof["comparison_context"] = body[end:end + _WINDOW]
            key = f"github:{REPO}#{number}:{kind}"
            state = classify(reread, comments, pr_context, actor=actor,
                             feedback_state=issue_feedback_state,
                             validation_error=pr_error, timeline_truncated=truncated,
                             activity_days=activity_days, now=now)
            cards.append({
                "id": key, "issue_number": number, "title": reread.get("title") or "",
                "issue_url": reread["html_url"], "issue_updated_at": reread.get("updated_at"),
                "issue_sha256": digest(reread.get("body") or ""), "kind": kind,
                "claim_scope": "literal source mention; claim not independently verified",
                "verification_needed": ("Check whether linked issue is an actual blocking prerequisite."
                                        if kind == "declared_dependency" else SIGNALS[kind][1]),
                "related_issue_number": proofs[0].get("target_issue"), "evidence": proofs,
                "contacts": contacts, "contact_basis": basis,
                "review_status": feedback.get(key, "new"),
                "opportunity_state": state,
                "state_check_error": pr_error,
                "communication_status": "human_approval_required", "sent": False,
            })
    cards.sort(key=lambda c: (c["issue_number"], c["kind"]))
    new_top5 = review_queue(cards)
    states_by_issue = {c["issue_number"]: c["opportunity_state"]["status"] for c in cards}
    result = {
        "schema": 1, "status": "review_only", "seed": seed, "repo": REPO,
        "generated_at_utc": (now or dt.datetime.now(dt.timezone.utc)).isoformat(),
        "population_open": len(population), "excluded_preselected": sorted(excluded),
        "sampled": len(selected), "verified_issue_reads": verified,
        "selected_issue_numbers": selected, "candidates": cards,
        "state_actor": actor, "new_top5": new_top5,
        "state_counts": dict(Counter(states_by_issue.values())),
        "signal_counts": dict(Counter(c["kind"] for c in cards)),
        "limitations": "Deterministic, weekly rotating 50-issue sample of currently open tasks; "
                       "heuristic text triage only, not verified impact or a project-wide ranking. "
                       "Cross-referenced PRs and assignees indicate possible activity, not a fix. "
                       "Only a bounded timeline is checked; absence of a PR is not proof none exists. "
                       "New means unclaimed in observed public evidence, not maintainer-approved. "
                       "Human review required before communication; no posts sent.",
    }
    if targets:
        # Re-check proposed targets (Nexus-maintained list) for new claims.
        # A target that cannot be re-read is recorded as an error, never as
        # still free.
        checked, target_errors = [], []
        for target in targets:
            try:
                checked += recheck_targets([target], fetch)
            except (ValueError, TypeError, KeyError, urllib.error.URLError, TimeoutError) as exc:
                target_errors.append({"target": str(target), "error": type(exc).__name__})
        result["target_recheck"] = {"targets": checked, "errors": target_errors}
    if ledger is not None:
        updated = update_ledger(ledger, seed, selected, {c["issue_number"] for c in cards})
        eligible_open = [i["number"] for i in population if i["number"] not in excluded]
        result["coverage"] = coverage_summary(updated, eligible_open, seed)
        result["coverage_ledger"] = updated
    return result


def review_queue(cards):
    # Stable, issue-deduplicated queue. No impact ranking is implied.
    new_top5, seen_new = [], set()
    for card in cards:
        issue_number = card["issue_number"]
        state = card["opportunity_state"]["status"]
        eligible = state == "new" or card["opportunity_state"]["reason"] == "assigned_stale"
        if eligible and issue_number not in seen_new and len(new_top5) < 5:
            new_top5.append(card["id"])
            seen_new.add(issue_number)
    return new_top5


def performance_evidence_kind(quote: str) -> str:
    """Describe the reported comparison, without validating the claim."""
    unit = re.search(r"tokens/s\b|\b(?:TFLOP/s|MFU)\b|[x×][`'\s]*speedup\b", quote, re.I)
    baseline = re.search(r"\b(?:vs|over|compared with)\b", quote, re.I)
    # A relative change such as "+4 % over 6,971" supplies its own unit.
    if baseline and re.search(r"\d\s*%", quote):
        return "measured_result"
    if unit and re.search(r"\d", quote) and (baseline or "%" in quote):
        return "measured_result"
    return "summary_fragment"


@dataclass(frozen=True)
class Metric:
    value: str
    unit: str
    relative_pct: str | None
    source_url: str
    baseline: str | None = None
    baseline_source: Literal["excerpt", "full_comment"] | None = None


_NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_REPORTED = re.compile(
    rf"(?<![\w.,])(?:(?P<change>[+−±-]{_NUMBER})\s*%(?!\s*MFU\b)"
    rf"|(?P<value>{_NUMBER})\s*(?P<unit>tokens/s/GPU\b|TFLOP/s/GPU\b|%\s*MFU\b|×))"
)


_WINDOW = 96
_COMPARISON = re.compile(
    rf"\s*(?:(?:over|vs\.?)\s+({_NUMBER})\b|"
    r"(?:compared (?:with|to)|relative to|than)\s+"
    r"([\w/-]+(?:[.,]\d+)*(?:[ \t]+[\w/-]+(?:[.,]\d+)*){0,5}))", re.I
)


def find_baseline(text: str, pct_span: tuple[int, int]) -> str | None:
    end = pct_span[1]
    match = _COMPARISON.match(text, end, end + _WINDOW)
    if match:
        baseline = match[1] or match[2]
        if baseline.lower() not in {"for", "the", "a", "an"}:
            return baseline
    return None


def extract_reported_metrics(text: str, source_url: str = "", full_comment: str | None = None) -> list[Metric]:
    """Keep reported precision and signs. A change need not refer to any one rate."""
    metrics = []
    for match in _REPORTED.finditer(text):
        if change := match["change"]:
            baseline = find_baseline(text, match.span())
            source = "excerpt" if baseline else None
            if not baseline and full_comment and full_comment.count(text) == 1:
                offset = full_comment.index(text)
                baseline = find_baseline(full_comment, (offset + match.start(), offset + match.end()))
                if baseline:
                    source = "full_comment"
            metrics.append(Metric(change, "%", change, source_url, baseline, source))
        else:
            unit = "% MFU" if match["unit"].startswith("%") else match["unit"]
            metrics.append(Metric(match["value"], unit, None, source_url))
    return metrics


def reported_numbers(metrics: list[Metric]) -> str:
    labels = {"tokens/s/GPU": " tok/s/GPU", "TFLOP/s/GPU": " TFLOP/s/GPU",
              "% MFU": " % MFU", "%": " %", "×": "×"}
    def comparison(metric):
        if not metric.relative_pct:
            return ""
        return f" vs {metric.baseline}" if metric.baseline else " (baseline not stated in excerpt)"

    return " · ".join(m.value + label + comparison(m) for unit, label in labels.items()
                      for m in metrics if m.unit == unit)


WEEK = re.compile(r"^(\d{4})-W(\d{2})$")
LEDGER_SCHEMA = 1
LEDGER_NAME = "discovery_coverage.json"
LEDGER_FIELDS = {"first_week", "last_week", "samples", "produced_card", "first_card_week"}


def week_ordinal(week: str) -> int:
    """Ordinal of the Monday of an ISO week, so gaps compare across year boundaries."""
    match = WEEK.fullmatch(week)
    if not match:
        raise ValueError(f"Invalid ISO week {week!r}")
    try:
        monday = dt.date.fromisocalendar(int(match[1]), int(match[2]), 1)
    except ValueError:
        raise ValueError(f"Invalid ISO week {week!r}") from None
    return monday.toordinal()


def empty_ledger() -> dict:
    return {"schema": LEDGER_SCHEMA, "repo": REPO, "weeks": [], "issues": {}}


def load_ledger(path) -> dict:
    """Read the sample-coverage ledger; a missing file means no week was recorded yet."""
    path = Path(path)
    if not path.exists():
        return empty_ledger()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid coverage ledger JSON: {exc}") from exc
    if (not isinstance(data, dict) or data.get("schema") != LEDGER_SCHEMA
            or data.get("repo") != REPO
            or not isinstance(data.get("weeks"), list)
            or not all(isinstance(w, str) for w in data["weeks"])
            or not isinstance(data.get("issues"), dict)):
        raise ValueError("Unsupported coverage ledger schema")
    for week in data["weeks"]:
        week_ordinal(week)
    for key, entry in data["issues"].items():
        if not isinstance(key, str) or not key.isdigit() or not isinstance(entry, dict) \
                or set(entry) != LEDGER_FIELDS:
            raise ValueError(f"Invalid coverage ledger entry for issue {key!r}")
        week_ordinal(entry["first_week"])
        week_ordinal(entry["last_week"])
        first_card = entry["first_card_week"]
        if first_card is not None:
            week_ordinal(first_card)
        if (not isinstance(entry["samples"], int) or isinstance(entry["samples"], bool)
                or entry["samples"] < 1 or not isinstance(entry["produced_card"], bool)
                or entry["produced_card"] != (first_card is not None)):
            raise ValueError(f"Invalid coverage ledger entry for issue {key!r}")
    return data


def save_ledger(path, ledger: dict) -> None:
    ordered = {
        "schema": ledger["schema"], "repo": ledger["repo"], "weeks": ledger["weeks"],
        "issues": {key: ledger["issues"][key] for key in sorted(ledger["issues"], key=int)},
    }
    Path(path).write_text(json.dumps(ordered, indent=2, ensure_ascii=False) + "\n",
                          encoding="utf-8")


def update_ledger(ledger: dict, week: str, sampled, card_issues) -> dict:
    """Record one weekly sample; re-running an already recorded week changes nothing."""
    week_ordinal(week)
    if week in ledger["weeks"]:
        return ledger
    cards = set(card_issues)
    issues = {key: dict(entry) for key, entry in ledger["issues"].items()}
    for number in sampled:
        key = str(number)
        produced = number in cards
        entry = issues.get(key)
        if entry is None:
            issues[key] = {
                "first_week": week, "last_week": week, "samples": 1,
                "produced_card": produced, "first_card_week": week if produced else None,
            }
        else:
            entry["last_week"] = week
            entry["samples"] += 1
            if produced and not entry["produced_card"]:
                entry["produced_card"] = True
                entry["first_card_week"] = week
    return {"schema": ledger["schema"], "repo": ledger["repo"],
            "weeks": [*ledger["weeks"], week], "issues": issues}


def coverage_summary(ledger: dict, open_numbers, week: str) -> dict:
    """Coverage of the currently open issues eligible for sampling; closed issues drop out.

    open_numbers must already exclude the original preselected cases, which the
    rotation never samples. The median gap covers checked issues only.
    """
    now = week_ordinal(week)
    issues = ledger["issues"]
    open_numbers = sorted(set(open_numbers))
    checked = [n for n in open_numbers if str(n) in issues]
    gaps = sorted((now - week_ordinal(issues[str(n)]["last_week"])) // 7 for n in checked)
    median = statistics.median(gaps) if gaps else None
    if median is not None and float(median).is_integer():
        median = int(median)
    total = len(open_numbers)
    return {
        "week": week,
        "open_eligible": total,
        "ever_checked": len(checked),
        "never_checked": total - len(checked),
        "percent": round(100 * len(checked) / total, 1) if total else None,
        "median_weeks_since_last_check": median,
    }


def coverage_line(coverage: dict) -> str:
    """One report line under 'Sample'; definitions live in docs/DISCOVERY_COVERAGE.md."""
    percent = coverage["percent"]
    median = coverage["median_weeks_since_last_check"]
    pct = "n/a" if percent is None else f"{percent:.1f}"
    gap = "n/a" if median is None else str(median)
    return (f"Ever checked: **{coverage['ever_checked']}** of **{coverage['open_eligible']}** "
            f"currently open issues eligible for sampling (**{pct}** %); "
            f"never checked: **{coverage['never_checked']}**; "
            f"median weeks since last check: **{gap}**.")


def markdown(data):
    # A discovery snapshot covers one repository. Keep stable IDs per signal.
    groups = {}
    for card in data["candidates"]:
        groups.setdefault(card["issue_number"], []).append(card)

    stale = {c["id"] for c in data["candidates"]
             if c["opportunity_state"]["reason"] == "assigned_stale"}
    lines = [
        "# Research opportunity discovery — human review", "",
        "**Read-only experiment. No messages were sent.** Mentions are evidence for triage, "
        "not proof of a performance gain, confirmed blocker, or available contributor.", "",
        f"Sample: **{data['sampled']}** ID-selected open issues out of "
        f"**{data['population_open']}** open issues, excluding "
        f"**{len(data['excluded_preselected'])}** original cases. Seed: {data['seed']}. "
        f"Source re-reads: **{data['verified_issue_reads']}**.",
    ]
    recheck = data.get("target_recheck")
    if recheck:
        lines += ["", "## Proposed targets that are no longer free", ""]
        flagged = [r for r in recheck["targets"] if r["state"] != "still_free"]
        for record in flagged:
            link = f"[{record['target']}]({record['issue_url']})"
            if record["state"] == "claimed":
                lines.append(f"- {link} — claimed by @{record['author'] or 'unknown'} on "
                             f"{record['date'] or 'unknown date'}: "
                             f"{json.dumps(record['quote'], ensure_ascii=False)} ({record['url']})")
            elif record["state"] == "linked_pr":
                lines.append(f"- {link} — linked pull request: "
                             + ", ".join(p["url"] for p in record["prs"]))
            else:
                lines.append(f"- {link} — issue closed")
        if not flagged:
            lines.append(f"None: {len(recheck['targets'])} proposed target(s) re-checked, no work "
                         "claim, linked pull request or closure observed. This is not proof "
                         "that no work exists.")
        for error in recheck["errors"]:
            lines.append(f"- {error['target']}: could not be re-checked ({error['error']}), "
                         "not counted as still free.")
        lines.append("")
    if data.get("coverage"):
        lines.append(coverage_line(data["coverage"]))
    lines += [
        "",
        f"Found **{len(groups)}** source-linked review cards with "
        f"**{len(data['candidates'])}** signals. "
        "No automatic impact ranking.", "",
        f"**{sum(c['kind'] == 'open_question' for c in data['candidates'])}** issues "
        "matched `open_question` in this sample. A later author or assignee reply ending "
        "in a statement counts as a possible answer.", "",
        ("## Up to five new or stale assigned review candidates" if stale else
         "## Up to five new, unclaimed review candidates"), "",
    ]
    by_id = {card["id"]: card for card in data["candidates"]}
    if not data.get("new_top5"):
        lines += ["None in this sample passed the public state checks. This is not proof that no work exists.", ""]
    for key in data.get("new_top5", []):
        card = by_id[key]
        signals = ", ".join(item["kind"] for item in groups[card["issue_number"]])
        label = "**Stale assignment** — " if key in stale else ""
        lines.append(f"- {label}[#{card['issue_number']}: {card['title']}]({card['issue_url']}) "
                     f"— {signals}; inspect the evidence before volunteering.")
    lines += ["", "## All source-backed candidates and dispositions", ""]
    for cards in groups.values():
        c = cards[0]
        title = c["title"].replace("\n", " ")
        lines += [
            f"## [{c['issue_number']}: {title}]({c['issue_url']})", "",
            f"- Opportunity state: **{c['opportunity_state']['status']}** "
            f"({c['opportunity_state']['reason']})",
            f"- State evidence: {', '.join(c['opportunity_state']['evidence_urls'])}",
            *( [f"- State check unavailable: {c['state_check_error']}"]
               if c.get("state_check_error") else [] ),
            f"- Suggested contact (not notified): {', '.join('@' + x for x in c['contacts']) or 'unknown'} "
            f"({c['contact_basis']})",
        ]
        state = c["opportunity_state"]
        if "activity_days" in state:
            lines.append(f"- Last observed assignee activity ({state['activity_days']}-day window): "
                         f"{state['last_activity_at'] or 'none observed'}")
        excerpts = {}
        reported = {}
        for signal in cards:
            lines += [
                f"- Signal: {signal['kind']} — {signal['claim_scope']}",
                f"  - Required verification: {signal['verification_needed']}",
                f"  - Manual feedback state: {signal['review_status']}",
                f"  - Stable ID: {signal['id']}",
            ]
            if signal["kind"] == "performance_mention":
                kinds = {}
                for proof in signal["evidence"]:
                    kind = performance_evidence_kind(proof["quote"])
                    kinds[kind] = None
                    if kind == "measured_result":
                        quote = proof["quote"]
                        metrics = extract_reported_metrics(
                            quote, proof["source_url"], quote + proof.get("comparison_context", "")
                        )
                        if metrics:
                            reported[proof["source_url"]] = reported_numbers(metrics)
                lines.append(f"  - Evidence kind: {', '.join(kinds)}")
            target = signal["related_issue_number"]
            if target:
                lines.append(f"  - Explicit dependency mention: [#{target}](https://github.com/{data['repo']}/issues/{target}) "
                             "(target status not independently checked).")
            for proof in signal["evidence"]:
                # A shared metric excerpt can omit the question from the same source.
                question_url = proof["source_url"] if signal["kind"] == "open_question" else None
                excerpts.setdefault((proof["sha256"], question_url), proof)
        if reported:
            groups_text = [f"{numbers} [c{i}]({url})"
                           for i, (url, numbers) in enumerate(reported.items(), 1)]
            lines.append("- Reported numbers (unverified): " + "; ".join(groups_text))
        lines.append("- Source excerpts:")
        for e in excerpts.values():
            clean = " ".join(e["quote"].split()).replace(chr(96), "'")
            lines.append(f"  - [{e['origin']}]({e['source_url']}): {clean} "
                         f"(SHA256 {e['sha256']})")
        lines.append("")
    lines += ["## Limitations", "", data["limitations"], "",
              "Feedback is human-entered, not automatically verified against GitHub. "
              "Absence from a rotating sample does not indicate an issue is resolved."]
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--impact-cases", default="impact_cases.json")
    parser.add_argument("--feedback", default="results/opportunity_feedback.jsonl")
    parser.add_argument("--output", default="results")
    parser.add_argument("--seed", default=None)
    parser.add_argument("--activity-days", type=int, default=30)
    parser.add_argument("--actor", default=None, help="GitHub login for personal follow-up detection")
    parser.add_argument("--coverage-ledger", default=None,
                        help=f"Sample-coverage ledger path (default: <output>/{LEDGER_NAME})")
    args = parser.parse_args(argv)
    try:
        case_data = json.loads(Path(args.impact_cases).read_text(encoding="utf-8"))
        excluded = {int(c["number"]) for c in case_data["cases"] if c["repo"] == REPO}
        if len(excluded) != 10:
            raise ValueError("Expected original ten-case exclusion list")
        out = Path(args.output)
        targets = None
        targets_path = out / "open_targets.json"
        if targets_path.exists():
            listing = json.loads(targets_path.read_text(encoding="utf-8"))
            targets = listing.get("targets") if isinstance(listing, dict) else None
            if not isinstance(targets, list) or any(not isinstance(t, str) for t in targets):
                raise ValueError("Invalid open targets listing")
        ledger_path = Path(args.coverage_ledger) if args.coverage_ledger else out / LEDGER_NAME
        result = build(excluded=excluded, seed=args.seed,
                       feedback=read_feedback(Path(args.feedback)), actor=args.actor,
                       activity_days=args.activity_days,
                       ledger=load_ledger(ledger_path), targets=targets)
        out.mkdir(parents=True, exist_ok=True)
        ledger = result.pop("coverage_ledger", None)
        if ledger is not None:
            save_ledger(ledger_path, ledger)
        (out / "discovery.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        (out / "DISCOVERY.md").write_text(markdown(result), encoding="utf-8")
        print(f"Discovery: {len(result['candidates'])} signals, "
              f"{len(result['new_top5'])} for review / {result['sampled']} issues")
        return 0
    except (OSError, ValueError, TypeError, KeyError, urllib.error.URLError) as exc:
        print(f"Discovery failed without publishing: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
