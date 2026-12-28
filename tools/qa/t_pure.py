import sys, datetime
sys.path.insert(0, "/home/claude/src/src")
from rasme_shared_core import persian_text as pt
from rasme_kasebi_persian.core import jalali, fiscal_year as fy
from rasme_shared_core import numbering, inventory_valuation as iv, vat_quarter as vq
from decimal import Decimal
fails = []
def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else "  -> " + str(info)))
    if not cond: fails.append(name)

# Persian digits
check("persian digits", pt.to_persian_digits("1403/09 ABC 12") == "۱۴۰۳/۰۹ ABC ۱۲", pt.to_persian_digits("1403/09 ABC 12"))
check("standard digits from persian (ASCII digits only)", pt.to_standard_digits("۱۲۳") == "123", pt.to_standard_digits("۱۲۳"))
# Jalali round trip for many dates
bad = 0
d = datetime.date(2000, 1, 1)
while d < datetime.date(2040, 1, 1):
    jy, jm, jd = jalali.gregorian_to_jalali(d)
    g = jalali.jalali_to_gregorian(jy, jm, jd)
    if g != d:
        bad += 1
        if bad < 3: print("  roundtrip mismatch", d, (jy,jm,jd), g)
    d += datetime.timedelta(days=1)
check("jalali round trip 2000-2040", bad == 0, bad)
# Known anchors
check("1 Farvardin 1404 = 2025-03-21", jalali.jalali_to_gregorian(1404,1,1) == datetime.date(2025,3,21), jalali.jalali_to_gregorian(1404,1,1))
check("leap 1403", fy.is_jalali_leap_year(1403) is True, fy.is_jalali_leap_year(1403))
check("esfand 1403 last day 30", fy.last_day_of_esfand(1403) == 30, fy.last_day_of_esfand(1403))
check("esfand 1404 last day 29", fy.last_day_of_esfand(1404) == 29, fy.last_day_of_esfand(1404))
# leap year count in 1 cycle of 33 years should be 8
leaps = sum(1 for y in range(1300, 1333) if fy.is_jalali_leap_year(y))
check("33-year cycle has 8 leap years", leaps == 8, leaps)
check("fiscal_year_bounds 1403", fy.fiscal_year_bounds(1403)[0] is not None, fy.fiscal_year_bounds(1403))
# Money text: currency after amount
try:
    m = pt.rtl_money_text("۱٬۲۳۴٬۵۶۷", "تومان")
    print("  rtl_money_text ->", repr(m))
    check("money: currency after amount (text order)", m.index("تومان") > m.index("۱") if "تومان" in m else False, m)
except Exception as e:
    check("rtl_money_text runs", False, e)
for amt in [0, 999, 1000, 1234567, 12000000, -50000]:
    try:
        from rasme_shared_core import persian_text as p2
        s = pt.rtl_money_text(amt if isinstance(amt,str) else f"{amt:,}".replace(",", "٬"), "تومان")
        print("  money", amt, "->", repr(s))
    except Exception as e:
        check("money formatting for %s" % amt, False, e)
# Quantity with unit
try: print("  qty ->", repr(pt.rtl_quantity_text("20.22", "کیلوگرم")))
except Exception as e: check("qty", False, e)
# Search folding (Persian Arabic letter variants)
check("search fold ي/ك", pt.search_matches("كتاب", "کتاب"), "")
check("search fold digits", pt.search_matches("۱۲", "12"), "")
# Numbering: jalali date key / document prefix
# Inventory valuation (dict layers, as the service expects)
L=[{"quantity":Decimal("10"),"unit_cost_minor":Decimal("1000"),"layer_index":0,"source_id":"a"},{"quantity":Decimal("10"),"unit_cost_minor":Decimal("1500"),"layer_index":1,"source_id":"b"}]
check("moving average unit cost 1250", iv.moving_average_unit_cost(L) == Decimal("1250"), iv.moving_average_unit_cost(L))
check("FIFO 15 units cost 17500", iv.calculate_fifo_cost(Decimal("15"), L)["cost_minor"] == 17500)
print("\nFAILS:", fails)
