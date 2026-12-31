"""Find active European open-source AI projects and pause sources without tasks.

The checked-in `eu_opportunity_sources.json` stays the reviewed core. This module
keeps a small state next to it (branch `eu-discovery-state`): projects added
automatically with their evidence, paused projects, and when each source last
had a usable task. Read-only on GitHub apart from that state.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import urllib.error
import urllib.parse
from pathlib import Path

import eu_opportunity_discovery as d

TOPICS = ("machine-learning", "deep-learning", "llm", "nlp", "data-science", "pytorch",
          "artificial-intelligence", "computer-vision", "reinforcement-learning", "scikit-learn",
          "generative-ai", "speech-recognition", "federated-learning", "neuroimaging")
# These two also hold laboratory and statistics tools, so they do not prove AI on their own.
BROAD_TOPICS = {"data-science", "neuroimaging"}
AI_RE = re.compile(r"(?<!\w)(?:AI|ML|LLMs?|NLP|artificial intelligence|(?:machine|deep|reinforcement|federated|active|"
                   r"self-supervised) learning|neural networks?|language models?|computer vision)(?!\w)", re.I)
MIN_STARS = 100
PUSHED_WITHIN_DAYS = 30
MAX_NEW_PER_SEARCH = 5
MAX_REVIEWS = 25            # projects read in full per search (about ten requests each)
MERGE_WITHIN_DAYS = 90
PAUSE_AFTER_DAYS = 28       # no usable task for four weeks
RETRY_AFTER_DAYS = 56       # a paused project gets a new chance after eight weeks
MIN_ACTIVE = 10             # never pause below this
OUTSIDERS = {"CONTRIBUTOR", "FIRST_TIME_CONTRIBUTOR", "FIRST_TIMER", "NONE"}
COUNTRIES = {
    "Austria": "austria|österreich|vienna|wien|graz|linz",
    "Belgium": "belgium|brussels|leuven|ghent|gent", "Bulgaria": "bulgaria|sofia",
    "Croatia": "croatia|zagreb", "Cyprus": "cyprus", "Czechia": "czechia|czech republic|prague|brno",
    "Denmark": "denmark|copenhagen|aarhus", "Estonia": "estonia|tallinn|tartu",
    "Finland": "finland|helsinki|espoo|tampere",
    "France": "france|paris|saclay|grenoble|toulouse|lyon|rennes|sophia antipolis",
    "Germany": "germany|deutschland|berlin|munich|münchen|hamburg|cologne|köln|heidelberg|"
               "tübingen|freiburg|darmstadt|dortmund|aachen|stuttgart|leipzig|karlsruhe|bonn",
    "Greece": "greece|athens|thessaloniki", "Hungary": "hungary|budapest",
    "Ireland": "ireland|dublin", "Italy": "italy|italia|rome|milan|milano|turin|torino|trento|bologna",
    "Latvia": "latvia|riga", "Lithuania": "lithuania|vilnius", "Luxembourg": "luxembourg",
    "Malta": "malta", "Netherlands": "netherlands|amsterdam|delft|eindhoven|utrecht|leiden|nijmegen",
    "Norway": "norway|oslo|trondheim", "Poland": "poland|warsaw|kraków|krakow|wrocław|wroclaw",
    "Portugal": "portugal|lisbon|porto|coimbra", "Romania": "romania|bucharest|cluj",
    "Slovakia": "slovakia|bratislava", "Slovenia": "slovenia|ljubljana",
    "Spain": "spain|españa|barcelona|madrid|valencia|bilbao",
    "Sweden": "sweden|stockholm|gothenburg|uppsala|linköping",
    "Switzerland": "switzerland|zurich|zürich|lausanne|geneva|basel|bern|lugano",
    "European Union": "european union|europe",
}
COUNTRY_RES = {name: re.compile(rf"(?<!\w)(?:{words})(?!\w)", re.I) for name, words in COUNTRIES.items()}
# "Athens, GA", "Dublin, OH", "Paris, Texas": American towns with European names.
NOT_EUROPE_RE = re.compile(r"(?<!\w)(?:USA?|U\.S\.A?\.?|United States|America|Canada|Ontario|Texas|"
                           r"NYC|New York|San Francisco|Bay Area|Boston|Seattle|Ohio|Georgia|California|Illinois|Kentucky|Tennessee)(?!\w)|,\s*"
                           r"(?!(?:AT|BE|CH|CZ|DE|DK|ES|EU|FI|FR|GR|IE|IT|NL|NO|PL|PT|SE)\b)[A-Z]{2}\s*$")
ERRORS = (ValueError, TypeError, KeyError, urllib.error.URLError, TimeoutError)


def country_of(location):
    """European country named in a public profile location, else None."""
    if not isinstance(location, str) or NOT_EUROPE_RE.search(location):
        return None
    return next((name for name, rule in COUNTRY_RES.items() if rule.search(location)), None)


def is_ai_project(repo):
    """An AI topic or an AI term in the description; a topic like data-science is not enough."""
    return bool(set(repo.get("topics") or []) & (set(TOPICS) - BROAD_TOPICS)
                or AI_RE.search(repo.get("description") or ""))


def empty_state():
    return {"schema": 1, "added": [], "paused": {}, "last_useful": {}, "rejected": {},
            "last_search": None, "yield_runs": {}}


def load_state(path):
    if not path or not Path(path).exists():
        return empty_state()
    state = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(state, dict) or state.get("schema") != 1:
        raise ValueError("Unsupported project state")
    return {**empty_state(), **state}


def save_state(path, state):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def all_sources(config, state):
    """Reviewed core plus automatically added projects, each once, without the excluded ones."""
    core = config["repositories"]
    known = {s["repo"].lower() for s in core} | {r.lower() for r in config.get("excluded", [])}
    return core + [s for s in state["added"] if s["repo"].lower() not in known]


def active_sources(config, state):
    return [s for s in all_sources(config, state) if s["repo"] not in state["paused"]][:d.MAX_SOURCES]


def _days(since, today):
    return (today - dt.date.fromisoformat(since)).days


def _within_yield_window(entry, today):
    """Whether a stored yield run (#1390) falls inside the last YIELD_HISTORY_DAYS days."""
    try:
        day = dt.date.fromisoformat(str(entry.get("on")))
    except (ValueError, AttributeError):
        return False
    return 0 <= (today - day).days < d.YIELD_HISTORY_DAYS


def update_usefulness(config, state, result, *, today):
    """Remember who had a usable task, pause who had none for four weeks.

    Usable means free and either solvable or still open for a second look.
    Projects without any merge in a year, or whose rules rule out AI-written
    patches, are paused at once, so they take no place. A source that could not be read is left as it was.
    """
    useful = {c["repository"] for c in result["all_reviewed"]
              if c["state"]["status"] == "new"
              and (c.get("solvability") or {}).get("status") in {"solvable", "unclear"}}
    unread = {e.get("repository") for e in result["errors"] if e.get("stage") in {"list", "activity_check"}}
    active = [s["repo"] for s in active_sources(config, state)]
    dormant = {x["repository"] for x in result.get("dropped_sources") or []}
    last, room = state["last_useful"], len(active) - MIN_ACTIVE
    for repo in active:
        if repo in useful or repo not in last and repo not in dormant:
            last[repo] = today.isoformat()
        elif room > 0 and (repo in dormant or (
                repo not in unread and _days(last[repo], today) >= PAUSE_AFTER_DAYS)):
            state["paused"][repo] = today.isoformat()
            last.pop(repo, None)
            room -= 1
    free = d.MAX_SOURCES - len(active_sources(config, state))
    for repo, since in sorted(state["paused"].items(), key=lambda x: x[1]):
        if free > 0 and _days(since, today) >= RETRY_AFTER_DAYS:
            del state["paused"][repo]
            free -= 1
    history = state.setdefault("yield_runs", {})
    for repo, issues in (result.get("yield_issues") or {}).items():
        if not isinstance(issues, dict) or not issues:
            continue
        entries = [e for e in (history.get(repo) or []) if _within_yield_window(e, today)]
        entries.append({"on": today.isoformat(), "issues": issues})
        history[repo] = entries
    return state


def outsider_merge(fetch, repo, since):
    """URL of a recent merged pull request by a person outside the team, else None."""
    query = urllib.parse.urlencode({"state": "closed", "sort": "updated", "direction": "desc",
                                    "per_page": d.ACTIVITY_CHECK_PULLS})
    for pr in fetch(f"{d.API}/repos/{repo}/pulls?{query}"):
        merged = d._parse_timestamp(pr.get("merged_at"))
        if (merged is not None and merged >= since and pr.get("author_association") in OUTSIDERS
                and not d._is_bot_author(pr.get("user"))):
            return pr["html_url"]
    return None


def review_project(fetch, repo, country, owner_url, *, now):
    """(registry entry, None) for a suitable project, else (None, reason)."""
    name = repo["full_name"]
    merge = outsider_merge(fetch, name, now - dt.timedelta(days=MERGE_WITHIN_DAYS))
    if merge is None:
        return None, "no_recent_outside_contribution"
    failures = []
    facts = d.fetch_project_facts(fetch, name, failures)
    if failures:
        raise ValueError("Project facts incomplete")
    if facts["ai_contributions"] == "not_allowed":
        return None, "ai_contributions_not_allowed"
    if d.read_ai_rules(fetch, name)[0]:
        return None, "ai_rules"
    if facts["license"] in {"none", "unknown"}:
        return None, "no_license"
    return {"repo": name, "area": (repo.get("description") or "open-source AI").strip()[:160],
            "region": country, "source_checked_at": now.date().isoformat(),
            "repository_url": f"https://github.com/{name}", "affiliation_evidence_url": owner_url,
            "recent_outsider_merge_url": merge, "license": facts["license"],
            "contributing_url": facts["contributing_url"], "ai_contributions": facts["ai_contributions"],
            "ai_passage": facts["ai_passage"], "added_automatically": True}, None


def search(config, state, fetch=d.get_json, *, now=None):
    """Add up to MAX_NEW_PER_SEARCH suitable projects to the state; returns a report."""
    now = now or dt.datetime.now(dt.timezone.utc)
    today = now.date()
    report = {"found": 0, "european": 0, "reviewed": 0, "added": [], "rejected": {}, "errors": []}
    known = {s["repo"].lower() for s in all_sources(config, state)} | {r.lower() for r in config.get("excluded", [])}
    state["rejected"] = {r: v for r, v in state["rejected"].items()
                         if _days(v["checked_on"], today) < RETRY_AFTER_DAYS}
    found = {}
    pushed = (today - dt.timedelta(days=PUSHED_WITHIN_DAYS)).isoformat()
    for topic in TOPICS:
        query = urllib.parse.urlencode({"per_page": 100, "sort": "updated", "q": (
            f"topic:{topic} language:python stars:>{MIN_STARS} pushed:>{pushed} "
            "archived:false good-first-issues:>0")})
        try:
            for repo in fetch(f"{d.API}/search/repositories?{query}")["items"]:
                found[repo["full_name"]] = repo
        except ERRORS as exc:
            report["errors"].append({"stage": f"search:{topic}", "error": type(exc).__name__})
    report["found"] = len(found)
    if not found:
        return report
    room = min(MAX_NEW_PER_SEARCH, d.MAX_SOURCES - len(active_sources(config, state)))
    owners, owners_added = {}, set()
    # Projects with many open issues first: more to choose from for the report.
    for name, repo in sorted(found.items(), key=lambda x: (-x[1].get("open_issues_count", 0), x[0])):
        if len(report["added"]) >= room or report["reviewed"] >= MAX_REVIEWS:
            break
        login = repo["owner"]["login"]
        if name.lower() in known or name in state["rejected"] or login in owners_added:
            continue
        if not is_ai_project(repo):
            state["rejected"][name] = {"reason": "not_ai", "checked_on": today.isoformat()}
            continue
        try:
            if login not in owners:
                owners[login] = fetch(f"{d.API}/users/{login}")
            country = country_of(owners[login].get("location"))
            if country is None:
                state["rejected"][name] = {"reason": "no_european_location", "checked_on": today.isoformat()}
                continue
            report["european"] += 1
            report["reviewed"] += 1
            entry, reason = review_project(fetch, repo, country, f"https://github.com/{login}", now=now)
        except ERRORS as exc:
            report["errors"].append({"repository": name, "stage": "review", "error": type(exc).__name__})
            continue
        if entry is None:
            state["rejected"][name] = {"reason": reason, "checked_on": today.isoformat()}
            report["rejected"][name] = reason
        else:
            state["added"].append(entry)
            state["last_useful"][name] = today.isoformat()
            report["added"].append(entry)
            owners_added.add(login)
    state["last_search"] = today.isoformat()
    return report


def markdown(report, state):
    lines = ["# European project search", "",
             f"Found: {report['found']}; with a European location: {report['european']}; "
             f"read in full: {report['reviewed']}; added: {len(report['added'])}.", "", "## Added", ""]
    lines += [f"- [{e['repo']}]({e['repository_url']}) — {e['region']} "
              f"([profile]({e['affiliation_evidence_url']})), outside contribution: "
              f"{e['recent_outsider_merge_url']}, AI rule: {e['ai_contributions']}" for e in report["added"]] or ["None."]
    lines += ["", "## Not suitable", ""]
    lines += [f"- {name}: {reason}" for name, reason in report["rejected"].items()] or ["None."]
    lines += ["", "## Paused", ""]
    lines += [f"- {name} since {since}" for name, since in sorted(state["paused"].items())] or ["None."]
    lines += ["", "## Errors", ""]
    lines += [f"- {json.dumps(e)}" for e in report["errors"]] or ["None."]
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", default="eu_opportunity_sources.json")
    parser.add_argument("--state", required=True)
    parser.add_argument("--output", default="results/project_scout")
    args = parser.parse_args(argv)
    config = json.loads(Path(args.sources).read_text(encoding="utf-8"))
    state = load_state(args.state)
    report = search(config, state)
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    (out / "PROJECT_SCOUT.md").write_text(markdown(report, state), encoding="utf-8")
    save_state(args.state, state)
    print(f"::notice title=Project search::{report['found']} found, {report['european']} European, "
          f"{report['reviewed']} read, added: {', '.join(e['repo'] for e in report['added']) or 'none'}; "
          f"not suitable: {json.dumps(report['rejected'])}; errors: {len(report['errors'])}")
    return 0 if report["found"] else 2


if __name__ == "__main__":
    sys.exit(main())
