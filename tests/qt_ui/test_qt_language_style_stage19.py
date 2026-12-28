"""Data-safe language bridge regression tests for the Qt preview screens."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src"
import sys
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
try:
    from rasme_kasebi_persian.qt_ui.qt_compat import (  # noqa: E402
        QApplication, QWidget, QLabel, QComboBox, QTableWidget, QTableWidgetItem,
    )
    from rasme_kasebi_persian.qt_ui.language_style import (  # noqa: E402
        LANGUAGE_STYLE_CASUAL, LANGUAGE_STYLE_FORMAL, LanguageStyleStore,
        register_static_caption, register_static_combo_items,
        register_static_table_headers, apply_qt_language_style,
    )
except ImportError as exc:
    pytest.skip("PySide2 5.15.2.1 is not installed in this runtime: {}".format(exc), allow_module_level=True)

_APP = QApplication.instance() or QApplication([])


def test_static_caption_changes_and_round_trips_without_touching_unregistered_data():
    root = QWidget()
    static = QLabel("صاحب بار", root)
    record_value = QLabel("صاحب بار", root)
    register_static_caption(static, "صاحب بار")
    apply_qt_language_style(root, LANGUAGE_STYLE_CASUAL)
    assert static.text() == "صاحب جنس"
    assert record_value.text() == "صاحب بار"
    apply_qt_language_style(root, LANGUAGE_STYLE_FORMAL)
    assert static.text() == "صاحب بار"
    assert record_value.text() == "صاحب بار"
    root.deleteLater()


def test_static_combo_translates_display_only_and_preserves_canonical_item_data():
    root = QWidget()
    combo = QComboBox(root)
    combo.addItem("صاحب بار", "party_owner")
    register_static_combo_items(combo)
    apply_qt_language_style(combo, LANGUAGE_STYLE_CASUAL)
    assert combo.itemText(0) == "صاحب جنس"
    assert combo.itemData(0) == "party_owner"
    apply_qt_language_style(combo, LANGUAGE_STYLE_FORMAL)
    assert combo.itemText(0) == "صاحب بار"
    assert combo.itemData(0) == "party_owner"
    combo.deleteLater()


def test_table_header_localization_does_not_change_business_cells():
    root = QWidget()
    table = QTableWidget(1, 1, root)
    table.setHorizontalHeaderLabels(["صاحب بار"])
    table.setItem(0, 0, QTableWidgetItem("صاحب بار"))
    register_static_table_headers(table, ["صاحب بار"])
    apply_qt_language_style(table, LANGUAGE_STYLE_CASUAL)
    assert table.horizontalHeaderItem(0).text() == "صاحب جنس"
    assert table.item(0, 0).text() == "صاحب بار"
    apply_qt_language_style(table, LANGUAGE_STYLE_FORMAL)
    assert table.horizontalHeaderItem(0).text() == "صاحب بار"
    assert table.item(0, 0).text() == "صاحب بار"
    table.deleteLater()


def test_new_qt_user_language_store_defaults_to_formal():
    import tempfile
    with tempfile.TemporaryDirectory() as folder:
        store = LanguageStyleStore(folder, "new-qt-user")
        assert store.load() == LANGUAGE_STYLE_FORMAL
        store.save(LANGUAGE_STYLE_CASUAL)
        assert store.load() == LANGUAGE_STYLE_CASUAL
