import os
import tempfile
import time
import unittest
from pathlib import Path
from zipfile import ZipFile
from distscout import scan, VERSION


class TestJS(unittest.TestCase):
    def check(self, code, expected, files=(), name="main.js"):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / name).write_text(code, encoding="utf-8")
            for f in files:
                (root / f).parent.mkdir(exist_ok=True, parents=True)
                (root / f).touch()
            report = scan(root)
            with ZipFile(root / "test.zip", "w") as z:
                for f in [name, *files]:
                    z.write(root / f, f)
            self.assertEqual(scan(root / "test.zip"), report)
            self.assertEqual([(i["code"], i["line"]) for i in report["findings"]], expected)
            return report

    def test_imports(self):
        self.check('import {x} from "./a.mjs"; export * from "./b.js";', [], ["a.mjs", "b.js"])

    def test_missing(self):
        self.check('import "./a";\nexport {x} from "./b";', [("MISSING", 1), ("MISSING", 2)])

    def test_dynamic(self):
        self.check('import("./cart.js");\nimport(`./${route}.js`)', [("MISSING", 1), ("JS_DYNAMIC", 2)])

    def test_commonjs(self):
        self.check('require("./a");require.resolve("./b")', [], ["a.js", "b/index.js"], "app.cjs")

    def test_strict_esm(self):
        self.check('import "./a"', [("MISSING", 1)], ["a.js"])

    def test_syntax(self):
        self.check("const x = ;", [("JS_SYNTAX", 1)])

    def test_ignore(self):
        self.check("""// import './missing'
        /* require("./x") */
        const s = "import './x'"; const r = /fetch[(]/;""", [])

    def test_jsx(self):
        self.check("export const X = () => <main>Hi</main>", [], name="view.jsx")

    def test_inline(self):
        self.check('<script type="application/json">{}</script>\n<script type="module">\nimport "./a.js"</script>',
                   [("MISSING", 3)], name="index.html")

    def test_url(self):
        self.check('new Worker(new URL("./w.js?x", import.meta.url))', [("CASE", 1)], ["W.js"])

    def test_unknown_base(self):
        report = self.check('fetch("data.json")', [("JS_BASE", 1)])
        self.assertEqual(report["errors"], 0)

    def test_document(self):
        self.check('<base href="assets/"><script>fetch("data.json")</script>', [],
                   ["assets/data.json"], "index.html")

    def test_packages(self):
        self.check('import React from "react";', [("JS_PACKAGE", 1)])

    def test_remote(self):
        self.assertEqual(self.check('import "https://example.org/a.js"', [])["external"], 1)

    def test_no_execution(self):
        self.check('throw new Error("never execute");', [])

    def test_root_asset(self):
        self.check('new Audio("/sounds/pop.wav")', [("MISSING", 1)])

    def test_filter(self):
        from distscout_ui import rows
        r = self.check('import foo from "a";\nimport "./z";', [("JS_PACKAGE", 1), ("MISSING", 2)])
        self.assertEqual(len(list(rows(r, "", "Warning"))), 1)
        self.assertEqual(len(list(rows(r, "z", "Error"))), 1)


@unittest.skipUnless(os.getenv("DISPLAY"), "Requires a display")
class TestDemo(unittest.TestCase):
    def test_demo(self):
        from distscout_ui import Viewer, tk
        root = tk.Tk()
        self.addCleanup(root.destroy)
        ui = Viewer(root)
        ui.demo()
        deadline = time.monotonic() + 10
        while not ui.report and time.monotonic() < deadline:
            root.update()
        self.assertEqual(ui.report["errors"], 3)
        self.assertEqual(len(ui.table.get_children()), 4)
        self.assertEqual(root.title(), "DistScout " + VERSION)
        ui.level.set("Warning")
        self.assertEqual(len(ui.table.get_children()), 1)
        ui.table.selection_set(ui.table.get_children()[0])
        ui.copy()
        self.assertIn("JS_DYNAMIC", root.clipboard_get())
        ui.section.set("Changes")
        self.assertEqual(len(ui.table.get_children()), 4)
        ui.section.set("Largest files")
        self.assertEqual(len(ui.table.get_children()), 3)
        ui.section.set("Duplicates")
        self.assertEqual(len(ui.table.get_children()), 0)
