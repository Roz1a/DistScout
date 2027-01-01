import os
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import warnings
import zipfile
from unittest.mock import patch
from distscout import scan


class TestScan(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.zip = self.root / "build.zip"

    def build(self, pairs):
        with zipfile.ZipFile(self.zip, "w", zipfile.ZIP_DEFLATED) as z:
            for pair in pairs:
                z.writestr(*pair)
        return scan(self.zip)

    def codes(self, *pairs):
        return [i["code"] for i in self.build(pairs)["findings"]]

    def test_examples(self):
        self.assertEqual(scan("examples/good")["findings"], [])
        self.assertEqual(scan("examples/bad")["errors"], 3)

    def test_equivalent(self):
        pairs = [(p.name, p.read_bytes()) for p in Path("examples/bad").iterdir()]
        self.assertEqual(self.build(pairs), scan("examples/bad"))

    def test_unicode(self):
        self.assertEqual(self.codes(("a/index.html", '<img src="../тест%20a.png?v=1#b">'),
                                    ("тест a.png", "")), [])

    def test_css(self):
        r = self.build([("s.css", '/* url(fake) */\n@import "theme.css";\na{background:url(img.png)}')])
        self.assertEqual([x["line"] for x in r["findings"]], [2, 3])

    def test_base(self):
        self.assertEqual(self.codes(("x/i.html", '<base href="../assets/"><img src="a">'),
                                    ("assets/a", "")), [])

    def test_external(self):
        self.assertEqual(self.codes(("i.html", '<img src="//cdn/a"><img src="data:image/png,abc"><a href="/blog">')), [])

    def test_style(self):
        self.assertEqual(self.codes(("i.html", '<style>b{background:url(x)}</style>')), ["MISSING"])

    def test_collision(self):
        self.assertIn("COLLISION", self.codes(("A.png", ""), ("a.png", "")))

    def test_reserved(self):
        self.assertIn("WINDOWS_NAME", self.codes(("aux.txt", "")))

    def test_duplicate(self):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            self.assertIn("DUPLICATE", self.codes(("x.css", ""), ("x.css", "")))

    def test_link(self):
        info = zipfile.ZipInfo("link")
        info.create_system = 3
        info.external_attr = 0o120777 << 16
        self.assertIn("UNSAFE_ENTRY", self.codes((info, "dest")))

    def test_outside(self):
        self.assertIn("OUTSIDE", self.codes(("i.html", '<img src="../a">')))

    def test_no_extraction(self):
        self.assertIn("UNSAFE_ENTRY", self.codes(("../escape", "data")))
        self.assertEqual(list(self.root.iterdir()), [self.zip])

    def test_limits(self):
        with patch("distscout.MAX_FILE", 4), self.assertRaises(ValueError):
            self.build([("i.html", "12345")])

    def test_required(self):
        self.assertEqual(scan("examples/good", ["x"])["errors"], 1)

    def test_cli(self):
        for target, code, flags in [("examples/good", 0, []), ("examples/bad", 1, []),
                                    (self.root, 1, ["--strict"]), ("missing.zip", 2, [])]:
            proc = subprocess.run([sys.executable, "distscout.py", str(target), "--json", *flags],
                                  capture_output=True)
            self.assertEqual(proc.returncode, code)
            self.assertIsInstance(json.loads(proc.stdout), dict)

    def test_corrupt(self):
        self.zip.write_bytes(b"bad")
        with self.assertRaises(zipfile.BadZipFile):
            scan(self.zip)

    def test_invalid_text(self):
        with self.assertRaises(UnicodeError):
            self.build([("bad.css", bytes([255]))])

    def test_empty(self):
        self.assertIn("EMPTY", self.codes())

    def test_stable(self):
        pairs = [("a.html", '<img src="y">'), ("b.css", "url(z)")]
        self.assertEqual(self.build(pairs), self.build(reversed(pairs)))

    def test_filter(self):
        from gui import rows
        self.assertEqual(len(list(rows(scan("examples/bad"), "Logo"))), 1)


@unittest.skipUnless(os.getenv("DISPLAY"), "Run under Xvfb on Linux")
class TestWindow(unittest.TestCase):
    def test_open(self):
        import gui
        root = gui.tk.Tk()
        self.addCleanup(root.destroy)
        app = gui.Viewer(root)
        self.assertEqual(root.title(), "DistScout " + gui.VERSION)
        app.report = scan("examples/bad")
        app.refresh()
        root.update()
        self.assertEqual(len(app.table.get_children()), 3)
        app.query.set("missing")
        self.assertEqual(len(app.table.get_children()), 1)
