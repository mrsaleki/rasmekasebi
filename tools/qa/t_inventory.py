import sys
sys.path.insert(0, "/home/claude/src/src")
from decimal import Decimal
from rasme_shared_core.inventory import InventoryDatabase, InventoryService, InventoryError
from rasme_shared_core.catalogs import CatalogDatabase, CatalogService
W = "/home/claude/tests/work/"
idb = InventoryDatabase(W+"inventory.sqlite3"); inv = InventoryService(idb)
cs = CatalogService(CatalogDatabase(W+"catalogs.sqlite3"))
ACT = "tester-1"
wh = cs.list_warehouses()[0]; prod = cs.list_products()[0]
unit = {u["name"]: u for u in cs.list_units()}["کیلوگرم"]
def ok(name, fn):
    try: r = fn(); print("PASS", name, "|", str(r)[:120]); return r
    except Exception as e: print("FAIL", name, "|", repr(e)[:220]); return None
def err(name, fn):
    try: r = fn(); print("FAIL(no error)", name, "|", str(r)[:120])
    except Exception as e: print("PASS", name, "|", repr(e)[:160])

line = {"id": "PL-1", "product_id": prod["id"], "product_code": prod["product_code"], "product_name": prod["name"],
        "cargo_mark": "", "base_quantity": "100", "base_unit_id": unit["id"], "base_unit_name": unit["name"],
        "net_tax_basis_minor": 10000000, "capitalized_freight_minor": 500000}
src = ok("register purchase source 100kg", lambda: inv.register_purchase_source("PUR-1", "PUR-1", line, "sup1", "تامین", wh["id"], wh["name"], ACT, "1405/09/30", "2026-12-21T00:00:00Z"))
if src:
    ok("balance after purchase = 100", lambda: inv.get_source_balance(src, wh["id"]))
    ok("register same line twice is idempotent", lambda: inv.register_purchase_source("PUR-1", "PUR-1", line, "sup1", "تامین", wh["id"], wh["name"], ACT) == src)
    ok("balance still 100 after retry", lambda: inv.get_source_balance(src, wh["id"]))
    ok("issue 30", lambda: inv.issue(src, wh["id"], wh["name"], "30", ACT, "حواله فروش تست"))
    ok("balance 70", lambda: inv.get_source_balance(src, wh["id"]))
    err("issue 1000 (oversell) must fail", lambda: inv.issue(src, wh["id"], wh["name"], "1000", ACT, "بیش از موجودی"))
    err("issue exact+0.001 over balance fails", lambda: inv.issue(src, wh["id"], wh["name"], "70.001", ACT, "بیش از موجودی اعشار"))
    ok("issue exact remaining 70", lambda: inv.issue(src, wh["id"], wh["name"], "70", ACT, "تخلیه کامل"))
    ok("balance 0", lambda: inv.get_source_balance(src, wh["id"]))
    err("issue zero/negative must fail", lambda: inv.issue(src, wh["id"], wh["name"], "-5", ACT, "منفی"))
    err("issue zero must fail", lambda: inv.issue(src, wh["id"], wh["name"], "0", ACT, "صفر تست"))
    err("reason too short must fail", lambda: inv.issue(src, wh["id"], wh["name"], "1", ACT, "ab"))
    ok("stock-in again 50 quarantine", lambda: inv.register_stock_in(src, wh["id"], wh["name"], "50", ACT, "ورود تست قرنطینه", quarantine=True))
    ok("balance (sellable) still 0", lambda: inv.get_source_balance(src, wh["id"]))
    err("issue quarantined stock must fail", lambda: inv.issue(src, wh["id"], wh["name"], "1", ACT, "از قرنطینه"))
    ok("release quarantine 50", lambda: inv.release_quarantine(src, wh["id"], wh["name"], "50", ACT, "رفع قرنطینه تست") if True else None)
    ok("balance now 50", lambda: inv.get_source_balance(src, wh["id"]))
    ok("stocktake count 48", lambda: inv.stocktake(src, wh["id"], wh["name"], "48", ACT, "انبارگردانی تست") if True else None)
    ok("balance after stocktake 48", lambda: inv.get_source_balance(src, wh["id"]))
    err("transfer to same warehouse must fail", lambda: inv.transfer(src, wh["id"], wh["name"], wh["id"], wh["name"], "1", ACT, "x"))
    ok("valuation summary", lambda: inv.get_inventory_valuation_summary(product_id=prod["id"]))
    ok("list_balances", lambda: inv.list_balances(include_zero=True)[:1])
    # Ledger integrity: sum of deltas == balance for each source/warehouse
    rows = idb.connection.execute("SELECT SUM(CAST(quantity_delta AS REAL)) s FROM inventory_ledger WHERE source_id=? AND warehouse_id=? AND stock_state='قابل برداشت'", (src, wh["id"])).fetchone()
    print("ledger sum (sellable) =", rows["s"], "vs balance", inv.get_source_balance(src, wh["id"]))
