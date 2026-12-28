"""Non-interactive Tk smoke test for the corrected mixed RTL/LTR draft message."""
import json
import re
import tkinter as tk
from tkinter import messagebox
from pathlib import Path

from rasme_kasebi_persian.ui.global_messagebox_policy import install_global_messagebox_policy

SAMPLE = "پیش‌نویس فاکتور FFR-14051005-001-0001 ذخیره شد؛ هنوز اثری بر موجودی ندارد."
CONTROL = re.compile(r"[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
root = tk.Tk()
root.withdraw()
install_global_messagebox_policy(root)
result = {"sample": SAMPLE, "dialogs": []}

def close_after_inspect():
    found = []
    for child in root.winfo_children():
        if isinstance(child, tk.Toplevel):
            record = {"title": child.title(), "rows": [], "buttons": []}
            todo = list(child.winfo_children())
            while todo:
                widget = todo.pop(0)
                todo.extend(widget.winfo_children())
                if isinstance(widget, tk.Canvas) and hasattr(widget, "_rasme_message_rows"):
                    record["rows"] = widget._rasme_message_rows
                    record["no_control_marks"] = all(
                        not CONTROL.search(text)
                        for row in widget._rasme_message_rows for _direction, text in row
                    )
                if isinstance(widget, tk.Button):
                    record["buttons"].append(widget.cget("text"))
            found.append((child, record))
    for child, record in found:
        result["dialogs"].append(record)
        for widget in child.winfo_children():
            todo = [widget]
            while todo:
                cur = todo.pop()
                todo.extend(cur.winfo_children())
                if isinstance(cur, tk.Button) and cur.cget("text") == "تأیید":
                    cur.invoke()
                    break
    root.after(100, root.destroy)

root.after(400, close_after_inspect)
messagebox.showinfo("پیش‌نویس فروش", SAMPLE, parent=root)
root.mainloop()
print(json.dumps(result, ensure_ascii=False))
