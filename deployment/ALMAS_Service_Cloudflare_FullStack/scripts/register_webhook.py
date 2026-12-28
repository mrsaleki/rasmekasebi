# -*- coding: utf-8 -*-
"""Register or remove Bale webhook for the deployed ALMAS Service Worker.
The setup secret is typed invisibly and is never written to disk.
"""
import argparse
import getpass
import json
import sys
import urllib.error
import urllib.request

DEFAULT_BASE = "https://quiet-butterfly-d922.almas-service.workers.dev"

def request(base, route, secret):
    req = urllib.request.Request(
        base.rstrip("/") + route,
        data=b"{}",
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + secret},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=35) as response:
            raw = response.read().decode("utf-8", "replace")
            return response.status, json.loads(raw)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try: body = json.loads(raw)
        except Exception: body = {"error": "http_error", "status": exc.code}
        return exc.code, body
    except Exception as exc:
        print("ارتباط با Worker برقرار نشد. نشانی اینترنت و URL را بررسی کنید.")
        print("جزئیات فنی: " + type(exc).__name__)
        return 0, {"ok": False}

def main():
    parser = argparse.ArgumentParser(description="راه‌اندازی وب‌هوک بله برای ALMAS Service")
    parser.add_argument("--base-url", default=DEFAULT_BASE, help="نشانی Worker بدون اسلش انتهایی")
    parser.add_argument("--delete", action="store_true", help="حذف وب‌هوک برای بازگشت به دریافت محلی")
    args = parser.parse_args()
    action = "/api/admin/delete-webhook" if args.delete else "/api/admin/register-webhook"
    print("این ابزار توکن ربات را درخواست یا ذخیره نمی‌کند.")
    secret = getpass.getpass("رمز راه‌اندازی SETUP_SECRET (بدون نمایش): ").strip()
    if not secret:
        print("رمز راه‌اندازی خالی است؛ عملیات انجام نشد."); return 2
    status, data = request(args.base_url, action, secret)
    if status == 200 and data.get("ok"):
        print(data.get("message", "عملیات موفق بود."))
        if args.delete:
            print("اکنون می‌توانید برنامه محلی RUN_ALMAS_SERVICE.bat را دوباره اجرا کنید.")
        else:
            print("وب‌هوک بله به Worker متصل شد. حالا /start را در ربات آزمایش کنید.")
        return 0
    print("عملیات موفق نشد. کد HTTP:", status or "بدون پاسخ")
    print("نتیجه:", json.dumps(data, ensure_ascii=False))
    print("مطمئن شوید SETUP_SECRET، BALE_BOT_TOKEN، WEBHOOK_PATH_SECRET و APP_BASE_URL درست تنظیم شده‌اند.")
    return 1

if __name__ == "__main__":
    sys.exit(main())
