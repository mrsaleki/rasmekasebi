"""Regression tests for the completed Persian display-language pack."""
import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC = PROJECT_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from rasme_kasebi_persian.ui.language_style import (  # noqa: E402
    LANGUAGE_STYLE_CASUAL,
    LANGUAGE_STYLE_FORMAL,
    LanguageStyleStore,
    _PHRASE_PAIRS,
    install_window_title_translation,
    normalize_language_style,
    set_language_style,
    translate_caption,
)


class LanguageStyleCompleteTests(unittest.TestCase):
    def test_glossary_has_no_duplicate_formal_keys(self):
        formal_keys = [formal for formal, _casual in _PHRASE_PAIRS]
        self.assertEqual(len(formal_keys), len(set(formal_keys)))
        self.assertGreaterEqual(len(_PHRASE_PAIRS), 390)

    def test_all_glossary_phrases_round_trip(self):
        for formal, _casual in _PHRASE_PAIRS:
            with self.subTest(formal=formal):
                sample = formal.replace("{0}", "TEST123").replace("{}", "TEST123")
                casual = translate_caption(sample, LANGUAGE_STYLE_CASUAL)
                self.assertEqual(translate_caption(casual, LANGUAGE_STYLE_FORMAL), sample)

    def test_dynamic_tracking_code_is_preserved(self):
        original = "پیام شما ثبت شد و برای پاسخ به مسئول فروشگاه ارسال شد. شناسه پیگیری: 12345"
        casual = translate_caption(original, LANGUAGE_STYLE_CASUAL)
        self.assertIn("پیامت ثبت شد", casual)
        self.assertIn("12345", casual)
        self.assertEqual(translate_caption(casual, LANGUAGE_STYLE_FORMAL), original)

    def test_dynamic_deadline_and_amounts_are_preserved(self):
        pairs = (
            "تا تاریخ سررسید ۱۴۰۵/۰۹/۰۱ امکان انجام عملیات یا تغییر وضعیت این چک وجود ندارد.",
            "امتیاز قابل استفادهٔ مشتری کافی نیست؛ موجودی فعلی ۳ امتیاز است.",
            "در هر نوبت حداکثر ۸ لیبل قابل چاپ است.",
            "مقدار «۱۲۳٬۰۰۰» معتبر نیست.",
        )
        for original in pairs:
            with self.subTest(original=original):
                casual = translate_caption(original, LANGUAGE_STYLE_CASUAL)
                for token in ("۱۴۰۵/۰۹/۰۱", "۳ امتیاز", "۸", "۱۲۳٬۰۰۰"):
                    if token in original:
                        self.assertIn(token, casual)
                self.assertEqual(translate_caption(casual, LANGUAGE_STYLE_FORMAL), original)
        # Runtime text inside a placeholder must not be changed by generic particles.
        embedded_value = "مقدار «اگر» معتبر نیست."
        embedded_casual = translate_caption(embedded_value, LANGUAGE_STYLE_CASUAL)
        self.assertEqual(embedded_casual, "مقدار «اگر» درست نیست.")
        self.assertEqual(translate_caption(embedded_casual, LANGUAGE_STYLE_FORMAL), embedded_value)

    def test_requested_business_vocabulary(self):
        examples = {
            "به حساب واریز شده": "اومده تو حساب",
            "چک را خرج کردیم": "چک رو خرج کردیم",
            "ارسال مجدد": "دوباره بفرست",
            "تحویل ناقص": "بخشی از بار رو هنوز تحویل ندادیم",
            "صاحب بار": "صاحب جنس",
            "کالای امانی": "جنس امانت",
        }
        for formal, casual_expected in examples.items():
            with self.subTest(formal=formal):
                casual = translate_caption(formal, LANGUAGE_STYLE_CASUAL)
                self.assertEqual(casual, casual_expected)
                self.assertEqual(translate_caption(casual, LANGUAGE_STYLE_FORMAL), formal)

    def test_ascii_only_and_financial_display_are_not_changed(self):
        self.assertEqual(translate_caption("Invoice ID: ABC-123", LANGUAGE_STYLE_CASUAL), "Invoice ID: ABC-123")
        amount = "۱۲۳٬۰۰۰ تومان"
        self.assertEqual(translate_caption(amount, LANGUAGE_STYLE_CASUAL), amount)

    def test_tk_window_titles_follow_style_and_restore_source(self):
        # Exercise tkinter.Wm without creating a real window/display server.
        import tkinter

        class FakeTkCall(object):
            def __init__(self):
                self.current_title = ""

            def call(self, *args):
                if args[:2] != ("wm", "title"):
                    raise AssertionError("unexpected Tcl call: {!r}".format(args))
                if len(args) == 3 or (len(args) == 4 and args[3] is None):
                    return self.current_title
                self.current_title = str(args[3])
                return self.current_title

        class FakeWindow(tkinter.Wm):
            def __init__(self):
                self.tk = FakeTkCall()
                self._w = ".fake"

            def winfo_exists(self):
                return True

        install_window_title_translation()
        window = FakeWindow()
        self.addCleanup(set_language_style, LANGUAGE_STYLE_CASUAL)
        set_language_style(LANGUAGE_STYLE_CASUAL)
        window.title("عدم دسترسی به فاکتور فروش")
        self.assertEqual(window.tk.current_title, "به فاکتور فروش دسترسی نداری")
        self.assertEqual(window.title(), "به فاکتور فروش دسترسی نداری")
        set_language_style(LANGUAGE_STYLE_FORMAL)
        self.assertEqual(window.tk.current_title, "عدم دسترسی به فاکتور فروش")
        self.assertEqual(window._rasme_language_title_source, "عدم دسترسی به فاکتور فروش")

    def test_dynamic_menu_and_treeview_headings_follow_language_style(self):
        from unittest import mock
        from rasme_kasebi_persian.ui import rtl_layout

        class FakeMenu(object):
            def add(self, item_type, cnf=None, **kw):
                self.last_add = (item_type, cnf or {}, kw)
                return self.last_add

            def entryconfigure(self, index, cnf=None, **kw):
                self.last_entry = (index, cnf, kw)
                return self.last_entry

        class FakeTreeview(object):
            def heading(self, column, option=None, **kw):
                self.last_heading = (column, option, kw)
                return self.last_heading

        self.addCleanup(set_language_style, LANGUAGE_STYLE_CASUAL)
        set_language_style(LANGUAGE_STYLE_CASUAL)
        with mock.patch.object(rtl_layout.tk, "Menu", FakeMenu), \
             mock.patch.object(rtl_layout.ttk, "Treeview", FakeTreeview):
            rtl_layout._wrap_dynamic_menu_labels()
            rtl_layout._wrap_dynamic_treeview_headings()
            menu = FakeMenu()
            menu.add("command", label="صاحب بار")
            self.assertEqual(menu.last_add[2]["label"], "صاحب جنس")
            menu.entryconfigure(0, label="صاحب بار")
            self.assertEqual(menu.last_entry[2]["label"], "صاحب جنس")
            menu.add("command", cnf={"label": "صاحب بار"})
            self.assertEqual(menu.last_add[1]["label"], "صاحب جنس")
            table = FakeTreeview()
            table.heading("#1", text="صاحب بار")
            self.assertEqual(table.last_heading[2]["text"], "صاحب جنس")

    def test_print_reports_translate_captions_but_preserve_business_data(self):
        from unittest import mock
        from rasme_kasebi_persian.ui import financial_printing
        from rasme_kasebi_persian.ui.consignment_printing import _field
        from rasme_kasebi_persian.ui.purchase_printing import _base_html as purchase_html
        from rasme_kasebi_persian.ui.sales_printing import _base_html as sales_html

        self.addCleanup(set_language_style, LANGUAGE_STYLE_CASUAL)
        set_language_style(LANGUAGE_STYLE_CASUAL)

        for name, builder in (("sales", sales_html), ("purchase", purchase_html)):
            with self.subTest(report=name):
                options = {"totals": (("صاحب بار", "صاحب بار"),)}
                if name == "sales":
                    options["note"] = "صاحب بار"
                document = builder(
                    "گزارش گردش حساب", "", ("صاحب بار",), (("صاحب بار",),),
                    "ذغالی و طلایی", **options
                )
                self.assertIn("گزارش ریز حساب‌وکتاب", document)
                self.assertIn("<th>صاحب جنس</th>", document)
                self.assertIn("<td>صاحب بار</td>", document)
                self.assertIn("<strong>صاحب بار</strong>", document)

        self.assertIn('class="label">صاحب جنس</span><strong>صاحب بار</strong>', _field("صاحب بار", "صاحب بار"))
        self.assertEqual(financial_printing._caption("صاحب بار"), "صاحب جنس")
        with mock.patch.object(financial_printing, "open_local_html_file", return_value=True), \
             mock.patch.object(financial_printing, "append_attachment_count_note", return_value=None):
            output_path = financial_printing._document(
                "گزارش گردش حساب", "", (("صاحب بار", "صاحب بار"),), "language-test"
            )
        try:
            rendered = Path(output_path).read_text(encoding="utf-8")
            self.assertIn("گزارش ریز حساب‌وکتاب", rendered)
            self.assertIn("<th>صاحب جنس</th>", rendered)
            self.assertIn("<td>صاحب بار</td>", rendered)
        finally:
            Path(output_path).unlink(missing_ok=True)

    def test_cargo_labels_and_digital_approval_translate_only_static_copy(self):
        from rasme_kasebi_persian.ui.approval_printing import append_digital_approval_stamp
        from rasme_kasebi_persian.ui.cargo_label_printing import build_cargo_label_html

        self.addCleanup(set_language_style, LANGUAGE_STYLE_CASUAL)
        set_language_style(LANGUAGE_STYLE_CASUAL)
        label = build_cargo_label_html(
            {"document_no": "BAR-1405-1", "cargo_mark": "صاحب بار"},
            1, packaging_counts=(("کارتن", 1),),
        )
        self.assertIn("شمارهٔ بارنامه", label)
        self.assertIn("علامت بار: <strong>صاحب بار</strong>", label)
        self.assertIn("<title>چاپ لیبل بارنامه</title>", label)

        stamped = append_digital_approval_stamp("<html><head><style></style></head><body></body></html>", {
            "status": "accepted", "display_id": "APP-123", "party_name": "صاحب بار",
            "callback_user_name": "صاحب بار", "document_no": "BAR-1",
            "responded_at_display": "۱۴۰۵/۱۰/۰۴", "document_hash": "صاحب بار",
        })
        self.assertIn("APP-123", stamped)
        self.assertIn("صاحب بار", stamped)
        self.assertIn("تأییدیه دیجیتال ثبت‌شده از طریق پیام‌رسان بله", stamped)
        self.assertNotIn("{approval_id}", stamped)

    def test_new_user_language_default_is_formal(self):
        with tempfile.TemporaryDirectory() as directory:
            store = LanguageStyleStore(directory, user_id="new-language-user")
            self.assertEqual(store.load(), LANGUAGE_STYLE_FORMAL)

    def test_dynamic_label_values_are_not_translated_by_default(self):
        from rasme_kasebi_persian.ui.rtl_layout import _display_text_for
        from rasme_kasebi_persian.ui.caption_punctuation import normalize_persian_caption_text
        set_language_style(LANGUAGE_STYLE_CASUAL)
        self.addCleanup(set_language_style, LANGUAGE_STYLE_FORMAL)
        source = "صاحب بار"
        self.assertEqual(translate_caption(source), "صاحب جنس")
        self.assertEqual(
            _display_text_for(None, source, normalize_persian_caption_text, translate=False),
            source,
        )

    def test_static_readonly_combo_whitelist_excludes_dynamic_party_names(self):
        from rasme_kasebi_persian.ui.language_static_options import STATIC_READONLY_COMBO_GROUPS
        self.assertIn(("همه", "حقیقی", "حقوقی"), STATIC_READONLY_COMBO_GROUPS)
        self.assertNotIn(("صاحب بار", "شرکت الماس"), STATIC_READONLY_COMBO_GROUPS)

    def test_style_store_remains_compatible(self):
        with tempfile.TemporaryDirectory() as directory:
            store = LanguageStyleStore(directory, user_id="language-test")
            self.assertEqual(store.save(LANGUAGE_STYLE_FORMAL), LANGUAGE_STYLE_FORMAL)
            self.assertEqual(store.load(), LANGUAGE_STYLE_FORMAL)
            self.assertEqual(normalize_language_style("unknown"), LANGUAGE_STYLE_FORMAL)

    def test_excel_export_localizes_headers_but_preserves_rows(self):
        import zipfile
        from tempfile import TemporaryDirectory
        from rasme_kasebi_persian.ui.localized_excel import write_xlsx
        from rasme_kasebi_persian.ui.language_style import LANGUAGE_STYLE_CASUAL
        set_language_style(LANGUAGE_STYLE_CASUAL)
        palette = {"navy": "17365D", "border": "CBD5E1", "text": "263445", "row_alt": "F2F6FA"}
        with TemporaryDirectory() as folder:
            output = Path(folder) / "language_export.xlsx"
            write_xlsx(
                str(output), "گزارش گردش حساب", ("صاحب بار", "مبلغ"),
                (("صاحب بار", "۱۲۳٬۰۰۰"),), palette, footer_text="گزارش گردش حساب",
            )
            with zipfile.ZipFile(str(output)) as archive:
                workbook = archive.read("xl/workbook.xml").decode("utf-8")
                sheet = archive.read("xl/worksheets/sheet1.xml").decode("utf-8")
            self.assertIn("ریز حساب", workbook)
            self.assertIn("صاحب جنس", sheet)
            self.assertIn("صاحب بار", sheet)
            self.assertIn("۱۲۳٬۰۰۰", sheet)
        set_language_style(LANGUAGE_STYLE_FORMAL)

    def test_qt_messagebox_templates_translate_static_copy_and_preserve_dynamic_values(self):
        from rasme_kasebi_persian.ui.language_style import translate_messagebox_caption
        set_language_style(LANGUAGE_STYLE_CASUAL)
        title = translate_messagebox_caption("عدم دسترسی", LANGUAGE_STYLE_CASUAL)
        self.assertEqual(title, "دسترسی نداری")
        template = "آیا از {} کردن «{}» مطمئن هستید؟\nسوابق و ارتباطات این شخص حفظ می‌شود."
        rendered = template.format("غیرفعال", "صاحب بار")
        translated = translate_messagebox_caption(rendered, LANGUAGE_STYLE_CASUAL)
        self.assertNotEqual(rendered, translated)
        self.assertIn("غیرفعال", translated)
        self.assertIn("صاحب بار", translated)
        self.assertNotIn("صاحب جنس", translated)
        self.assertEqual(
            translate_messagebox_caption("خطای ناشناخته: صاحب بار", LANGUAGE_STYLE_CASUAL),
            "خطای ناشناخته: صاحب بار",
        )
        set_language_style(LANGUAGE_STYLE_FORMAL)

    def test_qt_messagebox_wrapper_localizes_static_text_and_leaves_runtime_error(self):
        import sys
        import types
        from unittest.mock import patch
        from rasme_kasebi_persian.qt_ui import language_style as qt_language_style

        fake_compat = types.ModuleType("rasme_kasebi_persian.qt_ui.qt_compat")
        class FakeMessageBox(object):
            @staticmethod
            def warning(*args, **kwargs):
                return args, kwargs
            @staticmethod
            def information(*args, **kwargs):
                return args, kwargs
            @staticmethod
            def critical(*args, **kwargs):
                return args, kwargs
            @staticmethod
            def question(*args, **kwargs):
                return args, kwargs
            @staticmethod
            def about(*args, **kwargs):
                return args, kwargs
        fake_compat.QMessageBox = FakeMessageBox
        previous_flag = qt_language_style._QT_MESSAGEBOX_TRANSLATION_INSTALLED
        try:
            qt_language_style._QT_MESSAGEBOX_TRANSLATION_INSTALLED = False
            with patch.dict(sys.modules, {"rasme_kasebi_persian.qt_ui.qt_compat": fake_compat}):
                qt_language_style.install_qt_messagebox_translation()
                set_language_style(LANGUAGE_STYLE_CASUAL)
                args, kwargs = FakeMessageBox.warning(
                    None, "عدم دسترسی", "مجوز ثبت شخص جدید را ندارید."
                )
                self.assertEqual(args[1], "دسترسی نداری")
                self.assertEqual(args[2], "اجازهٔ ثبت شخص جدید رو نداری.")
                args, _kwargs = FakeMessageBox.warning(
                    None, "خطای ثبت", "علت خطا: ConnectionResetByPeer"
                )
                self.assertEqual(args[2], "علت خطا: ConnectionResetByPeer")
        finally:
            qt_language_style._QT_MESSAGEBOX_TRANSLATION_INSTALLED = previous_flag
            set_language_style(LANGUAGE_STYLE_FORMAL)

    def test_qt_statusbar_wrapper_localizes_only_static_messages(self):
        import sys
        import types
        from unittest.mock import patch
        from rasme_kasebi_persian.qt_ui import language_style as qt_language_style

        fake_compat = types.ModuleType("rasme_kasebi_persian.qt_ui.qt_compat")
        class FakeStatusBar(object):
            def showMessage(self, message, *args, **kwargs):
                return (message, args, kwargs)
        fake_compat.QStatusBar = FakeStatusBar
        previous_flag = qt_language_style._QT_STATUSBAR_TRANSLATION_INSTALLED
        try:
            qt_language_style._QT_STATUSBAR_TRANSLATION_INSTALLED = False
            with patch.dict(sys.modules, {"rasme_kasebi_persian.qt_ui.qt_compat": fake_compat}):
                qt_language_style.install_qt_statusbar_translation()
                set_language_style(LANGUAGE_STYLE_CASUAL)
                result = FakeStatusBar().showMessage("کنترل نشست برای این پنجره فعال نیست.", 5000)
                self.assertEqual(result[0], "کنترل نشست برای این پنجره فعال نشده.")
                dynamic = "خطای نشست برای صاحب بار: ConnectionResetByPeer"
                result = FakeStatusBar().showMessage(dynamic, 5000)
                self.assertEqual(result[0], dynamic)
        finally:
            qt_language_style._QT_STATUSBAR_TRANSLATION_INSTALLED = previous_flag
            set_language_style(LANGUAGE_STYLE_FORMAL)

    def test_multi_sheet_excel_export_localizes_headers_but_preserves_rows(self):
        import zipfile
        from tempfile import TemporaryDirectory
        from rasme_kasebi_persian.ui.localized_excel import write_xlsx_multi
        set_language_style(LANGUAGE_STYLE_CASUAL)
        palette = {"navy": "17365D", "border": "CBD5E1", "text": "263445", "row_alt": "F2F6FA"}
        with TemporaryDirectory() as folder:
            output = Path(folder) / "language_export_multi.xlsx"
            write_xlsx_multi(
                str(output),
                [{"title": "گزارش گردش حساب", "headers": ("صاحب بار", "مبلغ"),
                  "rows": (("صاحب بار", "۱۲۳٬۰۰۰"),), "footer_text": "گزارش گردش حساب"}],
                palette,
            )
            with zipfile.ZipFile(str(output)) as archive:
                workbook = archive.read("xl/workbook.xml").decode("utf-8")
                sheet = archive.read("xl/worksheets/sheet1.xml").decode("utf-8")
            self.assertIn("ریز حساب", workbook)
            self.assertIn("صاحب جنس", sheet)
            self.assertIn("صاحب بار", sheet)
            self.assertIn("۱۲۳٬۰۰۰", sheet)
        set_language_style(LANGUAGE_STYLE_FORMAL)

    def test_canvas_translator_uses_exact_static_caption_allow_list(self):
        from rasme_kasebi_persian.ui import rtl_layout
        source = (Path(__file__).resolve().parents[1] / "src" / "rasme_kasebi_persian" / "ui" / "rtl_layout.py").read_text(encoding="utf-8")
        self.assertIn("static_canvas_captions = frozenset", source)
        self.assertIn("source in static_canvas_captions", source)
        self.assertIn("اطلاعات فروش برای نمایش موجود نیست", source)


    def test_messagebox_template_translation_preserves_embedded_business_data(self):
        from rasme_kasebi_persian.ui.language_style import translate_messagebox_caption
        set_language_style(LANGUAGE_STYLE_CASUAL)
        template = "بازکردن صفحهٔ «{}» ناموفق بود.\nجزئیات خطا: {}"
        rendered = template.format("صاحب بار", "خطای آزمایشی")
        translated = translate_messagebox_caption(rendered, LANGUAGE_STYLE_CASUAL)
        self.assertIn("صاحب بار", translated)
        self.assertNotIn("صاحب جنس", translated)
        self.assertNotEqual(rendered, translated)
        # Unrecognized dynamic strings are left untouched rather than guessed.
        self.assertEqual(translate_messagebox_caption("سلام صاحب بار", LANGUAGE_STYLE_CASUAL), "سلام صاحب بار")
        set_language_style(LANGUAGE_STYLE_FORMAL)



if __name__ == "__main__":
    unittest.main(verbosity=2)
