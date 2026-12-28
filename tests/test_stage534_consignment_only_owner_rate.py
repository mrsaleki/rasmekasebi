# -*- coding: utf-8 -*-
"""Stage534 contract tests: owner rate applies only to consignment-origin rows."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SALES = (ROOT / "src/rasme_kasebi_persian/ui/sales_screen.py").read_text(encoding="utf-8")


class Stage534ConsignmentOnlyOwnerRateTests(unittest.TestCase):
    def test_selected_stock_source_type_is_remembered(self):
        self.assertIn('self.preferred_source_types[product_id] = str((chosen.get("source") or {}).get("source_type") or "")', SALES)

    def test_owner_rate_control_disables_for_purchased_source(self):
        self.assertIn('self._set_owner_commission_enabled(source_type == "امانی", clear_when_disabled=True)', SALES)
        self.assertIn('entry.configure(state=state)', SALES)

    def test_broker_rate_control_is_not_disabled_by_owner_rate_toggle(self):
        helper = SALES.split('def _set_owner_commission_enabled', 1)[1].split('def _filter_unit_values', 1)[0]
        self.assertNotIn('broker_line_rate_entry', helper)
        self.assertNotIn('broker_line_rate_var.set', helper)

    def test_purchased_only_allocations_clear_owner_rate(self):
        self.assertIn('if allocation_types and "امانی" not in allocation_types:', SALES)
        self.assertIn('line["owner_commission_rate_percent"] = ""', SALES)

    def test_editing_existing_line_restores_correct_control_state(self):
        self.assertIn('self._set_owner_commission_enabled("امانی" in line_source_types', SALES)


if __name__ == "__main__":
    unittest.main()
