# -*- coding: utf-8 -*-
"""Integration tests for invoice-specific owner and broker commission rates.

Uses isolated in-memory databases and synthetic parties/consignments only.
No live customer database, bot credentials, or network endpoints are used.
"""
import os
import sqlite3
import tempfile
import unittest
from datetime import date

from rasme_kasebi_persian.core.jalali import gregorian_to_jalali
from rasme_shared_core.catalogs import CatalogDatabase, CatalogService
from rasme_shared_core.consignments import ConsignmentDatabase, ConsignmentService
from rasme_shared_core.financial_setup import FinancialSetupDatabase, FinancialSetupService
from rasme_shared_core.inventory import InventoryDatabase, InventoryService
from rasme_shared_core.parties import PartyDatabase, PartyService
from rasme_shared_core.sales import SalesDatabase, SalesService, SalesValidationError

ACTOR = "commission-rate-test"
GREGORIAN_DATE = "2026-12-27"
_JY, _JM, _JD = gregorian_to_jalali(date.fromisoformat(GREGORIAN_DATE))
JALALI_DATE = "{:04d}/{:02d}/{:02d}".format(_JY, _JM, _JD)


class InvoiceCommissionRateOverrideTests(unittest.TestCase):
    def setUp(self):
        self.databases = []

        def create_db(database_class):
            database = database_class(":memory:")
            self.databases.append(database)
            database.initialize()
            return database

        self.finance_db = create_db(FinancialSetupDatabase)
        self.finance = FinancialSetupService(self.finance_db)
        self.parties_db = create_db(PartyDatabase)
        self.parties = PartyService(self.parties_db)
        self.catalog_db = create_db(CatalogDatabase)
        self.catalog = CatalogService(self.catalog_db)
        self.inventory_db = create_db(InventoryDatabase)
        self.inventory = InventoryService(self.inventory_db)
        self.consignment_db = create_db(ConsignmentDatabase)
        self.consignments = ConsignmentService(
            self.consignment_db, self.parties, self.catalog, self.catalog.numbering,
            inventory_service=self.inventory,
        )
        self.sales_db = create_db(SalesDatabase)
        self.sales = SalesService(
            self.sales_db, self.parties, self.catalog, self.inventory,
            self.catalog.numbering, self.finance,
        )
        self.finance.save_configuration("IRT", [], ACTOR)

        self.owner = self.parties.create_party(ACTOR, {
            "party_type": "حقیقی", "roles": ["cargo_owner"],
            "display_name": "صاحب جنس آزمون", "mobile": "09120000111",
        })
        self.customer = self.parties.create_party(ACTOR, {
            "party_type": "حقیقی", "roles": ["customer"],
            "display_name": "مشتری آزمون", "mobile": "09120000112",
        })
        self.broker = self.parties.create_party(ACTOR, {
            "party_type": "حقیقی", "roles": ["broker"],
            "display_name": "واسطه آزمون", "mobile": "09120000113",
        })
        self.sales.save_broker_profile(self.broker["id"], "1", ACTOR)

        self.kg = {item["name"]: item for item in self.catalog.list_units()}["کیلوگرم"]
        self.product = self.catalog.create_product({
            "name": "جنس آزمایشی حق‌العمل", "category_id": None,
            "base_unit_id": self.kg["id"],
            "units": [{"unit_id": self.kg["id"], "is_sales_unit": True,
                       "is_purchase_unit": True, "conversion_mode": "ثابت",
                       "factor_to_base": "1"}],
            "packages": [],
        }, ACTOR)
        self.warehouse = self.catalog.create_warehouse(
            {"name": "انبار آزمایش حق‌العمل", "address": "آزمایشی"}, ACTOR,
        )
        consignment = self.consignments.create_draft({
            "owner_party_id": self.owner["id"],
            "warehouse_id": self.warehouse["id"],
            "jalali_date": JALALI_DATE,
            "waybill_reference_no": "TEST-COMMISSION",
            "notes": "آزمون حفظ قرارداد محموله",
            "transport_costs": {},
            "lines": [{
                "product_id": self.product["id"],
                "delivery_unit_id": self.kg["id"],
                "delivered_quantity": "20",
                "commission_mode": "درصد از فروش خالص",
                "commission_value": "5",
                "commission_unit_id": self.kg["id"],
                "cargo_mark": "بار آزمون",
            }],
        }, ACTOR)
        self.consignments.confirm(consignment["id"], ACTOR)

    def tearDown(self):
        for database in reversed(self.databases):
            try:
                database.close()
            except Exception:
                pass

    def _make_sale_line(self, quantity="2", price_minor=1000):
        sellable = self.sales.get_sellable_sources(self.product["id"], self.warehouse["id"])
        consignment_sources = [row for row in sellable if row.get("source_type") == "امانی"]
        self.assertTrue(consignment_sources, "test fixture must expose a sellable consignment lot")
        allocations = self.sales.prepare_source_allocations(
            self.product["id"], self.warehouse["id"], quantity,
            existing_allocations=(), preferred_source_ids=[consignment_sources[0]["source_id"]],
        )
        return {
            "product_id": self.product["id"],
            "product_name_snapshot": self.product["name"],
            "sale_unit_id": self.kg["id"],
            "sale_unit_name_snapshot": "کیلوگرم",
            "sale_quantity": quantity,
            "base_quantity": quantity,
            "sale_weight_value_snapshot": quantity,
            "sale_weight_unit_id": self.kg["id"],
            "sale_weight_unit_name_snapshot": "کیلوگرم",
            "price_basis_mode": "وزن",
            "cargo_mark": "بار آزمون",
            "unit_price_minor": price_minor,
            "line_discount_minor": 0,
            "vat_rate_snapshot": "0",
            "tax_category": "exempt",
            "output_vat": False,
            "allocations": allocations,
        }

    def _create_and_confirm_sale(self, owner_rate, broker_rate):
        payload = {
            "customer_party_id": self.customer["id"],
            "warehouse_id": self.warehouse["id"],
            "jalali_date": JALALI_DATE,
            "gregorian_date": GREGORIAN_DATE,
            "notes": "آزمون نرخ اختصاصی فاکتور",
            "lines": [self._make_sale_line()],
            "transport_costs": [],
            "document_discount_minor": 0,
            "customer_club_discount_minor": 0,
            "customer_club_credit_minor": 0,
            "owner_commission_rate_percent": owner_rate,
            "broker_party_id": self.broker["id"],
            "broker_rate_percent": broker_rate,
        }
        invoice = self.sales.create_draft(payload, ACTOR)
        self.assertEqual(invoice["owner_commission_rate_percent"], owner_rate)
        self.assertEqual(invoice["broker_rate_percent"], broker_rate)
        return self.sales.confirm_invoice(invoice["id"], ACTOR)

    def test_owner_commission_rate_is_overridden_per_invoice_without_changing_cargo_contract(self):
        first = self._create_and_confirm_sale("7", "2")
        second = self._create_and_confirm_sale("4", "3")

        rows = self.sales_db.connection.execute(
            "SELECT invoice_id,commission_value,commission_amount_minor,owner_payable_minor "
            "FROM sales_commission_entries ORDER BY rowid"
        ).fetchall()
        self.assertEqual(len(rows), 2)
        self.assertEqual([row["commission_value"] for row in rows], ["7", "4"])
        self.assertEqual([int(row["commission_amount_minor"]) for row in rows], [140, 80])
        self.assertEqual([int(row["owner_payable_minor"]) for row in rows], [1860, 1920])
        self.assertEqual(rows[0]["invoice_id"], first["id"])
        self.assertEqual(rows[1]["invoice_id"], second["id"])

        source = self.inventory_db.connection.execute(
            "SELECT commission_mode,commission_value FROM inventory_sources WHERE source_status='فعال' LIMIT 1"
        ).fetchone()
        self.assertEqual(source["commission_mode"], "درصد از فروش خالص")
        self.assertEqual(source["commission_value"], "5")
        self.assertEqual(first["owner_commission_rate_percent"], "7")
        self.assertEqual(second["owner_commission_rate_percent"], "4")

    def test_blank_invoice_rate_keeps_commission_rate_defined_at_consignment_entry(self):
        invoice = self._create_and_confirm_sale("", "1")
        row = self.sales_db.connection.execute(
            "SELECT commission_value,commission_amount_minor FROM sales_commission_entries WHERE invoice_id=?",
            (invoice["id"],),
        ).fetchone()
        self.assertEqual(row["commission_value"], "5")
        self.assertEqual(int(row["commission_amount_minor"]), 100)
        self.assertEqual(invoice["owner_commission_rate_percent"], "")

    def test_broker_rate_is_saved_and_calculated_per_invoice_without_changing_profile_default(self):
        first = self._create_and_confirm_sale("7", "2")
        second = self._create_and_confirm_sale("4", "3")
        entries = self.sales_db.connection.execute(
            "SELECT invoice_id,rate_percent,basis_minor,commission_amount_minor "
            "FROM sales_broker_commission_entries ORDER BY created_at,id"
        ).fetchall()
        self.assertEqual(len(entries), 2)
        self.assertEqual([row["rate_percent"] for row in entries], ["2", "3"])
        self.assertEqual([int(row["basis_minor"]) for row in entries], [2000, 2000])
        self.assertEqual([int(row["commission_amount_minor"]) for row in entries], [40, 60])
        self.assertEqual(entries[0]["invoice_id"], first["id"])
        self.assertEqual(entries[1]["invoice_id"], second["id"])
        profile = self.sales_db.connection.execute(
            "SELECT default_rate_percent FROM sales_broker_profiles WHERE party_id=?",
            (self.broker["id"],),
        ).fetchone()
        self.assertEqual(profile["default_rate_percent"], "1")

    def test_editing_a_draft_changes_rates_for_that_invoice_only(self):
        payload = {
            "customer_party_id": self.customer["id"],
            "warehouse_id": self.warehouse["id"],
            "jalali_date": JALALI_DATE,
            "gregorian_date": GREGORIAN_DATE,
            "notes": "آزمون تغییر درصد در پیش‌نویس",
            "lines": [self._make_sale_line()],
            "transport_costs": [],
            "document_discount_minor": 0,
            "customer_club_discount_minor": 0,
            "customer_club_credit_minor": 0,
            "owner_commission_rate_percent": "7",
            "broker_party_id": self.broker["id"],
            "broker_rate_percent": "2",
        }
        draft = self.sales.create_draft(payload, ACTOR)
        payload["owner_commission_rate_percent"] = "4"
        payload["broker_rate_percent"] = "3"
        updated = self.sales.update_draft(draft["id"], payload, ACTOR)
        self.assertEqual(updated["owner_commission_rate_percent"], "4")
        self.assertEqual(updated["broker_rate_percent"], "3")
        confirmed = self.sales.confirm_invoice(updated["id"], ACTOR)
        self.assertEqual(confirmed["owner_commission_rate_percent"], "4")
        owner_entry = self.sales_db.connection.execute(
            "SELECT commission_value,commission_amount_minor FROM sales_commission_entries WHERE invoice_id=?",
            (confirmed["id"],),
        ).fetchone()
        broker_entry = self.sales_db.connection.execute(
            "SELECT rate_percent,commission_amount_minor FROM sales_broker_commission_entries WHERE invoice_id=?",
            (confirmed["id"],),
        ).fetchone()
        self.assertEqual(owner_entry["commission_value"], "4")
        self.assertEqual(int(owner_entry["commission_amount_minor"]), 80)
        self.assertEqual(broker_entry["rate_percent"], "3")
        self.assertEqual(int(broker_entry["commission_amount_minor"]), 60)

    def test_invalid_invoice_owner_commission_rates_are_rejected(self):
        for value in ("0", "100.01", "-1", "abc"):
            with self.subTest(value=value):
                with self.assertRaises(SalesValidationError):
                    self.sales._normalize_invoice_owner_commission_rate(value)
        self.assertEqual(self.sales._normalize_invoice_owner_commission_rate("۷٫۵"), "7.5")

    def test_schema_adds_invoice_owner_rate_column(self):
        columns = {row[1] for row in self.sales_db.connection.execute("PRAGMA table_info(sales_invoices)")}
        self.assertIn("owner_commission_rate_percent", columns)
        self.assertEqual(int(self.sales_db.connection.execute("PRAGMA user_version").fetchone()[0]), 19)


if __name__ == "__main__":
    unittest.main()
