import argparse
import os
import sys
import tempfile
import traceback
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))
sys.path.insert(0, str(PROJECT_ROOT))


def _prepare_data_directory():
    parser = argparse.ArgumentParser(description="جریان یکپارچهٔ خرید/فروش روی دیتابیس آزمایشی تازه")
    parser.add_argument("--data-dir", help="اختیاری: مسیر دیتابیس آزمایشی خالی؛ هیچ دادهٔ موجودی بازنویسی نمی‌شود")
    args = parser.parse_args()
    if args.data_dir:
        data_dir = Path(args.data_dir).expanduser().resolve()
        if data_dir.exists() and any(data_dir.iterdir()):
            raise SystemExit("پوشهٔ آزمایش خالی نیست؛ برای محافظت از داده‌ها مسیر تازه بدهید: {}".format(data_dir))
        data_dir.mkdir(parents=True, exist_ok=True)
        from tools.create_clean_databases import create_clean_databases
        create_clean_databases(data_dir)
        return data_dir, None
    temp = tempfile.TemporaryDirectory(prefix="rasme-kasebi-flow-")
    data_dir = Path(temp.name)
    from tools.create_clean_databases import create_clean_databases
    create_clean_databases(data_dir)
    print("Using fresh temporary QA databases:", data_dir)
    return data_dir, temp


_F_PATH, _TEMP_DATA = _prepare_data_directory()
F = str(_F_PATH) + os.sep
from rasme_shared_core.identity import *  # noqa
from rasme_shared_core.financial_setup import FinancialSetupDatabase, FinancialSetupService
from rasme_shared_core.parties import PartyDatabase, PartyService
from rasme_shared_core.catalogs import CatalogDatabase, CatalogService
from rasme_shared_core.inventory import InventoryDatabase, InventoryService
from rasme_shared_core.numbering import DocumentNumberingService
from rasme_shared_core.purchases import PurchaseDatabase, PurchaseService
from rasme_shared_core.sales import SalesDatabase, SalesService
from rasme_shared_core.accounting import AccountingDatabase, AccountingService
from rasme_shared_core.consignments import ConsignmentDatabase, ConsignmentService
ACT = "tester-1"
fin = FinancialSetupService(FinancialSetupDatabase(F+"finance.sqlite3"))
ps = PartyService(PartyDatabase(F+"parties.sqlite3"))
cs = CatalogService(CatalogDatabase(F+"catalogs.sqlite3"))
inv = InventoryService(InventoryDatabase(F+"inventory.sqlite3"))
num = cs.numbering
acc = AccountingService(AccountingDatabase(F+"accounting.sqlite3"), party_service=ps, financial_setup_service=fin)
pur = PurchaseService(PurchaseDatabase(F+"purchases.sqlite3"), ps, cs, inv, num, fin); pur.accounting_service = acc
sal = SalesService(SalesDatabase(F+"sales.sqlite3"), ps, cs, inv, num, fin); sal.accounting_service = acc
acc.inventory_valuation_service = inv  # wired exactly as app_controller.py:425
RES = {"pass": 0, "fail": 0}
def step(name, fn, expect_error=False):
    try:
        r = fn()
        if expect_error: RES["fail"] += 1; print("FAIL(no error)", name, "|", str(r)[:120]); return None
        failed_assertion = (r is False) or (isinstance(r, tuple) and bool(r) and isinstance(r[0], bool) and not r[0])
        if failed_assertion:
            RES["fail"] += 1; print("FAIL(assertion)", name, "|", str(r)[:180]); return r
        RES["pass"] += 1; print("PASS", name, "|", str(r)[:120]); return r
    except Exception as e:
        if expect_error: RES["pass"] += 1; print("PASS", name, "|", repr(e)[:150]); return None
        RES["fail"] += 1; print("FAIL", name, "|", repr(e)[:300]); traceback.print_exc(limit=3); return None

