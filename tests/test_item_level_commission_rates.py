# -*- coding: utf-8 -*-
"""Per-invoice-line owner and broker commission tests for Stage530."""
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rasme_shared_core.sales import SalesDatabase, SalesService, SalesValidationError
from rasme_kasebi_persian.ui.sales_printing import (
    allocate_internal_broker_commission, commission_contract_display,
    broker_invoice_rate_display, build_sales_commission_report_html,
)
from rasme_kasebi_persian.ui.sales_screen import SalesCommissionReportWindow
from rasme_kasebi_persian.ui.financial_transactions_screen import (
    _commission_entry_rate_display, _commission_rate_display_for_invoice_line,
)


class ItemLevelCommissionTests(unittest.TestCase):
    def setUp(self):
        self.db = SalesDatabase(":memory:")
        self.db.initialize()
        # These tests exercise isolated ledger helper methods; domain foreign keys
        # are covered by the existing end-to-end sales/inventory test suite.
        self.db.connection.execute("PRAGMA foreign_keys=OFF")
        self.service = SalesService(self.db, None, None, None, None, None)

    def tearDown(self):
        self.db.close()

    @staticmethod
    def owner_line(line_id, amount, override=""):
        return {
            "id": line_id, "base_quantity": "10", "net_tax_basis_minor": amount,
            "owner_commission_rate_percent": override,
            "product_id": "product-" + line_id, "product_name_snapshot": "کالای " + line_id,
            "base_unit_name_snapshot": "کیلوگرم", "unit_price_minor": 1000,
            "price_basis_mode": "وزن", "sale_weight_unit_name_snapshot": "کیلوگرم",
            "sale_unit_name_snapshot": "کیلوگرم",
        }

    @staticmethod
    def owner_allocation(source_id, contract_rate="7"):
        return {
            "source_id": source_id, "base_quantity": "10", "source_type_snapshot": "امانی",
            "commission_mode": "درصد از فروش خالص", "commission_value": contract_rate,
            "commission_factor_to_base": "1", "commission_unit_name_snapshot": "کیلوگرم",
            "owner_party_id_snapshot": "owner-1", "owner_name_snapshot": "صاحب جنس آزمون",
            "source_document_no_snapshot": "CARGO-1", "consignment_id_snapshot": "consignment-1",
        }

    def test_owner_override_is_per_line_and_does_not_change_contract(self):
        invoice = {"id": "invoice-1", "document_no": "SALE-1", "customer_party_id": "customer-1",
                   "customer_name_snapshot": "مشتری آزمون", "base_currency": "IRT"}
        allocations = [self.owner_allocation("source-a"), self.owner_allocation("source-b"),
                       self.owner_allocation("source-c")]
        lines = [self.owner_line("line-a", 100000, "4"),
                 self.owner_line("line-b", 200000, "3"),
                 self.owner_line("line-c", 100000, "")]
        with self.db.transaction() as conn:
            for line, allocation in zip(lines, allocations):
                self.service._create_commission_entries(conn, invoice, line, [allocation], "tester")
        rows = self.db.connection.execute(
            "SELECT invoice_line_id,commission_mode,commission_value,commission_amount_minor,"
            "contract_commission_mode_snapshot,contract_commission_value_snapshot,invoice_override_rate_percent "
            "FROM sales_commission_entries ORDER BY invoice_line_id"
        ).fetchall()
        actual = {row["invoice_line_id"]: dict(row) for row in rows}
        self.assertEqual(actual["line-a"]["commission_amount_minor"], 4000)
        self.assertEqual(actual["line-b"]["commission_amount_minor"], 6000)
        self.assertEqual(actual["line-c"]["commission_amount_minor"], 7000)
        self.assertEqual(actual["line-a"]["contract_commission_value_snapshot"], "7")
        self.assertEqual(actual["line-b"]["contract_commission_value_snapshot"], "7")
        self.assertEqual(actual["line-a"]["commission_value"], "4")
        self.assertEqual(actual["line-b"]["commission_value"], "3")
        self.assertEqual(actual["line-a"]["invoice_override_rate_percent"], "4")
        self.assertEqual(actual["line-c"]["invoice_override_rate_percent"], "")
        self.assertEqual(allocations[0]["commission_value"], "7")

    def test_owner_override_rejects_store_owned_only_line(self):
        invoice = {"id": "invoice-2", "document_no": "SALE-2", "customer_party_id": "customer-1",
                   "customer_name_snapshot": "مشتری آزمون", "base_currency": "IRT"}
        line = self.owner_line("line-store", 100000, "4")
        with self.db.transaction() as conn:
            with self.assertRaises(SalesValidationError):
                self.service._create_commission_entries(
                    conn, invoice, line, [{"source_id": "purchase-1", "base_quantity": "10",
                                           "source_type_snapshot": "خرید", "commission_mode": "بدون قرارداد"}],
                    "tester")

    def _insert_invoice_for_broker(self, invoice_id):
        self.db.connection.execute(
            """INSERT INTO sales_invoices(
                id,document_no,jalali_date,gregorian_date,customer_party_id,customer_name_snapshot,
                warehouse_id,warehouse_name_snapshot,base_currency,status,created_at,updated_at,
                created_by_user_id,updated_by_user_id,broker_party_id,broker_name_snapshot,broker_rate_percent
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (invoice_id, "SALE-BROKER", "۱۴۰۵/۱۰/۰۶", "2026-12-27", "customer-1", "مشتری آزمون",
             "wh-1", "انبار آزمون", "IRT", "پیش‌نویس", "2026-12-27T00:00:00Z", "2026-12-27T00:00:00Z",
             "tester", "tester", "broker-1", "واسطه آزمون", "1"),
        )

    def test_broker_rate_is_per_line_and_return_reverses_only_returned_line(self):
        invoice_id = "invoice-broker"
        self._insert_invoice_for_broker(invoice_id)
        self.service._queue_broker_accounting_event = lambda *a, **k: ""
        self.service._queue_broker_bale_notice = lambda *a, **k: None
        self.service._queue_broker_notification_bot_notice = lambda *a, **k: None
        lines = [
            {"id": "broker-line-a", "line_no": 1, "net_tax_basis_minor": 100000,
             "broker_rate_percent": "2", "product_name_snapshot": "زرشک"},
            {"id": "broker-line-b", "line_no": 2, "net_tax_basis_minor": 200000,
             "broker_rate_percent": "3", "product_name_snapshot": "پسته"},
        ]
        invoice = {"id": invoice_id, "document_no": "SALE-BROKER", "gregorian_date": "2026-12-27",
                   "jalali_date": "۱۴۰۵/۱۰/۰۶", "broker_party_id": "broker-1",
                   "broker_name_snapshot": "واسطه آزمون", "broker_rate_percent": "1", "base_currency": "IRT"}
        with self.db.transaction() as conn:
            created = self.service._create_broker_accrual(conn, invoice, lines, "tester", "2026-12-27T00:00:00Z")
        self.assertEqual(len(created), 2)
        self.assertEqual([row["rate_percent"] for row in created], ["2", "3"])
        self.assertEqual([row["commission_amount_minor"] for row in created], [2000, 6000])
        invoice_totals = self.db.connection.execute(
            "SELECT broker_commission_minor,broker_commission_detail_version FROM sales_invoices WHERE id=?",
            (invoice_id,),
        ).fetchone()
        self.assertEqual(invoice_totals["broker_commission_minor"], 8000)
        self.assertEqual(invoice_totals["broker_commission_detail_version"], 1)
        with self.db.transaction() as conn:
            adjustments = self.service._adjust_broker_for_return(
                conn, invoice_id, "return-1", "RET-1", 50000, "برگشت بخشی از زرشک", "tester",
                "2026-12-27T00:00:00Z", line_bases={"broker-line-a": 50000},
            )
        self.assertEqual(len(adjustments), 1)
        self.assertEqual(adjustments[0]["reversal_minor"], 1000)
        ledger = self.service.get_broker_commission_ledger("broker-1")
        by_line = {row["invoice_line_id"]: row for row in ledger}
        self.assertEqual(by_line["broker-line-a"]["earned_minor"], 1000)
        self.assertEqual(by_line["broker-line-b"]["earned_minor"], 6000)

    def test_internal_report_allocates_broker_fee_per_invoice_line(self):
        rows = [
            {"invoice_id": "i1", "invoice_line_id": "l1", "broker_commission_detail_version": 1,
             "invoice_broker_line_commission_minor": 4000, "net_allocated_net_sale_minor": 30000},
            {"invoice_id": "i1", "invoice_line_id": "l1", "broker_commission_detail_version": 1,
             "invoice_broker_line_commission_minor": 4000, "net_allocated_net_sale_minor": 70000},
            {"invoice_id": "i1", "invoice_line_id": "l2", "broker_commission_detail_version": 1,
             "invoice_broker_line_commission_minor": 6000, "net_allocated_net_sale_minor": 200000},
        ]
        result = allocate_internal_broker_commission(rows)
        self.assertEqual(sum(r["report_broker_commission_minor"] for r in result), 10000)
        self.assertEqual(sum(r["report_broker_commission_minor"] for r in result[:2]), 4000)
        self.assertEqual(result[2]["report_broker_commission_minor"], 6000)



    def test_financial_history_and_invoice_details_show_per_item_rate_changes(self):
        entry_text = _commission_entry_rate_display({
            "commission_mode": "درصد از فروش خالص", "commission_value": "4",
            "contract_commission_mode_snapshot": "درصد از فروش خالص",
            "contract_commission_value_snapshot": "7", "invoice_override_rate_percent": "4",
        })
        self.assertIn("۷٪", entry_text)
        self.assertIn("۴٪", entry_text)
        owner_text, broker_text = _commission_rate_display_for_invoice_line({
            "owner_commission_rate_percent": "4", "broker_rate_percent": "2",
            "allocations": [{"source_type_snapshot": "امانی", "commission_mode": "درصد از فروش خالص",
                             "commission_value": "7"}],
        }, {"broker_party_id": "broker-1", "broker_rate_percent": "1"})
        self.assertIn("قرارداد ۷٪", owner_text)
        self.assertIn("این فاکتور ۴٪", owner_text)
        self.assertIn("اختصاصی ۲٪", broker_text)
        _owner_blank, broker_default = _commission_rate_display_for_invoice_line({
            "allocations": [{"source_type_snapshot": "امانی", "commission_mode": "درصد از فروش خالص",
                             "commission_value": "7"}],
        }, {"broker_party_id": "broker-1", "broker_rate_percent": "1"})
        self.assertIn("پیش‌فرض ۱٪", broker_default)

    def test_owner_and_internal_report_tables_show_line_specific_rates(self):
        row = {
            "consignment_no_snapshot": "بار-۱", "invoice_no_snapshot": "ف-۱",
            "invoice_jalali_date": "۱۴۰۵/۱۰/۰۶", "product_name_snapshot": "زرشک",
            "base_unit_name_snapshot": "کیلوگرم", "net_sold_base_quantity": "۱۰",
            "net_allocated_net_sale_minor": 100000, "allocated_gross_minor": 100000,
            "discount_and_returns_minor": 0, "net_commission_amount_minor": 4000,
            "currency": "IRT", "broker_name_snapshot": "واسطه محرمانه",
            "broker_party_id": "broker-1", "broker_rate_percent": "2",
            "invoice_broker_line_party_id": "broker-1",
            "invoice_broker_line_name_snapshot": "واسطه محرمانه",
            "invoice_broker_line_rate_percent": "2",
            "commission_mode": "درصد از فروش خالص", "commission_value": "4",
            "contract_commission_mode_snapshot": "درصد از فروش خالص",
            "contract_commission_value_snapshot": "7", "invoice_override_rate_percent": "4",
        }
        owner_values = SalesCommissionReportWindow._owner_commission_values(row)
        store_values = SalesCommissionReportWindow._store_commission_values(row)
        self.assertEqual(len(owner_values), 9)
        self.assertEqual(len(store_values), 11)
        self.assertIn("۷٪", owner_values[4])
        self.assertIn("۴٪", owner_values[4])
        self.assertIn("۷٪", store_values[4])
        self.assertIn("۴٪", store_values[4])
        # The owner-facing row has no broker party/rate/name fields at all.
        self.assertNotIn("واسطه", " ".join(str(value) for value in owner_values))
        report = build_sales_commission_report_html([row], {}, "forest", report_mode="owner")
        self.assertNotIn("واسطه محرمانه", report)
        self.assertIn("قرارداد", report)

    def test_report_displays_contract_and_invoice_rate_and_broker_line_rate(self):
        mode, value = commission_contract_display({
            "commission_mode": "درصد از فروش خالص", "commission_value": "4",
            "contract_commission_mode_snapshot": "درصد از فروش خالص",
            "contract_commission_value_snapshot": "7", "invoice_override_rate_percent": "4",
        })
        self.assertEqual(mode, "درصد از فروش خالص")
        self.assertIn("۷٪", value)
        self.assertIn("۴٪", value)
        self.assertIn("۳٪", broker_invoice_rate_display({
            "invoice_broker_line_party_id": "broker-1", "invoice_broker_line_name_snapshot": "واسطه آزمون",
            "invoice_broker_line_rate_percent": "3", "invoice_broker_rate_percent": "1",
        }))


if __name__ == "__main__":
    unittest.main()
