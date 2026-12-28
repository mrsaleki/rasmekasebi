import sys, sqlite3
sys.path.insert(0, "/home/claude/src/src")
from rasme_shared_core.accounting import AccountingDatabase, AccountingService, AccountingValidationError
W = "/home/claude/tests/work/"
adb = AccountingDatabase(W+"accounting.sqlite3"); acc = AccountingService(adb)
ACT = "tester-1"
post = {a["account_code"]: a["id"] for a in acc.list_accounts() if a["is_postable"]}
A, B = post["1150"], post["4200"]
def ok(name, fn):
    try: r = fn(); print("PASS", name, "|", str(r)[:140]); return r
    except Exception as e: print("FAIL", name, "|", repr(e)[:220]); return None
def err(name, fn):
    try: r = fn(); print("FAIL(no error)", name, "|", str(r)[:140])
    except Exception as e: print("PASS", name, "|", repr(e)[:140])
def J(lines, **k):
    d = {"jalali_date": "۱۴۰۵/۰۹/۳۰", "gregorian_date": "2026-12-21", "description": "سند آزمون", "currency_code": "IRT", "lines": lines}
    d.update(k); return d
bal = [{"account_id": A, "debit_minor": 1000000, "credit_minor": 0}, {"account_id": B, "debit_minor": 0, "credit_minor": 1000000}]
ok("balanced manual journal posts", lambda: acc.create_posted_manual_journal(J(bal), ACT))
err("unbalanced rejected", lambda: acc.create_posted_manual_journal(J([{"account_id": A, "debit_minor": 100, "credit_minor": 0}, {"account_id": B, "debit_minor": 0, "credit_minor": 90}]), ACT))
err("single line rejected", lambda: acc.create_posted_manual_journal(J([{"account_id": A, "debit_minor": 100, "credit_minor": 0}]), ACT))
err("zero-total rejected", lambda: acc.create_posted_manual_journal(J([{"account_id": A, "debit_minor": 0, "credit_minor": 0}, {"account_id": B, "debit_minor": 0, "credit_minor": 0}]), ACT))
err("both debit and credit on one line? (should be rejected or netted)", lambda: acc.create_posted_manual_journal(J([{"account_id": A, "debit_minor": 100, "credit_minor": 100}, {"account_id": B, "debit_minor": 0, "credit_minor": 0}]), ACT))
err("negative amount rejected", lambda: acc.create_posted_manual_journal(J([{"account_id": A, "debit_minor": -100, "credit_minor": 0}, {"account_id": B, "debit_minor": 0, "credit_minor": -100}]), ACT))
err("group (non-postable) account rejected", lambda: acc.create_posted_manual_journal(J([{"account_id": post and [a["id"] for a in acc.list_accounts() if a["account_code"]=="1000"][0], "debit_minor": 100, "credit_minor": 0}, {"account_id": B, "debit_minor": 0, "credit_minor": 100}]), ACT))
err("unknown currency rejected", lambda: acc.create_posted_manual_journal(J(bal, currency_code="XXX"), ACT))
err("bad gregorian date rejected", lambda: acc.create_posted_manual_journal(J(bal, gregorian_date="21/12/2026"), ACT))
err("empty description rejected", lambda: acc.create_posted_manual_journal(J(bal, description=""), ACT))
err("missing actor rejected", lambda: acc.create_posted_manual_journal(J(bal), ""))
err("operational source_type blocked (sales_invoice)", lambda: acc.create_posted_manual_journal(J(bal, source_type="sales_invoice"), ACT))

# Global invariants on the whole ledger
c = adb.connection
jl = c.execute("SELECT journal_id, SUM(CAST(debit_minor AS INTEGER)) d, SUM(CAST(credit_minor AS INTEGER)) c FROM accounting_journal_lines GROUP BY journal_id").fetchall() if True else []
unbalanced = [tuple(r) for r in jl if r[1] != r[2]]
print("INVARIANT journals=%d unbalanced=%d" % (len(jl), len(unbalanced)), unbalanced[:3])
tot = c.execute("SELECT SUM(CAST(debit_minor AS INTEGER)), SUM(CAST(credit_minor AS INTEGER)) FROM accounting_journal_lines").fetchone()
print("INVARIANT global debit=%s credit=%s" % tuple(tot))
dup = c.execute("SELECT journal_no, COUNT(*) FROM accounting_journals GROUP BY journal_no HAVING COUNT(*)>1").fetchall()
print("INVARIANT duplicate journal numbers:", [tuple(r) for r in dup])