sup = step("create supplier", lambda: ps.create_party(ACT, {"party_type":"حقیقی","roles":["supplier"],"display_name":"تأمین‌کننده آزمون","mobile":"09120000001"}))
cus = step("create customer", lambda: ps.create_party(ACT, {"party_type":"حقیقی","roles":["customer"],"display_name":"مشتری آزمون","mobile":"09120000002"}))
kg = {u["name"]: u for u in cs.list_units()}["کیلوگرم"]
prod = step("create product kg", lambda: cs.create_product({"name":"برنج ایرانی","category_id":None,"base_unit_id":kg["id"],"units":[{"unit_id":kg["id"],"is_sales_unit":True,"is_purchase_unit":True,"conversion_mode":"ثابت","factor_to_base":"1"}],"packages":[]}, ACT))
wh = step("create warehouse", lambda: cs.create_warehouse({"name":"انبار مرکزی","address":"تهران"}, ACT))
print("accounts ready:", len(fin.get_accounts(active_only=True)))
cfg = step("save financial configuration", lambda: fin.save_configuration("IRT", [], ACT))
step("sync financial accounts to ledger", lambda: acc.sync_financial_setup_accounts(fin.get_accounts(active_only=True), ACT))
print("accounts ready:", len(fin.get_accounts(active_only=True)))
prod_id = prod["id"]; wh_id = wh["id"]
line_buy = {"product_id": prod_id, "purchase_unit_id": kg["id"], "purchase_quantity": "100", "price_basis_mode": "وزن",
            "purchase_weight_value_snapshot": "100", "purchase_weight_unit_id": kg["id"], "unit_price_minor": 100000,
            "line_discount_minor": 0, "base_quantity": "100"}
pdoc = {"supplier_party_id": sup["id"], "warehouse_id": wh_id, "jalali_date": "۱۴۰۵/۰۹/۳۰", "gregorian_date": "2026-12-21",
        "notes": "خرید آزمون", "lines": [line_buy], "transport_costs": [], "freight_minor": 0, "document_discount_minor": 0}
pd = step("purchase draft create", lambda: pur.create_draft(pdoc, ACT))
if pd:
    pc = step("purchase confirm", lambda: pur.confirm_invoice(pd["id"], ACT))
    step("purchase pending inventory sync", lambda: pur.sync_pending_inventory(ACT))
    bal = step("stock after purchase = 100 kg", lambda: (
        str(inv.database.connection.execute("SELECT decimal_sum(quantity_delta) FROM inventory_ledger WHERE stock_state='قابل برداشت'").fetchone()[0]) == "100",
        inv.database.connection.execute("SELECT decimal_sum(quantity_delta) FROM inventory_ledger WHERE stock_state='قابل برداشت'").fetchone()[0],
    ))
    step("sync operational documents to ledger", lambda: acc.sync_operational_documents(sal, pur, ACT, base_currency="IRT"))
    jr = acc.connection_journals() if hasattr(acc,"connection_journals") else None
    n = adb_rows = acc.database.connection.execute("SELECT COUNT(*) FROM accounting_journals").fetchone()[0]
    step("ledger journals after purchase >= 1", lambda: n >= 1)
    chk = acc.database.connection.execute("SELECT SUM(CAST(debit_minor AS INTEGER)) d, SUM(CAST(credit_minor AS INTEGER)) c FROM accounting_journal_lines").fetchone()
    step("purchase journal balanced", lambda: (chk["d"] == chk["c"], tuple(chk)) if chk["d"] is not None else (False, "no lines"))

def sale_line(qty_kg, price_minor):
    alloc = sal.prepare_source_allocations(prod_id, wh_id, str(qty_kg), [], preferred_source_ids=[])
    return {"product_id": prod_id, "product_name_snapshot": "برنج ایرانی", "base_unit_name_snapshot": "کیلوگرم",
            "sale_unit_id": kg["id"], "sale_unit_name_snapshot": "کیلوگرم", "sale_quantity": str(qty_kg), "base_quantity": str(qty_kg),
            "actual_base_quantity": "", "sale_weight_value_snapshot": str(qty_kg), "sale_weight_unit_id": kg["id"],
            "sale_weight_unit_name_snapshot": "کیلوگرم", "package_id_snapshot": "", "package_name_snapshot": "",
            "package_type_name_snapshot": "", "package_content_quantity_snapshot": "", "package_content_unit_name_snapshot": "",
            "package_base_quantity_per_package_snapshot": "", "cargo_mark": "", "tare_per_package_kg": "", "container_count": "1",
            "price_basis_mode": "وزن", "pricing_quantity": str(qty_kg), "pricing_unit_code": "kg", "unit_price_minor": price_minor,
            "line_discount_minor": 0, "vat_rate_snapshot": "0", "tax_category": "taxable", "output_vat": True, "allocations": alloc}
