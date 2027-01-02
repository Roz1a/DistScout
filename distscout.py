"""Offline preflight checks for static web releases."""
import argparse
from collections import defaultdict
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import posixpath
import re
import stat
import sys
import unicodedata
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile
from contextlib import nullcontext
from distscout_js import javascript

from distscout_audit import candidates, manifest, size_limit, inventory, summarize, compare
from distscout_report import save_html

VERSION = "0.3.0"
MAX_FILE = 4 * 1024**2
MAX_TOTAL = 64 * 1024**2
CSS = re.compile(r"""(?i)url\(\s*['"]?([^'")]+?)['"]?\s*\)|@import\s+['"]([^'"]+)['"]""")
LOCAL = re.compile(r"(?i)^(file:|[a-z]:[\\/]|\\\\)")
RESERVED = re.compile(r"(?i)^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\.|$)")


def key(path):
    return unicodedata.normalize("NFC", path).casefold()


def styles(text, line=1):
    text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m[0].count("\n"), text, flags=re.S)
    start = 0
    for match in CSS.finditer(text):
        line += text.count("\n", start, match.start())
        start = match.start()
        yield line, match[1] or match[2]


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs = []
        self.scripts = []
        self.script = False
        self.base = None
        self.in_style = False

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        line = self.getpos()[0]
        if tag == "script":
            self.script = not data.get("src") and (data.get("type") or "").lower() in (
                "", "module", "application/javascript", "text/javascript")
        if tag == "base" and self.base is None:
            self.base = data.get("href")
        if tag == "style":
            self.in_style = True
        for field in ("srcset", "imagesrcset"):
            if data.get(field) and tag in ("source", "img", "link"):
                self.refs.extend(candidates(data[field], line))
        for attr in ("src", "poster", "style", "href", "data"):
            value = data.get(attr)
            if not value:
                continue
            if attr == "style":
                self.refs.extend(styles(value, line))
            elif attr == "href" and tag not in ("link", "image", "use"):
                continue
            elif attr == "data" and tag != "object":
                continue
            else:
                self.refs.append((line, value))

    def handle_endtag(self, tag):
        if tag == "script":
            self.script = False
        if tag == "style":
            self.in_style = False

    def handle_data(self, data):
        if self.script:
            self.scripts.append((self.getpos()[0], data))
        if self.in_style:
            self.refs.extend(styles(data, self.getpos()[0]))


def entries(root, archive):
    if archive:
        for info in archive.infolist():
            if not info.is_dir():
                yield info.filename, stat.S_ISLNK(info.external_attr >> 16), info
    else:
        def fail(exc):
            raise exc
        for directory, dirs, names in os.walk(root, onerror=fail):
            for name in dirs[:] + names:
                item = Path(directory) / name
                link = item.is_symlink() or getattr(item, "is_junction", lambda: False)()
                if name in dirs:
                    if link or name == ".git":
                        dirs.remove(name)
                    if not link:
                        continue
                yield item.relative_to(root).as_posix(), link or not item.is_file(), item


def scan(target, required=(), *, baseline=None, duplicates=False, max_total=None, max_file=None):
    report, current = _scan(target, required, duplicates, baseline is not None, max_total, max_file)
    if baseline is not None:
        previous, original = _scan(baseline, (), False, True, None, None)
        if any(f["code"] in ("DUPLICATE", "UNSAFE_ENTRY", "EMPTY") for f in previous["findings"]):
            raise ValueError("Baseline contains ambiguous entries or no files")
        report["comparison"] = compare(original, current)
    return report


