# -*- coding: utf-8 -*-
"""Stage536 regressions for invoice cargo marks and the paired rate row."""
from pathlib import Path
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rasme_shared_core.sales import SalesService, format_allocation_cargo_mark

SALES_UI = (ROOT / "src/rasme_kasebi_persian/ui/sales_screen.py").read_text(encoding="utf-8")


class Stage536CargoMarkDisplayTests(unittest.TestCase):
    def test_purchase_and_consignment_marks_are_both_used(self):
        allocations = [
            {"source_type_snapshot": "امانی", "cargo_mark_snapshot": "زرشک ممتاز", "base_quantity": "2"},
            {"source_type_snapshot": "خرید", "cargo_mark_snapshot": "پسته اکبری", "base_quantity": "3"},
        ]
        display = format_allocation_cargo_mark(allocations, "کیلوگرم")
        self.assertIn("زرشک ممتاز", display)
        self.assertIn("پسته اکبری", display)
        self.assertNotIn("موجودی فروشگاه", display)

    def test_missing_mark_is_explicit_instead_of_a_blank_invoice_cell(self):
        allocations = [{"source_type_snapshot": "خرید", "cargo_mark_snapshot": "", "base_quantity": "1"}]
        display = format_allocation_cargo_mark(allocations, "کیلوگرم")
        self.assertIn("علامت ثبت نشده", display)

    def test_old_allocations_refresh_empty_mark_snapshots_for_both_source_types(self):
        class FakeCatalog:
            def get_unit(self, _unit_id):
                return {"name": "کیلوگرم"}

        for source_type, source_mark in (("امانی", "بارنامه امانی قدیمی"), ("خرید", "علامت خرید قدیمی")):
            with self.subTest(source_type=source_type):
                invoice_id = "invoice-legacy-" + source_type
                invoice_row = {"id": invoice_id, "customer_club_credit_minor": 0, "customer_party_id": "customer"}
                line_row = {
                    "id": "line-legacy-" + source_type, "invoice_id": invoice_id, "line_no": 1,
                    "allocations_json": json.dumps([{
                        "source_id": "source-old-" + source_type, "base_quantity": "4",
                        "source_type_snapshot": source_type, "cargo_mark_snapshot": "",
                    }], ensure_ascii=False),
                    "base_unit_id": "unit-kg", "base_unit_name_snapshot": "کیلوگرم",
                    "cargo_mark_snapshot": "موجودی فروشگاه (۴ کیلوگرم)",
                }

                class SalesConnection:
                    def execute(self, sql, params=()):
                        if "FROM sales_invoices" in sql:
                            return type("Cursor", (), {"fetchone": lambda self: invoice_row})()
                        if "FROM sales_invoice_lines" in sql:
                            return type("Cursor", (), {"fetchall": lambda self: [line_row]})()
                        if "FROM sales_transport_costs" in sql:
                            return type("Cursor", (), {"fetchall": lambda self: []})()
                        if "inventory_sources" in sql:
                            raise AssertionError("inventory sources belong to inventory.sqlite3, not sales.sqlite3")
                        raise AssertionError(sql)

                class InventoryConnection:
                    def execute(self, sql, params=()):
                        if "FROM inventory_sources" in sql:
                            source_row = {"source_type": source_type, "cargo_mark": source_mark,
                                          "source_line_id": "purchase:source-line" if source_type == "خرید" else "source-line"}
                            return type("Cursor", (), {"fetchone": lambda self: source_row})()
                        raise AssertionError(sql)

                service = object.__new__(SalesService)
                service.database = type("DB", (), {"connection": SalesConnection()})()
                service.inventory_service = type("Inventory", (), {
                    "database": type("DB", (), {"connection": InventoryConnection()})(),
                    "purchase_database": None,
                })()
                service.consignment_service = None
                service.catalog_service = FakeCatalog()
                result = service.get_invoice(invoice_id)
                self.assertIn(source_mark, result["lines"][0]["cargo_mark"])
                self.assertIn(source_mark, result["lines"][0]["cargo_mark_snapshot"])

    def test_existing_consignment_allocations_refresh_source_mark_for_ui(self):
        source = (ROOT / "src/rasme_shared_core/sales.py").read_text(encoding="utf-8")
        self.assertIn("SELECT * FROM inventory_sources WHERE id=? AND source_status=", source)
        self.assertIn('allocation["cargo_mark_snapshot"] = resolved_mark or', source)
        self.assertIn('inventory_db = getattr(getattr(self, "inventory_service", None), "database", None)', source)

    def test_invoice_line_entry_and_grid_use_allocation_derived_marks(self):
        self.assertIn('line["cargo_mark"] = format_allocation_cargo_mark(line["allocations"], base_unit_name)',
                      (ROOT / "src/rasme_shared_core/sales.py").read_text(encoding="utf-8"))
        self.assertIn('format_public_cargo_mark_display(format_allocation_cargo_mark(', SALES_UI)


class Stage536PairedCommissionRateLayoutTests(unittest.TestCase):
    def test_owner_and_broker_rates_share_one_row_with_a_reasonable_gap(self):
        self.assertIn('field_row.grid(row=0, column=0, sticky="ew"', SALES_UI)
        self.assertIn('owner_rate_group.pack(side="right", anchor="e")', SALES_UI)
        self.assertIn('broker_rate_group.pack(side="right", anchor="e")', SALES_UI)
        self.assertIn('width=24', SALES_UI)
        self.assertIn('self.owner_commission_rate_cell = field_row', SALES_UI)
        self.assertIn('self.broker_line_rate_cell = field_row', SALES_UI)

    def test_both_rate_controls_keep_equal_compact_width_and_external_percent_sign(self):
        self.assertEqual(SALES_UI.count('entry = self._entry(group, variable, 12)'), 1)
        self.assertIn('caption.pack(side="right", padx=(0, 5))', SALES_UI)
        self.assertIn('suffix.pack(side="right", padx=(4, 3))', SALES_UI)
        self.assertIn('bind_persian_input(entry, live=False)', SALES_UI)


if __name__ == "__main__":
    unittest.main()
