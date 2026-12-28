# -*- coding: utf-8 -*-
"""Stage537 regressions for cargo mark preview and independent source databases."""
from pathlib import Path
from types import SimpleNamespace
import json
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rasme_shared_core.sales import (
    SalesService, format_allocation_cargo_mark, format_invoice_cargo_mark_preview,
)
from rasme_kasebi_persian.ui.sales_screen import SalesInvoiceDialog, SalesWarehouseStockPickerDialog


class FakeVar:
    def __init__(self, value=""):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class CargoMarkLegacyLabelTests(unittest.TestCase):
    def test_generic_shop_inventory_snapshot_is_never_hidden_as_blank(self):
        allocations = [{
            "source_type_snapshot": "خرید",
            "cargo_mark_snapshot": "موجودی فروشگاه (۴ کیلوگرم)",
            "base_quantity": "4",
        }]
        display = format_allocation_cargo_mark(allocations, "کیلوگرم")
        self.assertIn("علامت ثبت نشده", display)
        self.assertNotEqual(display.strip(), "—")

    def test_preview_has_an_explicit_status_for_empty_or_generic_source_marks(self):
        for value in ("", "موجودی فروشگاه", "ملکی", "موجودی فروشگاه (۲ کیلوگرم)"):
            with self.subTest(value=value):
                self.assertEqual(format_invoice_cargo_mark_preview(value), "علامت ثبت نشده")
        self.assertIn("زرشک ممتاز", format_invoice_cargo_mark_preview("زرشک ممتاز"))


class IndependentDatabaseRecoveryTests(unittest.TestCase):
    def _service_with_source_documents(self, source_type, source_mark):
        invoice_id = "invoice-legacy-" + source_type
        invoice_row = {
            "id": invoice_id, "customer_club_credit_minor": 0,
            "customer_party_id": "customer", "base_currency": "IRT",
        }
        line_row = {
            "id": "line-legacy-" + source_type, "invoice_id": invoice_id, "line_no": 1,
            "allocations_json": json.dumps([{
                "source_id": "source-old-" + source_type,
                "source_line_id_snapshot": "purchase:source-line" if source_type == "خرید" else "source-line",
                "base_quantity": "4", "source_type_snapshot": source_type,
                "cargo_mark_snapshot": "موجودی فروشگاه (۴ کیلوگرم)",
            }], ensure_ascii=False),
            "base_unit_id": "unit-kg", "base_unit_name_snapshot": "کیلوگرم",
            "cargo_mark_snapshot": "موجودی فروشگاه (۴ کیلوگرم)",
        }

        class SalesConnection:
            def execute(self, sql, params=()):
                if "FROM sales_invoices" in sql:
                    return SimpleNamespace(fetchone=lambda: invoice_row)
                if "FROM sales_invoice_lines" in sql:
                    return SimpleNamespace(fetchall=lambda: [line_row])
                if "FROM sales_transport_costs" in sql:
                    return SimpleNamespace(fetchall=lambda: [])
                # Critical regression guard: sales.sqlite3 must not be queried
                # for inventory_sources, which live in inventory.sqlite3.
                if "inventory_sources" in sql:
                    raise AssertionError("inventory_sources was queried through sales.sqlite3")
                raise AssertionError(sql)

        class InventoryConnection:
            def execute(self, sql, params=()):
                if "FROM inventory_sources" in sql:
                    source_row = {
                        "source_type": source_type, "cargo_mark": "",
                        "source_line_id": "purchase:source-line" if source_type == "خرید" else "source-line",
                    }
                    return SimpleNamespace(fetchone=lambda: source_row)
                raise AssertionError(sql)

        class SourceDocumentConnection:
            def execute(self, sql, params=()):
                expected_table = "purchase_invoice_lines" if source_type == "خرید" else "consignment_lines"
                if expected_table in sql:
                    return SimpleNamespace(fetchone=lambda: {"cargo_mark": source_mark})
                raise AssertionError(sql)

        inventory_database = SimpleNamespace(connection=InventoryConnection())
        inventory_service = SimpleNamespace(
            database=inventory_database,
            purchase_database=(SimpleNamespace(connection=SourceDocumentConnection()) if source_type == "خرید" else None),
        )
        consignment_service = (
            SimpleNamespace(database=SimpleNamespace(connection=SourceDocumentConnection()))
            if source_type == "امانی" else None
        )
        service = object.__new__(SalesService)
        service.database = SimpleNamespace(connection=SalesConnection())
        service.inventory_service = inventory_service
        service.consignment_service = consignment_service
        service.catalog_service = SimpleNamespace(get_unit=lambda _unit: {"name": "کیلوگرم"})
        return service, invoice_id

    def test_old_purchase_mark_is_recovered_from_purchase_database(self):
        service, invoice_id = self._service_with_source_documents("خرید", "علامت خرید ثبت‌شده")
        result = service.get_invoice(invoice_id)
        self.assertIn("علامت خرید ثبت‌شده", result["lines"][0]["cargo_mark"])

    def test_old_consignment_mark_is_recovered_from_consignment_database(self):
        service, invoice_id = self._service_with_source_documents("امانی", "علامت محموله امانی")
        result = service.get_invoice(invoice_id)
        self.assertIn("علامت محموله امانی", result["lines"][0]["cargo_mark"])


