"""Append-only, human-entered opportunity feedback; no GitHub write actions."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path

STATES = ("reviewed", "proposal_prepared", "published", "response_received", "resolved", "dismissed")
STATES += ("already_tried",)  # #1345: a coding run already worked on the issue
URL = re.compile(r"^https://github\.com/[\w.-]+/[\w.-]+/(?:issues|pull)/\d+(?:#\S+)?$")
ID = re.compile(r"^github:OpenEuroLLM/Taskboard#\d+:(?:reported_memory_issue|performance_mention|open_question|declared_dependency)$")
CONTRIBUTION = re.compile(r"github:([\w.-]+/[\w.-]+)#[1-9][0-9]*:contribution")
DEFAULT_LOG = Path("results/opportunity_feedback.jsonl")
LOGIN = re.compile(r"^[A-Za-z\d](?:[A-Za-z\d-]{0,37}[A-Za-z\d])?$")
ALLOWED = {
    "new": {"reviewed", "dismissed"},
    "reviewed": {"proposal_prepared", "dismissed"},
    "proposal_prepared": {"published", "reviewed", "dismissed"},
    "published": {"response_received", "dismissed"},
    "response_received": {"resolved", "proposal_prepared", "dismissed"},
    "resolved": set(), "dismissed": {"reviewed"},
}
# #1345: already_tried is reachable from every active state (not from resolved
# or dismissed) and can be reconsidered back to reviewed.
for _state in ("new", "reviewed", "proposal_prepared", "published", "response_received"):
    ALLOWED[_state].add("already_tried")
ALLOWED["already_tried"] = {"reviewed"}


def valid_id(key):
    """Well-formed Taskboard signal ID or contribution ID. #1439: the contribution
    repo is checked syntactically only — the run's sources include project-scout
    projects no checked-in file enumerates, both weekly workflows read this shared
    log, and a key matching no listed issue is inert."""
    if not isinstance(key, str):
        return False
    return bool(ID.fullmatch(key) or CONTRIBUTION.fullmatch(key))


def read_feedback_entries(path: Path) -> dict[str, dict]:
    """Replay all events; return the last entry per opportunity ID (#1439).
    A dismissed entry may carry `judged_on` (YYYY-MM-DD) and a `reason`: it hides
    the issue until the issue's `updated_at` date is later than `judged_on`.
    Entries without `judged_on` hide the issue as before."""
    state: dict[str, dict] = {}
    if not path.exists():
        return state
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            raise ValueError(f"Blank feedback log line {n}")
        try:
            entry = json.loads(line)
            key, new = entry["opportunity_id"], entry["status"]
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            raise ValueError(f"Invalid feedback event on line {n}: {exc}") from exc
        if not valid_id(key) or new not in STATES:
            raise ValueError(f"Invalid feedback event on line {n}")
        previous = state[key]["status"] if key in state else "new"
        if new not in ALLOWED.get(previous, set()):
            raise ValueError(f"Invalid feedback transition on line {n}")
        if not isinstance(entry.get("actor"), str) or not LOGIN.fullmatch(entry["actor"]):
            raise ValueError(f"Invalid reviewer on line {n}")
        if new in ("published", "response_received", "resolved") and (
                not isinstance(entry.get("reference_url"), str) or not URL.fullmatch(entry["reference_url"])):
            raise ValueError(f"A GitHub issue/PR reference is required on line {n}")
        judged_on, reason = entry.get("judged_on"), entry.get("reason")
        if judged_on is not None or reason is not None:
            if new != "dismissed":
                raise ValueError(f"judged_on and reason only fit dismissed entries on line {n}")
            try:
                if judged_on is not None and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(judged_on)):
                    raise ValueError
                if judged_on is not None:
                    dt.date.fromisoformat(judged_on)
            except (ValueError, TypeError):
                raise ValueError(f"Invalid judged_on date on line {n}") from None
            if reason is not None and not isinstance(reason, str):
                raise ValueError(f"Invalid reason on line {n}")
        state[key] = entry
    return state


def read_feedback(path: Path) -> dict[str, str]:
    """Replay all events; preserve decisions across changing weekly samples."""
    return {key: entry["status"] for key, entry in read_feedback_entries(path).items()}


def record(path: Path, opportunity_id: str, status: str, actor: str, reference_url="", note=""):
    state = read_feedback(path)
    if not valid_id(opportunity_id) or status not in ALLOWED.get(state.get(opportunity_id, "new"), set()):
        raise ValueError("Invalid opportunity ID or state transition")
    if not LOGIN.fullmatch(actor):
        raise ValueError("Invalid GitHub reviewer name")
    if status in ("published", "response_received", "resolved") and not URL.fullmatch(reference_url):
        raise ValueError("Published, response and resolved events need an explicit GitHub reference")
    if reference_url and not URL.fullmatch(reference_url):
        raise ValueError("Reference must link to a GitHub issue or pull request")
    if len(note) > 1000 or "\n" in note or "\r" in note:
        raise ValueError("Note must be one line and at most 1000 characters")
    event = {"timestamp_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
             "opportunity_id": opportunity_id, "status": status, "actor": actor,
             "reference_url": reference_url, "note": note,
             "evidence_status": "human_entered_not_verified_by_github"}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")
    return event


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", default=DEFAULT_LOG)
    parser.add_argument("--issue-id", required=True)
    parser.add_argument("--status", required=True, choices=STATES)
    parser.add_argument("--actor", required=True)
    parser.add_argument("--reference-url", default="")
    parser.add_argument("--note", default="")
    args = parser.parse_args(argv)
    try:
        event = record(Path(args.log), args.issue_id, args.status, args.actor, args.reference_url, args.note)
        print(f"Appended human feedback: {event['opportunity_id']} -> {event['status']}")
        return 0
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        print(f"Feedback not recorded: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
