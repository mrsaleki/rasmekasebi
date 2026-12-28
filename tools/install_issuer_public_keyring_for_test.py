# -*- coding: utf-8 -*-
"""Install the issuer's public-only key ring for an isolated development test.

This utility deliberately refuses to run for commercial builds. A raw key ring
is not an adequate trust anchor for a commercial customer application; commercial
releases must pin the intended issuer public key or verify a ring signed by a
separately pinned trust root.
"""
from __future__ import print_function

import argparse
import hashlib
import os
import shutil
import sys
import tempfile
from datetime import datetime, timezone

APP_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))


def _looks_like_source_root(path):
    """Return True when *path* contains both required project packages."""
    return (
        os.path.isfile(os.path.join(path, "rasme_kasebi_persian", "build_policy.py"))
        and os.path.isfile(os.path.join(path, "rasme_shared_core", "issuer_key_bridge.py"))
    )


def _find_import_root(project_root, current_dir=None):
    """Find the source import root without relying on the caller's CWD.

    Supported layouts are ``project/src/<package>``, ``project/<package>``,
    and one nested checkout such as ``project/app/src/<package>``. The search
    is deliberately bounded and excludes virtual environments/build folders.
    """
    project_root = os.path.abspath(project_root)
    current_dir = os.path.abspath(current_dir or os.getcwd())
    candidates = []
    seen = set()

    def add(path):
        path = os.path.abspath(path)
        key = os.path.normcase(path)
        if key not in seen:
            seen.add(key)
            if _looks_like_source_root(path):
                candidates.append(path)

    # Prefer the source tree adjacent to this utility, then a source tree
    # nested directly under the project folder.
    add(os.path.join(project_root, "src"))
    add(project_root)

    excluded = {".git", ".venv", "venv", "node_modules", "build", "dist", "__pycache__", ".tox"}
    try:
        children = sorted(
            name for name in os.listdir(project_root)
            if os.path.isdir(os.path.join(project_root, name)) and name.lower() not in excluded
        )
    except OSError:
        children = []
    for child in children:
        child_path = os.path.join(project_root, child)
        add(os.path.join(child_path, "src"))
        add(child_path)

    # If the utility was copied into a tools folder outside the source root,
    # inspect CWD and its immediate source layout as a fallback.
    if os.path.normcase(current_dir) != os.path.normcase(project_root):
        add(os.path.join(current_dir, "src"))
        add(current_dir)
        try:
            cwd_children = sorted(
                name for name in os.listdir(current_dir)
                if os.path.isdir(os.path.join(current_dir, name)) and name.lower() not in excluded
            )
        except OSError:
            cwd_children = []
        for child in cwd_children:
            child_path = os.path.join(current_dir, child)
            add(os.path.join(child_path, "src"))
            add(child_path)

    # Ancestors often expose the repo root when a tool is run from a nested
    # working directory. We test each ancestor directly, not its whole tree.
    for origin in (project_root, current_dir):
        parent = os.path.dirname(origin)
        for _ in range(4):
            if not parent or parent == os.path.dirname(parent):
                break
            add(os.path.join(parent, "src"))
            add(parent)
            parent = os.path.dirname(parent)

    if not candidates:
        raise ImportError(
            "ساختار سورس کامل رسم کاسبی پیدا نشد. باید این دو مسیر کنار هم موجود باشند: "
            "src\\rasme_kasebi_persian\\build_policy.py و "
            "src\\rasme_shared_core\\issuer_key_bridge.py. "
            "این ابزار را از پوشهٔ سورس کامل Stage507 اجرا کن؛ قرار دادن فایل ابزار به‌تنهایی کافی نیست. "
            "پوشهٔ ابزار: {} | پوشهٔ اجرا: {}".format(project_root, current_dir)
        )

    # First candidate follows the explicit precedence above; no arbitrary
    # directory walk or CWD-dependent import is used.
    return candidates[0]


try:
    SRC_ROOT = _find_import_root(APP_ROOT)
except ImportError as _source_error:
    print("خطای ساختار پروژه: {}".format(_source_error), file=sys.stderr)
    raise
if SRC_ROOT not in sys.path:
    sys.path.insert(0, SRC_ROOT)

try:
    from rasme_kasebi_persian.build_policy import BUILD_CHANNEL
    from rasme_shared_core.issuer_key_bridge import (
        MAX_KEYRING_BYTES,
        default_issuer_keyring_path,
        load_development_issuer_keys,
    )
except ModuleNotFoundError as _import_error:
    if _import_error.name in ("rasme_kasebi_persian", "rasme_shared_core"):
        raise ImportError(
            "ماژول‌های سورس پیدا نشدند. ابزار را از پوشهٔ کامل Stage507 اجرا کن؛ "
            "وجود پوشهٔ tools بدون پوشهٔ src کافی نیست. مسیر جست‌وجوشده: {}".format(SRC_ROOT)
        ) from _import_error
    raise


def _read_bounded(path):
    with open(path, "rb") as stream:
        raw = stream.read(MAX_KEYRING_BYTES + 1)
    if len(raw) > MAX_KEYRING_BYTES:
        raise ValueError("حجم حلقهٔ کلید از حد مجاز ۴ مگابایت بیشتر است.")
    return raw


