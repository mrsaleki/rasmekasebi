# -*- coding: utf-8 -*-
"""Stage533 contract: each per-line rate entry matches the broker field width."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SALES = (ROOT / "src/rasme_kasebi_persian/ui/sales_screen.py").read_text(encoding="utf-8")


class Stage533CommissionInlineLayoutTests(unittest.TestCase):
    def test_both_rate_controls_reference_the_actual_broker_entry_width(self):
        self.assertIn('reference_width = int(self.broker_entry.winfo_width())', SALES)
        self.assertIn('target_width = min(max(120, reference_width), available)', SALES)
        self.assertIn('self.broker_entry.bind("<Configure>", sync_rate_entry_width, add="+")', SALES)
        self.assertIn('self.top.after_idle(sync_rate_entry_width)', SALES)

    def test_caption_is_on_right_and_entry_sits_immediately_to_its_left(self):
        self.assertIn('caption.place(relx=1.0, rely=0.5, anchor="e")', SALES)
        self.assertIn('x=-(caption_width + 8), rely=0.5', SALES)
        self.assertIn('"حق‌العمل (%)"', SALES)
        self.assertIn('"واسطه‌گر (%)"', SALES)

    def test_fields_use_same_tk_width_contract_as_broker_selector(self):
        self.assertIn('self._picker_field(\n                broker_box, self.broker_var, self._choose_broker, button_text="جست‌وجوی واسطه", width=42', SALES)
        self.assertIn('entry = self._entry(field_row, variable, 42)', SALES)

    def test_persian_input_binding_and_proforma_safety_are_preserved(self):
        self.assertIn('bind_persian_input(entry, live=False)', SALES)
        self.assertIn('if not self.proforma_mode:', SALES)
        self.assertIn('self.owner_commission_rate_entry = None', SALES)
        self.assertIn('self.broker_line_rate_entry = None', SALES)


if __name__ == "__main__":
    unittest.main()
