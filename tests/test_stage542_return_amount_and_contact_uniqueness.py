# -*- coding: utf-8 -*-
"""Stage542 regressions for return-credit scaling and global phone-field uniqueness."""
from decimal import Decimal
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rasme_shared_core.parties import PartyDatabase, PartyService, PartyValidationError
from rasme_shared_core.sales import SalesService, SalesValidationError
from rasme_shared_core.document_chain_purge import OwnerDocumentChainPurgeService
from rasme_shared_core.inventory import InventoryDatabase, InventoryService, InventoryError


class ContactNumberUniquenessAcrossAllFieldsTests(unittest.TestCase):
    def setUp(self):
        self.db = PartyDatabase(":memory:")
        self.db.initialize()
        self.service = PartyService(self.db)
        self.actor = "stage542-test"

    def tearDown(self):
        self.db.close()

    def create_party(self, name, **phones):
        return self.service.create_party(self.actor, {
            "party_type": "حقیقی", "roles": ["customer"], "display_name": name,
            "phone_primary": phones.get("phone_primary", ""),
            "phone_secondary": phones.get("phone_secondary", ""),
            "mobile": phones.get("mobile", ""),
        })

    def test_primary_phone_cannot_be_reused_as_another_partys_mobile_with_iran_prefix(self):
        self.create_party("طرف حساب اصلی", phone_primary="02112345678")
        with self.assertRaisesRegex(PartyValidationError, "تلفن طرف‌حساب دیگری"):
            self.create_party("طرف حساب دوم", mobile="+98 21 12345678")

    def test_secondary_phone_cannot_be_reused_as_another_partys_mobile(self):
        self.create_party("طرف حساب اول", phone_secondary="09120000111")
        with self.assertRaises(PartyValidationError):
            self.create_party("طرف حساب دوم", mobile="0098-912-000-0111")

    def test_iran_country_prefix_with_or_without_trunk_zero_is_same_number(self):
        self.create_party("طرف حساب اول", phone_primary="09120000114")
        with self.assertRaises(PartyValidationError):
            self.create_party("طرف حساب دوم", phone_secondary="0098 0 912 000 0114")

    def test_same_party_cannot_duplicate_a_number_across_two_contact_fields(self):
        with self.assertRaises(PartyValidationError):
            self.create_party("طرف حساب تکراری", phone_primary="۰۹۱۲۰۰۰۰۱۱۲", mobile="+98 912 000 0112")

    def test_update_cannot_move_a_duplicate_into_a_different_contact_field(self):
        first = self.create_party("طرف حساب اول", phone_secondary="02112345679")
        second = self.create_party("طرف حساب دوم", mobile="09120000113")
        payload = dict(second)
        payload["phone_primary"] = "+98 21 12345679"
        with self.assertRaises(PartyValidationError):
            self.service.update_party(self.actor, second["id"], payload)

    def test_inactive_party_keeps_all_contact_numbers_reserved(self):
        party = self.create_party("طرف حساب غیرفعال", phone_primary="02112345680")
        self.service.set_active(self.actor, party["id"], False)
        with self.assertRaises(PartyValidationError):
            self.create_party("طرف حساب جدید", mobile="0098 21 12345680")


class _FakeCatalogUnits:
    def get_unit(self, unit_id):
        return {
            "g": {"id": "g", "name": "گرم", "symbol": "g", "dimension": "وزن", "weight_to_kg_factor": "0.001"},
            "kg": {"id": "kg", "name": "کیلوگرم", "symbol": "kg", "dimension": "وزن", "weight_to_kg_factor": "1"},
        }.get(str(unit_id or ""))


class ReturnCreditScaleReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("CREATE TABLE sales_returns(id TEXT PRIMARY KEY, sales_invoice_id TEXT NOT NULL)")
        self.service = object.__new__(SalesService)
        self.service.database = SimpleNamespace(connection=self.db)
        self.service.catalog_service = _FakeCatalogUnits()

    def tearDown(self):
        self.db.close()

    @staticmethod
    def line(line_id, amount, weight_snapshot, base_quantity="1000"):
        return {
            "id": line_id, "net_tax_basis_minor": amount, "vat_amount_minor": 0,
            "price_basis_mode": "وزن", "base_unit_dimension_snapshot": "وزن",
            "sale_weight_value_snapshot": str(weight_snapshot), "base_quantity": str(base_quantity),
            "base_unit_id": "g", "sale_weight_unit_id": "kg",
        }

    def test_1000x_weight_snapshot_is_corrected_to_invoice_header_and_return_credit(self):
        row = self.line("line-1", 2560000000, "1000")
        invoice = {"id": "invoice-1", "final_amount_minor": 2560000, "freight_minor": 0, "lines": [row]}
        scales = self.service._return_credit_scales(invoice)
        self.assertEqual(scales["line-1"], Decimal("0.001"))
        self.assertEqual(self.service._scaled_return_amounts(row, scales["line-1"]), (2560000, 0))

    def test_mixed_invoice_corrects_only_the_bad_weight_line(self):
        bad = self.line("line-bad", 2560000000, "1000")
        good = self.line("line-good", 100000, "1")
        invoice = {"id": "invoice-2", "final_amount_minor": 2660000, "freight_minor": 0,
                   "lines": [bad, good]}
        scales = self.service._return_credit_scales(invoice)
        self.assertEqual(scales["line-bad"], Decimal("0.001"))
        self.assertEqual(scales["line-good"], Decimal("1"))
        self.assertEqual(sum(sum(self.service._scaled_return_amounts(line, scales[line["id"]]))
                             for line in invoice["lines"]), 2660000)

    def test_correct_invoice_keeps_scale_one(self):
        row = self.line("line-1", 2560000, "1")
        invoice = {"id": "invoice-3", "final_amount_minor": 2560000, "freight_minor": 0, "lines": [row]}
        self.assertEqual(self.service._return_credit_scales(invoice), {"line-1": Decimal("1")})

    def test_ambiguous_mismatch_is_rejected_not_silently_refunded(self):
        row = self.line("line-1", 3000000, "1")
        invoice = {"id": "invoice-4", "final_amount_minor": 2560000, "freight_minor": 0, "lines": [row]}
        with self.assertRaisesRegex(SalesValidationError, "با مبلغ سربرگ برابر نیست"):
            self.service._return_credit_scales(invoice)

    def test_legacy_scale_correction_refuses_when_a_prior_return_exists(self):
        self.db.execute("INSERT INTO sales_returns VALUES('return-1','invoice-5')")
        row = self.line("line-1", 2560000000, "1000")
        invoice = {"id": "invoice-5", "final_amount_minor": 2560000, "freight_minor": 0, "lines": [row]}
        with self.assertRaisesRegex(SalesValidationError, "مدیر اصلی باید زنجیرهٔ اشتباه را حذف کند"):
            self.service._return_credit_scales(invoice)


