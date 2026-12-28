import sys
sys.path.insert(0, "/home/claude/src/src")
from rasme_kasebi_persian.core.bank_reconciliation_intelligence import reconcile_statement_smart as rs
from rasme_kasebi_persian.core.bank_reconciliation import reconcile_statement as rs_legacy
def status_of(res): return [r["status"] for r in res]
def ok(n, c, info=""): print(("PASS " if c else "FAIL ") + n, "" if c else "-> %s" % (info,)); return c
bank = [
 {"date": "2026-12-20", "amount_minor": 5000000, "direction": "credit", "description": "واریز نقدی تست", "reference": ""},
 {"date": "2026-12-21", "amount_minor": 7000000, "direction": "debit", "description": "برداشت نامشخص", "reference": ""},
 {"date": "2026-12-21", "amount_minor": 999, "direction": "credit", "description": "بی‌ارتباط", "reference": ""},
]
ledger = [
 {"date": "2026-12-20", "amount_minor": 5000000, "direction": "credit", "description": "دریافت از مشتری", "reference": "R1"},
 {"date": "2026-12-21", "amount_minor": 7000000, "direction": "debit", "description": "پرداخت به تأمین‌کننده", "reference": "P1"},
]
res = rs(bank, ledger)
print("statuses:", status_of(res))
ok("same-amount pair WITHOUT structured ledger metadata is NOT auto-matched (safe default)", not any(r["status"]=="matched" for r in res), status_of(res))
ok("unrelated 9.99 row stays unmatched", any(r["status"] in ("bank_only","unmatched") for r in res), status_of(res))
# legacy matcher: duplicates must require human review
dup_bank = [{"date":"2026-12-21","amount_minor":100,"direction":"debit","reference":""}]
dup_ledger = [{"date":"2026-12-21","amount_minor":100,"direction":"debit","reference":"A"},{"date":"2026-12-21","amount_minor":100,"direction":"debit","reference":"B"}]
st = status_of(rs_legacy(dup_bank, dup_ledger))
ok("legacy: duplicate candidates go to review, never auto-match", st[0] == "review", st)
ok("legacy: 1-to-1 exact match works", status_of(rs_legacy(bank[:1], ledger[:1]))[0] == "matched", status_of(rs_legacy(bank[:1], ledger[:1])))
ok("legacy: amount mismatch never matches", status_of(rs_legacy([dict(bank[0], amount_minor=1)], ledger[:1]))[0] != "matched", "")
ok("legacy: direction mismatch never matches", status_of(rs_legacy([dict(bank[0], direction="debit")], ledger[:1]))[0] != "matched", "")
ok("legacy: ledger-only rows are reported", "ledger_only" in status_of(rs_legacy([], ledger)), "")
ok("smart: empty inputs produce no suggestions", rs([], []) == [], rs([], []))
