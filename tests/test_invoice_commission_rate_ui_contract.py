# -*- coding: utf-8 -*-
"""Source-level UI contract checks for invoice-specific commission controls."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class InvoiceCommissionRateUIContractTests(unittest.TestCase):
    def test_owner_commission_override_is_invoice_scoped_and_blank_inherits_cargo_contract(self):
        source = (ROOT / "src/rasme_kasebi_persian/ui/sales_screen.py").read_text(encoding="utf-8")
        self.assertIn("حق‌العمل صاحب جنس در همین فاکتور", source)
        self.assertIn("owner_commission_rate_percent", source)
        self.assertIn("خالی = نرخ قرارداد زمان ورود محموله", source)
        self.assertIn("فقط برای همین فاکتور", source)

    def test_broker_rate_label_and_basis_are_invoice_scoped(self):
        source = (ROOT / "src/rasme_kasebi_persian/ui/sales_screen.py").read_text(encoding="utf-8")
        self.assertIn("نرخ پورسانت همین فاکتور (%)", source)
        self.assertIn("نرخ فقط برای همین فاکتور ذخیره می‌شود", source)

    def test_sales_service_stores_owner_override_and_applies_only_to_consignment_allocations(self):
        source = (ROOT / "src/rasme_shared_core/sales.py").read_text(encoding="utf-8")
        self.assertIn("owner_commission_rate_percent", source)
        self.assertIn("_apply_invoice_owner_commission_override", source)
        helper = source.split("def _apply_invoice_owner_commission_override", 1)[1].split("@guard_payload", 1)[0]
        self.assertIn('source_type_snapshot") or "") != "امانی"', helper)
        self.assertIn('"commission_mode"] = "درصد از فروش خالص"', helper)


if __name__ == "__main__":
    unittest.main()