class StockPickerPreviewTests(unittest.TestCase):
    def test_selecting_a_stock_source_populates_readonly_mark_preview(self):
        dialog = object.__new__(SalesInvoiceDialog)
        dialog.warehouse_map = {"انبار اصلی": {"id": "warehouse-1"}}
        dialog.warehouse_var = FakeVar("انبار اصلی")
        dialog.top = object()
        dialog.service = object()
        dialog.catalog_service = object()
        dialog.font_family = "Vazirmatn"
        dialog.theme_name = "forest"
        product = {"id": "product-1", "name": "زرشک", "units": []}
        selected = {
            "product": product, "source_id": "source-1",
            "source": {"source_type": "امانی", "cargo_mark": "زرشک ممتاز"},
            "display_label": "زرشک | محموله ۱ | علامت: زرشک ممتاز",
        }
        dialog.products = []
        dialog.product_map = {}
        dialog.product_labels = []
        dialog.preferred_source_ids = {}
        dialog.preferred_source_types = {}
        dialog.product_var = FakeVar("")
        dialog.cargo_mark_var = FakeVar("")
        dialog._on_product_changed = lambda: dialog.cargo_mark_var.set("")

        with patch(
            "rasme_kasebi_persian.ui.sales_screen.SalesWarehouseStockPickerDialog.ask",
            return_value=selected,
        ):
            dialog._choose_product()

        self.assertIn("زرشک ممتاز", dialog.cargo_mark_var.get())
        self.assertEqual(dialog.preferred_source_ids["product-1"], ["source-1"])

    def test_readonly_entry_uses_visible_input_style_not_disabled_style(self):
        source = (ROOT / "src/rasme_kasebi_persian/ui/sales_screen.py").read_text(encoding="utf-8")
        self.assertIn('"SalesCargoMarkReadonly.TEntry"', source)
        self.assertIn('fieldbackground=self.colors["input"]', source)
        self.assertIn('foreground=self.colors["text"]', source)
        self.assertIn('style="SalesCargoMarkReadonly.TEntry", state="readonly"', source)
        self.assertIn('self.line_tree.bind("<<TreeviewSelect>>", self._show_selected_line_cargo_mark', source)


class StockPickerSourceEnrichmentTests(unittest.TestCase):
    def _collect_with_original_source_document(self, source_type, mark):
        product_id = "product-" + ("purchase" if source_type == "خرید" else "consignment")
        source_line_id = "purchase:purchase-line" if source_type == "خرید" else "consignment-line"
        raw_source = {
            "id": "source-1", "product_id": product_id, "source_type": source_type,
            "source_line_id": source_line_id, "cargo_mark": "", "stock_state": "قابل برداشت",
            "balance": "12",
        }
        expected_table = "purchase_invoice_lines" if source_type == "خرید" else "consignment_lines"

        class SourceDocumentConnection:
            def execute(self, sql, params=()):
                if expected_table not in sql:
                    raise AssertionError("Unexpected source document table: " + sql)
                self.asserted_params = params
                return SimpleNamespace(fetchone=lambda: {"cargo_mark": mark})

        source_document_connection = SourceDocumentConnection()
        inventory = SimpleNamespace(
            list_balances=lambda **_kwargs: [dict(raw_source)],
            database=SimpleNamespace(connection=object()),
            purchase_database=(SimpleNamespace(connection=source_document_connection)
                               if source_type == "خرید" else None),
        )
        service = object.__new__(SalesService)
        service.inventory_service = inventory
        service.consignment_service = (
            SimpleNamespace(database=SimpleNamespace(connection=source_document_connection))
            if source_type == "امانی" else None
        )
        catalog = SimpleNamespace(list_products=lambda **_kwargs: [{"id": product_id, "name": "کالای آزمایشی"}])

        _, _, sources = SalesWarehouseStockPickerDialog.collect_sellable_choices(
            service, catalog, "warehouse-1",
        )
        self.assertEqual(raw_source["cargo_mark"], "")  # The source record itself was not mutated.
        self.assertEqual(sources[0]["cargo_mark"], mark)

    def test_picker_resolves_historical_purchase_mark_before_returning_source(self):
        self._collect_with_original_source_document("خرید", "علامت خرید قدیمی")

    def test_picker_resolves_historical_consignment_mark_before_returning_source(self):
        self._collect_with_original_source_document("امانی", "علامت بار امانی قدیمی")


if __name__ == "__main__":
    unittest.main()
