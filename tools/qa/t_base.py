import sys
sys.path.insert(0, "/home/claude/src/src")
from rasme_shared_core.parties import PartyDatabase, PartyService
from rasme_shared_core.catalogs import CatalogDatabase, CatalogService
from rasme_shared_core.inventory import InventoryDatabase, InventoryService, InventoryError
W = "/home/claude/tests/work/"
RES = []
def run(name, fn, expect_error=False):
    try:
        r = fn()
        ok = not expect_error
        RES.append((ok, name)); print("PASS" if ok else "FAIL(no error raised)", name, "|", str(r)[:150])
    except Exception as e:
        ok = expect_error
        RES.append((ok, name)); print("PASS" if ok else "FAIL", name, "|", repr(e)[:200])

pdb = PartyDatabase(W+"parties.sqlite3"); ps = PartyService(pdb)
cdb = CatalogDatabase(W+"catalogs.sqlite3"); cs = CatalogService(cdb)
idb = InventoryDatabase(W+"inventory.sqlite3"); inv = InventoryService(idb)
ACT = "tester-1"
P = lambda **k: dict({"party_type": "حقیقی", "roles": ["customer"]}, **k)

run("party create with Persian-digit mobile", lambda: ps.create_party(ACT, P(display_name="علی محمدی", mobile="۰۹۱۲۳۴۵۶۷۸۹")))
run("party search ASCII digits finds it", lambda: [p["display_name"] for p in ps.list_parties(search="09123456789")])
run("party search Persian digits finds it", lambda: [p["display_name"] for p in ps.list_parties(search="۰۹۱۲۳۴۵۶۷۸۹")])
run("party empty name rejected", lambda: ps.create_party(ACT, P(display_name="")), expect_error=True)
run("party bad mobile rejected", lambda: ps.create_party(ACT, P(display_name="بد", mobile="123")), expect_error=True)
run("party no role rejected", lambda: ps.create_party(ACT, P(display_name="بی‌نقش", roles=[])), expect_error=True)
run("legal person w/o 11-digit id rejected", lambda: ps.create_party(ACT, P(display_name="شرکت", party_type="حقوقی", national_or_company_id="12345")), expect_error=True)
run("natural person 10-digit national id accepted", lambda: ps.create_party(ACT, P(display_name="کد ملی", national_or_company_id="۰۰۱۲۳۴۵۶۷۸")))
run("bad email rejected", lambda: ps.create_party(ACT, P(display_name="ایمیل", email="abc")), expect_error=True)
run("bad postal code rejected", lambda: ps.create_party(ACT, P(display_name="پستی", postal_code="123")), expect_error=True)
run("registration no on natural person rejected", lambda: ps.create_party(ACT, P(display_name="ثبت", registration_number="123456")), expect_error=True)
run("custom codes sequential & unique", lambda: [p.get("custom_code") for p in ps.list_parties(limit=10)])
run("duplicate active mobile rejected", lambda: ps.create_party(ACT, P(display_name="تکراری", mobile="09123456789")), expect_error=True)

# Catalog
u = {x["name"]: x for x in cs.list_units()}
run("create category", lambda: cs.create_category({"name": "غلات"}, ACT))
run("create warehouse", lambda: cs.create_warehouse({"name": "انبار مرکزی", "address": "تهران"}, ACT))
run("warehouse duplicate name rejected", lambda: cs.create_warehouse({"name": "انبار مرکزی"}, ACT), expect_error=True)
prod = None
try:
    cats = cs.list_categories()
    prod = cs.create_product({"name": "برنج ایرانی", "category_id": cats[-1]["id"] if cats else None,
                              "base_unit_id": u["کیلوگرم"]["id"], "units": [], "packages": []}, ACT)
    print("product created:", str(prod)[:120])
except Exception as e:
    print("product create error:", repr(e)[:250])
ws = cs.list_warehouses()
print("warehouses:", [w["name"] for w in ws])
print("products:", [p["name"] for p in cs.list_products()])
