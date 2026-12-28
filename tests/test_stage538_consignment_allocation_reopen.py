# -*- coding: utf-8 -*-
"""Stage538 regression tests for manual consignment allocation availability."""
from pathlib import Path
from decimal import Decimal
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rasme_kasebi_persian.ui.sales_screen import (
    SalesInvoiceDialog, _manual_consignment_picker_plan,
)


class FakeVar:
    def __init__(self, value=""):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class FakeTree:
    def __init__(self, selected=("0",)):
        self.selected = tuple(selected)
        self.focused = None
        self.seen = None

    def selection(self):
        return self.selected

    def selection_set(self, item):
        self.selected = (str(item),)

    def focus(self, item):
        self.focused = str(item)

    def see(self, item):
        self.seen = str(item)


class ManualPickerPlanTests(unittest.TestCase):
    def test_explicit_click_can_replace_full_line_auto_purchase_with_consignment(self):
        prepared = [{"source_id": "purchase-1", "source_type_snapshot": "خرید", "base_quantity": "10"}]
        qty, seed, preserved = _manual_consignment_picker_plan(prepared, Decimal("10"))
        self.assertEqual(qty, Decimal("10"))
        self.assertEqual(seed, [])
        self.assertEqual(preserved, [])

    def test_existing_consignment_portion_can_be_reselected_without_losing_purchase_portion(self):
        consignment = {"source_id": "consignment-old", "source_type_snapshot": "امانی", "base_quantity": "3"}
        purchase = {"source_id": "purchase-1", "source_type_snapshot": "خرید", "base_quantity": "7"}
        qty, seed, preserved = _manual_consignment_picker_plan([consignment, purchase], Decimal("10"))
        self.assertEqual(qty, Decimal("3"))
        self.assertEqual(seed, [consignment])
        self.assertEqual(preserved, [purchase])

    def test_partial_auto_purchase_only_opens_picker_for_unfilled_remainder(self):
        purchase = {"source_id": "purchase-1", "source_type_snapshot": "خرید", "base_quantity": "4"}
        qty, seed, preserved = _manual_consignment_picker_plan([purchase], Decimal("10"))
        self.assertEqual(qty, Decimal("6"))
        self.assertEqual(seed, [])
        self.assertEqual(preserved, [purchase])


class ManualPickerCallbackTests(unittest.TestCase):
    def test_button_callback_opens_picker_even_when_purchase_stock_covers_entire_line(self):
        dialog = object.__new__(SalesInvoiceDialog)
        dialog.line_tree = FakeTree()
        dialog.lines = [{
            "product_id": "product-1", "product_name_snapshot": "زرشک",
            "base_unit_name_snapshot": "کیلوگرم", "base_quantity": "10",
            "allocations": [], "cargo_mark": "",
        }]
        dialog.customer_var = FakeVar("مشتری")
        dialog.customer_map = {"مشتری": {"id": "customer-1"}}
        dialog.warehouse_var = FakeVar("انبار اصلی")
        dialog.warehouse_map = {"انبار اصلی": {"id": "warehouse-1"}}
        dialog.catalog_service = type("Catalog", (), {
            "get_product": lambda self, _product_id: {"id": "product-1", "name": "زرشک", "base_unit_id": "unit-kg"},
            "get_unit": lambda self, _unit_id: {"name": "کیلوگرم"},
        })()
        purchase = {"source_id": "purchase-1", "source_type_snapshot": "خرید", "base_quantity": "10",
                    "cargo_mark_snapshot": "علامت خرید", "owner_name_snapshot": "تأمین‌کننده"}
        consignment = {"source_id": "consignment-1", "source_type_snapshot": "امانی", "base_quantity": "10",
                       "cargo_mark_snapshot": "علامت امانی", "owner_name_snapshot": "صاحب بار",
                       "commission_mode": "درصد از فروش خالص", "commission_value": "5"}

        class Service:
            def __init__(self):
                self.calls = 0

            def prepare_source_allocations(self, _product_id, _warehouse_id, _quantity, allocations=()):
                self.calls += 1
                if self.calls == 1:
                    return [dict(purchase)]
                return [dict(row) for row in (allocations or ())]

        dialog.service = Service()
        dialog.top = object()
        dialog.font_family = "Vazirmatn"
        dialog.theme_name = "forest"
        dialog.permissions = set()
        dialog.actor_user_id = "test-user"
        dialog.proforma_mode = False
        dialog.preferred_source_ids = {}
        dialog.cargo_mark_var = FakeVar("")
        dialog._refresh_line_tree = lambda: None

        captured = {}

        def fake_ask(_parent, _service, picker_line, *_args, **_kwargs):
            captured["quantity"] = picker_line["base_quantity"]
            captured["seed_allocations"] = list(picker_line.get("allocations") or [])
            return [dict(consignment)]

        with patch("rasme_kasebi_persian.ui.sales_screen.SalesSourceAllocationDialog.ask", side_effect=fake_ask):
            dialog.allocate_selected_line()

        self.assertEqual(captured["quantity"], "10")
        self.assertEqual(captured["seed_allocations"], [])
        self.assertEqual(dialog.lines[0]["allocations"][0]["source_type_snapshot"], "امانی")
        self.assertEqual(dialog.lines[0]["allocations"][0]["source_id"], "consignment-1")
        self.assertEqual(dialog.line_tree.selected, ("0",))

    def test_invoice_line_refresh_selects_the_new_or_edited_row(self):
        source = (ROOT / "src/rasme_kasebi_persian/ui/sales_screen.py").read_text(encoding="utf-8")
        self.assertIn("selected_line_index = len(self.lines) - 1", source)
        self.assertIn('self.line_tree.selection_set(str(selected_line_index))', source)
        self.assertIn('self.line_tree.see(str(selected_line_index))', source)


if __name__ == "__main__":
    unittest.main()