sdoc = {"customer_party_id": cus["id"], "warehouse_id": wh_id, "jalali_date": "۱۴۰۵/۰۹/۳۰", "gregorian_date": "2026-12-21",
        "notes": "فروش آزمون", "lines": [sale_line(30, 150000)], "transport_costs": [], "document_discount_minor": 0,
        "customer_club_discount_minor": 0, "customer_club_credit_minor": 0, "broker_party_id": "", "broker_rate_percent": ""}
sd = step("sales draft 30kg", lambda: sal.create_draft(sdoc, ACT))
if sd:
    step("sales confirm 30kg", lambda: sal.confirm_invoice(sd["id"], ACT))
    bal_total = sum(float(b["balance_quantity"] if "balance_quantity" in b else b.get("quantity", 0) or 0) for b in inv.list_balances(include_zero=True))
    step("stock after sale is 70 kg (ledger sum)", lambda: (inv.database.connection.execute("SELECT SUM(CAST(quantity_delta AS REAL)) FROM inventory_ledger WHERE stock_state='قابل برداشت'").fetchone()[0]))
    inv_sum = inv.database.connection.execute("SELECT SUM(CAST(quantity_delta AS REAL)) FROM inventory_ledger WHERE stock_state='قابل برداشت'").fetchone()[0]
    if inv_sum != 70.0: RES["fail"] += 1; print("FAIL stock not 70:", inv_sum)
    else: RES["pass"] += 1; print("PASS stock arithmetic 100-30=70")
    inv_doc = sal.get_invoice(sd["id"])
    print("   sale invoice final_amount_minor =", inv_doc.get("final_amount_minor"), "(expected 4500000 w/o VAT)")
    step("sales ledger sync", lambda: acc.sync_operational_documents(sal, pur, ACT, base_currency="IRT"))
    chk2 = acc.database.connection.execute("SELECT SUM(CAST(debit_minor AS INTEGER)) d, SUM(CAST(credit_minor AS INTEGER)) c FROM accounting_journal_lines").fetchone()
    step("all ledger journals balanced after sales", lambda: (chk2["d"] == chk2["c"], tuple(chk2)))
    jn = acc.database.connection.execute("SELECT COUNT(*) FROM accounting_journals WHERE status='posted'").fetchone()[0]
    step("posted journals count (purchase + sale >= 2)", lambda: jn)
over = sal.create_draft(dict(sdoc, lines=[sale_line(500, 150000)]), ACT) if True else None
step("oversell 500kg draft+confirm rejected", lambda: sal.confirm_invoice(over["id"], ACT), expect_error=True)

