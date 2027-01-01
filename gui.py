"""ReleaseGuard desktop viewer."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from releaseguard import scan, VERSION


def rows(report, search):
    for issue in report["findings"]:
        fields = (issue["level"].upper(), issue["code"], issue["path"],
                  issue["line"] or "", issue["detail"])
        if search.casefold() in " ".join(map(str, fields)).casefold():
            yield fields


class Viewer:
    def __init__(self, root):
        self.root = root
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.report = None
        root.title("ReleaseGuard " + VERSION)
        root.geometry("1000x580")
        root.minsize(720, 400)
        root.configure(bg="#101c29")
        top = tk.Frame(root, bg="#101c29", padx=20, pady=18)
        top.pack(fill="x")
        tk.Label(top, text="ReleaseGuard", font=("Helvetica", 19, "bold"),
                 bg="#101c29", fg="#72e4c4").pack(side="left")
        self.buttons = []
        for title, action in [("Save JSON", self.save), ("Open ZIP", self.zip),
                              ("Open folder", self.folder)]:
            button = ttk.Button(top, text=title, command=action)
            button.pack(side="right", padx=4)
            self.buttons.append(button)
        self.buttons[0].configure(state="disabled")
        body = ttk.Frame(root, padding=18)
        body.pack(fill="both", expand=True)
        self.status = tk.StringVar(value="Choose a build folder or ZIP file to check local assets.")
        ttk.Label(body, textvariable=self.status, font=("Helvetica", 12, "bold")).pack(anchor="w")
        self.target = tk.StringVar()
        ttk.Label(body, textvariable=self.target).pack(anchor="w", pady=5)
        bar = ttk.Frame(body)
        bar.pack(fill="x", pady=8)
        ttk.Label(bar, text="Filter findings   ").pack(side="left")
        self.query = tk.StringVar()
        ttk.Entry(bar, textvariable=self.query).pack(fill="x", expand=True)
        self.query.trace_add("write", self.refresh)
        frame = ttk.Frame(body)
        frame.pack(fill="both", expand=True)
        columns = ["Level", "Rule", "File", "Line", "Details"]
        self.table = ttk.Treeview(frame, columns=columns, show="headings")
        for col, width in zip(columns, [85, 145, 230, 55, 390]):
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

    def select(self, event):
        values = self.table.item(self.table.focus(), "values")
        if values:
            self.detail.set("  ·  ".join(map(str, values))[:600])

    def folder(self):
        self.start(filedialog.askdirectory())

    def zip(self):
        self.start(filedialog.askopenfilename(filetypes=[("ZIP archive", "*.zip")]))

    def start(self, path):
        if not path:
            return
        self.target.set(path)
        self.report = None
        self.query.set("")
        self.status.set("Checking files…")
        for button in self.buttons:
            button.configure(state="disabled")
        future = self.pool.submit(scan, path)

        def finish():
            if not future.done():
                self.root.after(60, finish)
                return
            for button in self.buttons[1:]:
                button.configure(state="normal")
            try:
                self.report = future.result()
            except Exception as exc:
                self.status.set("Scan incomplete")
                messagebox.showerror("Scan failed", str(exc))
                return
            self.buttons[0].configure(state="normal")
            warnings = len(self.report["findings"]) - self.report["errors"]
            self.status.set(("{errors} errors    /    %d warnings    /    {files} files    /    "
                             "{checked} HTML & CSS    /    {external} non-local URLs skipped" % warnings)
                            .format(**self.report))
            self.refresh()
        finish()

    def refresh(self, *args):
        self.table.delete(*self.table.get_children())
        self.detail.set("")
        if self.report:
            for fields in rows(self.report, self.query.get()):
                self.table.insert("", "end", values=fields, tags=(fields[0],))

    def save(self):
        filename = filedialog.asksaveasfilename(defaultextension=".json", initialfile="report.json")
        if filename:
            try:
                Path(filename).write_text(json.dumps(self.report, indent=2), encoding="utf-8")
            except OSError as exc:
                messagebox.showerror("Save failed", str(exc))


if __name__ == "__main__":
    window = tk.Tk()
    Viewer(window)
    window.mainloop()
