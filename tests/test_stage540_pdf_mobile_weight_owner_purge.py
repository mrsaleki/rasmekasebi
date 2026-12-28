# -*- coding: utf-8 -*-
"""Stage540 safety/regression tests: PDFs, unique mobile identity, weight pricing and owner purge."""
from decimal import Decimal
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rasme_kasebi_persian.ui.report_output_utils import save_html_report_as_pdf, print_table_report
from rasme_kasebi_persian.ui.sales_screen import (
    SalesInvoiceDialog, convert_weight_quantity, preferred_weight_pricing_unit,
)
from rasme_shared_core.document_chain_purge import (
    DocumentChainPurgeError, OwnerDocumentChainPurgeService,
)
from rasme_shared_core.accounting import AccountingDatabase, AccountingService
from rasme_shared_core.catalogs import CatalogDatabase, CatalogService
from rasme_shared_core.financial_setup import FinancialSetupDatabase, FinancialSetupService
from rasme_shared_core.inventory import InventoryDatabase, InventoryService
from rasme_shared_core.parties import PartyDatabase, PartyService, PartyValidationError
from rasme_shared_core.sales import SalesDatabase, SalesService
from rasme_shared_core.sales_workflow import calculate_sales_invoice


class PdfExportTests(unittest.TestCase):
    def test_pdf_helper_creates_validated_pdf_and_reports_success(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            target = Path(temp_dir) / "صورتحساب.pdf"

            def fake_renderer(_html_path, pdf_path):
                Path(pdf_path).write_bytes(b"%PDF-1.4\n" + b"RasmeKasebi test page content\n" * 50)
                return True

            with patch("rasme_kasebi_persian.ui.report_output_utils.filedialog.asksaveasfilename",
                       return_value=str(target)), \
                 patch("rasme_kasebi_persian.ui.local_printing.render_html_to_pdf", side_effect=fake_renderer), \
                 patch("rasme_kasebi_persian.ui.report_output_utils.messagebox.showinfo") as showinfo, \
                 patch("rasme_kasebi_persian.ui.report_output_utils.messagebox.showerror") as showerror:
                result = save_html_report_as_pdf(None, "صورتحساب مالی", "<html><body>test</body></html>")

            self.assertEqual(result, str(target))
            self.assertTrue(target.is_file())
            self.assertTrue(target.read_bytes().startswith(b"%PDF-"))
            self.assertGreater(target.stat().st_size, 500)
            showinfo.assert_called_once()
            showerror.assert_not_called()

    def test_financial_register_pdf_action_routes_to_save_as_pdf_not_browser_preview(self):
        with patch("rasme_kasebi_persian.ui.report_output_utils.save_html_report_as_pdf",
                   return_value="saved.pdf") as save_pdf, \
             patch("rasme_kasebi_persian.ui.local_printing.open_local_html_file") as open_html:
            result = print_table_report(
                None, "فهرست اسناد مالی", ("شماره", "شرح"), (("۱", "سند آزمایشی"),),
                "forest", purpose="pdf",
            )
        self.assertEqual(result, "saved.pdf")
        save_pdf.assert_called_once()
        open_html.assert_not_called()


class MobileUniquenessTests(unittest.TestCase):
    def setUp(self):
        self.db = PartyDatabase(":memory:")
        self.db.initialize()
        self.service = PartyService(self.db)
        self.actor = "stage540-test"

    def tearDown(self):
        self.db.close()

    def _create(self, name, mobile):
        return self.service.create_party(self.actor, {
            "party_type": "حقیقی", "roles": ["customer"],
            "display_name": name, "mobile": mobile,
        })

    def test_international_and_persian_digit_variants_cannot_duplicate_mobile(self):
        self._create("مشتری اول", "09120000101")
        for mobile in ("+98 912 000 0101", "0098-912-000-0101", "۰۹۱۲۰۰۰۰۱۰۱"):
            with self.subTest(mobile=mobile):
                with self.assertRaisesRegex(PartyValidationError, "شماره موبایل قبلاً"):
                    self._create("مشتری با نام دیگر", mobile)

    def test_inactive_party_mobile_is_still_reserved(self):
        first = self._create("مشتری غیرفعال", "09120000102")
        self.db.connection.execute("UPDATE parties SET is_active=0 WHERE id=?", (first["id"],))
        with self.assertRaisesRegex(PartyValidationError, "شماره موبایل قبلاً"):
            self._create("مشتری جدید", "00989120000102")


class WeightPricingTests(unittest.TestCase):
    def test_standard_weight_units_ignore_stale_custom_factors(self):
        gram = {"id": "g", "name": "گرم", "symbol": "g", "dimension": "وزن",
                "weight_to_kg_factor": "1"}  # stale legacy value must not win over canonical unit
        kilogram = {"id": "kg", "name": "کیلوگرم", "symbol": "kg", "dimension": "وزن",
                    "weight_to_kg_factor": "1000"}  # likewise
        self.assertEqual(convert_weight_quantity("1000", gram, kilogram), Decimal("1"))
        dialog = object.__new__(SalesInvoiceDialog)
        self.assertEqual(dialog._weight_factor_to_kg(gram), Decimal("0.001"))
        self.assertEqual(dialog._weight_factor_to_kg(kilogram), Decimal("1"))

    def test_kilogram_is_preferred_and_one_kilo_at_2560000_toman_is_not_multiplied(self):
        gram = {"id": "g", "name": "گرم", "dimension": "وزن", "is_active": 1}
        kg = {"id": "kg", "name": "کیلوگرم", "symbol": "kg", "dimension": "وزن", "is_active": 1}
        self.assertEqual(preferred_weight_pricing_unit([gram, kg], gram)["id"], "kg")
        calculated = calculate_sales_invoice([{
            "product_id": "product", "quantity": "1", "pricing_quantity": "1",
            "pricing_unit_code": "کیلوگرم", "unit_price_minor": 2560000,
            "line_discount_minor": 0, "vat_rate_snapshot": "0", "tax_category": "exempt",
        }])
        self.assertEqual(calculated["gross_minor"], 2560000)
        self.assertEqual(calculated["final_amount_minor"], 2560000)

    def test_manual_weight_unit_does_not_leak_into_next_new_line(self):
        source = (ROOT / "src/rasme_kasebi_persian/ui/sales_screen.py").read_text(encoding="utf-8")
        self.assertIn("self._weight_unit_user_selected = False\n            self._on_package_selected()", source)
        self.assertIn("self._weight_unit_user_selected = False\n        self.add_line_button.configure", source)
        self.assertIn("return Decimal(\"0.001\")", source)


class RealSalesPricingPipelineTests(unittest.TestCase):
    """Exercise the saved-line snapshot plus the exact invoice total calculation."""

    def setUp(self):
        self.databases = []

        def create(database_class):
            database = database_class(":memory:")
            self.databases.append(database)
            database.initialize()
            return database

        self.finance_db = create(FinancialSetupDatabase)
        self.finance = FinancialSetupService(self.finance_db)
        self.parties_db = create(PartyDatabase)
        self.parties = PartyService(self.parties_db)
        self.catalog_db = create(CatalogDatabase)
        self.catalogs = CatalogService(self.catalog_db)
        self.inventory_db = create(InventoryDatabase)
        self.inventory = InventoryService(self.inventory_db)
        self.sales_db = create(SalesDatabase)
        self.sales = SalesService(
            self.sales_db, self.parties, self.catalogs, self.inventory,
            self.catalogs.numbering, self.finance,
        )
        self.finance.save_configuration("IRT", [], "stage540-test")
        self.customer = self.parties.create_party("stage540-test", {
            "party_type": "حقیقی", "roles": ["customer"],
            "display_name": "مشتری آزمون قیمت وزن", "mobile": "09120000991",
        })
        units = self.catalogs.list_units(active_only=True)
        self.gram = next(row for row in units if row.get("name") == "گرم")
        self.kg = next(row for row in units if row.get("name") in ("کیلوگرم", "کیلو"))
        self.product = self.catalogs.create_product({
            "name": "کالای آزمون یک کیلوگرم", "category_id": None,
            "base_unit_id": self.gram["id"],
            "units": [
                {"unit_id": self.gram["id"], "is_sales_unit": True, "is_purchase_unit": True,
                 "conversion_mode": "ثابت", "factor_to_base": "1"},
                {"unit_id": self.kg["id"], "is_sales_unit": True, "is_purchase_unit": True,
                 "conversion_mode": "ثابت", "factor_to_base": "1000"},
            ],
            "packages": [],
        }, "stage540-test")

    def tearDown(self):
        for database in reversed(self.databases):
            try:
                database.close()
            except Exception:
                pass

    def test_snapshot_pipeline_keeps_one_kg_price_unit_as_one_and_total_as_2560000(self):
        raw_line = {
            "product_id": self.product["id"], "sale_unit_id": self.kg["id"],
            "sale_quantity": "1", "base_quantity": "1000",
            "sale_weight_value_snapshot": "1", "sale_weight_unit_id": self.kg["id"],
            "sale_weight_unit_name_snapshot": "کیلوگرم", "price_basis_mode": "وزن",
            "unit_price_minor": 2560000, "line_discount_minor": 0,
            "tax_category": "exempt", "vat_rate_snapshot": "0", "allocations": [],
        }
        _snapshots, calculation_lines = self.sales._snapshot_lines([raw_line], warehouse_id=None)
        invoice = calculate_sales_invoice(calculation_lines)
        self.assertEqual(Decimal(str(calculation_lines[0]["pricing_quantity"])), Decimal("1"))
        self.assertEqual(calculation_lines[0]["pricing_unit_code"], "کیلوگرم")
        self.assertEqual(invoice["gross_minor"], 2560000)
        self.assertEqual(invoice["final_amount_minor"], 2560000)


class FakeAccountingService(object):
    def __init__(self, journal, is_owner=True):
        self.journal = dict(journal)
        self.owner = bool(is_owner)

    def is_system_owner(self, actor_user_id):
        return self.owner and str(actor_user_id) == "main-owner"

    def get_journal(self, journal_id):
        return dict(self.journal) if str(journal_id) == str(self.journal["id"]) else None


class OwnerChainPurgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.data = Path(self.temp.name) / "data"
        self.data.mkdir()
        self.db_path = self.data / "accounting.sqlite3"
        self._make_accounting_db()
        self.journal = {
            "id": "journal-001", "journal_no": "JN-۰۰۱", "source_module": "manual",
            "source_type": "manual_adjustment", "source_id": "", "status": "posted",
        }
        self.accounting = FakeAccountingService(self.journal, is_owner=True)
        self.service = OwnerDocumentChainPurgeService(self.data, self.accounting)

    def tearDown(self):
        self.temp.cleanup()

    def _make_accounting_db(self):
        conn = sqlite3.connect(str(self.db_path))
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript("""
            CREATE TABLE accounting_journals(
                id TEXT PRIMARY KEY, journal_no TEXT NOT NULL, source_module TEXT NOT NULL,
                source_type TEXT NOT NULL, source_id TEXT NOT NULL DEFAULT '', status TEXT NOT NULL
            );
            CREATE TABLE accounting_journal_lines(
                id TEXT PRIMARY KEY, journal_id TEXT NOT NULL REFERENCES accounting_journals(id),
                party_id TEXT NOT NULL DEFAULT '', debit_minor INTEGER NOT NULL DEFAULT 0,
                credit_minor INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE accounting_event_audit(
                id TEXT PRIMARY KEY, journal_id TEXT NOT NULL REFERENCES accounting_journals(id),
                detail TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE parties(id TEXT PRIMARY KEY, display_name TEXT NOT NULL);
            CREATE TRIGGER protect_posted_journal BEFORE DELETE ON accounting_journals
            BEGIN SELECT RAISE(ABORT, 'posted journal is immutable'); END;
            INSERT INTO accounting_journals VALUES('journal-001','JN-۰۰۱','manual','manual_adjustment','','posted');
            INSERT INTO accounting_journal_lines VALUES('line-001','journal-001','party-1',100,0);
            INSERT INTO accounting_event_audit VALUES('audit-001','journal-001','created');
            INSERT INTO parties VALUES('party-1','طرف‌حساب باید باقی بماند');
        """)
        conn.commit()
        conn.close()

    def test_non_owner_and_bad_confirmation_are_rejected_before_backup(self):
        not_owner = OwnerDocumentChainPurgeService(self.data, FakeAccountingService(self.journal, is_owner=False))
        with self.assertRaises(DocumentChainPurgeError):
            not_owner.preview("journal-001", "operator")
        with self.assertRaises(DocumentChainPurgeError):
            self.service.purge("journal-001", "main-owner", "wrong", "اصلاح اشتباه ثبت سند مالی")
        self.assertFalse((self.data / "owner_purge_backups").exists())
        conn = sqlite3.connect(str(self.db_path))
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM accounting_journals").fetchone()[0], 1)
        conn.close()

    def test_owner_purge_removes_transactional_chain_but_keeps_master_and_trigger(self):
        preview = self.service.preview("journal-001", "main-owner")
        self.assertGreaterEqual(preview["total_rows"], 3)
        result = self.service.purge(
            "journal-001", "main-owner", "JN-۰۰۱", "اصلاح اشتباه ثبت سند مالی آزمایشی",
        )
        self.assertTrue(Path(result["backup_directory"]).is_dir())
        self.assertTrue(Path(result["audit_path"]).is_file())
        conn = sqlite3.connect(str(self.db_path))
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM accounting_journals").fetchone()[0], 0)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM accounting_journal_lines").fetchone()[0], 0)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM accounting_event_audit").fetchone()[0], 0)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM parties").fetchone()[0], 1)
        trigger = conn.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND name='protect_posted_journal'").fetchone()
        self.assertIsNotNone(trigger)
        conn.close()
        backup_db = Path(result["backup_directory"]) / "accounting.sqlite3"
        backup = sqlite3.connect(str(backup_db))
        self.assertEqual(backup.execute("SELECT COUNT(*) FROM accounting_journals").fetchone()[0], 1)
        backup.close()

    def test_unsupported_source_type_fails_closed(self):
        journal = dict(self.journal, source_module="cheques", source_type="cheque_lifecycle", source_id="ch-1")
        service = OwnerDocumentChainPurgeService(self.data, FakeAccountingService(journal))
        with self.assertRaisesRegex(DocumentChainPurgeError, "پشتیبانی نمی‌شود"):
            service.preview("journal-001", "main-owner")


if __name__ == "__main__":
    unittest.main()
