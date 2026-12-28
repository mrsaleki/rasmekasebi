# -*- coding: utf-8 -*-
"""Focused regression tests for pre-release accounting/inventory fixes.

These tests intentionally use temporary directories and in-memory doubles only;
no customer database or real credential is opened.
"""
import json
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from types import SimpleNamespace

from rasme_shared_core.accounting import AccountingDatabase, AccountingService, AccountingValidationError
from rasme_shared_core.fiscal_lock import assert_fiscal_period_open
from rasme_shared_core.inventory import InventoryDatabase, InventoryService
from rasme_shared_core.licensing import LicenseService, LicenseStore, LicenseBundleEvaluator, LicenseFormatError
from unittest import mock
from rasme_shared_core.purchases import PurchaseService
from rasme_shared_core.sales import SalesService, SalesValidationError


class CoreInvariantReleaseFixTests(unittest.TestCase):
    def test_invoice_aggregates_same_source_allocations_across_lines(self):
        service = object.__new__(SalesService)
        service.inventory_service = SimpleNamespace(
            get_source_balance=lambda source_id, warehouse_id, bucket: 10
        )
        allocations_per_line = {
            "line-1": [{"source_id": "source-a", "base_quantity": "8"}],
            "line-2": [{"source_id": "source-a", "base_quantity": "8"}],
        }
        service._validated_allocations = lambda data, warehouse_id, require=True: allocations_per_line[data["id"]]
        service.database = SimpleNamespace(transaction=lambda: self.fail("must fail before updates"))
        lines = [
            {"id": "line-1", "allocations_json": "[]"},
            {"id": "line-2", "allocations_json": "[]"},
        ]
        with self.assertRaisesRegex(SalesValidationError, "جمع تخصیص‌های این فاکتور"):
            service._validate_invoice_allocations("invoice-1", lines, "warehouse-1")

    def test_purchase_freight_paid_by_shop_does_not_inflate_supplier_payable(self):
        service = object.__new__(PurchaseService)
        normalized = {
            "to_depot": {"actual_payer_type": "فروشگاه", "shop_share_amount": 5000},
            "depot_to_warehouse": {"actual_payer_type": "تأمین‌کننده", "shop_share_amount": 1200},
        }
        service._normalize_transport_cost = lambda raw, code: normalized[code]
        costs, payable_freight = service._snapshot_transport_costs({
            "transport_costs": {"to_depot": {}, "depot_to_warehouse": {}}
        })
        self.assertEqual(len(costs), 2)
        self.assertEqual(payable_freight, 1200)

    def test_sales_freight_paid_directly_by_customer_does_not_inflate_receivable(self):
        service = object.__new__(SalesService)
        normalized = {
            "to_depot": {"actual_payer_type": "مشتری", "customer_share_amount": 5000},
            "depot_to_warehouse": {"actual_payer_type": "فروشگاه", "customer_share_amount": 1200},
        }
        service._normalize_transport_cost = lambda raw, code: normalized[code]
        costs, customer_reimbursement = service._snapshot_transport_costs({
            "transport_costs": {"to_depot": {}, "depot_to_warehouse": {}}
        })
        self.assertEqual(len(costs), 2)
        self.assertEqual(customer_reimbursement, 1200)

    def test_financial_year_is_not_implicitly_closed_after_nowruz(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db = SimpleNamespace(path=str(Path(temp_dir) / "test.db"))
            # Missing state means no explicit year close has been recorded.
            assert_fiscal_period_open(db, "2027-03-22", ValueError)
            state_path = Path(temp_dir) / "fiscal_year_state.json"
            state_path.write_text(json.dumps({"closed_through": "2027-03-20"}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "سال مالی بسته‌شده"):
                assert_fiscal_period_open(db, "2027-03-20", ValueError)
            assert_fiscal_period_open(db, "2027-03-21", ValueError)

    def test_license_clock_rollback_fails_closed_and_keeps_high_watermark(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            store = LicenseStore(str(Path(temp_dir) / "product_license.json"))
            service = LicenseService("rasme_kasebi", "device-test", store, clock=lambda: datetime(2026, 12, 24, tzinfo=timezone.utc))
            first_seen = datetime(2026, 12, 24, 0, 0, tzinfo=timezone.utc)
            self.assertIsNone(service._clock_guard_evaluation(first_seen))
            state_path = Path(temp_dir) / "license_clock_state.json"
            saved_before = json.loads(state_path.read_text(encoding="utf-8"))["last_seen_utc"]
            locked = service._clock_guard_evaluation(first_seen - timedelta(minutes=5))
            self.assertEqual(locked.status, "clock_rollback_locked")
            saved_after = json.loads(state_path.read_text(encoding="utf-8"))["last_seen_utc"]
            self.assertEqual(saved_before, saved_after)


    def _inventory_purchase(self, service, purchase_id, line_id, cost_minor, quantity="10", warehouse_id="warehouse-1", purchase_date="2026-12-01"):
        line = {
            "id": line_id, "product_id": "product-test", "product_name": "کالای آزمایشی",
            "base_unit_id": "kg", "base_unit_name": "کیلو", "base_quantity": quantity,
            "net_tax_basis_minor": cost_minor, "capitalized_freight_minor": 0,
        }
        return service.register_purchase_source(
            purchase_id, "خرید-" + purchase_id, line, "supplier-test", "تأمین‌کننده آزمایشی",
            warehouse_id, "انبار آزمایشی", "test-user", purchase_date=purchase_date
        )

    def test_moving_average_costs_sales_from_two_different_purchase_layers(self):
        db = InventoryDatabase(":memory:")
        try:
            db.initialize()
            inventory = InventoryService(db)
            source_a = self._inventory_purchase(inventory, "purchase-a", "line-a", 10000, "10", purchase_date="2026-12-01")
            source_b = self._inventory_purchase(inventory, "purchase-b", "line-b", 30000, "10", purchase_date="2026-12-02")
            for source_id, suffix in ((source_a, "a"), (source_b, "b")):
                result = inventory.issue_sale_quantity(
                    source_id, "warehouse-1", "انبار آزمایشی", "10", "فروش-" + suffix,
                    "sales-line-" + suffix, "customer-test", "مشتری آزمایشی", "test-user",
                    idempotency_key="sales-event-" + suffix
                )
                self.assertEqual(result["valuation_status"], "ثبت‌شده")
            cogs = db.connection.execute(
                "SELECT COALESCE(SUM(-value_delta_minor),0) FROM inventory_valuation_ledger WHERE event_type='فروش'"
            ).fetchone()[0]
            self.assertEqual(cogs, 40000)
            totals = db.connection.execute(
                "SELECT decimal_sum(quantity_delta),COALESCE(SUM(value_delta_minor),0) FROM inventory_valuation_ledger WHERE product_id='product-test' AND warehouse_id='warehouse-1'"
            ).fetchone()
            self.assertEqual(str(totals[0]), "0")
            self.assertEqual(totals[1], 0)
        finally:
            db.close()

    def test_waste_and_stocktake_variance_change_valuation_before_sale(self):
        db = InventoryDatabase(":memory:")
        try:
            db.initialize()
            inventory = InventoryService(db)
            source_id = self._inventory_purchase(inventory, "purchase-c", "line-c", 100000, "100")
            inventory.record_waste(source_id, "warehouse-1", "انبار آزمایشی", "10", "test-user", "ضایعات آزمایشی", "قابل برداشت")
            after_waste = db.connection.execute(
                "SELECT decimal_sum(quantity_delta),COALESCE(SUM(value_delta_minor),0) FROM inventory_valuation_ledger WHERE product_id='product-test' AND warehouse_id='warehouse-1'"
            ).fetchone()
            self.assertEqual(str(after_waste[0]), "90")
            self.assertEqual(after_waste[1], 90000)
            inventory.stocktake(source_id, "warehouse-1", "انبار آزمایشی", "100", "test-user", "اختلاف شمارش آزمایشی")
            after_stocktake = db.connection.execute(
                "SELECT decimal_sum(quantity_delta),COALESCE(SUM(value_delta_minor),0) FROM inventory_valuation_ledger WHERE product_id='product-test' AND warehouse_id='warehouse-1'"
            ).fetchone()
            self.assertEqual(str(after_stocktake[0]), "100")
            self.assertEqual(after_stocktake[1], 100000)
            inventory.release_quarantine(source_id, "warehouse-1", "انبار آزمایشی", "10", "test-user", "آزادسازی آزمایشی")
            sale = inventory.issue_sale_quantity(
                source_id, "warehouse-1", "انبار آزمایشی", "100", "فروش-پس-از-تعدیل",
                "sales-line-adjusted", "customer-test", "مشتری آزمایشی", "test-user",
                idempotency_key="sales-event-adjusted"
            )
            self.assertEqual(sale["valuation_status"], "ثبت‌شده")
            cogs = db.connection.execute(
                "SELECT COALESCE(SUM(-value_delta_minor),0) FROM inventory_valuation_ledger WHERE event_type='فروش'"
            ).fetchone()[0]
            self.assertEqual(cogs, 100000)
            final_pool = db.connection.execute(
                "SELECT decimal_sum(quantity_delta),COALESCE(SUM(value_delta_minor),0) FROM inventory_valuation_ledger WHERE product_id='product-test' AND warehouse_id='warehouse-1'"
            ).fetchone()
            self.assertEqual(str(final_pool[0]), "0")
            self.assertEqual(final_pool[1], 0)
        finally:
            db.close()


    def test_trial_to_perpetual_license_upgrade_on_same_device_is_accepted(self):
        now = datetime(2026, 12, 24, 0, 0, tzinfo=timezone.utc)
        payloads = {
            "trial-token": {
                "license_id": "trial-1", "license_type": "trial", "modules": ["sales"],
                "expires_at": (now + timedelta(days=1)).isoformat(), "organization_id": "org-1",
                "device_id": "device-1", "product_id": "rasme_kasebi", "base_license_id": None,
                "issued_at": (now - timedelta(days=1)).isoformat(), "not_before": (now - timedelta(days=1)).isoformat(),
            },
            "perpetual-token": {
                "license_id": "perpetual-2", "license_type": "perpetual", "modules": ["sales"],
                "expires_at": None, "organization_id": "org-1", "device_id": "device-1",
                "product_id": "rasme_kasebi", "base_license_id": None,
                "issued_at": (now - timedelta(minutes=1)).isoformat(), "not_before": (now - timedelta(minutes=1)).isoformat(),
            },
        }
        class FakeVerifier:
            def __init__(self, *args, **kwargs): self._now = now
            def clock(self): return self._now
            def verify_token(self, token):
                if token not in payloads:
                    raise ValueError("bad token")
                return dict(payloads[token])
        with tempfile.TemporaryDirectory() as temp_dir:
            store = LicenseStore(str(Path(temp_dir) / "product_license.json"))
            service = LicenseService(
                "rasme_kasebi", "device-1", store, public_key={"test": True},
                enforcement_enabled=True, clock=lambda: now,
            )
            with mock.patch("rasme_shared_core.licensing.LicenseVerifier", FakeVerifier):
                service.install_token("trial-token")
                service.install_token("perpetual-token")
            self.assertEqual(store.read_tokens(), ["perpetual-token"])
            self.assertEqual(payloads[store.read_tokens()[0]]["license_type"], "perpetual")


    def test_inventory_valuation_reversals_and_waste_post_expected_gl_accounts(self):
        accounting_db = AccountingDatabase(":memory:")
        inventory_db = InventoryDatabase(":memory:")
        try:
            accounting_db.initialize()
            inventory_db.initialize()
            inventory = InventoryService(inventory_db)
            source_id = self._inventory_purchase(
                inventory, "purchase-gl", "line-gl", 10000, "10", purchase_date="2026-12-01"
            )
            occurred = "2026-12-24T00:00:00+00:00"
            accounting = AccountingService(accounting_db)
            accounting.inventory_valuation_service = inventory
            # Compensating valuation events may post only when their original
            # inventory valuation journal actually exists and is still active.
            original_journals = [
                {
                    "jalali_date": "1405/10/03", "gregorian_date": "2026-12-24",
                    "description": "اصل بهای تمام‌شده فروش برای آزمون", "source_module": "test",
                    "source_type": "test_original_valuation", "source_id": "sale-original",
                    "source_document_no_snapshot": "TEST-SALE", "currency_code": "IRT",
                    "idempotency_key": "inventory-valuation:sale-original",
                    "lines": [
                        {"account_id": "system-account-5250", "debit_minor": 20000, "description": "بهای فروش"},
                        {"account_id": "system-account-1141", "credit_minor": 20000, "description": "موجودی"},
                    ],
                },
                {
                    "jalali_date": "1405/10/03", "gregorian_date": "2026-12-24",
                    "description": "اصل ارزش خرید برای آزمون", "source_module": "test",
                    "source_type": "test_original_valuation", "source_id": "purchase-original",
                    "source_document_no_snapshot": "TEST-PURCHASE", "currency_code": "IRT",
                    "idempotency_key": "inventory-valuation:purchase-original",
                    "lines": [
                        {"account_id": "system-account-1141", "debit_minor": 10000, "description": "موجودی"},
                        {"account_id": "system-account-1160", "credit_minor": 10000, "description": "خرید"},
                    ],
                },
            ]
            with accounting_db.transaction() as conn:
                for payload in original_journals:
                    accounting._create_posted_journal_in_transaction(conn, payload, "test-user")
            events = [
                ("reversal-sale", "برگشت ارزش‌گذاری در اصلاح فاکتور فروش", "10", 20000,
                 {"reverses_valuation_event_key": "sale-original"}),
                ("reversal-purchase", "برگشت ارزش‌گذاری در حذف فاکتور خرید", "-10", -10000,
                 {"reverses_valuation_event_key": "purchase-original"}),
                ("waste-gl", "ثبت ضایعات", "-1", -1000, {"document_no": "WASTE-TEST"}),
            ]
            with inventory_db.transaction() as conn:
                for key, event_type, quantity, value, details in events:
                    conn.execute(
                        """INSERT INTO inventory_valuation_ledger(
                            id,event_key,product_id,warehouse_id,source_id,event_type,quantity_delta,
                            value_delta_minor,unit_cost_minor,occurred_at,actor_user_id,details_json
                        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                        ("id-" + key, key, "product-test", "warehouse-1", source_id, event_type,
                         quantity, value, "1000", occurred, "test-user", json.dumps(details, ensure_ascii=False))
                    )
            self.assertEqual(accounting._sync_inventory_valuation_journals(actor_user_id="test-user"), 3)
            journals = {
                row["source_type"]: row["id"]
                for row in accounting_db.connection.execute(
                    "SELECT id,source_type FROM accounting_journals WHERE status='posted' AND source_type LIKE 'inventory_valuation_%'"
                ).fetchall()
            }
            expected = {
                "inventory_valuation_برگشت ارزش‌گذاری در اصلاح فاکتور فروش": ("1141", "5250", 20000),
                "inventory_valuation_برگشت ارزش‌گذاری در حذف فاکتور خرید": ("1160", "1141", 10000),
                "inventory_valuation_ثبت ضایعات": ("5300", "1141", 1000),
            }
            self.assertEqual(set(journals), set(expected))
            for source_type, (debit_code, credit_code, amount) in expected.items():
                rows = accounting_db.connection.execute(
                    """SELECT a.account_code,l.debit_minor,l.credit_minor
                       FROM accounting_journal_lines l JOIN chart_of_accounts a ON a.id=l.account_id
                       WHERE l.journal_id=?""", (journals[source_type],)
                ).fetchall()
                debits = [row for row in rows if row["account_code"] == debit_code and row["debit_minor"] == amount]
                credits = [row for row in rows if row["account_code"] == credit_code and row["credit_minor"] == amount]
                self.assertEqual(len(debits), 1, source_type)
                self.assertEqual(len(credits), 1, source_type)
        finally:
            inventory_db.close()
            accounting_db.close()

    def test_legacy_inventory_valuation_repairs_are_posted_to_inventory_and_purchase_clearing(self):
        accounting_db = AccountingDatabase(":memory:")
        inventory_db = InventoryDatabase(":memory:")
        try:
            accounting_db.initialize()
            inventory_db.initialize()
            inventory = InventoryService(inventory_db)
            source_zero = self._inventory_purchase(
                inventory, "legacy-zero-cost-purchase", "legacy-zero-line", 7000, "10",
                warehouse_id="warehouse-legacy-zero", purchase_date="2026-12-01"
            )
            source_missing = self._inventory_purchase(
                inventory, "legacy-missing-layer-purchase", "legacy-missing-line", 9000, "10",
                warehouse_id="warehouse-legacy-missing", purchase_date="2026-12-02"
            )
            # Reconstruct the two known legacy conditions on an isolated DB:
            # (a) a quantity layer whose value was zero; (b) physical stock with
            # no valuation layer at all. Production ledgers remain immutable.
            with inventory_db.transaction() as conn:
                conn.execute("DROP TRIGGER IF EXISTS trg_inventory_valuation_ledger_no_update")
                conn.execute("DROP TRIGGER IF EXISTS trg_inventory_valuation_ledger_no_delete")
                conn.execute(
                    "UPDATE inventory_valuation_ledger SET value_delta_minor=0 "
                    "WHERE source_id=? AND event_type='خرید'", (source_zero,)
                )
                conn.execute(
                    "DELETE FROM inventory_valuation_ledger WHERE source_id=? AND event_type='خرید'",
                    (source_missing,)
                )
                occurred = "2026-12-24T00:00:00+00:00"
                repairs = [
                    ("legacy-zero-cost-repair-test", source_zero, "warehouse-legacy-zero",
                     "تکمیل بهای لایهٔ موجودی قدیمی", "0", 7000,
                     {"source_document_no": "خرید-legacy-zero-cost-purchase", "repair_type": "legacy_zero_cost_layer_value_only"}),
                    ("legacy-missing-layer-repair-test", source_missing, "warehouse-legacy-missing",
                     "اصلاح ارزش‌گذاری موجودی قدیمی", "10", 9000,
                     {"source_document_no": "خرید-legacy-missing-layer-purchase", "repair_type": "legacy_owned_stock_missing_valuation_layer"}),
                ]
                for event_key, source_id, warehouse_id, event_type, quantity, value, details in repairs:
                    conn.execute("""INSERT INTO inventory_valuation_ledger(
                        id,event_key,product_id,warehouse_id,source_id,event_type,quantity_delta,
                        value_delta_minor,unit_cost_minor,occurred_at,actor_user_id,details_json
                    ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                        ("id-" + event_key, event_key, "product-test", warehouse_id, source_id,
                         event_type, quantity, value, "700" if value == 7000 else "900",
                         occurred, "test-user", json.dumps(details, ensure_ascii=False)))

            invoices = {
                "legacy-zero-cost-purchase": {
                    "id": "legacy-zero-cost-purchase", "document_no": "BUY-LEGACY-ZERO",
                    "status": "تأییدشده", "supplier_party_id": "supplier-test",
                    "supplier_name_snapshot": "تأمین‌کننده آزمایشی", "base_currency": "IRT",
                    "final_amount_minor": 7000, "input_vat_credit_minor": 0,
                    "jalali_date": "1405/09/10", "gregorian_date": "2026-12-01",
                    "lines": [{"id": "legacy-zero-line"}],
                },
                "legacy-missing-layer-purchase": {
                    "id": "legacy-missing-layer-purchase", "document_no": "BUY-LEGACY-MISSING",
                    "status": "تأییدشده", "supplier_party_id": "supplier-test",
                    "supplier_name_snapshot": "تأمین‌کننده آزمایشی", "base_currency": "IRT",
                    "final_amount_minor": 9000, "input_vat_credit_minor": 0,
                    "jalali_date": "1405/09/11", "gregorian_date": "2026-12-02",
                    "lines": [{"id": "legacy-missing-line"}],
                },
            }
            class PurchaseServiceStub:
                def list_invoices(self, status=None):
                    return [dict(invoice) for invoice in invoices.values()]
                def get_invoice(self, invoice_id):
                    return dict(invoices.get(str(invoice_id), {})) or None
                def list_returns(self):
                    return []

            accounting = AccountingService(accounting_db)
            accounting.inventory_valuation_service = inventory
            # These repair rows are each standalone balanced reclassification
            # entries; inspect the inventory and purchase-clearing legs directly.
            first_sync = accounting._sync_inventory_valuation_journals(
                purchase_service=PurchaseServiceStub(), actor_user_id="test-user"
            )
            self.assertEqual(first_sync, 2)
            balances = {
                str(row["account_code"]): int(row["debit_total"] or 0) - int(row["credit_total"] or 0)
                for row in accounting_db.connection.execute("""SELECT a.account_code,
                    SUM(l.debit_minor) debit_total,SUM(l.credit_minor) credit_total
                    FROM accounting_journal_lines l JOIN chart_of_accounts a ON a.id=l.account_id
                    JOIN accounting_journals j ON j.id=l.journal_id WHERE j.status='posted'
                    GROUP BY a.account_code""").fetchall()
            }
            self.assertEqual(balances.get("1141"), 16000)
            self.assertEqual(balances.get("1160"), -16000)
            repair_journals = accounting_db.connection.execute("""SELECT COUNT(*) FROM accounting_journals
                WHERE status='posted' AND source_type IN (
                    'inventory_valuation_تکمیل بهای لایهٔ موجودی قدیمی',
                    'inventory_valuation_اصلاح ارزش‌گذاری موجودی قدیمی')""").fetchone()[0]
            self.assertEqual(repair_journals, 2)
            # Re-sync is idempotent and cannot capitalize either repair twice.
            repeat = accounting._sync_inventory_valuation_journals(
                purchase_service=PurchaseServiceStub(), actor_user_id="test-user"
            )
            self.assertEqual(repeat, 0)
        finally:
            inventory_db.close()
            accounting_db.close()

    def test_persian_bulk_import_template_filenames_match_runtime_contract(self):
        from rasme_shared_core.bulk_import import PARTY_TEMPLATE_NAME, PRODUCT_TEMPLATE_NAME
        template_dir = Path(__file__).resolve().parents[1] / "src" / "rasme_kasebi_persian" / "assets" / "import_templates"
        self.assertTrue((template_dir / PARTY_TEMPLATE_NAME).is_file(), PARTY_TEMPLATE_NAME)
        self.assertTrue((template_dir / PRODUCT_TEMPLATE_NAME).is_file(), PRODUCT_TEMPLATE_NAME)
        self.assertEqual(len(list(template_dir.glob("*.xlsx"))), 2)

    def test_accounting_error_class_import_is_available(self):
        # Guard against accidental module/export breakage while editing common core.
        self.assertTrue(issubclass(AccountingValidationError, Exception))


if __name__ == "__main__":
    unittest.main()
