"""Tk GUI smoke test for inline Persian currency amounts in message dialogs."""
import json
import re
import tkinter as tk
from tkinter import messagebox

from rasme_shared_core.persian_text import rtl_money_text
from rasme_kasebi_persian.ui.global_messagebox_policy import (
    MESSAGE_RENDERER_BUILD,
    install_global_messagebox_policy,
)

_TOMAN_AMOUNT = rtl_money_text("۲٬۵۶۰٬۰۰۰", "تومان")
_RIAL_AMOUNT = rtl_money_text("۲٬۵۶۰٬۰۰۰", "ریال")
SAMPLES = [
    "دریافت {} برای فاکتور فروش ثبت شد.".format(_TOMAN_AMOUNT),
    "پرداخت {} بابت فاکتور خرید ثبت شد.".format(_TOMAN_AMOUNT),
    "مبلغ قابل پرداخت {} است.".format(_RIAL_AMOUNT),
]
EXPECTED_ROWS = [
    [("rtl", "دریافت"), ("ltr", "۲٬۵۶۰٬۰۰۰"), ("rtl", "تومان برای فاکتور فروش ثبت شد.")],
    [("rtl", "پرداخت"), ("ltr", "۲٬۵۶۰٬۰۰۰"), ("rtl", "تومان بابت فاکتور خرید ثبت شد.")],
    [("rtl", "مبلغ قابل پرداخت"), ("ltr", "۲٬۵۶۰٬۰۰۰"), ("rtl", "ریال است.")],
]
MESSAGE = "\n".join(SAMPLES)
CONTROL = re.compile(r"[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
root = tk.Tk()
root.withdraw()
install_global_messagebox_policy(root)
result = {"renderer": MESSAGE_RENDERER_BUILD, "samples": SAMPLES, "dialog_rows": []}


def inspect_and_close():
    try:
        for child in root.winfo_children():
            if not isinstance(child, tk.Toplevel):
                continue
            for host in child.winfo_children():
                todo = [host]
                while todo:
                    current = todo.pop(0)
                    todo.extend(current.winfo_children())
                    if not isinstance(current, tk.Canvas) or not hasattr(current, "_rasme_message_rows"):
                        continue
                    inner = current._rasme_message_inner
                    result["expected_model_rows_ok"] = current._rasme_message_rows == EXPECTED_ROWS
                    for row_index, expected_row in enumerate(current._rasme_message_rows):
                        if row_index >= len(inner.winfo_children()):
                            continue
                        line = inner.winfo_children()[row_index]
                        labels = [
                            widget for widget in line.winfo_children()
                            if isinstance(widget, tk.Label) and hasattr(widget, "_rasme_direction")
                        ]
                        labels.sort(key=lambda widget: widget.winfo_x(), reverse=True)
                        actual = [
                            {"text": widget.cget("text"), "direction": widget._rasme_direction,
                             "x": widget.winfo_x()}
                            for widget in labels
                        ]
                        result["dialog_rows"].append({
                            "expected": expected_row,
                            "actual": actual,
                            "text_order_ok": [item[1] for item in expected_row]
                                == [item["text"] for item in actual],
                            "direction_order_ok": [item[0] for item in expected_row]
                                == [item["direction"] for item in actual],
                            "positions_right_to_left": [item["x"] for item in actual]
                                == sorted([item["x"] for item in actual], reverse=True),
                            "no_added_bidi_controls": not any(CONTROL.search(item["text"]) for item in actual),
                        })
                    try:
                        from PIL import ImageGrab
                        child.update_idletasks()
                        x, y = child.winfo_rootx(), child.winfo_rooty()
                        ImageGrab.grab(bbox=(x, y, x + child.winfo_width(), y + child.winfo_height())).save(
                            "/mnt/data/stage560_delivery/STAGE560_GUI_SMOKE.png"
                        )
                    except Exception as exc:
                        result["screenshot_note"] = str(exc)
            for host in child.winfo_children():
                todo = [host]
                while todo:
                    current = todo.pop(0)
                    todo.extend(current.winfo_children())
                    if isinstance(current, tk.Button) and current.cget("text") == "تأیید":
                        current.invoke()
                        break
    finally:
        root.after(100, root.destroy)


root.after(500, inspect_and_close)
messagebox.showwarning("بررسی مبلغ عملیات مالی", MESSAGE, parent=root)
root.mainloop()
print(json.dumps(result, ensure_ascii=False))
if len(result["dialog_rows"]) != 3 or not result.get("expected_model_rows_ok") or not all(
    item["text_order_ok"] and item["direction_order_ok"]
    and item["positions_right_to_left"] and item["no_added_bidi_controls"]
    for item in result["dialog_rows"]
):
    raise SystemExit(2)
