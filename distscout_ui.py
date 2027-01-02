"""DistScout desktop viewer."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from distscout import scan, VERSION, save_html, size_limit


def rows(report, search, severity="All"):
    for issue in report["findings"]:
        if severity != "All" and issue["level"] != severity.lower():
            continue
        fields = (issue["level"].upper(), issue["code"], issue["path"],
                  issue["line"] or "", issue["detail"])
        if search.casefold() in " ".join(map(str, fields)).casefold():
            yield fields


class Viewer:
    def __init__(self, root):
        self.root = root
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.report = None
        root.title("DistScout " + VERSION)
        root.geometry("1080x700")
        root.minsize(920, 580)
        root.configure(bg="#101c29")
        top = tk.Frame(root, bg="#101c29", padx=20, pady=18)
        top.pack(fill="x")
        tk.Label(top, text="DistScout", font=("Helvetica", 19, "bold"),
                 bg="#101c29", fg="#72e4c4").pack(side="left")
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("Treeview", rowheight=32, background="white", fieldbackground="white")
        style.configure("Treeview.Heading", padding=7, background="#e5edf4")
        style.map("Treeview", background=[("selected", "#135870")], foreground=[("selected", "#ffffff")])
        style.configure("TButton", padding=(9, 6), borderwidth=0, background="#e6f4f1")
        style.configure("TFrame", background="#f5f8fa")
        style.configure("TLabel", background="#f5f8fa", foreground="#153447")
        self.buttons = []
        for title, action in [("Save HTML", self.html), ("Save JSON", self.save), ("Open ZIP", self.zip),
                              ("Open folder", self.folder), ("Try demo", self.demo)]:
            button = ttk.Button(top, text=title, command=action)
            button.pack(side="right", padx=4)
            self.buttons.append(button)
        for button in self.buttons[:2]:
            button.configure(state="disabled")
        body = ttk.Frame(root, padding=18)
        body.pack(fill="both", expand=True)
        options = ttk.Frame(body)
        options.pack(fill="x", pady=(0, 12))
        self.base = tk.StringVar()
        self.deep = tk.BooleanVar()
        self.limit = tk.StringVar()
        self.path = None
        ttk.Label(options, text="Previous build").pack(side="left")
        ttk.Entry(options, textvariable=self.base, width=22).pack(side="left", padx=5)
        ttk.Button(options, text="Folder", command=lambda: self.choose_base(False)).pack(side="left")
        ttk.Button(options, text="ZIP", command=lambda: self.choose_base(True)).pack(side="left", padx=3)
        ttk.Button(options, text="Clear", command=lambda: self.base.set("")).pack(side="left")
        ttk.Checkbutton(options, text="Find duplicates", variable=self.deep).pack(side="left", padx=10)
        ttk.Label(options, text="Limit (MiB)").pack(side="left")
        ttk.Entry(options, textvariable=self.limit, width=6).pack(side="left", padx=5)
        self.rerun = ttk.Button(options, text="Rescan", state="disabled", command=lambda: self.start(self.path))
        self.rerun.pack(side="right")
        self.status = tk.StringVar(value="Choose a build folder or ZIP file to check local assets.")
        ttk.Label(body, textvariable=self.status, font=("Helvetica", 12, "bold")).pack(anchor="w")
        metrics = tk.Frame(body, bg="#f5f8fa")
        metrics.pack(fill="x", pady=(12, 4))
        self.counts = {}
        for label, color in [("Files", "#255473"), ("Unpacked", "#255473"), ("Documents", "#255473"),
                             ("Errors", "#b73929"), ("Warnings", "#946100")]:
            value = self.counts[label] = tk.StringVar(value="–")
            box = tk.Frame(metrics, bg="white", padx=12, pady=6)
            box.pack(side="left", expand=True, fill="x", padx=2)
            tk.Label(box, text=label, bg="white", fg="#526774").pack(anchor="w")
            tk.Label(box, textvariable=value, bg="white", fg=color,
                     font=("Helvetica", 17, "bold")).pack(anchor="w")
        self.target = tk.StringVar()
        ttk.Label(body, textvariable=self.target).pack(anchor="w", pady=5)
        bar = ttk.Frame(body)
        bar.pack(fill="x", pady=8)
        self.section = tk.StringVar(value="Findings")
        self.sections = ttk.Combobox(bar, state="readonly", textvariable=self.section,
                                     values=("Findings", "Largest files"), width=18)
        self.sections.pack(side="left", padx=(0, 8))
        self.section.trace_add("write", self.refresh)
        ttk.Label(bar, text="Search   ").pack(side="left")
        self.level = tk.StringVar(value="All")
        self.severity = ttk.Combobox(bar, textvariable=self.level, state="readonly", width=11,
                                     values=("All", "Error", "Warning"))
        self.severity.pack(side="right", padx=6)
        self.level.trace_add("write", self.refresh)
        ttk.Button(bar, text="Copy row", command=self.copy).pack(side="right")
        self.query = tk.StringVar()
        ttk.Entry(bar, textvariable=self.query).pack(fill="x", expand=True)
        self.query.trace_add("write", self.refresh)
        frame = ttk.Frame(body)
        frame.pack(fill="both", expand=True)
        columns = ["Level", "Rule", "File", "Line", "Details"]
        self.table = ttk.Treeview(frame, columns=columns, show="headings")
        for col, width in zip(columns, [95, 140, 240, 100, 350]):
            self.table.heading(col, text=col, anchor="w")
            self.table.column(col, width=width, minwidth=45)
        for level, color in [("ERROR", "#ffe4df"), ("WARNING", "#fff1c8")]:
            self.table.tag_configure(level, background=color, foreground="#142335")
        scroll = ttk.Scrollbar(frame, command=self.table.yview)
        scroll.pack(side="right", fill="y")
        self.table.configure(yscrollcommand=scroll.set)
        self.table.pack(fill="both", expand=True)
        self.detail = tk.StringVar(value="Select a finding to read the full path and details.")
        ttk.Label(body, textvariable=self.detail, wraplength=670).pack(anchor="w", pady=8)
        self.table.bind("<<TreeviewSelect>>", self.select)
        root.bind("<Control-c>", lambda e: self.copy() if e.widget == self.table else None)

    def copy(self):
        if self.table.selection():
            self.root.clipboard_clear()
            self.root.clipboard_append("  ".join(map(str, self.table.item(self.table.selection()[0], "values"))))

    def demo(self):
        import tempfile
        from zipfile import ZipFile
        tmp = tempfile.TemporaryDirectory()
        path = Path(tmp.name) / "demo.zip"
        with ZipFile(path, "w") as archive:
            archive.writestr("index.html", '<script src="main.js"></script>\n<img src="Logo.png">')
            archive.writestr("logo.png", b"")
            archive.writestr("main.js", 'import "./cart.js";\nimport("./pages/" + route);\nnew URL("./hero.webp", import.meta.url);')
        # Compare with an older release that still contains the cart module.
        old = path.with_name("previous.zip")
        with ZipFile(old, "w") as archive:
            archive.writestr("cart.js", "export default 1")
            archive.writestr("index.html", "<h1>Shop</h1>")
        self.start(path, tmp, old)

    def select(self, event):
        values = self.table.item(self.table.focus(), "values")
        if values:
            self.detail.set("  ·  ".join(map(str, values))[:600])

    def folder(self):
        self.start(filedialog.askdirectory())

    def zip(self):
        self.start(filedialog.askopenfilename(filetypes=[("ZIP archive", "*.zip")]))

    def choose_base(self, zipped):
        name = filedialog.askopenfilename(filetypes=[("ZIP archive", "*.zip")]) if zipped else filedialog.askdirectory()
        if name:
            self.base.set(name)

    def start(self, path, demo=None, old=None):
        if not path:
            return
        baseline = old if demo else self.base.get().strip() or None
        try:
            budget = size_limit(self.limit.get().strip() + "MiB") if not demo and self.limit.get().strip() else None
        except ValueError:
            messagebox.showerror("Invalid limit", "Enter a whole number of MiB or leave blank.")
            return
        self.path = None if demo else path
        self.rerun.configure(state="disabled")
        self.section.set("Findings")
        self.target.set("Demo  /  storefront.zip" if demo else str(path))
        self.level.set("All")
        for value in self.counts.values():
            value.set("–")
        self.report = None
        self.query.set("")
        self.status.set("Checking files…")
        for button in self.buttons:
            button.configure(state="disabled")
        future = self.pool.submit(scan, path, baseline=baseline, duplicates=bool(demo or self.deep.get()),
                                  max_total=budget)

        def finish():
            if not future.done():
                self.root.after(60, finish)
                return
            if demo:
                demo.cleanup()
            if self.path:
                self.rerun.configure(state="normal")
            for button in self.buttons[2:]:
                button.configure(state="normal")
            try:
                self.report = future.result()
            except Exception as exc:
                self.status.set("Scan incomplete")
                messagebox.showerror("Scan failed", str(exc))
                return
            for button in self.buttons[:2]:
                button.configure(state="normal")
            sections = ["Findings", "Largest files"]
            if "comparison" in self.report:
                sections.append("Changes")
            if self.report["duplicates_checked"]:
                sections.append("Duplicates")
            self.sections.configure(values=sections)
            warnings = len(self.report["findings"]) - self.report["errors"]
            errors = self.report["errors"]
            for var, count in zip(self.counts.values(), [self.report["files"], f"{self.report['bytes'] / 1048576:.2f} MiB" if self.report["bytes"] >= 1048576 else f"{self.report['bytes']:,} B", self.report["checked"], errors, warnings]):
                var.set(str(count))
            verdict = "Fix before shipping" if errors else "Review warnings" if warnings else "No findings"
            if "comparison" in self.report:
                diff = self.report["comparison"]
                verdict += f"    ·    {len(diff['changes'])} changes ({diff['delta']:+,} B)"
            self.status.set(f"{verdict}    ·    {self.report['external']} non-local URLs skipped")
            self.refresh()
        finish()

    def refresh(self, *args):
        self.table.delete(*self.table.get_children())
        self.detail.set("")
        if not self.report:
            return
        section = self.section.get()
        self.severity.configure(state="readonly" if section == "Findings" else "disabled")
        if section == "Changes":
            headers = ("Status", "Change (B)", "File", "Before", "After (bytes)")
            records = ((c["status"], f"{c['delta']:+,}", c["path"], c["before"] if c["before"] is not None else "–",
                        c["after"] if c["after"] is not None else "–") for c in self.report["comparison"]["changes"])
        elif section == "Largest files":
            headers = ("Rank", "Size (B)", "File", "", "")
            records = ((i, f"{f['bytes']:,}", f["path"], "", "") for i, f in enumerate(self.report["largest"], 1))
        elif section == "Duplicates":
            headers = ("Copies", "Extra bytes", "First path", "", "Other copies")
            records = ((len(g["paths"]), f"{g['extra_bytes']:,}", g["paths"][0], "", " · ".join(g["paths"][1:]))
                       for g in self.report["duplicates"])
        else:
            headers = ("Level", "Rule", "File", "Line", "Details")
            records = rows(self.report, "", self.level.get())
        for col, header in zip(self.table["columns"], headers):
            self.table.heading(col, text=header)
        count = 0
        search = self.query.get().casefold()
        for fields in records:
            if search and search not in " ".join(map(str, fields)).casefold():
                continue
            if count < 5000:
                self.table.insert("", "end", values=fields, tags=(str(fields[0]),))
            count += 1
        if not count:
            self.detail.set("No results for this view.")
        elif count > 5000:
            self.detail.set(f"Showing 5000 of {count}. Export HTML or JSON for the complete list.")

    def html(self):
        filename = filedialog.asksaveasfilename(defaultextension=".html", initialfile="dist-report.html")
        if filename:
            try:
                save_html(self.report, filename)
            except OSError as exc:
                messagebox.showerror("Choose a new report filename", str(exc))

    def save(self):
        filename = filedialog.asksaveasfilename(defaultextension=".json", initialfile="report.json")
        if filename:
            try:
                Path(filename).write_text(json.dumps(self.report, indent=2), encoding="utf-8")
            except OSError as exc:
                messagebox.showerror("Save failed", str(exc))


def main():
    window = tk.Tk()
    Viewer(window)
    window.mainloop()
