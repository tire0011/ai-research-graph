"""Offline tests for the marked-test probe (agent-lab #1446); no network."""

import io
import tarfile
import unittest
import urllib.error

from marked_tests import fetch_marked_tests, marked_tests

SOURCE = """
import pytest
# see https://github.com/o/r/issues/41
@pytest.mark.skip
@pytest.mark.xfail(reason="broken, see #123")
def test_a():
    pytest.skip("not ready #9")
def test_b():
    pytest.param(1, marks=pytest.mark.skipif("sys.platform == 'win32'", reason="#77"))
    pytest.param(2, marks=pytest.mark.xfail(reason="https://github.com/x/y/issues/5"))
    pytest.param(3, marks=pytest.mark.xfail(reason="platform"))
"""


def archive(files):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, text in files.items():
            data = text.encode()
            info = tarfile.TarInfo(f"repo-main/{name}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class MarkedTestsTests(unittest.TestCase):
    def test_forms_and_references(self):
        markers = marked_tests("tests/test_x.py", SOURCE, "o/r")["markers"]
        self.assertEqual({(m["kind"], m["issue"]) for m in markers},
                         {("skip", 41), ("xfail", 123), ("skip", 9), ("skipif", 77)})
        self.assertEqual(marked_tests("t.py", "def broken(:", "o/r")["status"], "syntax_error")


class FetchTests(unittest.TestCase):
    def test_archive_reading(self):
        data = archive({"tests/test_x.py": SOURCE, "tests/test_y.py": "def broken(:",
                        "src/app.py": "x = 1  # not a test file #1"})
        result = fetch_marked_tests(lambda url: data, "o/r")
        self.assertEqual((result["status"], result["files"], result["unparseable"]), ("ok", 2, 1))
        self.assertEqual(len(result["markers"]), 4)

    def test_failed_downloads_give_unknown(self):
        def fail(url):
            raise urllib.error.URLError("no network")
        self.assertEqual(fetch_marked_tests(fail, "o/r")["reason"], "download")
        big = fetch_marked_tests(lambda url: b"x" * 100, "o/r", max_bytes=10)
        self.assertEqual((big["status"], big["reason"]), ("unknown", "too_large"))
        bad = fetch_marked_tests(lambda url: b"not a tar", "o/r")
        self.assertEqual((bad["status"], bad["reason"]), ("unknown", "archive_unreadable"))
        with self.assertRaises(ValueError):
            fetch_marked_tests(lambda url: b"", "not a repo")
