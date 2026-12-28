# -*- coding: utf-8 -*-
"""End-to-end pre-release accounting/inventory regression tests.

All tests use temporary/in-memory SQLite databases and fake invoice readers;
no customer database, live messaging token, or real network endpoint is used.
"""
import json
import unittest
from datetime import date
from types import SimpleNamespace

from rasme_kasebi_persian.core.jalali import gregorian_to_jalali
from rasme_shared_core.accounting import AccountingDatabase, AccountingService, AccountingValidationError
from rasme_shared_core.inventory import InventoryDatabase, InventoryService, InventoryError


def _jalali_text(gregorian_text):
    parts = gregorian_to_jalali(date.fromisoformat(gregorian_text))
    return "{:04d}/{:02d}/{:02d}".format(*parts)


def _purchase_line(line_id, amount_minor, quantity="10"):
    return {
        "id": line_id,
        "product_id": "product-test",
        "product_name": "کالای آزمایشی",
        "base_unit_id": "kg",
        "base_unit_name": "کیلو",
        "base_quantity": quantity,
        "net_tax_basis_minor": amount_minor,
        "capitalized_freight_minor": 0,
    }


def _purchase_header(purchase_id, line_id, amount_minor, quantity="10"):
    gregorian = "2026-12-24"
    return {
        "id": purchase_id,
        "document_no": "PUR-" + purchase_id,
        "jalali_date": _jalali_text(gregorian),
        "gregorian_date": gregorian,
        "base_currency": "IRT",
        "final_amount_minor": amount_minor,
        "input_vat_credit_minor": 0,
        "supplier_party_id": "supplier-test",
        "supplier_name_snapshot": "تأمین‌کننده آزمایشی",
        "lines": [{
            "id": line_id,
            "net_tax_basis_minor": amount_minor,
            "base_quantity": quantity,
        }],
    }


def _sales_header(invoice_id, line_id, amount_minor=100000, quantity="10"):
    gregorian = "2026-12-24"
    return {
        "id": invoice_id,
        "document_no": "SAL-" + invoice_id,
        "jalali_date": _jalali_text(gregorian),
        "gregorian_date": gregorian,
        "base_currency": "IRT",
        "final_amount_minor": amount_minor,
        "customer_party_id": "customer-test",
        "customer_name_snapshot": "مشتری آزمایشی",
        "lines": [{
            "id": line_id,
            "net_tax_basis_minor": amount_minor,
            "base_quantity": quantity,
        }],
    }


class FakeInvoiceService:
    def __init__(self, invoices):
        self.invoices = {str(item["id"]): dict(item) for item in invoices}

    def list_invoices(self, status=None):
        return [dict(item) for item in self.invoices.values()]

    def get_invoice(self, invoice_id):
        item = self.invoices.get(str(invoice_id))
        return dict(item) if item else None

    def list_returns(self):
        return []

    def list_owner_commission_entries(self):
        return []


