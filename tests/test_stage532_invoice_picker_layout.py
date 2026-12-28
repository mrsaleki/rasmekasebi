# -*- coding: utf-8 -*-
"""Regression checks: per-line commission controls must not squeeze invoice pickers."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SALES = (ROOT / "src/rasme_kasebi_persian/ui/sales_screen.py").read_text(encoding="utf-8")


class Stage532InvoicePickerLayoutTests(unittest.TestCase):
    def test_commission_fields_are_isolated_from_four_column_picker_grid(self):
        self.assertIn('self.commission_rate_panel.grid(\n                row=6, column=0, columnspan=4, sticky="ew"', SALES)
        self.assertIn('self.commission_rate_panel.grid(\n                row=6, column=0, columnspan=4, sticky="ew"', SALES)
        self.assertIn('owner_rate_group.pack(side="right", anchor="e")', SALES)
        self.assertIn('broker_rate_group.pack(side="right", anchor="e")', SALES)
        self.assertIn('width=24).pack(side="right")', SALES)
        self.assertNotIn(
            'self._field_cell(\n                linebox, "درصد حق‌العمل همین کالا', SALES,
        )
        self.assertNotIn(
            'self._field_cell(\n                linebox, "درصد پورسانت واسطه', SALES,
        )

    def test_product_and_picker_controls_keep_their_original_dedicated_row(self):
        self.assertIn('linebox, "کالا و موجودی انبار", self.product_host, 0, 2, 2', SALES)
        self.assertIn('self.product_combo.pack(side="right", fill="x", expand=True, padx=(2, 0))', SALES)
        self.assertIn('self.product_pick_button.pack(side="left", padx=(4, 0), fill="y")', SALES)
        self.assertIn('linebox, "واحد فروش", self.unit_host, 0, 0, 2', SALES)

    def test_line_rate_entries_remain_bound_to_per_item_variables_and_persian_input(self):
        self.assertIn('entry = self._entry(group, variable, 12)', SALES)
        self.assertIn('"owner_commission_rate_entry", "owner_commission_rate_caption"', SALES)
        self.assertIn('"broker_line_rate_entry", "broker_line_rate_caption"', SALES)
        self.assertGreaterEqual(SALES.count('bind_persian_input(entry, live=False)'), 2)
        self.assertIn('owner_rate_group = build_inline_rate_group(', SALES)
        self.assertIn('broker_rate_group = build_inline_rate_group(', SALES)

    def test_invoice_field_labels_and_controls_are_top_aligned_across_uneven_rows(self):
        self.assertIn('label_widget.grid(row=row, column=label_column, sticky="ne"', SALES)
        self.assertIn('columnspan=max(1, span - 1), sticky="new"', SALES)

    def test_action_rows_remain_below_the_new_rate_panel(self):
        self.assertIn('row=8, column=2, columnspan=2', SALES)
        self.assertIn('row=8, column=0, columnspan=2', SALES)
        self.assertIn('row=9, column=0, columnspan=2', SALES)
        self.assertIn('row=9, column=2, columnspan=2', SALES)


if __name__ == "__main__":
    unittest.main()
