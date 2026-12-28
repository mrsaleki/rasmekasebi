# -*- coding: utf-8 -*-
"""Stage549 regressions for cargo-mark clarity and single-chain return dispositions.

Uses isolated in-memory databases; no production DB, secrets, or live integrations.
"""
import json
import sys
import unittest
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rasme_shared_core.sales import (
    SalesDatabase, SalesService, format_allocation_cargo_mark, return_stock_state_summary,
)
from rasme_shared_core.inventory import InventoryDatabase, InventoryService
from rasme_kasebi_persian.ui.sales_screen import SalesBatchDocumentDialog


class FakeVar:
    def __init__(self, value=""):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class CargoMarkSeparationTests(unittest.TestCase):
    def test_sale_quantity_and_unit_are_never_appended_to_cargo_mark(self):
        rendered = format_allocation_cargo_mark([{
            "source_id": "source-1",
            "cargo_mark_snapshot": "زرشک ممتاز ۱۴۰۵",
            "base_quantity": "20",
        }], "کیلوگرم")
        self.assertEqual(rendered.replace("\u200f", ""), "زرشک ممتاز ۱۴۰۵")
        self.assertNotIn("20", rendered)
        self.assertNotIn("کیلوگرم", rendered)

    def test_duplicate_source_mark_is_shown_once_and_missing_mark_is_explicit(self):
        rendered = format_allocation_cargo_mark([
            {"cargo_mark_snapshot": "زرشک ممتاز", "base_quantity": "10"},
            {"cargo_mark_snapshot": "زرشک ممتاز", "base_quantity": "10"},
            {"cargo_mark_snapshot": "موجودی فروشگاه (۳ کیلوگرم)", "base_quantity": "3"},
        ], "کیلوگرم")
        self.assertEqual(rendered.replace("\u200f", ""), "زرشک ممتاز؛ علامت ثبت نشده")

    def test_return_disposition_summary_uses_persian_numbers_and_base_unit(self):
        rendered = return_stock_state_summary([
            {"stock_state": "قابل برداشت", "base_quantity": "4"},
            {"stock_state": "ضایعات", "base_quantity": "2"},
            {"stock_state": "قرنطینه", "base_quantity": "1"},
        ], base_unit_name="کیلوگرم")
        self.assertEqual(
            rendered,
            "قابل برداشت: ۴ کیلوگرم؛ قرنطینه: ۱ کیلوگرم؛ ضایعات: ۲ کیلوگرم",
        )


class ReturnDispositionFormTests(unittest.TestCase):
    def test_one_invoice_line_can_be_split_across_all_three_dispositions(self):
        dialog = object.__new__(SalesBatchDocumentDialog)
        line_id = "sales-line-1"
        source_label = "زرشک ممتاز | موجودی ۲۰ کیلوگرم"
        dialog.document_type = "return"
        dialog.available_lines = [{"id": line_id, "product_name_snapshot": "زرشک"}]
        dialog.available_tree = SimpleNamespace(selection=lambda: (line_id,))
        dialog.source_var = FakeVar(source_label)
        dialog.source_by_label = {source_label: {"source_id": "source-1", "base_quantity": "20"}}
        dialog.quantity_var = FakeVar("4")
        dialog.state_var = FakeVar("قابل برداشت")
        dialog.staged = {}
        dialog._parse_base_quantity = lambda value: Decimal(str(value))
        dialog._render_staged_lines = lambda: None
        dialog._refresh_source_choices = lambda _line: None

        dialog._add_line()
        dialog.quantity_var.set("2")
        dialog.state_var.set("ضایعات")
        dialog._add_line()
        dialog.quantity_var.set("1")
        dialog.state_var.set("قرنطینه")
        dialog._add_line()

        staged = dialog.staged[line_id]
        self.assertEqual(staged["returned_base_quantity"], "7")
        self.assertEqual(staged["stock_state"], "ترکیبی")
        self.assertEqual(
            [(item["base_quantity"], item["stock_state"]) for item in staged["allocations"]],
            [("4", "قابل برداشت"), ("2", "ضایعات"), ("1", "قرنطینه")],
        )


class SalesReturnChainIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.db = SalesDatabase(":memory:")
        self.db.initialize()
        self.addCleanup(self.db.close)
        self.service = SalesService(
            self.db, party_service=None,
            catalog_service=SimpleNamespace(get_warehouse=lambda warehouse_id: {
                "id": warehouse_id, "name": "انبار آزمایشی", "is_active": True,
            }),
            inventory_service=SimpleNamespace(),
            numbering_service=SimpleNamespace(next_number=lambda *_a, **_kw: "SR-TEST-0001"),
            financial_setup_service=None,
        )
        self.invoice_id = "invoice-1"
        self.line_id = "line-1"
        self.source_id = "source-1"
        invoice = {
            "id": self.invoice_id,
            "document_no": "SAL-TEST-0001",
            "jalali_date": "۱۴۰۵/۱۰/۰۷",
            "gregorian_date": "2026-12-28",
            "customer_party_id": "customer-1",
            "customer_name_snapshot": "مشتری آزمایشی",
            "warehouse_id": "warehouse-1",
            "warehouse_name_snapshot": "انبار آزمایشی",
            "base_currency": "IRT",
            "status": "پیش‌نویس",
            "gross_minor": 10000,
            "line_discount_minor": 0,
            "document_discount_minor": 0,
            "customer_club_discount_minor": 0,
            "customer_club_credit_minor": 0,
            "freight_minor": 0,
            "vat_amount_minor": 0,
            "output_vat_minor": 0,
            "final_amount_minor": 10000,
            "notes": "",
            "inventory_sync_status": "ثبت‌شده",
            "created_at": "2026-12-28T00:00:00Z",
            "updated_at": "2026-12-28T00:00:00Z",
            "created_by_user_id": "test-user",
            "updated_by_user_id": "test-user",
        }
        with self.db.transaction() as conn:
            conn.execute("""INSERT INTO sales_invoices(
                id,document_no,jalali_date,gregorian_date,customer_party_id,customer_name_snapshot,
                warehouse_id,warehouse_name_snapshot,base_currency,status,gross_minor,final_amount_minor,
                inventory_sync_status,created_at,updated_at,created_by_user_id,updated_by_user_id
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
                invoice["id"], invoice["document_no"], invoice["jalali_date"], invoice["gregorian_date"],
                invoice["customer_party_id"], invoice["customer_name_snapshot"], invoice["warehouse_id"],
                invoice["warehouse_name_snapshot"], invoice["base_currency"], invoice["status"],
                invoice["gross_minor"], invoice["final_amount_minor"], invoice["inventory_sync_status"],
                invoice["created_at"], invoice["updated_at"], invoice["created_by_user_id"],
                invoice["updated_by_user_id"],
            ))
            conn.execute("""INSERT INTO sales_invoice_lines(
                id,invoice_id,line_no,product_id,product_name_snapshot,sale_unit_id,sale_unit_name_snapshot,
                sale_quantity,base_unit_id,base_unit_name_snapshot,base_quantity,cargo_mark,unit_price_minor,
                gross_minor,net_tax_basis_minor,allocations_json
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
                self.line_id, self.invoice_id, 1, "product-1", "زرشک", "kg", "کیلوگرم", "10",
                "kg", "کیلوگرم", "10", "زرشک ممتاز", 1000, 10000, 10000,
                json.dumps([{
                    "source_id": self.source_id, "base_quantity": "10", "source_type_snapshot": "امانی",
                    "source_document_no_snapshot": "CON-001", "owner_party_id_snapshot": "owner-1",
                    "owner_name_snapshot": "صاحب بار آزمایشی", "cargo_mark_snapshot": "زرشک ممتاز",
                }], ensure_ascii=False),
            ))
            conn.execute("UPDATE sales_invoices SET status='تأییدشده' WHERE id=?", (self.invoice_id,))
            conn.execute("""INSERT INTO sales_commission_entries(
                id,invoice_id,invoice_no_snapshot,invoice_line_id,source_id,source_type_snapshot,
                source_document_no_snapshot,consignment_id_snapshot,owner_party_id,owner_name_snapshot,
                customer_party_id,customer_name_snapshot,product_id,product_name_snapshot,cargo_mark_snapshot,
                sold_base_quantity,base_unit_name_snapshot,commission_quantity,commission_unit_name_snapshot,
                allocated_net_sale_minor,unit_price_minor,price_basis_mode,pricing_unit_name_snapshot,
                net_sale_per_base_unit,commission_mode,commission_value,commission_amount_minor,
                owner_payable_minor,shop_margin_minor,currency,created_at,actor_user_id
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
                "commission-1", self.invoice_id, "SAL-TEST-0001", self.line_id, self.source_id, "امانی",
                "CON-001", "consignment-1", "owner-1", "صاحب بار آزمایشی", "customer-1", "مشتری آزمایشی",
                "product-1", "زرشک", "زرشک ممتاز", "10", "کیلوگرم", "10", "کیلوگرم", 10000,
                1000, "وزن", "کیلوگرم", "1000", "درصد", "10", 1000, 800, 200, "IRT",
                "2026-12-28T00:00:00Z", "test-user",
            ))

        invoice["status"] = "تأییدشده"
        self.invoice = dict(invoice)
        self.invoice["lines"] = [{
            "id": self.line_id, "invoice_id": self.invoice_id, "line_no": 1,
            "product_id": "product-1", "product_name_snapshot": "زرشک",
            "sale_unit_id": "kg", "sale_unit_name_snapshot": "کیلوگرم", "sale_quantity": "10",
            "base_unit_id": "kg", "base_unit_name_snapshot": "کیلوگرم", "base_quantity": "10",
            "gross_minor": 10000, "net_tax_basis_minor": 10000, "vat_amount_minor": 0,
            "tax_category": "taxable", "cargo_mark": "زرشک ممتاز",
            "allocations": [{
                "source_id": self.source_id, "base_quantity": "10", "source_type_snapshot": "امانی",
                "source_document_no_snapshot": "CON-001", "owner_party_id_snapshot": "owner-1",
                "owner_name_snapshot": "صاحب بار آزمایشی", "cargo_mark_snapshot": "زرشک ممتاز",
            }],
        }]
        # Isolate document orchestration from external inventory/accounting workers;
        # the persistent outbox remains real and is what the test validates.
        self.service.get_invoice = lambda invoice_id: self.invoice if str(invoice_id) == self.invoice_id else None
        self.service.has_confirmed_delivery_note = lambda _invoice_id: True
        self.service.sync_pending_inventory = lambda **_kwargs: {"processed": 0, "failed": []}
        self.service.sync_broker_accounting_outbox = lambda *_args, **_kwargs: None
        self.service._return_credit_scales = lambda _invoice: {self.line_id: Decimal("1")}
        self.service._returned_line_totals = lambda _line_id: (Decimal("0"), 0, 0, {})
        self.service._delivered_line_totals = lambda _line_id, _allocs: (
            Decimal("10"), {self.source_id: Decimal("10")}, True,
        )
        self.service._adjust_broker_for_return = lambda *_args, **_kwargs: None
        self.service._audit = lambda *_args, **_kwargs: None

    def test_mixed_dispositions_are_one_return_document_and_one_owner_reversal(self):
        returned = self.service.create_return(self.invoice_id, {
            "reason": "ضایعات و برگشت آزمایشی",
            "lines": [{
                "sales_line_id": self.line_id,
                "returned_base_quantity": "7",
                "stock_state": "ترکیبی",
                "allocations": [
                    {"source_id": self.source_id, "base_quantity": "4", "stock_state": "قابل برداشت"},
                    {"source_id": self.source_id, "base_quantity": "2", "stock_state": "ضایعات"},
                    {"source_id": self.source_id, "base_quantity": "1", "stock_state": "قرنطینه"},
                ],
            }],
        }, "test-user")

        self.assertEqual(returned["customer_credit_minor"], 7000)
        self.assertEqual(len(returned["lines"]), 1)
        line = returned["lines"][0]
        self.assertEqual(line["stock_state"], "ترکیبی")
        self.assertEqual(line["returned_base_quantity"], "7")
        self.assertIn("قابل برداشت: ۴ کیلوگرم", line["disposition_summary"])
        self.assertIn("قرنطینه: ۱ کیلوگرم", line["disposition_summary"])
        self.assertIn("ضایعات: ۲ کیلوگرم", line["disposition_summary"])

        outbox = self.db.connection.execute(
            "SELECT payload_json FROM sales_return_outbox WHERE reference_id=? ORDER BY rowid",
            (returned["id"],),
        ).fetchall()
        payloads = [json.loads(row["payload_json"]) for row in outbox]
        self.assertEqual([item["stock_state"] for item in payloads], ["قابل برداشت", "ضایعات", "قرنطینه"])
        self.assertEqual([item["base_quantity"] for item in payloads], ["4", "2", "1"])

        adjustments = self.db.connection.execute(
            "SELECT * FROM sales_return_commission_adjustments WHERE return_id=?",
            (returned["id"],),
        ).fetchall()
        self.assertEqual(len(adjustments), 1)
        self.assertEqual(adjustments[0]["source_id"], self.source_id)
        self.assertEqual(adjustments[0]["returned_base_quantity"], "7")
        self.assertEqual(adjustments[0]["net_credit_minor"], 7000)
        self.assertEqual(adjustments[0]["commission_reversal_minor"], -700)
        self.assertEqual(adjustments[0]["owner_payable_reversal_minor"], -560)
        self.assertEqual(adjustments[0]["shop_margin_reversal_minor"], -140)

        owner_rows = self.service.list_owner_commission_entries(owner_party_id="owner-1")
        owner_row = next(row for row in owner_rows if row.get("source_id") == self.source_id)
        self.assertIn("قابل برداشت: ۴ کیلوگرم", owner_row["returned_disposition_summary"])
        self.assertIn("قرنطینه: ۱ کیلوگرم", owner_row["returned_disposition_summary"])
        self.assertIn("ضایعات: ۲ کیلوگرم", owner_row["returned_disposition_summary"])


class InventoryWasteReclassificationTests(unittest.TestCase):
    def setUp(self):
        self.db = InventoryDatabase(":memory:")
        self.db.initialize()
        self.addCleanup(self.db.close)
        self.inventory = InventoryService(self.db)

    def test_store_owned_waste_return_reclassifies_value_once(self):
        source_id = self.inventory.register_purchase_source(
            "purchase-1", "PUR-1", {
                "id": "purchase-line-1", "product_id": "product-1", "product_name": "زرشک",
                "base_unit_id": "kg", "base_unit_name": "کیلوگرم", "base_quantity": "10",
                "net_tax_basis_minor": 10000, "capitalized_freight_minor": 0,
            }, "supplier-1", "تأمین‌کننده", "warehouse-1", "انبار آزمایشی", "test-user",
            purchase_date="2026-12-28",
        )
        self.inventory.issue_sale_quantity(
            source_id, "warehouse-1", "انبار آزمایشی", "5", "SAL-1", "sales-line-1",
            "customer-1", "مشتری", "test-user", idempotency_key="sale-event-1",
        )
        result = self.inventory.return_sale_quantity(
            source_id, "warehouse-1", "انبار آزمایشی", "2", "RET-1", "SAL-1", "sales-line-1",
            "customer-1", "مشتری", "test-user", stock_state="ضایعات", reason="کالای برگشتی آسیب دیده",
            idempotency_key="return-event-waste-1",
        )
        self.assertEqual(result["stock_state"], "ضایعات")
        valuation = self.db.connection.execute(
            "SELECT event_type,quantity_delta,value_delta_minor,event_key FROM inventory_valuation_ledger "
            "WHERE event_key LIKE 'sales-return-waste:return-event-waste-1%' ORDER BY event_key"
        ).fetchall()
        self.assertTrue(valuation)
        self.assertTrue(all(row["event_type"] == "ضایعات برگشت فروش" for row in valuation))
        self.assertEqual(sum(Decimal(str(row["quantity_delta"])) for row in valuation), Decimal("-2"))
        self.assertEqual(sum(int(row["value_delta_minor"] or 0) for row in valuation), -2000)
        duplicate = self.inventory.return_sale_quantity(
            source_id, "warehouse-1", "انبار آزمایشی", "2", "RET-1", "SAL-1", "sales-line-1",
            "customer-1", "مشتری", "test-user", stock_state="ضایعات", reason="کالای برگشتی آسیب دیده",
            idempotency_key="return-event-waste-1",
        )
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual(self.db.connection.execute(
            "SELECT COUNT(*) FROM inventory_valuation_ledger WHERE event_type='ضایعات برگشت فروش'"
        ).fetchone()[0], len(valuation))


if __name__ == "__main__":
    unittest.main()