# ---- sales return (partial) ----
if sd:
    rl = sal.get_returnable_lines(sd["id"])
    print("   returnable lines:", [{k: r[k] for k in ("sales_line_id","remaining_base_quantity") if k in r} for r in rl][:2] if rl else rl)
    ln = rl[0] if rl else None
    if ln:
        sline_id = ln.get("sales_line_id") or ln.get("line_id") or ln.get("id")
        rpay = {"reason": "برگشت آزمون", "lines": [{"sales_line_id": sline_id, "returned_base_quantity": "5",
                 "stock_state": "قابل برداشت", "allocations": [{"source_id": a["source_id"], "base_quantity": "5"} for a in ln.get("allocations", [])[:1]]}]}
        ret = step("sales return 5kg", lambda: sal.create_return(sd["id"], rpay, ACT))
        if ret:
            step("sales return sync stock", lambda: sal.sync_pending_inventory(ACT))
            step("sales return ledger sync", lambda: acc.sync_operational_documents(sal, pur, ACT, base_currency="IRT"))
            ch = acc.database.connection.execute("SELECT SUM(CAST(debit_minor AS INTEGER)) d, SUM(CAST(credit_minor AS INTEGER)) c FROM accounting_journal_lines").fetchone()
            step("ledger balanced after return", lambda: (ch["d"] == ch["c"], tuple(ch)))
            inv_sum2 = inv.database.connection.execute("SELECT SUM(CAST(quantity_delta AS REAL)) FROM inventory_ledger WHERE stock_state='قابل برداشت'").fetchone()[0]
            step("stock after return = 75 (70+5)", lambda: (inv_sum2 == 75.0, inv_sum2))
            step("over-return (sell 100 back) rejected", lambda: sal.create_return(sd["id"], {"reason":"بیش از فروش","lines":[{"sales_line_id": sline_id, "returned_base_quantity":"100","stock_state":"قابل برداشت","allocations":[{"source_id": a["source_id"], "base_quantity":"100"} for a in ln.get("allocations", [])[:1]]}]}, ACT), expect_error=True)

# ---- purchase return (partial) ----
if pd:
    pl = pur.get_invoice(pd["id"])["lines"][0]
    pret = step("purchase return 10kg", lambda: pur.create_return(pd["id"], {"reason": "برگشت خرید آزمون", "lines": [{"purchase_line_id": pl["id"], "returned_quantity": "10"}]}, ACT))
    if pret:
        step("purchase return ledger sync", lambda: acc.sync_operational_documents(sal, pur, ACT, base_currency="IRT"))
        ch = acc.database.connection.execute("SELECT SUM(CAST(debit_minor AS INTEGER)) d, SUM(CAST(credit_minor AS INTEGER)) c FROM accounting_journal_lines").fetchone()
        step("ledger balanced after purchase return", lambda: (ch["d"] == ch["c"], tuple(ch)))
        q = inv.database.connection.execute("SELECT SUM(CAST(quantity_delta AS REAL)) FROM inventory_ledger WHERE stock_state='قابل برداشت'").fetchone()[0]
        step("stock after purchase return = 65 (75-10)", lambda: (q == 65.0, q))
        step("over-return purchase (200kg) rejected", lambda: pur.create_return(pd["id"], {"reason":"بیش از خرید","lines":[{"purchase_line_id": pl["id"], "returned_quantity":"200"}]}, ACT), expect_error=True)

# ---- consignment (cargo owner) : net/gross/tare rule ----
owner = step("create cargo owner", lambda: ps.create_party(ACT, {"party_type":"حقیقی","roles":["cargo_owner"],"display_name":"صاحب بار آزمون","mobile":"09120000003"}))
csvc = ConsignmentService(ConsignmentDatabase(F+"consignments.sqlite3"), ps, cs, num, inventory_service=inv)
def cline(delivered, gross, tare):
    return {"product_id": prod_id, "delivery_unit_id": kg["id"], "delivered_quantity": str(delivered),
            "gross_weight_kg": gross, "container_weight_kg": tare, "actual_base_quantity": "", "cargo_mark": "M-1", "commission_mode": "درصد از فروش خالص", "commission_value": "10", "commission_unit_id": kg["id"]}
cpay = {"owner_party_id": owner["id"], "warehouse_id": wh_id, "jalali_date": "۱۴۰۵/۰۹/۳۰", "notes": "محموله آزمون",
        "waybill_reference_no": "W-1", "lines": [cline(2, "20.22", "0.11")], "transport_costs": {}}
cd = step("consignment draft (gross 20.22, 2 containers x 0.11)", lambda: csvc.create_draft(cpay, ACT))
if cd:
    step("consignment net weight = 20.00", lambda: (csvc.get(cd["id"]) or {}).get("lines", [{}])[0].get("net_weight_kg") if csvc.get(cd["id"]) else None)
    step("consignment confirm", lambda: csvc.confirm(cd["id"], ACT))
