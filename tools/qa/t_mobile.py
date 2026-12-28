import sys
sys.path.insert(0, "/home/claude/src/src")
from rasme_shared_core.parties import PartyDatabase, PartyService, PartyValidationError
ps = PartyService(PartyDatabase("/home/claude/tests/mob/parties.sqlite3"))
ACT="t"; P=lambda **k: dict({"party_type":"حقیقی","roles":["customer"]}, **k)
res=[]
def chk(name, cond, info=""):
    print(("PASS " if cond else "FAIL ")+name+("" if cond else " -> "+str(info)[:160])); res.append(cond)
def raises(fn):
    try: fn(); return False
    except PartyValidationError as e: return "قبلاً" in str(e)
a = ps.create_party(ACT, P(display_name="علی", mobile="۰۹۱۲۰۰۰۰۰۰۱"))
chk("first party with mobile created", a is not None)
chk("second ACTIVE party same mobile (Persian digits) rejected", raises(lambda: ps.create_party(ACT, P(display_name="رضا", mobile="09120000001"))))
b = ps.create_party(ACT, P(display_name="بدون موبایل"))
chk("party without mobile allowed twice", ps.create_party(ACT, P(display_name="بی‌موبایل ۲")) is not None)
chk("update another party to taken mobile rejected", raises(lambda: ps.update_party(ACT, b["id"], dict(P(display_name="بدون موبایل", mobile="09120000001")))))
ps.set_active(ACT, a["id"], False)
c = ps.create_party(ACT, P(display_name="جدید", mobile="09120000001"))
chk("after deactivating owner, same mobile can be reused", c is not None)
chk("reactivating old owner with duplicate mobile rejected", raises(lambda: ps.set_active(ACT, a["id"], True)))
d = ps.create_party(ACT, P(display_name="خانواده", mobile="09120000009"))
chk("editing a party keeping its own mobile is allowed", ps.update_party(ACT, d["id"], P(display_name="خانواده ویرایش", mobile="09120000009")) is not None)
print("RESULT", sum(res), "/", len(res))
