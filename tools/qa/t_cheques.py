import sys
sys.path.insert(0, "/home/claude/src/src")
from rasme_shared_core.cheques import ChequeDatabase, ChequeService, TRANSITIONS
from rasme_kasebi_persian.core.bank_reconciliation import reconcile_statement
W = "/home/claude/tests/work/"
cs = ChequeService(ChequeDatabase(W+"cheques.sqlite3"))
ACT = "tester-1"
def ok(n, f):
    try: r = f(); print("PASS", n, "|", str(r)[:130]); return r
    except Exception as e: print("FAIL", n, "|", repr(e)[:200]); return None
def err(n, f):
    try: r = f(); print("FAIL(no error)", n, "|", str(r)[:130])
    except Exception as e: print("PASS", n, "|", repr(e)[:150])
base = dict(bank_name="ملت", branch_name="مرکزی", currency_code="IRT", financial_account_id="", party_id="", party_name_snapshot="علی", description="", sayadi_id="")
rec = ok("create received cheque", lambda: cs.create(ACT, dict(base, direction="received", cheque_number="۱۲۳۴۵۶", amount_minor=5000000, issue_date="2026-12-01", due_date="2026-12-25")))
iss = ok("create issued cheque", lambda: cs.create(ACT, dict(base, direction="issued", cheque_number="999001", amount_minor=7000000, issue_date="2026-12-01", due_date="2027-01-10")))
err("duplicate cheque number same bank rejected", lambda: cs.create(ACT, dict(base, direction="received", cheque_number="123456", amount_minor=1, issue_date="2026-12-01", due_date="2026-12-25")))
err("zero amount rejected", lambda: cs.create(ACT, dict(base, direction="received", cheque_number="555", amount_minor=0, issue_date="2026-12-01", due_date="2026-12-25")))
err("due before issue rejected", lambda: cs.create(ACT, dict(base, direction="received", cheque_number="556", amount_minor=10, issue_date="2026-12-10", due_date="2026-12-01")))
err("bad direction rejected", lambda: cs.create(ACT, dict(base, direction="other", cheque_number="557", amount_minor=10, issue_date="2026-12-01", due_date="2026-12-25")))
if iss:
    err("issued cheque 'paid' directly must be blocked (pass flow)", lambda: cs.change_status(ACT, iss["id"], "paid", ""))
    print("issued allowed transitions:", cs.allowed_transitions(iss["id"]))
    err("issued cheque jump to unknown status rejected", lambda: cs.change_status(ACT, iss["id"], "bogus", ""))
if rec:
    print("received allowed transitions:", cs.allowed_transitions(rec["id"]))
    err("received cheque illegal transition rejected (to returned when not due?)", lambda: cs.change_status(ACT, rec["id"], "returned", ""))
    print("due list (2026-12-30):", [ (c.get("cheque_number"), c.get("status")) for c in cs.list_due(as_of="2026-12-30")][:5])
print("status counts:", cs.get_status_counts())
print("TRANSITIONS:", TRANSITIONS)
