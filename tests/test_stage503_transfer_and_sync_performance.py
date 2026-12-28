# -*- coding: utf-8 -*-
"""Stage503 regression coverage for warehouse transfer value and batch sync cost."""
import tempfile
import unittest
from pathlib import Path

from rasme_shared_core.accounting import AccountingDatabase, AccountingService
from rasme_shared_core.inventory import InventoryDatabase, InventoryService


class Stage503TransferValuationTests(unittest.TestCase):
    @staticmethod
    def _add_source(db, source_id, qty, value_minor, unit_cost_minor):
        conn = db.connection
        conn.execute("""INSERT INTO inventory_sources(
            id,source_line_id,consignment_id,consignment_no,owner_party_id,owner_name,
            product_id,product_code,product_name,warehouse_id,warehouse_name,
            base_unit_id,base_unit_name,opening_quantity,created_at,source_status,
            source_type,source_document_id,unit_cost_minor)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (source_id, "line-" + source_id, "PURCHASE:" + source_id, "BUY-" + source_id,
             "", "موجودی فروشگاه", "product-1", "P1", "کالای آزمایشی", "warehouse-1", "انبار اول",
             "kg", "کیلوگرم", str(qty), "2026-12-24T10:00:00Z", "فعال", "خرید",
             "purchase-" + source_id, str(unit_cost_minor)))
        conn.execute("""INSERT INTO inventory_ledger(
            id,source_id,warehouse_id,warehouse_name,event_type,quantity_delta,
            stock_state,occurred_at,actor_user_id) VALUES(?,?,?,?,?,?,?,?,?)""",
            ("physical-" + source_id, source_id, "warehouse-1", "انبار اول", "ورود از خرید",
             str(qty), "قابل برداشت", "2026-12-24T10:00:00Z", "stage503-test"))
        conn.execute("""INSERT INTO inventory_valuation_ledger(
            id,event_key,product_id,warehouse_id,source_id,event_type,quantity_delta,
            value_delta_minor,unit_cost_minor,occurred_at,actor_user_id,details_json)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            ("value-" + source_id, "value-event-" + source_id, "product-1", "warehouse-1",
             source_id, "خرید", str(qty), int(value_minor), str(unit_cost_minor),
             "2026-12-24T10:00:00Z", "stage503-test", "{}"))

    def test_moving_average_transfer_uses_warehouse_pool_average_and_preserves_total_value(self):
        with tempfile.TemporaryDirectory() as folder:
            db = InventoryDatabase(str(Path(folder) / "inventory.sqlite3"))
            db.initialize()
            service = InventoryService(db)
            self._add_source(db, "source-a", 50, 50000, 1000)
            self._add_source(db, "source-b", 50, 150000, 3000)

            result = service.transfer(
                "source-a", "warehouse-1", "انبار اول", "warehouse-2", "انبار دوم",
                "10", "stage503-test", "انتقال آزمایشی با میانگین متحرک",
            )
            self.assertFalse(result.get("duplicate", False))

            rows = db.connection.execute("""SELECT warehouse_id,
                decimal_sum(quantity_delta) quantity, SUM(value_delta_minor) value_minor
                FROM inventory_valuation_ledger WHERE product_id='product-1'
                  AND event_type<>'تغییر روش ارزش‌گذاری' GROUP BY warehouse_id ORDER BY warehouse_id""").fetchall()
            totals = {str(row["warehouse_id"]): (str(row["quantity"]), int(row["value_minor"] or 0))
                      for row in rows}
            # Pool average is (50,000 + 150,000) / (50 + 50) = 2,000.
            self.assertEqual(totals["warehouse-1"], ("90", 180000))
            self.assertEqual(totals["warehouse-2"], ("10", 20000))
            total_quantity = sum(int(value[0]) for value in totals.values())
            total_value = sum(value[1] for value in totals.values())
            self.assertEqual(total_quantity, 100)
            self.assertEqual(total_value, 200000)
            db.close()


class Stage503OwnerSyncBatchTests(unittest.TestCase):
    def test_owner_commission_sync_preloads_state_once_for_many_historical_entries(self):
        with tempfile.TemporaryDirectory() as folder:
            db = AccountingDatabase(str(Path(folder) / "accounting.sqlite3"))
            db.initialize()
            service = AccountingService(db)
            now = "2026-12-24T10:00:00Z"
            entries = []
            for index in range(25):
                source_id = "commission-{}".format(index)
                entries.append({
                    "id": source_id, "owner_party_id": "owner-{}".format(index),
                    "owner_name_snapshot": "صاحب بار {}".format(index),
                    "consignment_id_snapshot": "consignment-{}".format(index),
                    "invoice_no_snapshot": "SELL-{}".format(index),
                    "source_document_no_snapshot": "BAR-{}".format(index),
                    "currency": "IRT", "net_owner_payable_minor": 5000,
                    "invoice_jalali_date": "1405/10/03", "invoice_gregorian_date": "2026-12-24",
                })
                db.connection.execute("""INSERT INTO accounting_owner_sync_state(
                    sync_kind,source_id,party_id,party_name_snapshot,consignment_id,
                    consignment_no_snapshot,currency_code,posted_amount_minor,revision_no,
                    document_date,jalali_date,updated_at)
                    VALUES('commission',?,?,?,?,?,'IRT',5000,1,'2026-12-24','1405/10/03',?)""",
                    (source_id, "owner-{}".format(index), "صاحب بار {}".format(index),
                     "consignment-{}".format(index), "BAR-{}".format(index), now))

            class SalesStub:
                @staticmethod
                def list_owner_commission_entries():
                    return entries

            statements = []
            db.connection.set_trace_callback(statements.append)
            try:
                changed = service._sync_owner_commissions(SalesStub(), "stage503-test")
            finally:
                db.connection.set_trace_callback(None)
            self.assertEqual(changed, 0)
            state_selects = [statement for statement in statements
                             if statement.strip().upper().startswith("SELECT")
                             and "ACCOUNTING_OWNER_SYNC_STATE" in statement.upper()]
            self.assertEqual(len(state_selects), 1,
                             "batch owner sync should read existing source states once, not once per invoice")
            posted = db.connection.execute(
                "SELECT COUNT(*) FROM accounting_journals WHERE status='posted' AND source_type='owner_commission'").fetchone()[0]
            self.assertEqual(int(posted), 0)
            db.close()


if __name__ == "__main__":
    unittest.main()
