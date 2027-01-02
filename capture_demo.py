"""Generate screenshots of the actual Tk window under Xvfb."""
import time
from pathlib import Path
from PIL import ImageGrab
from distscout_ui import Viewer, tk

root = tk.Tk()
ui = Viewer(root)
ui.demo()
until = time.monotonic() + 15
while not ui.report and time.monotonic() < until:
    root.update()
assert ui.report and ui.report["errors"] == 3
out = Path("out")
out.mkdir(exist_ok=True)
frames = []
for title, level in [("overview", "All"), ("warnings", "Warning"), ("changes", "All")]:
    if title == "changes":
        ui.section.set("Changes")
    ui.level.set(level)
    row = ui.table.get_children()[0]
    ui.table.focus(row)
    ui.table.selection_set(row)
    root.update()
    x, y = root.winfo_rootx(), root.winfo_rooty()
    image = ImageGrab.grab((x, y, x + root.winfo_width(), y + root.winfo_height()))
    image.save(out / (title + ".png"))
    frames.append(image)
frames[0].save(out / "demo.gif", save_all=True, append_images=frames[1:], duration=2300, loop=0)
root.destroy()
