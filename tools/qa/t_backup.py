import sys, os, shutil, sqlite3
sys.path.insert(0, "/home/claude/src/src")
from rasme_shared_core import backup as bk
SRC = "/home/claude/tests/flow"; OUT = "/home/claude/tests/bkp"
shutil.rmtree(OUT, ignore_errors=True); os.makedirs(OUT)
def ok(n, f):
    try: r = f(); print("PASS", n, "|", str(r)[:140]); return r
    except Exception as e: print("FAIL", n, "|", repr(e)[:260]); return None
def count(db, table):
    return sqlite3.connect(db).execute("SELECT COUNT(*) FROM %s" % table).fetchone()[0]
z = ok("create backup", lambda: bk.create_backup(SRC, OUT, app_version="0.17.321"))
zip_path = (z or {}).get("path") if isinstance(z, dict) else z
if not zip_path:
    zips = [os.path.join(OUT, f) for f in os.listdir(OUT) if f.endswith(".zip")]; zip_path = zips[0] if zips else None
print("   zip:", zip_path)
if zip_path:
    ok("verify backup integrity", lambda: bk.verify_backup(zip_path))
    target = "/home/claude/tests/restored"; shutil.rmtree(target, ignore_errors=True); os.makedirs(target)
    ok("prepare restore into empty dir", lambda: bk.prepare_restore(zip_path, target))
    ok("apply pending restore", lambda: bk.apply_pending_restore(target))
    for db, table in [("parties.sqlite3", "parties"), ("sales.sqlite3", "sales_invoices"), ("purchases.sqlite3", "purchase_invoices"), ("accounting.sqlite3", "accounting_journals")]:
        a = count(os.path.join(SRC, db), table); p = os.path.join(target, db)
        b = count(p, table) if os.path.exists(p) else None
        print(("PASS" if a == b else "FAIL"), "restore %s.%s: source=%s restored=%s" % (db, table, a, b))
    print("fiscal state copied:", os.path.exists(os.path.join(target, "fiscal_year_state.json")))