class ReturnStockCompensationTests(unittest.TestCase):
    def setUp(self):
        self.db = InventoryDatabase(":memory:")
        self.db.initialize()
        self.inventory = InventoryService(self.db)
        self.source_id = "source-1"
        self.warehouse_id = "warehouse-1"
        with self.db.transaction() as conn:
            conn.execute("""INSERT INTO inventory_sources(
                id,source_line_id,consignment_id,consignment_no,owner_party_id,owner_name,
                product_id,product_code,product_name,cargo_mark,grade,warehouse_id,warehouse_name,
                base_unit_id,base_unit_name,opening_quantity,created_at,source_status,source_type,
                source_document_id,source_document_no,supplier_party_id,supplier_name,commission_mode,
                commission_value,commission_unit_id,commission_unit_name,commission_factor_to_base,
                source_document_date,source_document_created_at,unit_cost_minor
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (self.source_id, "source-line-1", "", "", "", "", "product-1", "", "کالای آزمون",
                 "", "", self.warehouse_id, "انبار آزمون", "kg", "کیلوگرم", "10", "2026-01-01T10:00:00+00:00",
                 "فعال", "خرید", "purchase-1", "PUR-1", "supplier-1", "تأمین‌کننده", "بدون قرارداد", "",
                 "", "", "", "2026-01-01", "2026-01-01T10:00:00+00:00", 1000))
            conn.execute("""INSERT INTO inventory_ledger(
                id,source_id,warehouse_id,warehouse_name,document_id,event_type,quantity_delta,
                stock_state,occurred_at,actor_user_id,details_json
            ) VALUES(?,?,?,?,NULL,'ورود از خرید','10','قابل برداشت','2026-01-01T10:00:00+00:00','tester','{}')""",
                ("opening-ledger", self.source_id, self.warehouse_id, "انبار آزمون"))
            conn.execute("""INSERT INTO inventory_ledger(
                id,source_id,warehouse_id,warehouse_name,document_id,event_type,quantity_delta,
                stock_state,occurred_at,actor_user_id,details_json
            ) VALUES(?,?,?,?,NULL,'فروش','-3','قابل برداشت','2026-01-02T10:00:00+00:00','tester',?)""",
                ("sale-ledger", self.source_id, self.warehouse_id, "انبار آزمون",
                 '{"sales_no":"SAL-1","sales_line_id":"line-1","requested_source_id":"source-1"}'))
            conn.execute("INSERT INTO inventory_external_events VALUES(?,?,?,?,?)",
                         ("sale-event-1", self.source_id, "sale-ledger", "فروش", "2026-01-02T10:00:00+00:00"))
            conn.execute("""INSERT INTO inventory_ledger(
                id,source_id,warehouse_id,warehouse_name,document_id,event_type,quantity_delta,
                stock_state,occurred_at,actor_user_id,details_json
            ) VALUES(?,?,?,?,NULL,'برگشت از فروش','1','قرنطینه','2026-01-03T10:00:00+00:00','tester',?)""",
                ("return-ledger", self.source_id, self.warehouse_id, "انبار آزمون",
                 '{"sales_no":"SAL-1","sales_line_id":"line-1","sales_return_no":"RET-1","sales_return_id":"ret-1"}'))
            conn.execute("INSERT INTO inventory_external_events VALUES(?,?,?,?,?)",
                         ("return-event-1", self.source_id, "return-ledger", "برگشت از فروش", "2026-01-03T10:00:00+00:00"))
            conn.execute("""INSERT INTO inventory_valuation_ledger(
                id,event_key,product_id,warehouse_id,source_id,event_type,quantity_delta,value_delta_minor,
                unit_cost_minor,occurred_at,actor_user_id,details_json
            ) VALUES(?,?,?,?,?,'خرید','10',10000,'1000','2026-01-01T10:00:00+00:00','tester','{}')""",
                ("purchase-value", "purchase:purchase-event-1", "product-1", self.warehouse_id, self.source_id))
            conn.execute("""INSERT INTO inventory_valuation_ledger(
                id,event_key,product_id,warehouse_id,source_id,event_type,quantity_delta,value_delta_minor,
                unit_cost_minor,occurred_at,actor_user_id,details_json
            ) VALUES(?,?,?,?,?,'فروش','-3',-3000,'1000','2026-01-02T10:00:00+00:00','tester',?)""",
                ("sale-value", "sale:sale-event-1", "product-1", self.warehouse_id, self.source_id,
                 '{"sales_no":"SAL-1","sales_line_id":"line-1","requested_source_id":"source-1"}'))
            conn.execute("""INSERT INTO inventory_valuation_ledger(
                id,event_key,product_id,warehouse_id,source_id,event_type,quantity_delta,value_delta_minor,
                unit_cost_minor,occurred_at,actor_user_id,details_json
            ) VALUES(?,?,?,?,?,'برگشت فروش','1',1000,'1000','2026-01-03T10:00:00+00:00','tester',?)""",
                ("return-value", "sales-return:return-event-1", "product-1", self.warehouse_id, self.source_id,
                 '{"sales_no":"SAL-1","sales_line_id":"line-1"}'))
        self.sale_event = {"id": "sale-event-1", "status": "ثبت‌شده", "payload_json":
            '{"source_id":"source-1","base_quantity":"3","sales_no":"SAL-1","sales_line_id":"line-1","warehouse_id":"warehouse-1","warehouse_name":"انبار آزمون","actor_user_id":"tester"}'}
        self.return_event = {"id": "return-event-1", "status": "ثبت‌شده", "payload_json":
            '{"source_id":"source-1","base_quantity":"1","sales_no":"SAL-1","sales_line_id":"line-1","sales_return_no":"RET-1","warehouse_id":"warehouse-1","warehouse_name":"انبار آزمون","stock_state":"قرنطینه","actor_user_id":"tester"}'}

    def tearDown(self):
        self.db.close()

    def test_return_and_sale_compensations_restore_pre_invoice_stock_and_valuation(self):
        reason = "حذف زنجیره فاکتور و برگشت به درخواست مدیر اصلی"
        revision = "owner-chain-purge:j-1:ret-1"
        reversed_returns = self.inventory.reverse_sales_return_stock(
            "ret-1", [self.return_event], "tester", reason, revision,
            sales_invoice_id="inv-1", sales_no="SAL-1")
        self.assertEqual(reversed_returns, 1)
        reversed_sales = self.inventory.reverse_sales_invoice_stock(
            "inv-1", [self.sale_event], "tester", reason, "owner-chain-purge:j-1:inv-1")
        self.assertEqual(reversed_sales, 1)
        quantity = self.db.connection.execute(
            "SELECT decimal_sum(quantity_delta) FROM inventory_ledger WHERE source_id=?", (self.source_id,)).fetchone()[0]
        valued_quantity = self.db.connection.execute(
            "SELECT decimal_sum(quantity_delta) FROM inventory_valuation_ledger WHERE product_id='product-1' "
            "AND event_type<>'تغییر روش ارزش‌گذاری'").fetchone()[0]
        valued_amount = self.db.connection.execute(
            "SELECT COALESCE(SUM(value_delta_minor),0) FROM inventory_valuation_ledger WHERE product_id='product-1'").fetchone()[0]
        self.assertEqual(Decimal(str(quantity)), Decimal("10"))
        self.assertEqual(Decimal(str(valued_quantity)), Decimal("10"))
        self.assertEqual(int(valued_amount), 10000)
        self.assertEqual(self.inventory.reverse_sales_return_stock(
            "ret-1", [self.return_event], "tester", reason, revision,
            sales_invoice_id="inv-1", sales_no="SAL-1"), 0)

    def test_multiple_returns_from_same_invoice_source_are_compensated_as_one_batch(self):
        with self.db.transaction() as conn:
            conn.execute("""INSERT INTO inventory_ledger(
                id,source_id,warehouse_id,warehouse_name,document_id,event_type,quantity_delta,
                stock_state,occurred_at,actor_user_id,details_json
            ) VALUES(?,?,?,?,NULL,'برگشت از فروش','0.5','قرنطینه','2026-01-03T11:00:00+00:00','tester',?)""",
                ("return-ledger-2", self.source_id, self.warehouse_id, "انبار آزمون",
                 '{"sales_no":"SAL-1","sales_line_id":"line-1","sales_return_no":"RET-2","sales_return_id":"ret-2"}'))
            conn.execute("INSERT INTO inventory_external_events VALUES(?,?,?,?,?)",
                         ("return-event-2", self.source_id, "return-ledger-2", "برگشت از فروش", "2026-01-03T11:00:00+00:00"))
            conn.execute("""INSERT INTO inventory_valuation_ledger(
                id,event_key,product_id,warehouse_id,source_id,event_type,quantity_delta,value_delta_minor,
                unit_cost_minor,occurred_at,actor_user_id,details_json
            ) VALUES(?,?,?,?,?,'برگشت فروش','0.5',500,'1000','2026-01-03T11:00:00+00:00','tester',?)""",
                ("return-value-2", "sales-return:return-event-2", "product-1", self.warehouse_id, self.source_id,
                 '{"sales_no":"SAL-1","sales_line_id":"line-1"}'))
        second_return_event = {"id": "return-event-2", "reference_id": "ret-2", "status": "ثبت‌شده",
            "_chain_sales_return_id": "ret-2", "_chain_sales_invoice_id": "inv-1", "_chain_sales_no": "SAL-1",
            "payload_json": '{"source_id":"source-1","base_quantity":"0.5","sales_no":"SAL-1","sales_line_id":"line-1","sales_return_no":"RET-2","warehouse_id":"warehouse-1","warehouse_name":"انبار آزمون","stock_state":"قرنطینه","actor_user_id":"tester"}'}
        first_return_event = dict(self.return_event, reference_id="ret-1", _chain_sales_return_id="ret-1",
            _chain_sales_invoice_id="inv-1", _chain_sales_no="SAL-1")
        reversed_returns = self.inventory.reverse_sales_return_stock(
            "ret-1,ret-2", [first_return_event, second_return_event], "tester",
            "حذف زنجیره فاکتور و دو برگشت توسط مدیر اصلی", "owner-chain-purge:j-2:inv-1",
            sales_invoice_id="inv-1", sales_no="SAL-1")
        self.assertEqual(reversed_returns, 2)
        self.inventory.reverse_sales_invoice_stock(
            "inv-1", [self.sale_event], "tester", "حذف زنجیره فاکتور و دو برگشت توسط مدیر اصلی",
            "owner-chain-purge:j-2:inv-1")
        quantity = self.db.connection.execute(
            "SELECT decimal_sum(quantity_delta) FROM inventory_ledger WHERE source_id=?", (self.source_id,)).fetchone()[0]
        valued_quantity = self.db.connection.execute(
            "SELECT decimal_sum(quantity_delta) FROM inventory_valuation_ledger WHERE product_id='product-1' "
            "AND event_type<>'تغییر روش ارزش‌گذاری'").fetchone()[0]
        valued_amount = self.db.connection.execute(
            "SELECT COALESCE(SUM(value_delta_minor),0) FROM inventory_valuation_ledger WHERE product_id='product-1'").fetchone()[0]
        self.assertEqual(Decimal(str(quantity)), Decimal("10"))
        self.assertEqual(Decimal(str(valued_quantity)), Decimal("10"))
        self.assertEqual(int(valued_amount), 10000)

    def test_return_stock_purge_refuses_if_same_source_was_used_later(self):
        with self.db.transaction() as conn:
            conn.execute("""INSERT INTO inventory_ledger(
                id,source_id,warehouse_id,warehouse_name,document_id,event_type,quantity_delta,
                stock_state,occurred_at,actor_user_id,details_json
            ) VALUES(?,?,?,?,NULL,'فروش','-1','قابل برداشت','2026-01-04T10:00:00+00:00','tester',?)""",
                ("later-sale", self.source_id, self.warehouse_id, "انبار آزمون",
                 '{"sales_no":"SAL-2","sales_line_id":"line-2"}'))
        with self.assertRaisesRegex(InventoryError, "گردش بعدی"):
            self.inventory.reverse_sales_return_stock(
                "ret-1", [self.return_event], "tester",
                "حذف زنجیره برگشت فروش توسط مدیر اصلی", "owner-chain-purge:j-1:ret-1",
                sales_invoice_id="inv-1", sales_no="SAL-1")
        rows = self.db.connection.execute(
            "SELECT COUNT(*) FROM inventory_ledger WHERE event_type='برگشت زنجیره برگشت فروش'").fetchone()[0]
        self.assertEqual(rows, 0)


class ReturnInventoryChainGraphTests(unittest.TestCase):
    """The owner chain collector must include stock/valuation rows generated by a return."""
    def test_invoice_root_collects_return_and_cross_database_stock_rows(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            data = Path(temp_dir)
            sales_path = data / "sales.sqlite3"
            inventory_path = data / "inventory.sqlite3"
            sconn = sqlite3.connect(str(sales_path))
            sconn.executescript("""
                CREATE TABLE sales_invoices(id TEXT PRIMARY KEY, document_no TEXT);
                CREATE TABLE sales_invoice_lines(id TEXT PRIMARY KEY, invoice_id TEXT);
                CREATE TABLE sales_returns(id TEXT PRIMARY KEY, sales_invoice_id TEXT);
                CREATE TABLE sales_return_lines(id TEXT PRIMARY KEY, return_id TEXT, sales_line_id TEXT);
                CREATE TABLE sales_return_outbox(id TEXT PRIMARY KEY, reference_id TEXT, reference_line_id TEXT);
                INSERT INTO sales_invoices VALUES('inv-1','SAL-1');
                INSERT INTO sales_invoice_lines VALUES('line-1','inv-1');
                INSERT INTO sales_returns VALUES('ret-1','inv-1');
                INSERT INTO sales_return_lines VALUES('ret-line-1','ret-1','line-1');
                INSERT INTO sales_return_outbox VALUES('return-event-1','ret-1','ret-line-1');
            """)
            sconn.commit(); sconn.close()
            iconn = sqlite3.connect(str(inventory_path))
            iconn.executescript("""
                CREATE TABLE inventory_external_events(
                    external_event_id TEXT PRIMARY KEY, source_id TEXT, ledger_id TEXT, event_type TEXT, created_at TEXT
                );
                CREATE TABLE inventory_ledger(
                    id TEXT PRIMARY KEY, source_id TEXT, document_id TEXT, event_type TEXT, quantity_delta TEXT, details_json TEXT
                );
                CREATE TABLE inventory_documents(id TEXT PRIMARY KEY, document_no TEXT);
                CREATE TABLE inventory_document_lines(id TEXT PRIMARY KEY, document_id TEXT);
                CREATE TABLE inventory_valuation_ledger(id TEXT PRIMARY KEY, event_key TEXT, details_json TEXT);
                INSERT INTO inventory_external_events VALUES('return-event-1','source-1','return-ledger-1','برگشت از فروش','now');
                INSERT INTO inventory_ledger VALUES('return-ledger-1','source-1','return-doc-1','برگشت از فروش','1000','{}');
                INSERT INTO inventory_documents VALUES('return-doc-1','RET-STOCK-1');
                INSERT INTO inventory_document_lines VALUES('return-doc-line-1','return-doc-1');
                INSERT INTO inventory_valuation_ledger VALUES('return-val-1','sales-return:return-event-1','{}');
                INSERT INTO inventory_ledger VALUES('return-reversal-ledger-1','source-1','return-reversal-doc-1','برگشت زنجیره برگشت فروش','-1000','{"sales_invoice_id":"inv-1","sales_return_id":"ret-1","original_external_event_id":"return-event-1"}');
                INSERT INTO inventory_external_events VALUES('sales-return-chain-purge:owner-chain-purge:j-1:ret-1:return-event-1','source-1','return-reversal-ledger-1','برگشت زنجیره برگشت فروش','now');
                INSERT INTO inventory_documents VALUES('return-reversal-doc-1','RET-REV-STOCK-1');
                INSERT INTO inventory_document_lines VALUES('return-reversal-doc-line-1','return-reversal-doc-1');
                INSERT INTO inventory_ledger VALUES('reversal-ledger-1','source-1','reversal-doc-1','اصلاح فاکتور فروش','1000','{"sales_invoice_id":"inv-1","original_external_event_id":"sale-event-1"}');
                INSERT INTO inventory_external_events VALUES('sales-revision:delete-unpaid:inv-1:sale-event-1','source-1','reversal-ledger-1','اصلاح فاکتور فروش','now');
                INSERT INTO inventory_documents VALUES('reversal-doc-1','REV-STOCK-1');
                INSERT INTO inventory_document_lines VALUES('reversal-doc-line-1','reversal-doc-1');
                INSERT INTO inventory_valuation_ledger VALUES('return-val-reversal-1','sales-return:return-event-1:layer:purge-reversal:owner-chain-purge:j-1:ret-1:0','{"sales_invoice_id":"inv-1","sales_return_id":"ret-1","original_external_event_id":"return-event-1"}');
            """)
            iconn.commit(); iconn.close()
            service = OwnerDocumentChainPurgeService(data, accounting_service=SimpleNamespace())
            roots = [{"path": sales_path.resolve(), "table": "sales_invoices", "id": "inv-1"}]
            records = service._collect_chain(roots, {"sales.sqlite3": sales_path.resolve(), "inventory.sqlite3": inventory_path.resolve()})
            found = {(Path(item["path"]).name, item["table"], item["id"]) for item in records}
            for expected in (
                ("sales.sqlite3", "sales_returns", "ret-1"),
                ("sales.sqlite3", "sales_return_lines", "ret-line-1"),
                ("sales.sqlite3", "sales_return_outbox", "return-event-1"),
                ("inventory.sqlite3", "inventory_external_events", "return-event-1"),
                ("inventory.sqlite3", "inventory_ledger", "return-ledger-1"),
                ("inventory.sqlite3", "inventory_documents", "return-doc-1"),
                ("inventory.sqlite3", "inventory_document_lines", "return-doc-line-1"),
                ("inventory.sqlite3", "inventory_valuation_ledger", "return-val-1"),
                ("inventory.sqlite3", "inventory_ledger", "return-reversal-ledger-1"),
                ("inventory.sqlite3", "inventory_external_events", "sales-return-chain-purge:owner-chain-purge:j-1:ret-1:return-event-1"),
                ("inventory.sqlite3", "inventory_documents", "return-reversal-doc-1"),
                ("inventory.sqlite3", "inventory_document_lines", "return-reversal-doc-line-1"),
                ("inventory.sqlite3", "inventory_valuation_ledger", "return-val-reversal-1"),
                ("inventory.sqlite3", "inventory_ledger", "reversal-ledger-1"),
                ("inventory.sqlite3", "inventory_external_events", "sales-revision:delete-unpaid:inv-1:sale-event-1"),
                ("inventory.sqlite3", "inventory_valuation_ledger", "return-val-1"),
            ):
                self.assertIn(expected, found, expected)
