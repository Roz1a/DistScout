"""Path-aware reference parsing and release comparisons."""
from collections import defaultdict
import hashlib
import json
import re


def candidates(value, line):
    # URL tokens may have internal commas, including a data URI's separator.
    pos = 0
    while pos < len(value):
        if value[pos] in " \n\t\r\f,":
            line += value[pos] == "\n"
            pos += 1
            continue
        start = pos
        while pos < len(value) and value[pos] not in " \n\t\r\f":
            pos += 1
        token = value[start:pos]
        yield line, token.rstrip(",")
        if token.endswith(","):
            continue
        depth = 0
        while pos < len(value):
            c = value[pos]
            line += c == "\n"
            pos += 1
            if c == "," and not depth:
                break
            depth = max(0, depth + (c == "(") - (c == ")"))


def manifest(text, issue):
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        issue("MANIFEST", exc.msg, exc.lineno)
        return
    if not isinstance(data, dict):
        issue("MANIFEST", "Expected a JSON object", 0)
        return
    def records(obj, field):
        items = obj.get(field, [])
        if not isinstance(items, list):
            issue("MANIFEST", field + " must be an array", 0)
            return
        for item in items:
            if isinstance(item, dict):
                yield item
            else:
                issue("MANIFEST", "Invalid entry in " + field, 0)
    def assets(obj, field):
        for item in records(obj, field):
            src = item.get("src")
            if isinstance(src, str) and src.strip():
                yield 0, src
            else:
                issue("MANIFEST", field + " needs a non-empty src", 0)
    yield from assets(data, "icons")
    yield from assets(data, "screenshots")
    for shortcut in records(data, "shortcuts"):
        yield from assets(shortcut, "icons")


def size_limit(value):
    match = re.fullmatch(r"(\d+)(B|KiB|MiB|GiB)?", value.strip(), re.I)
    if not match:
        raise ValueError("Expected bytes or an integer with KiB, MiB or GiB")
    power = ["b", "kib", "mib", "gib"].index((match[2] or "B").lower())
    return int(match[1]) * 1024**power


def inventory(files, archive, deep):
    sizes = {name: item.file_size if archive else item.stat().st_size
             for name, item in files.items()}
    digests = {}
    if deep:
        if sum(sizes.values()) > 2 * 1024**3:
            raise ValueError("Comparison and duplicate detection support up to 2 GiB per build")
        for name, item in files.items():
            digest = hashlib.sha256()
            with (archive.open(item) if archive else item.open("rb")) as source:
                while chunk := source.read(1024 * 512):
                    digest.update(chunk)
            digests[name] = digest.digest()
    return sizes, digests


def summarize(sizes, digests, duplicates):
    ordered = sorted(sizes, key=lambda p: (-sizes[p], p))
    groups = defaultdict(list)
    if duplicates:
        for name in ordered:
            if sizes[name]:
                groups[digests[name]].append(name)
    return {
        "bytes": sum(sizes.values()),
        "largest": [{"path": p, "bytes": sizes[p]} for p in ordered[:10]],
        "duplicates_checked": duplicates,
        "duplicates": [{"paths": paths, "extra_bytes": sizes[paths[0]] * (len(paths) - 1)}
                       for paths in groups.values() if len(paths) > 1],
    }


def compare(old, new):
    before, after = old[0], new[0]
    changes = []
    for path in sorted(before.keys() | after.keys()):
        if path not in before:
            status = "added"
        elif path not in after:
            status = "removed"
        elif old[1][path] != new[1][path]:
            status = "modified"
        else:
            continue
        changes.append(dict(path=path, status=status, before=before.get(path),
                            after=after.get(path), delta=after.get(path, 0) - before.get(path, 0)))
    changes.sort(key=lambda c: -abs(c["delta"]))
    return dict(previous_bytes=sum(before.values()), delta=sum(after.values()) - sum(before.values()),
                changes=changes)
