# -*- coding: utf-8 -*-
"""Regression tests for displaying the source contract when invoice rate is blank."""
import unittest
from rasme_kasebi_persian.ui.sales_screen import (
    _owner_commission_contract_display,
    _owner_commission_override_allowed,
)


class OwnerCommissionBlankDisplayTests(unittest.TestCase):
    def test_blank_invoice_override_displays_percentage_contract(self):
        allocations = [{
            "source_type_snapshot": "امانی",
            "commission_mode": "درصد از فروش خالص",
            "commission_value": "5",
            "commission_unit_name_snapshot": "کیلوگرم",
        }]
        label = _owner_commission_contract_display(allocations, "", "IRT")
        self.assertIn("قرارداد ۵٪", label)
        self.assertNotEqual(label, "بدون حق‌العمل")
        self.assertTrue(_owner_commission_override_allowed(allocations))

    def test_blank_invoice_override_displays_fixed_per_unit_contract(self):
        allocations = [{
            "source_type_snapshot": "امانی",
            "commission_mode": "مبلغ ثابت به‌ازای واحد",
            "commission_value": "500000",
            "commission_unit_name_snapshot": "کیلوگرم",
        }]
        label = _owner_commission_contract_display(allocations, "", "IRT")
        self.assertIn("حق‌العمل ثابت", label)
        self.assertIn("۵۰۰٬۰۰۰", label)
        self.assertIn("کیلوگرم", label)
        self.assertNotIn("بدون حق‌العمل", label)
        self.assertFalse(_owner_commission_override_allowed(allocations))

    def test_blank_invoice_override_displays_agreed_owner_price_contract(self):
        allocations = [{
            "source_type_snapshot": "امانی",
            "commission_mode": "قیمت توافقی صاحب بار",
            "commission_value": "750000",
            "commission_unit_name_snapshot": "کیلوگرم",
        }]
        label = _owner_commission_contract_display(allocations, "", "IRT")
        self.assertIn("قیمت توافقی", label)
        self.assertIn("۷۵۰٬۰۰۰", label)
        self.assertNotIn("بدون حق‌العمل", label)
        self.assertFalse(_owner_commission_override_allowed(allocations))

    def test_missing_consignment_contract_is_not_mislabeled_as_no_commission(self):
        allocations = [{
            "source_type_snapshot": "امانی",
            "commission_mode": "بدون قرارداد",
            "commission_value": "",
        }]
        label = _owner_commission_contract_display(allocations, "", "IRT")
        self.assertEqual(label, "قرارداد ثبت نشده")
        self.assertNotEqual(label, "بدون حق‌العمل")
        self.assertFalse(_owner_commission_override_allowed(allocations))

    def test_unallocated_line_is_not_mislabeled_as_without_commission(self):
        self.assertEqual(
            _owner_commission_contract_display([], "", "IRT"),
            "تخصیص منبع مشخص نیست",
        )

    def test_unknown_nonconsignment_source_is_not_mislabeled_as_without_commission(self):
        allocations = [{"source_type_snapshot": "منبع نامشخص", "commission_mode": "", "commission_value": ""}]
        self.assertEqual(
            _owner_commission_contract_display(allocations, "", "IRT"),
            "منبع/قرارداد نامشخص",
        )

    def test_purchased_stock_only_is_correctly_labeled_without_owner_commission(self):
        allocations = [{
            "source_type_snapshot": "خرید",
            "commission_mode": "بدون قرارداد",
            "commission_value": "",
        }]
        self.assertEqual(_owner_commission_contract_display(allocations, "", "IRT"), "بدون حق‌العمل")
        self.assertFalse(_owner_commission_override_allowed(allocations))

    def test_mixed_consignment_and_purchase_displays_contract_and_only_allows_valid_percent_override(self):
        allocations = [
            {"source_type_snapshot": "امانی", "commission_mode": "درصد از فروش خالص", "commission_value": "5"},
            {"source_type_snapshot": "خرید", "commission_mode": "بدون قرارداد", "commission_value": ""},
        ]
        label = _owner_commission_contract_display(allocations, "4", "IRT")
        self.assertIn("قرارداد ۵٪", label)
        self.assertIn("این فاکتور ۴٪", label)
        self.assertTrue(_owner_commission_override_allowed(allocations))

    def test_percentage_override_is_flagged_when_source_contract_is_not_percentage_based(self):
        allocations = [{
            "source_type_snapshot": "امانی",
            "commission_mode": "مبلغ ثابت به‌ازای واحد",
            "commission_value": "500000",
            "commission_unit_name_snapshot": "کیلوگرم",
        }]
        label = _owner_commission_contract_display(allocations, "4", "IRT")
        self.assertIn("با قرارداد سازگار نیست", label)
        self.assertFalse(_owner_commission_override_allowed(allocations))


if __name__ == "__main__":
    unittest.main()
