# -*- coding: utf-8 -*-
"""Integration checks for unpaid invoice removal across separate domain databases.

Uses fresh in-memory SQLite databases and the same service wiring as the desktop app.
No customer data, real messaging token, or network endpoint is used.
"""
import unittest
from datetime import date

from rasme_kasebi_persian.core.jalali import gregorian_to_jalali
from rasme_shared_core.accounting import AccountingDatabase, AccountingService
from rasme_shared_core.catalogs import CatalogDatabase, CatalogService
from rasme_shared_core.financial_setup import FinancialSetupDatabase, FinancialSetupService
from rasme_shared_core.inventory import InventoryDatabase, InventoryService
from rasme_shared_core.parties import PartyDatabase, PartyService
from rasme_shared_core.purchases import PurchaseDatabase, PurchaseService
from rasme_shared_core.sales import SalesDatabase, SalesService


ACTOR = "invoice-removal-integration-test"
GREGORIAN_DATE = "2026-12-24"
_JY, _JM, _JD = gregorian_to_jalali(date.fromisoformat(GREGORIAN_DATE))
JALALI_DATE = "{:04d}/{:02d}/{:02d}".format(_JY, _JM, _JD)


class InvoiceRemovalValuationBalanceTests(unittest.TestCase):
    def setUp(self):
        self.databases = []

        def create_db(database_class):
            db = database_class(":memory:")
            self.databases.append(db)
            db.initialize()
            return db

        self.finance_db = create_db(FinancialSetupDatabase)
        self.finance = FinancialSetupService(self.finance_db)
        self.parties_db = create_db(PartyDatabase)
        self.parties = PartyService(self.parties_db)
        self.catalogs_db = create_db(CatalogDatabase)
        self.catalogs = CatalogService(self.catalogs_db)
        self.inventory_db = create_db(InventoryDatabase)
        self.inventory = InventoryService(self.inventory_db)
        self.purchases_db = create_db(PurchaseDatabase)
        self.purchases = PurchaseService(
            self.purchases_db, self.parties, self.catalogs, self.inventory,
            self.catalogs.numbering, self.finance,
        )
        self.sales_db = create_db(SalesDatabase)
        self.sales = SalesService(
            self.sales_db, self.parties, self.catalogs, self.inventory,
            self.catalogs.numbering, self.finance,
        )
        self.accounting_db = create_db(AccountingDatabase)
        self.accounting = AccountingService(
            self.accounting_db, party_service=self.parties,
            financial_setup_service=self.finance,
        )
        self.purchases.accounting_service = self.accounting
        self.sales.accounting_service = self.accounting
        self.accounting.inventory_valuation_service = self.inventory
        self.finance.save_configuration("IRT", [], ACTOR)
        self.accounting.sync_financial_setup_accounts(
            self.finance.get_accounts(active_only=True), ACTOR,
        )

        self.supplier = self.parties.create_party(ACTOR, {
            "party_type": "حقیقی", "roles": ["supplier"],
            "display_name": "تأمین‌کننده آزمون حذف", "mobile": "09120000101",
        })
        self.customer = self.parties.create_party(ACTOR, {
            "party_type": "حقیقی", "roles": ["customer"],
            "display_name": "مشتری آزمون حذف", "mobile": "09120000102",
        })
        self.kg = {u["name"]: u for u in self.catalogs.list_units()}["کیلوگرم"]
        self.product = self.catalogs.create_product({
            "name": "کالای آزمون حذف فاکتور", "category_id": None,
            "base_unit_id": self.kg["id"],
            "units": [{"unit_id": self.kg["id"], "is_sales_unit": True,
                       "is_purchase_unit": True, "conversion_mode": "ثابت",
                       "factor_to_base": "1"}],
            "packages": [],
        }, ACTOR)
        self.warehouse = self.catalogs.create_warehouse(
            {"name": "انبار آزمون حذف", "address": "آزمایشی"}, ACTOR,
        )

    def tearDown(self):
        for db in reversed(self.databases):
            try:
                db.close()
            except Exception:
                pass

    def _account_balance(self, code):
        row = self.accounting_db.connection.execute(
            """SELECT COALESCE(SUM(l.debit_minor),0)-COALESCE(SUM(l.credit_minor),0) AS balance
               FROM accounting_journal_lines l
               JOIN chart_of_accounts a ON a.id=l.account_id
               JOIN accounting_journals j ON j.id=l.journal_id
               WHERE a.account_code=? AND j.status='posted'""", (str(code),),
        ).fetchone()
        return int(row["balance"] or 0)

    def _physical_quantity(self):
        row = self.inventory_db.connection.execute(
            """SELECT decimal_sum(quantity_delta) AS quantity
               FROM inventory_ledger WHERE stock_state='قابل برداشت'"""
        ).fetchone()
        return str(row["quantity"] or "0")

    def _make_purchase(self, quantity="10", unit_price_minor=1000, sync_accounting=True):
        line = {
            "product_id": self.product["id"], "purchase_unit_id": self.kg["id"],
            "purchase_quantity": quantity, "price_basis_mode": "وزن",
            "purchase_weight_value_snapshot": quantity,
            "purchase_weight_unit_id": self.kg["id"],
            "unit_price_minor": unit_price_minor, "line_discount_minor": 0,
            "base_quantity": quantity,
        }
        payload = {
            "supplier_party_id": self.supplier["id"], "warehouse_id": self.warehouse["id"],
            "jalali_date": JALALI_DATE, "gregorian_date": GREGORIAN_DATE,
            "notes": "آزمون حذف فاکتور خرید", "lines": [line],
            "transport_costs": [], "freight_minor": 0, "document_discount_minor": 0,
        }
        invoice = self.purchases.create_draft(payload, ACTOR)
        self.purchases.confirm_invoice(invoice["id"], ACTOR)
        self.purchases.sync_pending_inventory(ACTOR)
        if sync_accounting:
            self.accounting.sync_operational_documents(
                self.sales, self.purchases, ACTOR, base_currency="IRT",
            )
        return self.purchases.get_invoice(invoice["id"])

    def _make_sale(self, quantity="3", unit_price_minor=2000, sync_accounting=True):
        allocations = self.sales.prepare_source_allocations(
            self.product["id"], self.warehouse["id"], quantity, [], preferred_source_ids=[],
        )
        line = {
            "product_id": self.product["id"], "product_name_snapshot": self.product["name"],
            "base_unit_name_snapshot": "کیلوگرم", "sale_unit_id": self.kg["id"],
            "sale_unit_name_snapshot": "کیلوگرم", "sale_quantity": quantity,
            "base_quantity": quantity, "actual_base_quantity": "",
            "sale_weight_value_snapshot": quantity, "sale_weight_unit_id": self.kg["id"],
            "sale_weight_unit_name_snapshot": "کیلوگرم", "package_id_snapshot": "",
            "package_name_snapshot": "", "package_type_name_snapshot": "",
            "package_content_quantity_snapshot": "", "package_content_unit_name_snapshot": "",
            "package_base_quantity_per_package_snapshot": "", "cargo_mark": "",
            "tare_per_package_kg": "", "container_count": "1", "price_basis_mode": "وزن",
            "pricing_quantity": quantity, "pricing_unit_code": "kg",
            "unit_price_minor": unit_price_minor, "line_discount_minor": 0,
            "vat_rate_snapshot": "0", "tax_category": "taxable", "output_vat": False,
            "allocations": allocations,
        }
        payload = {
            "customer_party_id": self.customer["id"], "warehouse_id": self.warehouse["id"],
            "jalali_date": JALALI_DATE, "gregorian_date": GREGORIAN_DATE,
            "notes": "آزمون حذف فاکتور فروش", "lines": [line],
            "transport_costs": [], "document_discount_minor": 0,
            "customer_club_discount_minor": 0, "customer_club_credit_minor": 0,
            "broker_party_id": "", "broker_rate_percent": "",
        }
        invoice = self.sales.create_draft(payload, ACTOR)
        self.sales.confirm_invoice(invoice["id"], ACTOR)
        self.sales.sync_pending_inventory(ACTOR)
        if sync_accounting:
            self.accounting.sync_operational_documents(
                self.sales, self.purchases, ACTOR, base_currency="IRT",
            )
        return self.sales.get_invoice(invoice["id"])

    def test_deleting_unpaid_confirmed_purchase_reverses_inventory_valuation_once(self):
        purchase = self._make_purchase()
        self.assertEqual(self._physical_quantity(), "10")
        self.assertEqual(self._account_balance("1141"), 10000)
        self.assertEqual(self._account_balance("1160"), 0)

        deleted = self.purchases.delete_unpaid_invoice(
            purchase["id"], ACTOR, reason="آزمون حذف خرید پرداخت‌نشده",
        )
        self.assertTrue(deleted.get("is_deleted"))

        # The delete operation itself must leave stock and GL aligned; the normal
        # document sync below is only a retry/idempotency check.
        self.assertEqual(self._physical_quantity(), "0")
        self.assertEqual(self._account_balance("1141"), 0)
        self.assertEqual(self._account_balance("1160"), 0)
        self.assertEqual(self._account_balance("2100"), 0)
        self.assertEqual(self._account_balance("1195"), 0)
        balances_before_retry = {code: self._account_balance(code) for code in ("1141", "1160", "2100", "1195")}
        self.accounting.sync_operational_documents(
            self.sales, self.purchases, ACTOR, base_currency="IRT",
        )
        self.assertEqual({code: self._account_balance(code) for code in balances_before_retry}, balances_before_retry)
        valuation = self.inventory_db.connection.execute(
            """SELECT COALESCE(SUM(value_delta_minor),0) AS value_minor
               FROM inventory_valuation_ledger WHERE source_id IN
               (SELECT id FROM inventory_sources WHERE source_document_id=?)""", (purchase["id"],),
        ).fetchone()
        self.assertEqual(int(valuation["value_minor"] or 0), 0)

    def test_deleting_purchase_before_first_gl_sync_does_not_post_orphan_reversal(self):
        purchase = self._make_purchase(sync_accounting=False)
        self.assertEqual(self._physical_quantity(), "10")
        self.assertEqual(self._account_balance("1141"), 0)

        deleted = self.purchases.delete_unpaid_invoice(
            purchase["id"], ACTOR, reason="حذف خرید پیش از همگام‌سازی دفترکل",
        )
        self.assertTrue(deleted.get("is_deleted"))
        self.assertEqual(self._physical_quantity(), "0")
        self.assertEqual(self._account_balance("1141"), 0)
        self.assertEqual(self._account_balance("1160"), 0)
        self.assertEqual(self._account_balance("2100"), 0)
        self.accounting.sync_operational_documents(
            self.sales, self.purchases, ACTOR, base_currency="IRT",
        )
        self.assertEqual(self._account_balance("1141"), 0)
        self.assertEqual(self._account_balance("1160"), 0)

    def test_deleting_sale_before_first_cogs_sync_does_not_post_orphan_reversal(self):
        self._make_purchase(sync_accounting=True)
        sale = self._make_sale(sync_accounting=False)
        self.assertEqual(self._physical_quantity(), "7")
        self.assertEqual(self._account_balance("1141"), 10000)
        self.assertEqual(self._account_balance("5250"), 0)

        deleted = self.sales.delete_unpaid_invoice(
            sale["id"], ACTOR, reason="حذف فروش پیش از همگام‌سازی دفترکل",
        )
        self.assertTrue(deleted.get("is_deleted"))
        self.assertEqual(self._physical_quantity(), "10")
        self.assertEqual(self._account_balance("1141"), 10000)
        self.assertEqual(self._account_balance("5250"), 0)
        self.accounting.sync_operational_documents(
            self.sales, self.purchases, ACTOR, base_currency="IRT",
        )
        self.assertEqual(self._account_balance("1141"), 10000)
        self.assertEqual(self._account_balance("5250"), 0)

    def test_deleting_unpaid_confirmed_sale_restores_stock_and_cogs_once(self):
        self._make_purchase()
        sale = self._make_sale()
        self.assertEqual(self._physical_quantity(), "7")
        self.assertEqual(self._account_balance("1141"), 7000)
        self.assertEqual(self._account_balance("5250"), 3000)

        deleted = self.sales.delete_unpaid_invoice(
            sale["id"], ACTOR, reason="آزمون حذف فروش پرداخت‌نشده",
        )
        self.assertTrue(deleted.get("is_deleted"))

        self.assertEqual(self._physical_quantity(), "10")
        self.assertEqual(self._account_balance("1141"), 10000)
        self.assertEqual(self._account_balance("5250"), 0)
        self.assertEqual(self._account_balance("1130"), 0)
        self.assertEqual(self._account_balance("4100"), 0)
        self.assertEqual(self._account_balance("2500"), 0)
        balances_before_retry = {code: self._account_balance(code) for code in ("1141", "5250", "1130", "4100", "2500")}
        self.accounting.sync_operational_documents(
            self.sales, self.purchases, ACTOR, base_currency="IRT",
        )
        self.assertEqual({code: self._account_balance(code) for code in balances_before_retry}, balances_before_retry)
        # The immutable original sale valuation row references the sale line/event,
        # while its compensating row stores sales_invoice_id. They intentionally do
        # not have identical details_json; assert the net sale valuation over this
        # isolated test database rather than trying to join on display-only details.
        valuation = self.inventory_db.connection.execute(
            """SELECT COALESCE(SUM(value_delta_minor),0) AS value_minor
               FROM inventory_valuation_ledger
               WHERE event_type IN ('فروش','برگشت ارزش‌گذاری در اصلاح فاکتور فروش')"""
        ).fetchone()
        self.assertEqual(int(valuation["value_minor"] or 0), 0)


if __name__ == "__main__":
    unittest.main()
