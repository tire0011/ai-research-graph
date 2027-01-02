"""Open issues referenced by xfail/skip test markers (agent-lab #1446).

Manual, read-only, not in the scheduled run; failures are "unknown", never
"no markers"; nothing is posted.
"""

import ast
import io
import re
import tarfile
import tokenize

from eu_opportunity_discovery import PATCH_TEST_FILE_RE, REPO_RE

MAX_ARCHIVE_BYTES = 100 * 1024 * 1024
MARK_KINDS, CALL_KINDS = {"xfail", "skip", "skipif"}, {"xfail", "skip"}
ISSUE_URL_RE = re.compile(r"https?://github\.com/([\w.-]+)/([\w.-]+)/issues/(\d+)")
ISSUE_REF_RE = re.compile(r"#(\d+)\b")
FETCH_ERRORS = (ValueError, TypeError, KeyError, AttributeError, OSError, EOFError, tarfile.TarError)


def _mark(expr):
    """Kind of a pytest.mark.<kind> expression (called or not), else None."""
    if isinstance(expr, ast.Call):
        expr = expr.func
    if not isinstance(expr, ast.Attribute) or expr.attr not in MARK_KINDS:
        return None
    value = expr.value
    root = value.value if isinstance(value, ast.Attribute) else value
    if ((getattr(value, "attr", None) == "mark" or getattr(value, "id", None) == "mark")
            and getattr(root, "id", None) in ("pytest", "mark")):
        return expr.attr
    return None


def _comments(source):
    """{line: comment text} of one source (empty when tokenize fails)."""
    found = {}
    try:
        for tok in tokenize.generate_tokens(io.StringIO(source).readline):
            if tok.type == tokenize.COMMENT:
                found[tok.start[0]] = tok.string
    except (tokenize.TokenError, IndentationError, SyntaxError):
        pass
    return found


def _issue_refs(texts, repo):
    """Same-repo issue numbers in texts (#123 or a full issue URL of repo)."""
    numbers = set()
    for text in texts:
        numbers |= {int(n) for o, r, n in ISSUE_URL_RE.findall(text)
                    if f"{o}/{r}".casefold() == repo.casefold()}
        numbers |= {int(n) for n in ISSUE_REF_RE.findall(ISSUE_URL_RE.sub(" ", text))}
    return numbers


def marked_tests(path, source, repo):
    """Issue-referencing xfail/skip markers of one test file (#1446), pure.

    ast finds pytest.mark.xfail/skip/skipif (decorators, pytest.param marks,
    pytestmark assignments) and pytest.xfail()/pytest.skip() calls; the issue
    number comes from the reason text or a comment on the marker's lines or
    the line above (#123 or a same-repository issue URL, others ignored).
    Markers without a same-repository number are ignored. Unparseable files
    give status "syntax_error" (counted by the caller, never fatal). Markers
    carry path, line, kind and issue.
    """
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return {"path": path, "status": "syntax_error", "markers": []}
    comments, seen, found = _comments(source), set(), []
    for node in ast.walk(tree):
        kind = _mark(node)
        if kind is None and isinstance(node, ast.Call):
            func = node.func
            if (isinstance(func, ast.Attribute) and func.attr in CALL_KINDS
                    and isinstance(func.value, ast.Name) and func.value.id == "pytest"):
                kind = func.attr
        if kind is not None and (node.lineno, kind) not in seen:
            seen.add((node.lineno, kind))
            found.append((node, kind))
    markers = []
    for node, kind in found:
        texts = [n.value for n in ast.walk(node)
                 if isinstance(n, ast.Constant) and isinstance(n.value, str)]
        last = node.end_lineno or node.lineno
        texts += [comments[l] for l in range(max(1, node.lineno - 1), last + 1) if l in comments]
        markers += [{"path": path, "line": node.lineno, "kind": kind, "issue": n}
                    for n in sorted(_issue_refs(texts, repo))]
    return {"path": path, "status": "ok", "markers": markers}


def fetch_marked_tests(fetch, repo, *, max_bytes=MAX_ARCHIVE_BYTES):
    """Markers of one project's default-branch source archive (#1446).

    fetch(url) returns the archive bytes (at most max_bytes); test files
    (PATCH_TEST_FILE_RE) are read in memory with tarfile, never extracted,
    imported or run. A failed, non-bytes, too-large or unreadable answer gives
    status "unknown", never "no markers"; undecodable or unparseable files
    count as "unparseable".
    """
    if not isinstance(repo, str) or not REPO_RE.fullmatch(repo):
        raise ValueError("Invalid repository")
    unknown = {"repository": repo, "status": "unknown", "files": 0, "unparseable": 0, "markers": []}
    reason = "download"
    try:
        data = fetch(f"https://codeload.github.com/{repo}/tar.gz/HEAD")
        if not isinstance(data, (bytes, bytearray)):
            raise ValueError("Not bytes")
        if len(data) > max_bytes:
            reason = "too_large"
            raise ValueError(reason)
        reason = "archive_unreadable"
        tar = tarfile.open(fileobj=io.BytesIO(data), mode="r:*")
        members = [m for m in tar.getmembers() if m.isfile()]
    except FETCH_ERRORS:
        return {**unknown, "reason": reason}
    files = unparseable = 0
    markers = []
    with tar:
        roots = {m.name.split("/", 1)[0] for m in members}
        prefix = f"{roots.pop()}/" if len(roots) == 1 else ""
        for member in members:
            path = member.name[len(prefix):] if member.name.startswith(prefix) else member.name
            if not PATCH_TEST_FILE_RE.search(path):
                continue
            files += 1
            try:
                found = marked_tests(path, tar.extractfile(member).read().decode("utf-8"), repo)
                if found["status"] != "ok":
                    raise ValueError("Unparseable test file")
            except FETCH_ERRORS:
                unparseable += 1
                continue
            markers += found["markers"]
    return {"repository": repo, "status": "ok", "files": files,
            "unparseable": unparseable, "markers": markers}
