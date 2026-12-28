"""Real Tk widget-layout smoke test for Latin document IDs containing Persian digits."""
import json
import re
import tkinter as tk
from tkinter import messagebox
from pathlib import Path

from rasme_kasebi_persian.ui.global_messagebox_policy import (
    MESSAGE_RENDERER_BUILD, install_global_messagebox_policy,
)

SAMPLE = (
    "پیش‌نویس فاکتور FFR-۱۴۰۵/۱۰/۰۷-۸-۰۰۰۱ به‌روزرسانی شد؛ "
    "هنوز اثری بر موجودی ندارد."
)
EXPECTED_RUNS = [
    "پیش‌نویس فاکتور",
    "FFR-۱۴۰۵/۱۰/۰۷-۸-۰۰۰۱",
    "به‌روزرسانی شد؛ هنوز اثری بر موجودی ندارد.",
]
CONTROL = re.compile(r"[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
root = tk.Tk()
root.withdraw()
install_global_messagebox_policy(root)
result = {"build": MESSAGE_RENDERER_BUILD, "sample": SAMPLE, "dialogs": []}


def inspect_and_close():
    found = []
    for child in root.winfo_children():
        if isinstance(child, tk.Toplevel):
            for widget in child.winfo_children():
                todo = [widget]
                while todo:
                    current = todo.pop(0)
                    todo.extend(current.winfo_children())
                    if isinstance(current, tk.Canvas) and hasattr(current, "_rasme_message_rows"):
                        inner = current._rasme_message_inner
                        line = next((w for w in inner.winfo_children() if isinstance(w, tk.Frame)), None)
                        labels = [] if line is None else [
                            w for w in line.winfo_children() if isinstance(w, tk.Label) and hasattr(w, "_rasme_direction")
                        ]
                        ordered = sorted(labels, key=lambda w: w.winfo_x(), reverse=True)
                        record = {
                            "runs_right_to_left": [w.cget("text") for w in ordered],
                            "directions_right_to_left": [getattr(w, "_rasme_direction", "") for w in ordered],
                            "x_right_to_left": [w.winfo_x() for w in ordered],
                            "has_control_chars": any(CONTROL.search(w.cget("text")) for w in labels),
                            "renderer_build": getattr(current, "_rasme_message_renderer_build", ""),
                        }
                        record["visual_order_ok"] = (
                            record["runs_right_to_left"] == EXPECTED_RUNS
                            and record["directions_right_to_left"] == ["rtl", "ltr", "rtl"]
                            and record["x_right_to_left"] == sorted(record["x_right_to_left"], reverse=True)
                            and not record["has_control_chars"]
                        )
                        found.append(record)
                        try:
                            from PIL import ImageGrab
                            child.update_idletasks()
                            x, y = child.winfo_rootx(), child.winfo_rooty()
                            ImageGrab.grab(bbox=(x, y, x + child.winfo_width(), y + child.winfo_height())).save(
                                "/mnt/data/stage557_gui_smoke.png"
                            )
                        except Exception as exc:
                            record["screenshot_note"] = str(exc)
    result["dialogs"] = found
    for child in root.winfo_children():
        if isinstance(child, tk.Toplevel):
            for widget in child.winfo_children():
                todo = [widget]
                while todo:
                    current = todo.pop()
                    todo.extend(current.winfo_children())
                    if isinstance(current, tk.Button) and current.cget("text") == "تأیید":
                        current.invoke()
                        break
    root.after(100, root.destroy)


root.after(650, inspect_and_close)
messagebox.showinfo("پیش‌نویس فروش", SAMPLE, parent=root)
root.mainloop()
print(json.dumps(result, ensure_ascii=False))
if not result["dialogs"] or not all(item.get("visual_order_ok") for item in result["dialogs"]):
    raise SystemExit(2)
