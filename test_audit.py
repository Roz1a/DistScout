import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from distscout import scan, save_html
from distscout_audit import size_limit


class AuditTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.current = self.root / "current"
        self.current.mkdir()
        self.html = self.current / "index.html"
        self.html.write_bytes(b"hello")
        self.before = self.root / "previous.zip"
        with ZipFile(self.before, "w") as archive:
            archive.writestr("index.html", "world")
            archive.writestr("removed.js", "123")
        self.out = self.root / "report.html"

    def codes(self, **kw):
        return [r["code"] for r in scan(self.current, **kw)["findings"]]

    def test_compare_contents(self):
        (self.current / "empty").touch()
        diff = scan(self.current, baseline=self.before)["comparison"]
        self.assertEqual(diff["delta"], -3)
        self.assertEqual({i["path"]: i["status"] for i in diff["changes"]},
                         {"empty": "added", "removed.js": "removed", "index.html": "modified"})

    def test_identical(self):
        self.assertFalse(scan(self.current, baseline=self.current)["comparison"]["changes"])

    def test_reverse(self):
        self.assertEqual(scan(self.before, baseline=self.current)["comparison"]["delta"], 3)

    def test_size(self):
        self.assertEqual(self.codes(max_file=5, max_total=5), [])
        self.assertEqual(self.codes(max_file=4, max_total=4), ["TOTAL_SIZE", "FILE_SIZE"])

    def test_units(self):
        for value, expected in [("1KiB", 1024), ("0", 0), ("2mib", 2097152), ("3B", 3)]:
            self.assertEqual(size_limit(value), expected)
        for value in ["-3", "2.5", "500MB", "a"]:
            with self.assertRaises(ValueError):
                size_limit(value)

    def test_duplicate_groups(self):
        for n in ("B", "A"):
            (self.current / n).write_bytes(b"hello")
        self.assertEqual(scan(self.current, duplicates=True)["duplicates"],
                         [dict(paths=["A", "B", "index.html"], extra_bytes=10)])
        self.assertFalse(scan(self.current)["duplicates_checked"])

    def test_multiple_candidates(self):
        self.html.write_text('<picture><source srcset="a.png 1x, b.png 2x"><img srcset="c.png, d.png"></picture>')
        self.assertEqual(self.codes(), ["MISSING"] * 4)

    def test_data_url(self):
        self.html.write_text('<img srcset="data:image/png;base64,AAA 1x, logo.png 2x">')
        r = scan(self.current)
        self.assertEqual((r["external"], r["errors"]), (1, 1))

    def test_preload(self):
        self.html.write_text('<link imagesrcset="a.png 100w, b.png 200w">')
        self.assertEqual(self.codes(), ["MISSING"] * 2)

    def test_manifest(self):
        (self.current / "app.webmanifest").write_text(json.dumps({
            "icons": [{"src": "x.png"}], "screenshots": [{"src": "y.jpg"}],
            "shortcuts": [{"icons": [{"src": "z.png"}]}]}))
        self.assertEqual(self.codes(), ["MISSING"] * 3)

    def test_manifest_relative(self):
        folder = self.current / "app"
        folder.mkdir()
        (folder / "manifest.json").write_text('{"icons":[{"src":"logo.png"}]}')
        (folder / "logo.png").touch()
        self.assertEqual(self.codes(), [])

    def test_invalid_manifest(self):
        for value in ['[]', '{"icons":42}', '{"icons":[null]}', '{"icons":[{}]}', 'bad']:
            (self.current / "app.webmanifest").write_text(value)
            self.assertEqual(self.codes(), ["MANIFEST"])

    def test_bad_url(self):
        self.html.write_text('<img src="http://["><img src="absent.png">')
        self.assertEqual(self.codes(), ["INVALID_URL", "MISSING"])

    def test_invalid_baseline(self):
        with ZipFile(self.before, "w") as z:
            z.writestr("../bad", "x")
        with self.assertRaises(ValueError):
            scan(self.current, baseline=self.before)

    def test_report_escaping(self):
        self.html.write_text('<img src="&lt;/script&gt;&lt;script&gt;alert(1)&lt;/script&gt;">')
        save_html(scan(self.current), self.out)
        self.assertNotIn("<script>alert", self.out.read_text(encoding="utf-8"))
        with self.assertRaises(FileExistsError):
            save_html(scan(self.current), self.out)

    def test_cli(self):
        p = subprocess.run([sys.executable, "distscout.py", str(self.current), "--json", "--html",
                            str(self.out), "--compare", str(self.before), "--max-total", "4"],
                           capture_output=True)
        self.assertEqual(p.returncode, 1)
        self.assertEqual(json.loads(p.stdout)["comparison"]["delta"], -3)
        self.assertTrue(self.out.is_file())

    @unittest.skipUnless(os.environ.get("DS_BROWSER_TEST"), "Browser test on Linux CI")
    def test_html_browser(self):
        from playwright.sync_api import sync_playwright
        self.html.write_text('<img src="no.png">' * 55)
        save_html(scan(self.current, baseline=self.before, duplicates=True), self.out)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome")
            page = browser.new_page()
            page.goto(self.out.as_uri())
            self.assertEqual(page.locator("tbody tr").count(), 50)
            page.get_by_text("Next", exact=True).click()
            self.assertEqual(page.locator("tbody tr").count(), 5)
            page.get_by_text("Changes · 2").click()
            page.get_by_role("searchbox").fill("removed.js")
            self.assertEqual(page.locator("tbody tr").count(), 1)
            page.get_by_text("Duplicates · 0").click()
            self.assertIn("No entries", page.locator("tbody").inner_text())
            browser.close()