def _scan(target, required, duplicates, comparing, max_total, max_file):
    root = Path(target)
    issues, files = [], {}
    index = defaultdict(set)
    total = checked = external = 0

    def report(code, path, detail, line=0, warning=False):
        if len(issues) >= 5000:
            raise ValueError("Too many findings. Check a smaller build.")
        issues.append(dict(level="warning" if warning else "error", code=code,
                           path=path, line=line, detail=detail))

    with (nullcontext() if root.is_dir() else ZipFile(root)) as archive:
        for name, link, item in entries(root, archive):
            parts = name.split("/")
            if link or any(p in ("", ".", "..") for p in parts) or "\\" in name or LOCAL.match(name):
                report("UNSAFE_ENTRY", name, "Remove link, special file or ambiguous path")
                continue
            if len(files) >= 100000:
                raise ValueError("File count exceeds 100000")
            if name in files:
                report("DUPLICATE", name, "Duplicate archive member")
                continue
            if any(RESERVED.match(p) or p.endswith((" ", ".")) or
                   re.search(r'[<>:"|?*\x00-\x1f]', p) for p in parts):
                report("WINDOWS_NAME", name, "Rename for Windows compatibility")
            files[name] = item
            index[key(name)].add(name)

        sizes, digests = inventory(files, archive, comparing or duplicates)
        stats = summarize(sizes, digests, duplicates)
        if max_total is not None and stats["bytes"] > max_total:
            report("TOTAL_SIZE", ".", f"{stats['bytes']} bytes exceeds {max_total}")
        if max_file is not None:
            for path, size in sizes.items():
                if size > max_file:
                    report("FILE_SIZE", path, f"{size} bytes exceeds {max_file}")
        for group in index.values():
            if len(group) > 1:
                names = sorted(group)
                report("COLLISION", names[0], "Conflicts with " + ", ".join(names[1:]))
        if not files:
            report("EMPTY", ".", "No regular files found")
        for name in sorted(set(required)):
            if name not in files:
                report("REQUIRED", name, "Required file is missing")

        for name, item in sorted(files.items()):
            is_manifest = name.lower().endswith(".webmanifest") or posixpath.basename(name).lower() == "manifest.json"
            if not is_manifest and not name.lower().endswith((".html", ".htm", ".css", ".js", ".mjs", ".cjs", ".jsx")):
                continue
            with (archive.open(item) if archive else item.open("rb")) as source:
                raw = source.read(MAX_FILE + 1)
            total += len(raw)
            if total > MAX_TOTAL or len(raw) > MAX_FILE:
                raise ValueError("Text limit exceeded at " + name)
            text = raw.decode("utf-8-sig")
            base = posixpath.dirname(name)
            def js_issue(code, detail, line, warning=False):
                report(code, name, detail, line, warning)

            if is_manifest:
                refs = manifest(text, js_issue)
            elif name.lower().endswith((".js", ".mjs", ".cjs", ".jsx")):
                refs = javascript(text, js_issue)
            elif name.lower().endswith(".css"):
                refs = styles(text)
            else:
                page = Page()
                page.feed(text)
                page.close()
                refs = page.refs
                if page.base:
                    prefix = urlsplit(page.base)
                    if prefix.scheme or prefix.netloc:
                        report("BASE", name, "Non-local base, references skipped", warning=True)
                        continue
                    if prefix.path:
                        base = posixpath.dirname(posixpath.join(base, unquote(prefix.path))).lstrip("/")
                for first, script in page.scripts:
                    refs.extend(javascript(script, js_issue, first, base))
            checked += 1
            for line, value, *modes in refs:
                value = value.strip()
                if LOCAL.match(value):
                    report("LOCAL_PATH", name, "Replace machine-specific URL with a relative path", line)
                    continue
                try:
                    url = urlsplit(value)
                except ValueError:
                    report("INVALID_URL", name, "Malformed resource address", line)
                    continue
                if url.scheme or value.startswith("//"):
                    external += 1
                    continue
                path = unquote(url.path)
                if not path:
                    continue
                resolved = posixpath.normpath(posixpath.join(base, path)).lstrip("/")
                if resolved == ".." or resolved.startswith("../"):
                    report("OUTSIDE", name, resolved, line)
                elif resolved not in files:
                    candidates = [resolved]
                    if modes == ["commonjs"]:
                        for suffix in (".js", ".json", ".node"):
                            candidates.extend([resolved + suffix, resolved + "/index" + suffix])
                        if any(candidate in files for candidate in candidates):
                            continue
                    matches = next((index[key(c)] for c in candidates if key(c) in index), None)
                    if matches:
                        report("CASE", name, resolved + " -> " + sorted(matches)[0], line)
                    else:
                        report("MISSING", name, resolved, line)
    if not checked:
        report("NO_WEB", ".", "No HTML, CSS, JS or manifest checked", warning=True)
    issues.sort(key=lambda i: (i["path"], i["line"], i["code"], i["detail"]))
    return dict(version=VERSION, files=len(files), checked=checked, external=external,
                errors=sum(i["level"] == "error" for i in issues), findings=issues, **stats), (sizes, digests)


def main(argv=None):
    cli = argparse.ArgumentParser(prog="distscout", description=__doc__)
    cli.add_argument("target")
    cli.add_argument("--compare", metavar="PREVIOUS", help="Compare file contents with a previous folder or ZIP")
    cli.add_argument("--duplicates", action="store_true", help="Find identical nonempty files")
    cli.add_argument("--max-total", type=size_limit, metavar="SIZE", help="Uncompressed budget, e.g. 10MiB")
    cli.add_argument("--max-file", type=size_limit, metavar="SIZE", help="Per-file budget, e.g. 500KiB")
    cli.add_argument("--html", metavar="OUTPUT", help="Write a standalone HTML report to a new file")
    cli.add_argument("--json", action="store_true")
    cli.add_argument("--strict", action="store_true", help="Fail on warnings too")
    cli.add_argument("--require", action="append", default=[], metavar="PATH")
    cli.add_argument("--version", action="version", version=VERSION)
    args = cli.parse_args(argv)
    try:
        result = scan(args.target, args.require, baseline=args.compare, duplicates=args.duplicates,
                      max_total=args.max_total, max_file=args.max_file)
        if args.html:
            save_html(result, args.html)
    except Exception as exc:
        print(json.dumps({"failure": str(exc)}) if args.json else "Scan failed: " + ascii(str(exc)),
              file=sys.stdout if args.json else sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, ensure_ascii=True))
    else:
        for entry in result["findings"]:
            message = "{level} {code} {path}:{line}  {detail}".format(**entry)
            print("".join(c if c.isprintable() else repr(c)[1:-1] for c in message))
        def show(text):
            print("".join(c if c.isprintable() else repr(c)[1:-1] for c in text))

        if "comparison" in result:
            diff = result["comparison"]
            for change in diff["changes"]:
                show("{status} {path}  {delta:+} B".format(**change))
            print(f"Size change: {diff['delta']:+} B")
        for group in result["duplicates"]:
            show(f"Duplicate copies ({group['extra_bytes']} B): " + ", ".join(group["paths"]))
        print("{files} files | {bytes} B | {checked} documents | {external} non-local URLs skipped | {errors} errors".format(**result))
    return int(bool(result["errors"] or (args.strict and result["findings"])))


if __name__ == "__main__":
    sys.exit(main())