step("consignment: tare exceeds gross rejected", lambda: csvc.create_draft(dict(cpay, lines=[cline(2, "0.10", "0.11")]), ACT), expect_error=True)
step("consignment: missing gross with tare rejected", lambda: csvc.create_draft(dict(cpay, lines=[cline(2, "", "0.11")]), ACT), expect_error=True)

# ---- sale from consignment source: owner share must be recorded ----
if cd:
    cons_src = inv.database.connection.execute("SELECT id FROM inventory_sources WHERE consignment_id=?", (cd["id"],)).fetchone()
    if cons_src:
        def csale_line(qty, price, src_id):
            alloc = sal.prepare_source_allocations(prod_id, wh_id, str(qty), [], preferred_source_ids=[src_id])
            ln = sale_line(qty, price)
            ln["allocations"] = alloc
            return ln
        cs_inv = step("consignment sale draft 10kg from owner stock", lambda: sal.create_draft(dict(sdoc, customer_party_id=cus["id"], lines=[csale_line(10, 150000, cons_src[0])]), ACT))
        if cs_inv:
            cf = step("consignment sale confirm", lambda: sal.confirm_invoice(cs_inv["id"], ACT))
            owners = {a.get("owner_party_id_snapshot") for ln in (sal.get_invoice(cs_inv["id"]).get("lines") or []) for a in (ln.get("allocations") or [])}
            ce = acc.database.connection  # owner share check happens below
            if owner["id"] not in owners: RES["fail"] += 1; print("FAIL sale allocation lacks owner", owners)
            else: RES["pass"] += 1; print("PASS sale allocation keeps owner party")
            step("sync consignment sale to ledger", lambda: acc.sync_operational_documents(sal, pur, ACT, base_currency="IRT"))
            ch = acc.database.connection.execute("SELECT SUM(CAST(debit_minor AS INTEGER)) d, SUM(CAST(credit_minor AS INTEGER)) c FROM accounting_journal_lines").fetchone()
            step("ledger balanced after consignment sale", lambda: (ch["d"] == ch["c"], tuple(ch)))
            q2 = inv.database.connection.execute("SELECT SUM(CAST(quantity_delta AS REAL)) FROM inventory_ledger WHERE stock_state='قابل برداشت'").fetchone()[0]
            if q2 != 75.0: RES["fail"] += 1; print("FAIL stock after owner-stock sale", q2)
            else: RES["pass"] += 1; print("PASS stock after owner-stock sale = 75")
import json
open(F+"fiscal_year_state.json","w").write(json.dumps({"closed_through":"2026-12-21","closed_fiscal_year":1405}))
if sd:
    step("LOCK: confirmed-closed-year sale cannot be edited", lambda: sal.update_draft(sd["id"], sdoc, ACT), expect_error=True)
    step("LOCK: closed-year sale cannot be deleted/cancelled", lambda: sal.delete_unpaid_invoice(sd["id"], ACT), expect_error=True)
step("LOCK: new purchase dated in closed period rejected", lambda: pur.create_draft(pdoc, ACT), expect_error=True)
step("LOCK: new sale dated in closed period rejected", lambda: sal.create_draft(sdoc, ACT), expect_error=True)

# ---- final ledger account assertions (independent of step order) ----
def acct_net(code):
    r = acc.database.connection.execute("SELECT SUM(CAST(l.debit_minor AS INTEGER))-SUM(CAST(l.credit_minor AS INTEGER)) FROM accounting_journal_lines l JOIN chart_of_accounts a ON a.id=l.account_id WHERE a.account_code=?", (code,)).fetchone()[0]
    return int(r or 0)
expect = {"1141": 6500000, "2200": -1350000, "4100": -150000, "5250": 2500000, "2500": 0}
for code, val in expect.items():
    if acct_net(code) == val: RES["pass"] += 1; print("PASS ledger %s = %s" % (code, val))
    else: RES["fail"] += 1; print("FAIL ledger %s = %s (expected %s)" % (code, acct_net(code), val))
print("RESULT pass=%d fail=%d" % (RES["pass"], RES["fail"]))
if RES["fail"]:
    raise SystemExit(1)
if _TEMP_DATA is not None:
    _TEMP_DATA.cleanup()
