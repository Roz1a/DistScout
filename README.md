# DistScout

[![Tests](https://github.com/Roz1a/DistScout/actions/workflows/tests.yml/badge.svg)](https://github.com/Roz1a/DistScout/actions/workflows/tests.yml)
[Downloads](https://github.com/Roz1a/DistScout/releases) · [Русский](https://github.com/Roz1a/DistScout/blob/main/README.ru.md) · [Report a problem](https://github.com/Roz1a/DistScout/issues/new)

Compare two web builds, catch broken imports and find duplicate assets in the **folders or ZIPs you ship**. DistScout reads HTML, CSS and JavaScript locally, without running the application or extracting the archive.

![Interactive demo showing all findings and the warnings filter](https://github.com/Roz1a/DistScout/releases/download/v0.3.0/demo.gif)

## Compare a release

```sh
distscout current.zip --compare ./previous --duplicates --max-total 50MiB --max-file 5MiB --html review.html
```

Open **review.html** locally to search findings, inspect file changes, see the ten largest files and review duplicate groups. The report is self-contained and includes file paths. Review it before sharing. Choose a new filename on each run to avoid overwriting a report. HTML export works alongside JSON.

- **Changes** compares exact paths and SHA-256 contents. Equal-length replacements count. Renames appear as removal plus addition. A missing reference still fails the scan, while a removed file alone is informational.
- **Duplicates** groups identical nonempty files. Extra bytes count all but one copy. Check callers before deleting any file.
- **Budgets** use uncompressed sizes. Supply whole bytes or integer KiB, MiB or GiB. Going over either limit exits 1. Comparisons and duplicate checks read all regular files, up to 2 GiB per build.
- In the desktop app select a previous folder or ZIP, set an optional limit in MiB, then open the current build. Use **Rescan** after changing the options. Desktop lists show up to 5000 matches, exports include all rows.

## Try it in a minute

Download the desktop installer for your platform and choose **Try demo**. Switch from All to Warning to isolate an import assembled at runtime. Select a row to copy the finding or save the complete JSON report. Desktop installers are unsigned. The macOS package is not notarized. Check the architecture before installing.

For the command line, use Python 3.11–3.13 and the wheel from [the release](https://github.com/Roz1a/DistScout/releases/tag/v0.3.0). Run the following in the download directory.

```sh
python -m pip install ./distscout-0.3.0-py3-none-any.whl
distscout ./dist --require index.html
distscout ./site.zip --json > report.json
distscout-gui
```

From a source checkout run `python -m pip install .`, then `distscout examples/good` or `distscout examples/bad`. The latter intentionally exits 1. On Windows use `py -3` if needed. The Python GUI needs Tkinter (python3-tk on many Linux distributions).

## What a report means

```text
error CASE index.html:1  Theme.css -> theme.css
error MISSING index.html:2  logo.png
error LOCAL_PATH index.html:3  Replace machine-specific URL with a relative path
```

Use the archive root as the site root. Paths use forward slashes and exact case. Repeat `--require` for assets loaded dynamically. Exit 0 means no blocking findings, 1 means errors or strict warnings, 2 means the scan failed. Use `--strict` to block on warnings. A successful JSON report has version, files, checked, external, errors and findings. Each finding includes level, code, path, line (0 for file-level issues) and detail. A JSON scan failure has a failure string. Treat paths and report strings as untrusted input.

| Input | Checks |
| --- | --- |
| HTML and CSS | src, poster, srcset, imagesrcset, link/image/use href, object data, local base, embedded styles, CSS url() and quoted imports |
| JS, MJS, CJS, JSX and inline scripts | Tree-sitter syntax diagnostics, imports, re-exports, literal import(), require(), require.resolve(), new URL with import.meta.url |
| Web app manifests | Icons, shortcut icons and screenshots in manifest.json and .webmanifest files |
| ZIP and directory entries | Missing assets, case and Unicode collisions, duplicates, links, escaping paths and common Windows naming issues |

DistScout skips remote URLs. Package aliases, computed imports and document-relative calls in standalone scripts produce warnings when resolution is uncertain. Only basic CommonJS file and index resolution is implemented. No package installation, TypeScript, bundler config, routing, browser emulation or media integrity testing. CSS checks are heuristic. Use trusted UTF-8 builds with a site root at /. Limits are 4 MiB per scanned document, 64 MiB total text, 100000 regular files and 5000 findings. ZIP metadata is read before these limits.

[Full screenshot](https://github.com/Roz1a/DistScout/releases/download/v0.3.0/overview.png) · [Filtered results](https://github.com/Roz1a/DistScout/releases/download/v0.3.0/warnings.png)

## Help improve detection

Found a missed reference or false alarm? [Open an issue](https://github.com/Roz1a/DistScout/issues/new) with a tiny public example, expected result, OS and DistScout version. Remove private names and credentials. For development, install the checkout and run `python -m unittest -v`. On Linux use `xvfb-run -a python -m unittest -v` for window tests.