class PreReleaseEndToEndTests(unittest.TestCase):
    def setUp(self):
        self.inventory_db = InventoryDatabase(":memory:")
        self.inventory_db.initialize()
        self.inventory = InventoryService(self.inventory_db)
        self.accounting_db = AccountingDatabase(":memory:")
        self.accounting_db.initialize()
        self.accounting = AccountingService(self.accounting_db)
        self.accounting.inventory_valuation_service = self.inventory
        self.addCleanup(self.inventory_db.close)
        self.addCleanup(self.accounting_db.close)

    def _register_purchase_source(self, purchase_id, line_id, cost_minor, quantity="10", warehouse_id="warehouse-1"):
        return self.inventory.register_purchase_source(
            purchase_id,
            "خرید-" + purchase_id,
            _purchase_line(line_id, cost_minor, quantity),
            "supplier-test", "تأمین‌کننده آزمایشی",
            warehouse_id, "انبار آزمایشی", "test-user",
            purchase_date="2026-12-24",
        )

    def _net_account_balance(self, account_code):
        row = self.accounting_db.connection.execute(
            """SELECT COALESCE(SUM(l.debit_minor),0)-COALESCE(SUM(l.credit_minor),0) AS balance
               FROM accounting_journal_lines l
               JOIN chart_of_accounts a ON a.id=l.account_id
               JOIN accounting_journals j ON j.id=l.journal_id
               WHERE a.account_code=? AND j.status='posted'""",
            (str(account_code),),
        ).fetchone()
        return int(row["balance"] or 0)

    def test_partial_returns_from_two_sources_in_same_sales_line_work_for_both_methods(self):
        for method in ("میانگین موزون متحرک", "FIFO"):
            with self.subTest(method=method):
                db = InventoryDatabase(":memory:")
                db.initialize()
                try:
                    inventory = InventoryService(db)
                    inventory.set_valuation_method(method)
                    def register(purchase_id, line_id, cost):
                        return inventory.register_purchase_source(
                            purchase_id, "خرید-" + purchase_id,
                            _purchase_line(line_id, cost, "5"),
                            "supplier-test", "تأمین‌کننده آزمایشی",
                            "warehouse-1", "انبار آزمایشی", "test-user",
                            purchase_date="2026-12-24")
                    source_a = register("purchase-a-" + method, "line-a-" + method, 10000)
                    source_b = register("purchase-b-" + method, "line-b-" + method, 30000)
                    inventory.issue_sale_quantity(source_a, "warehouse-1", "انبار آزمایشی", "5",
                        "SALES-RET-1", "sales-line-shared", "customer-test", "مشتری آزمایشی", "test-user",
                        idempotency_key="sale-a-" + method)
                    inventory.issue_sale_quantity(source_b, "warehouse-1", "انبار آزمایشی", "5",
                        "SALES-RET-1", "sales-line-shared", "customer-test", "مشتری آزمایشی", "test-user",
                        idempotency_key="sale-b-" + method)
                    inventory.return_sale_quantity(source_a, "warehouse-1", "انبار آزمایشی", "5",
                        "RET-1", "SALES-RET-1", "sales-line-shared", "customer-test", "مشتری آزمایشی",
                        "test-user", stock_state="قابل برداشت", reason="برگشت آزمایشی کالا",
                        idempotency_key="return-a-" + method)
                    inventory.return_sale_quantity(source_b, "warehouse-1", "انبار آزمایشی", "5",
                        "RET-2", "SALES-RET-1", "sales-line-shared", "customer-test", "مشتری آزمایشی",
                        "test-user", stock_state="قابل برداشت", reason="برگشت آزمایشی کالا",
                        idempotency_key="return-b-" + method)
                    physical = db.connection.execute(
                        "SELECT decimal_sum(quantity_delta) FROM inventory_ledger WHERE source_id=?",
                        (source_a,)).fetchone()[0]
                    physical_b = db.connection.execute(
                        "SELECT decimal_sum(quantity_delta) FROM inventory_ledger WHERE source_id=?",
                        (source_b,)).fetchone()[0]
                    self.assertEqual(str(physical), "5")
                    self.assertEqual(str(physical_b), "5")
                    self.assertEqual(db.connection.execute(
                        "SELECT COUNT(*) FROM inventory_valuation_outbox WHERE status='در انتظار ثبت'"
                    ).fetchone()[0], 0)
                finally:
                    db.close()

    def test_moving_average_transfer_and_purchase_return_keep_warehouse_value_nonnegative(self):
        source_a = self._register_purchase_source("purchase-transfer-a", "line-transfer-a", 10000, "10")
        source_b = self._register_purchase_source("purchase-transfer-b", "line-transfer-b", 30000, "10")
        self.inventory.transfer(source_a, "warehouse-1", "انبار اول",
                                "warehouse-2", "انبار دوم", "10", "test-user", "انتقال آزمایشی")
        before = self.inventory_db.connection.execute(
            """SELECT warehouse_id,decimal_sum(quantity_delta) qty,SUM(value_delta_minor) value_minor
               FROM inventory_valuation_ledger WHERE event_type<>'تغییر روش ارزش‌گذاری'
               GROUP BY warehouse_id ORDER BY warehouse_id""").fetchall()
        totals_before = {row["warehouse_id"]: (str(row["qty"]), int(row["value_minor"] or 0)) for row in before}
        self.assertEqual(totals_before["warehouse-1"], ("10", 20000))
        self.assertEqual(totals_before["warehouse-2"], ("10", 20000))
        self.inventory.return_purchase_quantity(
            source_b, "warehouse-1", "انبار اول", "5", "PUR-RET-1", "test-user",
            "برگشت آزمایشی خرید", idempotency_key="purchase-return-a",
            return_credit_minor=15000)
        after = self.inventory_db.connection.execute(
            """SELECT warehouse_id,decimal_sum(quantity_delta) qty,SUM(value_delta_minor) value_minor
               FROM inventory_valuation_ledger WHERE event_type<>'تغییر روش ارزش‌گذاری'
               GROUP BY warehouse_id ORDER BY warehouse_id""").fetchall()
        totals_after = {row["warehouse_id"]: (str(row["qty"]), int(row["value_minor"] or 0)) for row in after}
        self.assertEqual(totals_after["warehouse-1"], ("5", 10000))
        self.assertEqual(totals_after["warehouse-2"], ("10", 20000))
        self.assertTrue(all(qty == "0" or value >= 0 for qty, value in totals_after.values()))

    def test_confirmed_sale_revision_reverses_old_cogs_before_posting_new_cogs(self):
        source = self._register_purchase_source("purchase-sale-revision", "purchase-line-sale-revision", 100000)
        purchase_service = FakeInvoiceService([_purchase_header("purchase-sale-revision", "purchase-line-sale-revision", 100000)])
        self.accounting._sync_inventory_valuation_journals(purchase_service=purchase_service, actor_user_id="test-user")
        sale_event_key = "sales-out-revision-original"
        self.inventory.issue_sale_quantity(source, "warehouse-1", "انبار آزمایشی", "5",
            "SALES-REV", "sales-line-old", "customer-test", "مشتری آزمایشی", "test-user",
            idempotency_key=sale_event_key)
        old_sales = FakeInvoiceService([_sales_header("sales-invoice-revision", "sales-line-old", 50000, "5")])
        self.accounting._sync_inventory_valuation_journals(sales_service=old_sales, purchase_service=purchase_service, actor_user_id="test-user")
        self.assertEqual(self._net_account_balance("5250"), 50000)
        self.inventory.reverse_sales_invoice_stock("sales-invoice-revision", [
            {"id": sale_event_key, "payload_json": json.dumps({"sales_no": "SALES-REV", "sales_line_id": "sales-line-old"})}
        ], "test-user", "اصلاح آزمایشی فاکتور", "sales-revision-test-1")
        self.inventory.issue_sale_quantity(source, "warehouse-1", "انبار آزمایشی", "2",
            "SALES-REV", "sales-line-new", "customer-test", "مشتری آزمایشی", "test-user",
            idempotency_key="sales-out-revision-new")
        new_sales = FakeInvoiceService([_sales_header("sales-invoice-revision", "sales-line-new", 20000, "2")])
        self.accounting._sync_inventory_valuation_journals(sales_service=new_sales, purchase_service=purchase_service, actor_user_id="test-user")
        self.assertEqual(self._net_account_balance("5250"), 20000)
        self.assertEqual(self._net_account_balance("1141"), 80000)
        self.assertEqual(self.inventory_db.connection.execute(
            "SELECT decimal_sum(quantity_delta) FROM inventory_valuation_ledger WHERE product_id='product-test' AND warehouse_id='warehouse-1'"
        ).fetchone()[0], "8")

    def test_confirmed_purchase_revision_leaves_only_new_inventory_value(self):
        self._register_purchase_source("purchase-old", "purchase-line-old", 100000)
        old_purchase = FakeInvoiceService([_purchase_header("purchase-old", "purchase-line-old", 100000)])
        self.accounting._sync_inventory_valuation_journals(purchase_service=old_purchase, actor_user_id="test-user")
        self.inventory.cancel_purchase_stock("purchase-old", "test-user", "اصلاح آزمایشی خرید", "purchase-revision-test-1")
        self._register_purchase_source("purchase-new", "purchase-line-new", 120000)
        new_purchase = FakeInvoiceService([_purchase_header("purchase-new", "purchase-line-new", 120000)])
        self.accounting._sync_inventory_valuation_journals(purchase_service=new_purchase, actor_user_id="test-user")
        self.assertEqual(self._net_account_balance("1141"), 120000)
        self.assertEqual(self._net_account_balance("1160"), -120000)
        value = self.inventory_db.connection.execute(
            "SELECT decimal_sum(quantity_delta) qty,SUM(value_delta_minor) value_minor FROM inventory_valuation_ledger WHERE product_id='product-test' AND warehouse_id='warehouse-1'"
        ).fetchone()
        self.assertEqual(str(value["qty"]), "10")
        self.assertEqual(int(value["value_minor"]), 120000)


    def test_inventory_sale_revision_retry_does_not_restore_stock_twice(self):
        source_id = self._register_purchase_source(
            "purchase-retry-reversal", "purchase-line-retry-reversal", 100000, "10"
        )
        event_key = "sale-event-retry-reversal"
        self.inventory.issue_sale_quantity(
            source_id, "warehouse-1", "انبار آزمایشی", "4", "SAL-RETRY",
            "line-retry", "customer-test", "مشتری آزمایشی", "test-user",
            idempotency_key=event_key,
        )

        def pool():
            row = self.inventory_db.connection.execute(
                "SELECT decimal_sum(quantity_delta) qty,SUM(value_delta_minor) value_minor "
                "FROM inventory_valuation_ledger WHERE product_id='product-test' AND warehouse_id='warehouse-1'"
            ).fetchone()
            return str(row["qty"]), int(row["value_minor"] or 0)

        self.assertEqual(pool(), ("6", 60000))
        event = {"id": event_key, "payload_json": json.dumps({
            "sales_no": "SAL-RETRY", "sales_line_id": "line-retry"
        }, ensure_ascii=False)}
        first = self.inventory.reverse_sales_invoice_stock(
            "sales-invoice-retry", [event], "test-user", "اصلاح آزمایشی فروش", "delete-unpaid:sales-invoice-retry"
        )
        self.assertEqual(first, 1)
        self.assertEqual(pool(), ("10", 100000))

        # Models recovery after the physical reversal committed but a later GL step failed.
        retry = self.inventory.reverse_sales_invoice_stock(
            "sales-invoice-retry", [event], "test-user", "اصلاح آزمایشی فروش", "delete-unpaid:sales-invoice-retry"
        )
        self.assertEqual(retry, 0)
        self.assertEqual(pool(), ("10", 100000))
        self.assertEqual(self.inventory_db.connection.execute(
            "SELECT COUNT(*) FROM inventory_valuation_ledger "
            "WHERE event_type='برگشت ارزش‌گذاری در اصلاح فاکتور فروش'"
        ).fetchone()[0], 1)

    def test_cumulative_return_cannot_exceed_quantity_sold_from_same_source(self):
        source_id = self._register_purchase_source(
            "purchase-return-overrun", "purchase-line-return-overrun", 100000, "10"
        )
        self.inventory.issue_sale_quantity(
            source_id, "warehouse-1", "انبار آزمایشی", "5", "SAL-OVERRETURN",
            "line-overreturn", "customer-test", "مشتری آزمایشی", "test-user",
            idempotency_key="sale-event-overreturn",
        )
        self.inventory.return_sale_quantity(
            source_id, "warehouse-1", "انبار آزمایشی", "3", "RET-OVER-1", "SAL-OVERRETURN",
            "line-overreturn", "customer-test", "مشتری آزمایشی", "test-user",
            stock_state="قابل برداشت", reason="برگشت آزمایشی اول", idempotency_key="return-over-1",
        )
        with self.assertRaisesRegex(InventoryError, "مقدار برگشتی تجمعی"):
            self.inventory.return_sale_quantity(
                source_id, "warehouse-1", "انبار آزمایشی", "3", "RET-OVER-2", "SAL-OVERRETURN",
                "line-overreturn", "customer-test", "مشتری آزمایشی", "test-user",
                stock_state="قابل برداشت", reason="برگشت آزمایشی دوم", idempotency_key="return-over-2",
            )
        row = self.inventory_db.connection.execute(
            "SELECT decimal_sum(quantity_delta) qty FROM inventory_ledger WHERE source_id=?", (source_id,)
        ).fetchone()
        self.assertEqual(str(row["qty"]), "8")
        self.assertEqual(self.inventory_db.connection.execute(
            "SELECT COUNT(*) FROM inventory_external_events WHERE external_event_id='return-over-2'"
        ).fetchone()[0], 0)


    def test_payment_cannot_make_cashbox_negative(self):
        cash_account = self.accounting.create_account({
            "account_code": "1111", "account_name": "صندوق آزمایشی",
            "account_type": "asset", "normal_side": "debit",
            "parent_account_id": "system-account-1110",
        }, "test-user")
        with self.accounting_db.transaction() as conn:
            conn.execute(
                """INSERT INTO financial_account_ledger_links(
                    financial_account_id,financial_account_kind,financial_account_title_snapshot,
                    ledger_account_id,created_at,created_by_user_id
                ) VALUES(?,?,?,?,?,?)""",
                ("cashbox-test", "cashbox", "صندوق آزمایشی", cash_account["id"],
                 "2026-12-24T00:00:00Z", "test-user"),
            )
        payload = {
            "transaction_type": "payment", "payment_target": "expense",
            "amount_minor": 500, "currency_code": "IRT",
            "jalali_date": _jalali_text("2026-12-24"), "gregorian_date": "2026-12-24",
            "description": "هزینهٔ آزمایشی از صندوق خالی",
            "financial_account_id": "cashbox-test", "method_code": "cash",
            "expense_account_id": "system-account-5300",
        }
        with self.assertRaisesRegex(AccountingValidationError, "موجودی صندوق برای این پرداخت کافی نیست"):
            self.accounting.record_cash_transaction(payload, "test-user")
        self.assertEqual(self.accounting_db.connection.execute(
            "SELECT COUNT(*) FROM cash_transactions"
        ).fetchone()[0], 0)
        self.assertEqual(self._net_account_balance("1111"), 0)

    def test_purchase_input_vat_posts_to_dedicated_tax_asset_account(self):
        invoice = _purchase_header("purchase-vat", "line-vat", 110000)
        invoice["input_vat_credit_minor"] = 10000
        service = FakeInvoiceService([invoice])
        self.accounting.party_service = SimpleNamespace(get_party=lambda party_id: {
            "id": str(party_id), "display_name": "تأمین‌کننده آزمایشی",
            "is_active": True, "roles": ["supplier"],
        })
        self.accounting.sync_operational_documents(purchase_service=service, actor_user_id="test-user")
        journal = self.accounting_db.connection.execute(
            "SELECT id FROM accounting_journals WHERE idempotency_key='purchases:payable-invoice:purchase-vat'"
        ).fetchone()
        self.assertIsNotNone(journal)
        lines = self.accounting_db.connection.execute(
            """SELECT a.account_code,l.debit_minor,l.credit_minor
               FROM accounting_journal_lines l JOIN chart_of_accounts a ON a.id=l.account_id
               WHERE l.journal_id=?""", (journal["id"],)
        ).fetchall()
        actual = {(row["account_code"], int(row["debit_minor"] or 0), int(row["credit_minor"] or 0)) for row in lines}
        self.assertIn(("1195", 10000, 0), actual)
        self.assertIn(("1160", 100000, 0), actual)
        self.assertIn(("2100", 0, 110000), actual)

    def test_consignment_commission_revenue_releases_after_owner_freight_expense_matches(self):
        invoice = {
            "id": "sales-commission-freight",
            "document_no": "SALE-CF-1",
            "base_currency": "IRT",
            "final_amount_minor": 10000,
            "freight_minor": 0,
            "output_vat_minor": 0,
            "lines": [{
                "id": "sales-line-cf",
                "net_tax_basis_minor": 10000,
                "allocations": [{
                    "source_id": "consignment-source",
                    "source_type_snapshot": "امانی",
                    "base_quantity": "1",
                }],
            }],
        }
        sales_service = SimpleNamespace(
            get_invoice=lambda _id: invoice,
            list_owner_commission_entries=lambda: [{
                "invoice_id": invoice["id"], "invoice_line_id": "sales-line-cf",
                "source_id": "consignment-source", "source_type": "امانی",
                "consignment_id_snapshot": "consignment-1", "net_owner_payable_minor": 5000,
                "owner_payable_minor": 5000, "currency": "IRT",
            }],
            list_returns=lambda: [],
            get_return=lambda _id: None,
        )
        now_text = "2026-12-24T00:00:00Z"
        with self.accounting_db.transaction() as conn:
            conn.execute("""INSERT INTO accounting_owner_sync_state(
                sync_kind,source_id,party_id,party_name_snapshot,consignment_id,
                consignment_no_snapshot,currency_code,posted_amount_minor,revision_no,
                document_date,jalali_date,updated_at
            ) VALUES('consignment_transport','transport-1','owner-1','صاحب بار','consignment-1',
                     'CONS-1','IRT',5000,1,'2026-12-24',?,?)""", (_jalali_text("2026-12-24"), now_text))
        before = self.accounting._build_sales_classification_targets(sales_service, invoice)
        self.assertIsNone(before)

        journal_payload = {
            "jalali_date": _jalali_text("2026-12-24"), "gregorian_date": "2026-12-24",
            "description": "هزینهٔ کرایهٔ پرداخت‌شده برای صاحب بار", "source_module": "cash",
            "source_type": "cash_expense", "source_id": "cash-expense-1",
            "source_document_no_snapshot": "EXP-1", "currency_code": "IRT",
            "idempotency_key": "test-owner-freight-expense-journal",
            "lines": [
                {"account_id": "system-account-5300", "debit_minor": 5000, "description": "هزینه کرایه"},
                {"account_id": "system-account-1150", "credit_minor": 5000, "description": "کاهش دارایی برای آزمون پرداخت"},
            ],
        }
        with self.accounting_db.transaction() as conn:
            journal_id, _ = self.accounting._create_posted_journal_in_transaction(conn, journal_payload, "test-user")
            conn.execute("""INSERT INTO cash_transactions(
                id,transaction_no,transaction_type,transaction_date,jalali_date,party_id,party_role,
                party_name_snapshot,financial_account_id,ledger_account_id,financial_account_title_snapshot,
                amount_minor,currency_code,method_code,reference_no,description,expense_account_id,
                journal_id,status,idempotency_key,created_at,created_by_user_id
            ) VALUES('cash-expense-1','EXP-1','payment','2026-12-24',?,'owner-1','cargo_owner','صاحب بار',
                     'system-account-1150','system-account-1150','دارایی جاری',5000,'IRT','cash','',
                     'پرداخت کرایه صاحب بار','system-account-5300',?,'posted','test-owner-freight-expense',?, 'test-user')""",
                (_jalali_text("2026-12-24"), journal_id, now_text))
            conn.execute("""INSERT INTO accounting_owner_cost_deductions(
                id,source_type,source_id,revision_no,party_id,party_name_snapshot,consignment_id,
                consignment_no_snapshot,title_snapshot,amount_minor,currency_code,document_date,
                jalali_date,journal_id,transaction_id,created_at,created_by_user_id
            ) VALUES('owner-expense-deduction-1','cash_expense','cash-expense-1',1,'owner-1','صاحب بار',
                     'consignment-1','CONS-1','کرایهٔ سهم صاحب بار',5000,'IRT','2026-12-24',?,?,
                     'cash-expense-1',?,'test-user')""",
                (_jalali_text("2026-12-24"), journal_id, now_text))
        after = self.accounting._build_sales_classification_targets(sales_service, invoice)
        self.assertIsNotNone(after)
        self.assertEqual(after["commission_revenue_minor"], 5000)


if __name__ == "__main__":
    unittest.main()