def _choose_file():
    try:
        import tkinter as tk
        from tkinter import filedialog
    except Exception:
        return None
    root = tk.Tk()
    root.withdraw()
    try:
        path = filedialog.askopenfilename(
            title="انتخاب حلقهٔ عمومی صادرشده از مدیر مجوز الماس",
            filetypes=[("حلقهٔ کلید عمومی JSON", "*.json"), ("همهٔ فایل‌ها", "*.*")],
        )
    finally:
        root.destroy()
    return path or None


def _atomic_write(path, data):
    folder = os.path.dirname(os.path.abspath(path))
    if not os.path.isdir(folder):
        os.makedirs(folder)
    fd, temporary = tempfile.mkstemp(prefix=".almas-keyring-", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            try:
                os.fsync(stream.fileno())
            except OSError:
                pass
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            try:
                os.remove(temporary)
            except OSError:
                pass


def _ids(document):
    return {entry["key_id"] for entry in document.get("keys", [])}


def install(source, replace=False):
    if BUILD_CHANNEL != "development":
        raise RuntimeError(
            "این ابزار فقط برای سورس/بستهٔ توسعه‌ای است؛ حلقهٔ خام نباید در نسخهٔ تجاری مورد اعتماد قرار گیرد."
        )
    source = os.path.abspath(os.path.expanduser(source))
    if not os.path.isfile(source):
        raise ValueError("فایل حلقهٔ عمومی پیدا نشد: {}".format(source))
    destination = default_issuer_keyring_path()
    if os.path.normcase(source) == os.path.normcase(os.path.abspath(destination)):
        document = load_development_issuer_keys(source)
        return {"destination": destination, "active_key_id": document["active_key_id"],
                "key_count": len(document["keys"]), "already_installed": True, "backup": None}

    raw = _read_bounded(source)
    # Validate exactly the same shape/IDs/DER that the application bridge accepts.
    source_doc = load_development_issuer_keys(source)
    backup = None
    if os.path.isfile(destination):
        existing_doc = load_development_issuer_keys(destination)
        if hashlib.sha256(_read_bounded(destination)).hexdigest() == hashlib.sha256(raw).hexdigest():
            return {"destination": destination, "active_key_id": source_doc["active_key_id"],
                    "key_count": len(source_doc["keys"]), "already_installed": True, "backup": None}
        if not replace:
            raise FileExistsError(
                "حلقهٔ کلید دیگری از قبل نصب است. برای جلوگیری از جایگزینی ناخواسته، "
                "ابزار متوقف شد. فقط پس از بررسی حلقهٔ صادرشده، دوباره با گزینهٔ --replace اجرا کن."
            )
        old_ids = _ids(existing_doc)
        new_ids = _ids(source_doc)
        if not old_ids.issubset(new_ids):
            removed = sorted(old_ids - new_ids)
            raise ValueError(
                "حلقهٔ جدید برخی کلیدهای قبلی را حذف می‌کند؛ برای حفظ مجوزهای قبلی رد شد. "
                "شناسه‌های حذف‌شده: {}".format(", ".join(removed))
            )
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup = destination + ".backup-" + stamp
        if os.path.exists(backup):
            raise FileExistsError("مسیر نسخهٔ پشتیبان از قبل وجود دارد: {}".format(backup))
        shutil.copy2(destination, backup)

    _atomic_write(destination, raw)
    final_doc = load_development_issuer_keys(destination)
    if final_doc["active_key_id"] != source_doc["active_key_id"] or _ids(final_doc) != _ids(source_doc):
        raise RuntimeError("بررسی مجدد حلقه پس از نصب با فایل مبدأ یکسان نبود.")
    return {"destination": destination, "active_key_id": final_doc["active_key_id"],
            "key_count": len(final_doc["keys"]), "already_installed": False, "backup": backup}


def main(argv=None):
    parser = argparse.ArgumentParser(description="نصب حلقهٔ عمومی فقط برای آزمون توسعه‌ای رسم کاسبی")
    parser.add_argument("source", nargs="?", help="مسیر فایل ALMAS_PUBLIC_KEYRING.json")
    parser.add_argument("--replace", action="store_true", help="جایگزینی حلقهٔ قبلی پس از بررسی حفظ کلیدهای آن")
    args = parser.parse_args(argv)
    source = args.source or _choose_file()
    if not source:
        print("عملیات لغو شد؛ فایلی انتخاب نشد.")
        return 2
    try:
        result = install(source, replace=args.replace)
    except Exception as exc:
        print("نصب حلقهٔ کلید ناموفق بود: {}".format(exc))
        return 1
    print("حلقهٔ کلید عمومی با موفقیت بررسی شد.")
    print("شناسهٔ کلید فعال: {}".format(result["active_key_id"]))
    print("تعداد کلیدهای عمومی: {}".format(result["key_count"]))
    print("مسیر نصب: {}".format(result["destination"]))
    if result["backup"]:
        print("نسخهٔ قبلی نگهداری شد: {}".format(result["backup"]))
    if result["already_installed"]:
        print("این حلقه از قبل نصب شده بود؛ تغییری اعمال نشد.")
    print("یادآوری: فقط کلیدهای عمومی در این فایل هستند؛ کلید خصوصی را هرگز منتقل نکن.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
