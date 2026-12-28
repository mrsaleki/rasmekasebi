"""Stage541 regression tests for owner-only full-chain purge with settlements and stock rollback."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from rasme_shared_core.document_chain_purge import (
    OwnerDocumentChainPurgeService, DocumentChainPurgeError,
)


class FakeAccountingService:
    def __init__(self, path, owner_id="main-owner", transactions=None):
        self.path = Path(path)
        self.owner_id = owner_id
        self.transactions = dict(transactions or {})

    def is_system_owner(self, actor_user_id):
        return str(actor_user_id or "") == self.owner_id

    def get_journal(self, journal_id):
        conn = sqlite3.connect(str(self.path))
        conn.row_factory = sqlite3.Row
        try:
            row = conn.execute("SELECT * FROM accounting_journals WHERE id=?", (str(journal_id),)).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    def get_cash_transaction(self, transaction_id):
        return self.transactions.get(str(transaction_id))


class FakeInvoiceService:
    def __init__(self, path, inventory_path):
        self.path = Path(path)
        self.inventory_path = Path(inventory_path)
        self.calls = []

    def get_invoice(self, invoice_id):
        conn = sqlite3.connect(str(self.path))
        conn.row_factory = sqlite3.Row
        try:
            row = conn.execute("SELECT * FROM sales_invoices WHERE id=?", (str(invoice_id),)).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    def delete_unpaid_invoice(self, invoice_id, actor_user_id, reason="", allow_settled_chain_purge=False):
        if not allow_settled_chain_purge:
            raise AssertionError("the owner chain purge must explicitly use settlement cascade mode")
        self.calls.append((str(invoice_id), str(actor_user_id), bool(allow_settled_chain_purge)))
        invoice = self.get_invoice(invoice_id)
        if not invoice or invoice.get("is_deleted"):
            raise ValueError("invoice missing or already deleted")
        conn = sqlite3.connect(str(self.inventory_path))
        try:
            conn.execute("UPDATE inventory_state SET on_hand=on_hand+? WHERE product_id=?",
                         (int(invoice["sold_quantity"]), str(invoice["product_id"])))
            conn.execute("INSERT INTO inventory_ledger(id,source_id,event_type,quantity) VALUES(?,?,?,?)",
                         ("reverse-" + str(invoice_id), str(invoice_id), "برگشت از حذف فروش", int(invoice["sold_quantity"])))
            conn.commit()
        finally:
            conn.close()
        conn = sqlite3.connect(str(self.path))
        try:
            conn.execute("UPDATE sales_invoices SET status='لغوشده',is_deleted=1 WHERE id=?", (str(invoice_id),))
            conn.commit()
        finally:
            conn.close()
        return True


class Stage541PaidChainPurgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.data = Path(self.temp.name) / "data"
        self.data.mkdir()
        self.accounting_path = self.data / "accounting.sqlite3"
        self.sales_path = self.data / "sales.sqlite3"
        self.inventory_path = self.data / "inventory.sqlite3"
        self.cheques_path = self.data / "cheques.sqlite3"
        self._make_accounting()
        self._make_sales()
        self._make_inventory()
        self.sales = FakeInvoiceService(self.sales_path, self.inventory_path)
        self.accounting = FakeAccountingService(self.accounting_path, transactions={
            "cash-1": {"id": "cash-1", "status": "posted", "components": []},
        })
        self.service = OwnerDocumentChainPurgeService(
            self.data, self.accounting, self.sales, purchase_service=None,
        )

    def tearDown(self):
        self.temp.cleanup()

    def _make_accounting(self):
        conn = sqlite3.connect(str(self.accounting_path))
        conn.executescript("""
            CREATE TABLE accounting_journals(
                id TEXT PRIMARY KEY, journal_no TEXT NOT NULL, source_module TEXT NOT NULL,
                source_type TEXT NOT NULL, source_id TEXT NOT NULL DEFAULT '', status TEXT NOT NULL,
                reversal_of_journal_id TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE accounting_journal_lines(
                id TEXT PRIMARY KEY, journal_id TEXT NOT NULL, source_line_id TEXT NOT NULL DEFAULT '',
                debit_minor INTEGER NOT NULL DEFAULT 0, credit_minor INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE cash_transactions(
                id TEXT PRIMARY KEY, transaction_no TEXT NOT NULL, transaction_type TEXT NOT NULL,
                journal_id TEXT NOT NULL, reversal_journal_id TEXT NOT NULL DEFAULT '', status TEXT NOT NULL
            );
            CREATE TABLE cash_transaction_allocations(
                id TEXT PRIMARY KEY, transaction_id TEXT NOT NULL, allocation_type TEXT NOT NULL,
                document_id TEXT NOT NULL, party_id TEXT NOT NULL DEFAULT '', amount_minor INTEGER NOT NULL
            );
            CREATE TABLE cash_transaction_components(
                id TEXT PRIMARY KEY, transaction_id TEXT NOT NULL, component_type TEXT NOT NULL,
                cheque_id TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE cash_transaction_owner_allocations(
                id TEXT PRIMARY KEY, transaction_id TEXT NOT NULL, invoice_id TEXT NOT NULL,
                commission_entry_id TEXT NOT NULL DEFAULT '', amount_minor INTEGER NOT NULL DEFAULT 1
            );
            CREATE TABLE cash_advance_applications(
                id TEXT PRIMARY KEY, document_type TEXT NOT NULL, document_id TEXT NOT NULL,
                journal_id TEXT NOT NULL, amount_minor INTEGER NOT NULL
            );
            CREATE TABLE customer_club_credit_applications(
                id TEXT PRIMARY KEY, invoice_id TEXT NOT NULL, journal_id TEXT NOT NULL,
                amount_minor INTEGER NOT NULL
            );
            CREATE TABLE accounting_event_audit(
                id TEXT PRIMARY KEY, journal_id TEXT NOT NULL, detail TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE parties(id TEXT PRIMARY KEY, display_name TEXT NOT NULL);
            CREATE TRIGGER protect_posted_journal BEFORE DELETE ON accounting_journals
            BEGIN SELECT RAISE(ABORT, 'posted journal is immutable'); END;
        """)
        journals = [
            ("j-sale-a", "GL-SALE-A", "sales", "receivable_invoice", "inv-a", "posted", ""),
            ("j-sale-b", "GL-SALE-B", "sales", "receivable_invoice", "inv-b", "posted", ""),
            ("j-cash", "GL-CASH-1", "cashbank", "cash_receipt", "cash-1", "posted", ""),
        ]
        conn.executemany("INSERT INTO accounting_journals VALUES(?,?,?,?,?,?,?)", journals)
        lines = [
            ("line-sale-a", "j-sale-a", "inv-a", 100, 0),
            ("line-sale-b", "j-sale-b", "inv-b", 200, 0),
            ("line-cash", "j-cash", "cash-1", 300, 0),
        ]
        conn.executemany("INSERT INTO accounting_journal_lines VALUES(?,?,?,?,?)", lines)
        conn.execute("INSERT INTO cash_transactions VALUES('cash-1','RC-1','receipt','j-cash','','posted')")
        conn.executemany("INSERT INTO cash_transaction_allocations VALUES(?,?,?,?,?,?)", [
            ("alloc-a", "cash-1", "sales_invoice", "inv-a", "cust-a", 100),
            ("alloc-b", "cash-1", "sales_invoice", "inv-b", "cust-b", 200),
        ])
        conn.execute("INSERT INTO parties VALUES('cust-a','مشتری اول')")
        conn.execute("INSERT INTO parties VALUES('cust-b','مشتری دوم')")
        conn.commit()
        conn.close()

    def _make_sales(self):
        conn = sqlite3.connect(str(self.sales_path))
        conn.executescript("""
            CREATE TABLE sales_invoices(
                id TEXT PRIMARY KEY, status TEXT NOT NULL, is_deleted INTEGER NOT NULL DEFAULT 0,
                document_no TEXT NOT NULL, product_id TEXT NOT NULL, sold_quantity INTEGER NOT NULL
            );
            CREATE TABLE sales_invoice_lines(
                id TEXT PRIMARY KEY, invoice_id TEXT NOT NULL, quantity INTEGER NOT NULL
            );
            CREATE TABLE sales_outbox(
                id TEXT PRIMARY KEY, reference_id TEXT NOT NULL, reference_line_id TEXT NOT NULL,
                status TEXT NOT NULL
            );
            CREATE TABLE sales_commission_entries(
                id TEXT PRIMARY KEY, invoice_id TEXT NOT NULL, source_id TEXT NOT NULL DEFAULT ''
            );
        """)
        conn.executemany("INSERT INTO sales_invoices VALUES(?,?,?,?,?,?)", [
            ("inv-a", "تأییدشده", 0, "فروش-A", "product-a", 1),
            ("inv-b", "تأییدشده", 0, "فروش-B", "product-b", 2),
        ])
        conn.executemany("INSERT INTO sales_invoice_lines VALUES(?,?,?)", [
            ("line-a", "inv-a", 1), ("line-b", "inv-b", 2),
        ])
        conn.commit()
        conn.close()

    def _make_inventory(self):
        conn = sqlite3.connect(str(self.inventory_path))
        conn.executescript("""
            CREATE TABLE inventory_state(id TEXT PRIMARY KEY, product_id TEXT NOT NULL, on_hand INTEGER NOT NULL);
            CREATE TABLE inventory_ledger(id TEXT PRIMARY KEY, source_id TEXT NOT NULL, event_type TEXT NOT NULL, quantity INTEGER NOT NULL);
        """)
        conn.executemany("INSERT INTO inventory_state VALUES(?,?,?)", [
            ("state-a", "product-a", 4), ("state-b", "product-b", 3),
        ])
        conn.executemany("INSERT INTO inventory_ledger VALUES(?,?,?,?)", [
            ("out-a", "inv-a", "فروش", -1), ("out-b", "inv-b", "فروش", -2),
        ])
        conn.commit()
        conn.close()

    def test_paid_invoice_chain_includes_payment_and_all_invoices_shared_by_that_payment(self):
        preview = self.service.preview("j-sale-a", "main-owner")
        self.assertEqual(preview["affected_invoice_count"], 2)
        self.assertEqual(preview["affected_cash_transaction_count"], 1)
        self.assertGreaterEqual(preview["total_rows"], 10)
        result = self.service.purge("j-sale-a", "main-owner", "GL-SALE-A", "حذف زنجیرهٔ اشتباه آزمایشی فروش")
        self.assertEqual(result["affected_invoice_count"], 2)
        self.assertEqual(result["affected_cash_transaction_count"], 1)
        self.assertEqual(self.sales.calls, [
            ("inv-a", "main-owner", True), ("inv-b", "main-owner", True),
        ])
        conn = sqlite3.connect(str(self.accounting_path))
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM cash_transactions").fetchone()[0], 0)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM cash_transaction_allocations").fetchone()[0], 0)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM accounting_journals").fetchone()[0], 0)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM parties").fetchone()[0], 2)
        conn.close()
        conn = sqlite3.connect(str(self.sales_path))
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM sales_invoices").fetchone()[0], 0)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM sales_invoice_lines").fetchone()[0], 0)
        conn.close()
        conn = sqlite3.connect(str(self.inventory_path))
        state = dict((row[0], row[1]) for row in conn.execute("SELECT product_id,on_hand FROM inventory_state"))
        self.assertEqual(state, {"product-a": 5, "product-b": 5})
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM inventory_ledger").fetchone()[0], 0)
        conn.close()
        self.assertTrue(Path(result["backup_directory"]).is_dir())

    def test_broker_payment_and_accounting_outbox_are_included_in_invoice_chain(self):
        conn = sqlite3.connect(str(self.sales_path))
        conn.executescript("""
            CREATE TABLE sales_broker_commission_entries(
                id TEXT PRIMARY KEY, invoice_id TEXT NOT NULL, party_id TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE sales_broker_accounting_outbox(
                id TEXT PRIMARY KEY, entry_id TEXT NOT NULL, adjustment_id TEXT,
                journal_id TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE sales_broker_payments(
                id TEXT PRIMARY KEY, cash_transaction_id TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE sales_broker_payment_allocations(
                id TEXT PRIMARY KEY, payment_id TEXT NOT NULL, commission_entry_id TEXT NOT NULL, amount_minor INTEGER NOT NULL
            );
            CREATE TRIGGER protect_broker_payments BEFORE DELETE ON sales_broker_payments
            BEGIN SELECT RAISE(ABORT, 'broker payment retained'); END;
        """)
        conn.executemany("INSERT INTO sales_broker_commission_entries VALUES(?,?,?)", [
            ("broker-entry-a", "inv-a", "broker-party"),
            ("broker-entry-b", "inv-b", "broker-party"),
        ])
        conn.executemany("INSERT INTO sales_broker_accounting_outbox VALUES(?,?,?,?,?)", [
            ("broker-outbox-a", "broker-entry-a", "", "j-broker-a", "ثبت‌شده"),
            ("broker-outbox-b", "broker-entry-b", "", "j-broker-b", "ثبت‌شده"),
        ])
        conn.execute("INSERT INTO sales_broker_payments VALUES('broker-pay','broker-cash','ثبت‌شده')")
        conn.executemany("INSERT INTO sales_broker_payment_allocations VALUES(?,?,?,?)", [
            ("broker-pay-alloc-a", "broker-pay", "broker-entry-a", 10),
            ("broker-pay-alloc-b", "broker-pay", "broker-entry-b", 20),
        ])
        conn.commit(); conn.close()
        conn = sqlite3.connect(str(self.accounting_path))
        conn.executemany("INSERT INTO accounting_journals VALUES(?,?,?,?,?,?,?)", [
            ("j-broker-a", "GL-BROKER-A", "sales", "broker_commission", "broker-outbox-a", "posted", ""),
            ("j-broker-b", "GL-BROKER-B", "sales", "broker_commission", "broker-outbox-b", "posted", ""),
            ("j-broker-payment", "GL-BROKER-PAY", "cashbank", "cash_payment", "broker-cash", "posted", ""),
        ])
        conn.execute("INSERT INTO accounting_journal_lines VALUES('jl-broker-a','j-broker-a','broker-entry-a',10,0)")
        conn.execute("INSERT INTO accounting_journal_lines VALUES('jl-broker-b','j-broker-b','broker-entry-b',20,0)")
        conn.execute("INSERT INTO accounting_journal_lines VALUES('jl-broker-payment','j-broker-payment','broker-pay',30,0)")
        conn.execute("INSERT INTO cash_transactions VALUES('broker-cash','BP-1','payment','j-broker-payment','','posted')")
        conn.commit(); conn.close()
        self.accounting.transactions["broker-cash"] = {"id": "broker-cash", "status": "posted", "components": []}

        preview = self.service.preview("j-sale-a", "main-owner")
        self.assertEqual(preview["affected_broker_payment_count"], 1)
        self.assertEqual(preview["affected_cash_transaction_count"], 2)
        result = self.service.purge("j-sale-a", "main-owner", "GL-SALE-A", "حذف زنجیرهٔ فروش و تسویه واسطه")
        self.assertEqual(result["affected_broker_payment_count"], 1)
        conn = sqlite3.connect(str(self.sales_path))
        for table in ("sales_broker_payments", "sales_broker_payment_allocations", "sales_broker_commission_entries", "sales_broker_accounting_outbox"):
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM {}".format(table)).fetchone()[0], 0, table)
        conn.close()
        conn = sqlite3.connect(str(self.accounting_path))
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM cash_transactions").fetchone()[0], 0)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM accounting_journals").fetchone()[0], 0)
        conn.close()

    def test_preview_fails_closed_when_payment_allocation_references_missing_invoice(self):
        conn = sqlite3.connect(str(self.accounting_path))
        conn.execute("INSERT INTO cash_transaction_allocations VALUES('alloc-missing','cash-1','sales_invoice','missing-invoice','cust-x',5)")
        conn.commit(); conn.close()
        with self.assertRaisesRegex(DocumentChainPurgeError, "فاکتور وابسته"):
            self.service.preview("j-sale-a", "main-owner")


class Stage541ChequeStateRollbackTests(unittest.TestCase):
    def test_purging_cheque_transfer_restores_cheque_master_and_removes_only_that_transaction_history(self):
        with tempfile.TemporaryDirectory() as temp:
            data = Path(temp) / "data"
            data.mkdir()
            accounting_path = data / "accounting.sqlite3"
            cheque_path = data / "cheques.sqlite3"
            conn = sqlite3.connect(str(accounting_path))
            conn.executescript("""
                CREATE TABLE accounting_journals(id TEXT PRIMARY KEY,journal_no TEXT,source_module TEXT,source_type TEXT,source_id TEXT,status TEXT,reversal_of_journal_id TEXT DEFAULT '');
                CREATE TABLE accounting_journal_lines(id TEXT PRIMARY KEY,journal_id TEXT,source_line_id TEXT DEFAULT '',debit_minor INTEGER DEFAULT 0,credit_minor INTEGER DEFAULT 0);
                CREATE TABLE cash_transactions(id TEXT PRIMARY KEY,transaction_no TEXT,transaction_type TEXT,journal_id TEXT,reversal_journal_id TEXT DEFAULT '',status TEXT);
                CREATE TABLE cash_transaction_components(id TEXT PRIMARY KEY,transaction_id TEXT,component_type TEXT,cheque_id TEXT DEFAULT '');
                INSERT INTO accounting_journals VALUES('j-cash','GL-CASH','cashbank','cash_payment','cash-1','posted','');
                INSERT INTO accounting_journal_lines VALUES('jl-cash','j-cash','cash-1',100,0);
                INSERT INTO cash_transactions VALUES('cash-1','CP-1','payment','j-cash','','posted');
                INSERT INTO cash_transaction_components VALUES('comp-1','cash-1','cheque_transfer','cheque-1');
            """)
            conn.commit(); conn.close()
            event_at = "2026-12-27T15:00:00Z"
            conn = sqlite3.connect(str(cheque_path))
            conn.executescript("""
                CREATE TABLE cheques(id TEXT PRIMARY KEY,status TEXT,current_holder_party_id TEXT,current_holder_name_snapshot TEXT,updated_at TEXT,updated_by_user_id TEXT);
                CREATE TABLE cheque_financial_events(id TEXT PRIMARY KEY,cheque_id TEXT,cash_transaction_id TEXT,component_type TEXT,event_at TEXT,actor_user_id TEXT,note TEXT);
                CREATE TABLE cheque_status_events(id TEXT PRIMARY KEY,cheque_id TEXT,from_status TEXT,to_status TEXT,event_at TEXT,actor_user_id TEXT,note TEXT);
                CREATE TABLE cheque_holder_events(id TEXT PRIMARY KEY,cheque_id TEXT,from_holder_party_id TEXT,from_holder_name_snapshot TEXT,to_holder_party_id TEXT,to_holder_name_snapshot TEXT,event_at TEXT,actor_user_id TEXT,cash_transaction_id TEXT,note TEXT);
                CREATE TABLE cheque_deposits(id TEXT PRIMARY KEY,cheque_id TEXT,deposited_at TEXT,confirmed_at TEXT DEFAULT '');
                INSERT INTO cheques VALUES('cheque-1','transferred','party-holder','دارنده','2026-12-27T15:00:00Z','main-owner');
                INSERT INTO cheque_financial_events VALUES('f-1','cheque-1','cash-1','cheque_transfer','2026-12-27T15:00:00Z','main-owner','واگذاری');
                INSERT INTO cheque_status_events VALUES('s-1','cheque-1','received','transferred','2026-12-27T15:00:00Z','main-owner','واگذاری');
                INSERT INTO cheque_holder_events VALUES('h-1','cheque-1','','فروشگاه','party-holder','دارنده','2026-12-27T15:00:00Z','main-owner','cash-1','واگذاری');
            """)
            conn.commit(); conn.close()
            fake = FakeAccountingService(accounting_path, transactions={
                "cash-1": {"id": "cash-1", "status": "posted", "components": [
                    {"component_type": "cheque_transfer", "cheque_id": "cheque-1"},
                ]},
            })
            service = OwnerDocumentChainPurgeService(data, fake)
            result = service.purge("j-cash", "main-owner", "GL-CASH", "حذف زنجیرهٔ پرداخت چک آزمایشی")
            conn = sqlite3.connect(str(cheque_path))
            cheque = conn.execute("SELECT status,current_holder_party_id,current_holder_name_snapshot FROM cheques WHERE id='cheque-1'").fetchone()
            self.assertEqual(cheque, ("received", "", "فروشگاه"))
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM cheque_financial_events").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM cheque_status_events").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM cheque_holder_events").fetchone()[0], 0)
            conn.close()
            self.assertEqual(result["cheque_events_restored"], 1)


if __name__ == "__main__":
    unittest.main()
