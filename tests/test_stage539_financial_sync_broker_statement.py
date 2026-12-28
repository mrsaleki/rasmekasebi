# -*- coding: utf-8 -*-
"""Stage539 regression tests for proxy-safe GL sync, broker traceability and statements."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from rasme_shared_core.consignments import ConsignmentDatabase, ConsignmentService
from rasme_shared_core.licensing import ModuleGatedServiceProxy
class AllowModuleAccess:
    """Test-only license policy; only public proxy calls would consult it."""
    def require_module(self, *_args, **_kwargs):
        return True

    def require_modules(self, *_args, **_kwargs):
        return True


class Stage539FinancialSyncIntegrationTests(unittest.TestCase):
    def setUp(self):
        # Import the integration fixture locally so unittest discovery does not
        # accidentally collect its pre-existing test cases a second time.
        from test_invoice_removal_valuation_balance import (
            InvoiceRemovalValuationBalanceTests, ACTOR, JALALI_DATE, GREGORIAN_DATE,
        )
        self.fixture = InvoiceRemovalValuationBalanceTests()
        self.fixture.setUp()
        self.t = self.fixture
        self.actor = ACTOR
        self.jalali_date = JALALI_DATE
        self.gregorian_date = GREGORIAN_DATE
        self.policy = AllowModuleAccess()

    def tearDown(self):
        self.t.tearDown()

    def _proxy(self, service, module):
        return ModuleGatedServiceProxy(service, module, self.policy)

    def _make_broker(self, name="واسطه آزمایش"):
        broker = self.t.parties.create_party(self.actor, {
            "party_type": "حقیقی", "roles": ["broker"],
            "display_name": name, "mobile": "09120000999",
        })
        self.t.sales.save_broker_profile(broker["id"], "1", self.actor)
        return broker

    def _make_broker_sale(self, broker, allocations, cargo_mark=""):
        t = self.t
        quantity = "3"
        line = {
            "product_id": t.product["id"], "product_name_snapshot": t.product["name"],
            "base_unit_name_snapshot": "کیلوگرم", "sale_unit_id": t.kg["id"],
            "sale_unit_name_snapshot": "کیلوگرم", "sale_quantity": quantity,
            "base_quantity": quantity, "actual_base_quantity": "",
            "sale_weight_value_snapshot": quantity, "sale_weight_unit_id": t.kg["id"],
            "sale_weight_unit_name_snapshot": "کیلوگرم", "package_id_snapshot": "",
            "package_name_snapshot": "", "package_type_name_snapshot": "",
            "package_content_quantity_snapshot": "", "package_content_unit_name_snapshot": "",
            "package_base_quantity_per_package_snapshot": "", "cargo_mark": cargo_mark,
            "tare_per_package_kg": "", "container_count": "1", "price_basis_mode": "وزن",
            "pricing_quantity": quantity, "pricing_unit_code": "kg",
            "unit_price_minor": 2000, "line_discount_minor": 0, "vat_rate_snapshot": "0",
            "tax_category": "taxable", "output_vat": False, "allocations": allocations,
            "broker_rate_percent": "2",
        }
        payload = {
            "customer_party_id": t.customer["id"], "warehouse_id": t.warehouse["id"],
            "jalali_date": self.jalali_date, "gregorian_date": self.gregorian_date,
            "notes": "آزمون همگام‌سازی Stage539", "lines": [line],
            "transport_costs": [], "document_discount_minor": 0,
            "customer_club_discount_minor": 0, "customer_club_credit_minor": 0,
            "broker_party_id": broker["id"], "broker_rate_percent": "1",
        }
        draft = t.sales.create_draft(payload, self.actor)
        return t.sales.confirm_invoice(draft["id"], self.actor)

    def _account_lines(self, code, party_id=None):
        sql = """SELECT COALESCE(SUM(l.debit_minor),0) debit,
                         COALESCE(SUM(l.credit_minor),0) credit
                  FROM accounting_journal_lines l
                  JOIN chart_of_accounts a ON a.id=l.account_id
                  JOIN accounting_journals j ON j.id=l.journal_id
                  WHERE a.account_code=? AND j.status='posted'"""
        params = [str(code)]
        if party_id is not None:
            sql += " AND l.party_id=?"
            params.append(str(party_id))
        row = self.t.accounting_db.connection.execute(sql, params).fetchone()
        return int(row["debit"] or 0), int(row["credit"] or 0)

    def _sync_through_ui_proxies(self, consignment=None):
        return self.t.accounting.sync_operational_documents(
            sales_service=self._proxy(self.t.sales, "sales"),
            purchase_service=self._proxy(self.t.purchases, "purchases"),
            consignment_service=self._proxy(consignment, "consignment") if consignment else None,
            actor_user_id=self.actor, base_currency="IRT",
        )

    def test_proxy_sync_does_not_raise_database_and_broker_is_trackable_in_shop_and_party(self):
        t = self.t
        t._make_purchase(sync_accounting=False)
        broker = self._make_broker()
        allocations = t.sales.prepare_source_allocations(
            t.product["id"], t.warehouse["id"], "3", [], preferred_source_ids=[],
        )
        invoice = self._make_broker_sale(broker, allocations)

        result = self._sync_through_ui_proxies()
        self.assertEqual(result["sales_invoices"], 1)
        self.assertEqual(result["purchase_invoices"], 1)
        self.assertEqual(result["broker_commission_pending"], 0)

        ledger = t.sales.get_broker_commission_ledger(broker["id"])
        self.assertEqual(len(ledger), 1)
        self.assertEqual(ledger[0]["accounting_status"], "ثبت‌شده")
        commission = int(ledger[0]["commission_amount_minor"])
        self.assertEqual(commission, 120)

        shop_expense_debit, shop_expense_credit = self._account_lines("5320")
        self.assertEqual(shop_expense_debit, commission)
        self.assertEqual(shop_expense_credit, 0)
        broker_debit, broker_credit = self._account_lines("2210", broker["id"])
        self.assertEqual(broker_debit, 0)
        self.assertEqual(broker_credit, commission)

        broker_balances = t.accounting.get_party_balances(broker["id"], "IRT")
        broker_liability = next(row for row in broker_balances if row["account_code"] == "2210")
        self.assertEqual(broker_liability["credit_minor"], commission)

        store_report_rows = [row for row in t.sales.list_store_owned_sales_report_rows()
                             if str(row.get("invoice_id") or "") == str(invoice["id"])]
        self.assertTrue(store_report_rows)
        self.assertEqual(
            sum(int(row.get("invoice_broker_line_commission_minor") or 0) for row in store_report_rows),
            commission,
        )
        self.assertTrue(any("واسطه آزمایش" in str(row.get("invoice_broker_line_name_snapshot") or "")
                            for row in store_report_rows))

        # Re-syncing an already confirmed invoice must not duplicate either journal.
        journals_before = int(t.accounting_db.connection.execute(
            "SELECT COUNT(*) FROM accounting_journals WHERE idempotency_key LIKE '%broker%' OR idempotency_key LIKE 'sales:receivable-invoice:%'"
        ).fetchone()[0])
        self._sync_through_ui_proxies()
        journals_after = int(t.accounting_db.connection.execute(
            "SELECT COUNT(*) FROM accounting_journals WHERE idempotency_key LIKE '%broker%' OR idempotency_key LIKE 'sales:receivable-invoice:%'"
        ).fetchone()[0])
        self.assertEqual(journals_after, journals_before)

    def test_consignment_owner_share_and_broker_payable_both_post_when_services_are_proxied(self):
        t = self.t
        cons_db = ConsignmentDatabase(":memory:")
        cons_db.initialize()
        t.databases.append(cons_db)
        owner = t.parties.create_party(self.actor, {
            "party_type": "حقیقی", "roles": ["cargo_owner"],
            "display_name": "صاحب بار آزمایش", "mobile": "09120000998",
        })
        consignment = ConsignmentService(
            cons_db, t.parties, t.catalogs, t.catalogs.numbering, t.inventory,
        )
        t.sales.consignment_service = consignment
        cons_draft = consignment.create_draft({
            "owner_party_id": owner["id"], "warehouse_id": t.warehouse["id"],
            "jalali_date": self.jalali_date, "waybill_reference_no": "STAGE539-OWNER",
            "lines": [{
                "product_id": t.product["id"], "delivered_quantity": "10",
                "cargo_mark": "بار امانی آزمایش", "commission_mode": "درصد از فروش خالص",
                "commission_value": "5",
            }],
        }, self.actor)
        consignment.confirm(cons_draft["id"], self.actor)
        sources = t.sales.get_sellable_sources(t.product["id"], t.warehouse["id"])
        consignment_source = next(row for row in sources if row.get("source_type") == "امانی")
        allocations = t.sales.prepare_source_allocations(
            t.product["id"], t.warehouse["id"], "3", [],
            preferred_source_ids=[consignment_source["source_id"]],
        )
        broker = self._make_broker()
        invoice = self._make_broker_sale(broker, allocations, cargo_mark="بار امانی آزمایش")

        result = self._sync_through_ui_proxies(consignment=consignment)
        self.assertEqual(result["sales_invoices"], 1)
        owner_balances = t.accounting.get_party_balances(owner["id"], "IRT")
        owner_liability = next(row for row in owner_balances if row["account_code"] == "2200")
        self.assertEqual(int(owner_liability["credit_minor"]), 5700)

        broker_balances = t.accounting.get_party_balances(broker["id"], "IRT")
        broker_liability = next(row for row in broker_balances if row["account_code"] == "2210")
        self.assertEqual(int(broker_liability["credit_minor"]), 120)
        self.assertEqual(self._account_lines("5320")[0], 120)

        owner_entries = [row for row in t.sales.list_owner_commission_entries()
                         if str(row.get("invoice_id") or "") == str(invoice["id"])]
        self.assertEqual(len(owner_entries), 1)
        self.assertEqual(int(owner_entries[0]["net_owner_payable_minor"]), 5700)

    def test_customer_statement_preserves_readable_column_widths_and_horizontal_navigation(self):
        source = (ROOT / "src/rasme_kasebi_persian/ui/party_ledger_screen.py").read_text(encoding="utf-8")
        self.assertIn('wide_statement_table = prefix in ("LedgerStatement", "LedgerDetail")', source)
        self.assertIn('hscroll = ttk.Scrollbar(host, orient="horizontal", command=tree.xview)', source)
        self.assertIn('tree.configure(yscrollcommand=vscroll.set, xscrollcommand=hscroll.set)', source)
        self.assertIn('anchor="e", stretch=False', source)
        self.assertIn('("description", "شرح", 340)', source)
        self.assertIn('("balance", "مانده", 180)', source)
        # Wide statement tables intentionally bypass responsive shrinking/hiding.
        self.assertIn('if wide_statement_table:', source)
        self.assertIn('else:\n            tree.configure(yscrollcommand=vscroll.set)', source)

    def test_confirmed_invoice_failure_message_covers_broker_and_prevents_reconfirming(self):
        source = (ROOT / "src/rasme_kasebi_persian/ui/sales_screen.py").read_text(encoding="utf-8")
        self.assertEqual(source.count("همگام‌سازی دفترکل، سهم صاحب بار یا پورسانت واسطه کامل نشد"), 2)
        self.assertEqual(source.count("فاکتور را دوباره قطعی نکنید"), 2)
        self.assertEqual(source.count("کلید یکتا کنترل می‌شوند تا تکراری ثبت نشوند"), 2)


if __name__ == "__main__":
    unittest.main()
