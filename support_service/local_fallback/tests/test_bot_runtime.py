import tempfile
import unittest
from pathlib import Path

from almas_service.bot_runtime import AlmasServiceBot
from almas_service.support_store import SupportStore


class FakeClient:
    def __init__(self):
        self.sent = []
        self.copied = []
        self.deleted_webhook = False

    def get_me(self):
        return {"id": 123, "username": "almas_servicebot", "first_name": "الماس سرویس"}

    def delete_webhook(self):
        self.deleted_webhook = True
        return True

    def send_message(self, chat_id, text, reply_markup=None, reply_to_message_id=None):
        self.sent.append({"chat_id": str(chat_id), "text": text, "reply_markup": reply_markup})
        return {"message_id": len(self.sent)}

    def copy_message(self, chat_id, from_chat_id, message_id, caption=None):
        self.copied.append((str(chat_id), str(from_chat_id), str(message_id)))
        return {"message_id": len(self.copied)}

    def answer_callback_query(self, callback_query_id, text=None):
        return True


class BotRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.client = FakeClient()
        self.store = SupportStore(self.root / "support.sqlite3")
        self.bot = AlmasServiceBot(
            data_dir=self.root,
            staff_ids=["9001"],
            client=self.client,
            store=self.store,
        )

    def tearDown(self):
        self.temp.cleanup()

    @staticmethod
    def msg(chat_id, text=None, user_id=None, **extra):
        message = {
            "message_id": 1,
            "chat": {"id": int(chat_id), "type": "private"},
            "from": {"id": int(user_id or chat_id), "first_name": "کاربر آزمایشی", "username": "test_user"},
        }
        if text is not None:
            message["text"] = text
        message.update(extra)
        return message

    def test_startup_switches_to_polling_and_loads_identity(self):
        result = self.bot.startup()
        self.assertEqual(result["username"], "almas_servicebot")
        self.assertTrue(self.client.deleted_webhook)
        self.assertEqual(self.bot.bot_username, "almas_servicebot")

    def test_start_shows_main_keyboard(self):
        self.bot.handle_message(self.msg(100, "/start"))
        self.assertIn("خوش آمدید", self.client.sent[-1]["text"])
        keyboard = self.client.sent[-1]["reply_markup"]["keyboard"]
        self.assertIn("📚 راهنمای نرم‌افزار", [x for row in keyboard for x in row])

    def test_support_context_is_saved_and_attached_to_ticket(self):
        context = (
            "گزارش اطلاعات برای پشتیبانی گروه تجاری الماس\n"
            "شناسه قالب: ALMAS-SUPPORT/1\n"
            "نام نرم‌افزار: رسم کاسبی\n"
            "نسخه نرم‌افزار: 0.17.314\n"
            "نام مشتری/بنگاه: بنکداری تست\n"
            "نام کاربری درخواست‌دهنده: manager\n"
            "نوع مجوز: دائمی\n"
            "وضعیت مجوز: فعال\n"
            "پایان اعتبار: بدون انقضا\n"
            "امکانات مجاز: فروش (فعال)، امور مالی (فعال)\n"
            "این اطلاعات با تأیید کاربر برای راهنمایی و پشتیبانی ارسال شده است."
        )
        self.bot.handle_message(self.msg(100, context))
        saved = self.store.get_customer_context(100)
        self.assertEqual(saved["business_name"], "بنکداری تست")
        self.assertNotIn("database_path", saved)

        self.bot.handle_message(self.msg(100, "📝 ثبت درخواست پشتیبانی"))
        category = self.bot.categories[0]
        self.bot.handle_message(self.msg(100, category))
        subject = self.bot.articles_by_category[category][0]["title"]
        self.bot.handle_message(self.msg(100, subject))
        self.bot.handle_message(self.msg(100, "در ثبت اطلاعات با مشکل روبه‌رو شده‌ام."))

        ticket = self.store.get_ticket("ALM-000001")
        self.assertIsNotNone(ticket)
        self.assertEqual(ticket["support_context"]["software_version"], "0.17.314")
        self.assertEqual(self.store.get_customer_context(100), {})
        notification = next(x["text"] for x in self.client.sent if x["chat_id"] == "9001" and "ALM-000001" in x["text"])
        self.assertIn("امکانات مجاز", notification)

    def test_staff_reply_and_close_are_sent_to_customer(self):
        self.bot.handle_message(self.msg(100, "📝 ثبت درخواست پشتیبانی"))
        category = self.bot.categories[0]
        self.bot.handle_message(self.msg(100, category))
        subject = self.bot.articles_by_category[category][0]["title"]
        self.bot.handle_message(self.msg(100, subject))
        self.bot.handle_message(self.msg(100, "مشکل آزمایشی"))
        self.bot.handle_message(self.msg(9001, "/reply ALM-000001 پاسخ آزمایشی کارشناس", user_id=9001))
        self.assertTrue(any(x["chat_id"] == "100" and "پاسخ آزمایشی کارشناس" in x["text"] for x in self.client.sent))
        self.assertEqual(self.store.get_ticket("ALM-000001")["messages"][-1]["sender_role"], "staff")
        self.bot.handle_message(self.msg(9001, "/close ALM-000001", user_id=9001))
        self.assertEqual(self.store.get_ticket("ALM-000001")["status"], "closed")

    def test_customer_attachment_is_copied_to_staff(self):
        self.bot.handle_message(self.msg(100, "📝 ثبت درخواست پشتیبانی"))
        category = self.bot.categories[0]
        self.bot.handle_message(self.msg(100, category))
        subject = self.bot.articles_by_category[category][0]["title"]
        self.bot.handle_message(self.msg(100, subject))
        self.bot.handle_message(self.msg(100, "مشکل آزمایشی"))
        photo = [{"file_id": "BALE_FILE_ID_TEST"}]
        self.bot.handle_message(self.msg(100, None, photo=photo, caption="تصویر خطا"))
        self.assertEqual(self.client.copied[-1], ("9001", "100", "1"))
        ticket = self.store.get_ticket("ALM-000001")
        self.assertEqual(ticket["messages"][-1]["message_type"], "photo")

    def test_staff_file_reply_requires_selected_open_ticket(self):
        self.bot.handle_message(self.msg(100, "📝 ثبت درخواست پشتیبانی"))
        category = self.bot.categories[0]
        self.bot.handle_message(self.msg(100, category))
        subject = self.bot.articles_by_category[category][0]["title"]
        self.bot.handle_message(self.msg(100, subject))
        self.bot.handle_message(self.msg(100, "مشکل آزمایشی"))
        self.bot.handle_message(self.msg(9001, "/replyfile ALM-000001", user_id=9001))
        self.bot.handle_message(self.msg(9001, None, user_id=9001, document={"file_id": "FILE_TEST"}))
        self.assertEqual(self.client.copied[-1], ("100", "9001", "1"))

    def test_staff_start_shows_staff_menu(self):
        self.bot.handle_message(self.msg(9001, "/start", user_id=9001))
        keyboard = self.client.sent[-1]["reply_markup"]["keyboard"]
        self.assertIn("🗂 درخواست‌های باز", [x for row in keyboard for x in row])

    def test_article_list_paginates_long_categories(self):
        category = max(self.bot.articles_by_category, key=lambda x: len(self.bot.articles_by_category[x]))
        self.bot._show_articles(100, category, "guide", 0)
        state, data = self.store.get_state(100)
        self.assertEqual(state, "select_guide_article")
        if len(self.bot.articles_by_category[category]) > 8:
            self.assertEqual(data["page"], 0)
            self.bot.handle_message(self.msg(100, "صفحه بعد ▶️"))
            state, data = self.store.get_state(100)
            self.assertEqual(data["page"], 1)


    def test_consignment_guide_shows_steps_and_direct_ticket_path(self):
        self.bot.handle_message(self.msg(101, "/start"))
        self.bot.handle_message(self.msg(101, "📚 راهنمای نرم‌افزار"))
        self.bot.handle_message(self.msg(101, "محموله‌ها"))
        before = len(self.client.sent)
        self.bot.handle_message(self.msg(101, "ثبت محموله جدید"))
        guide_messages = self.client.sent[before:]
        combined = "\n".join(item["text"] for item in guide_messages)
        self.assertIn("ثبت رسید جدید", combined)
        self.assertIn("وزن ناخالص اظهار شده", combined)
        self.assertIn("ذخیره پیش‌نویس", combined)
        self.assertNotIn("راهنمای مرحله‌به‌مرحله این موضوع هنوز برای نسخه نصب‌شده", combined)
        self.assertIsNone(guide_messages[0]["reply_markup"] if len(guide_messages) > 1 else None)
        last_keyboard = guide_messages[-1]["reply_markup"]["keyboard"]
        self.assertIn("📝 همین موضوع هنوز حل نشده", [x for row in last_keyboard for x in row])

        self.bot.handle_message(self.msg(101, "📝 همین موضوع هنوز حل نشده"))
        state, data = self.store.get_state(101)
        self.assertEqual(state, "collect_ticket_description")
        self.assertEqual(data["subject"], "ثبت محموله جدید")
        self.bot.handle_message(self.msg(101, "در ثبت وزن محموله خطا می‌گیرم."))
        ticket = self.store.get_ticket("ALM-000001")
        self.assertEqual(ticket["subject"], "ثبت محموله جدید")
        self.assertEqual(ticket["category"], "محموله‌ها")


    def test_information_base_guides_are_real_step_by_step_articles(self):
        expected = {
            "مشخصات بنگاه": "نام تجاری / عنوان بنگاه",
            "صندوق‌ها و حساب‌های بانکی": "واحد پول پایه دفاتر",
            "اشخاص و طرف‌حساب‌ها": "نام و نام خانوادگی / نام شرکت",
            "گروه کالاها": "افزودن گروه",
            "مدیریت کالاها": "واحد پایه موجودی",
            "واحدهای اندازه‌گیری": "گروه واحد",
            "انبارها": "کد انبار",
        }
        category = "اطلاعات پایه"
        for title, phrase in expected.items():
            article = next(x for x in self.bot.articles_by_category[category] if x["title"] == title)
            content = self.bot._read_article_content(article)
            self.assertTrue(content, title)
            self.assertIn(phrase, content, title)
            self.assertNotEqual(article.get("publication_status"), "approved")

    def test_long_guide_is_sent_in_order_without_truncation(self):
        long_text = "\n".join("گام {}: توضیح کامل برای راهنمای آزمایشی.".format(i) for i in range(1, 180))
        before = len(self.client.sent)
        self.bot._send(104, long_text, [["پایان"]])
        sent = self.client.sent[before:]
        combined = "\n".join(item["text"] for item in sent)
        self.assertGreater(len(sent), 1)
        self.assertIn("گام 1:", combined)
        self.assertIn("گام 179:", combined)
        self.assertTrue(all(len(item["text"]) <= 4096 for item in sent))
        self.assertTrue(all(item["reply_markup"] is None for item in sent[:-1]))
        self.assertEqual(sent[-1]["reply_markup"]["keyboard"], [["پایان"]])

    def test_guide_feedback_resolved_returns_to_main_menu(self):
        self.bot.handle_message(self.msg(102, "/start"))
        self.bot.handle_message(self.msg(102, "📚 راهنمای نرم‌افزار"))
        self.bot.handle_message(self.msg(102, "محموله‌ها"))
        self.bot.handle_message(self.msg(102, "ثبت محموله جدید"))
        self.bot.handle_message(self.msg(102, "✅ مشکل حل شد"))
        self.assertIn("خوشحالیم", self.client.sent[-1]["text"])
        self.assertEqual(self.store.get_state(102)[0], "")

    def test_unregistered_user_cannot_use_staff_commands(self):
        self.bot.handle_message(self.msg(100, "/tickets"))
        self.assertFalse(any("درخواست‌های باز" in x["text"] for x in self.client.sent))

    def test_faq_is_a_separate_fifth_main_menu_button(self):
        self.bot.handle_message(self.msg(120, "/start"))
        keyboard = self.client.sent[-1]["reply_markup"]["keyboard"]
        self.assertIn(["❓ سؤال‌های پرتکرار"], keyboard)

    def test_faq_flow_displays_answer_and_opens_ticket_when_unresolved(self):
        self.bot.handle_message(self.msg(121, "/start"))
        self.bot.handle_message(self.msg(121, "❓ سؤال‌های پرتکرار"))
        category = self.bot.faq_categories[0]
        self.bot.handle_message(self.msg(121, category))
        question = self.bot.faq_by_category[category][0]["q"]
        self.bot.handle_message(self.msg(121, question))
        self.assertIn(question, self.client.sent[-1]["text"])
        self.assertIn("برای نصب", self.client.sent[-1]["text"])
        self.bot.handle_message(self.msg(121, "📝 هنوز پاسخ نگرفتم؛ ثبت درخواست"))
        self.assertEqual(self.store.get_state(121)[0], "collect_ticket_description")
        self.bot.handle_message(self.msg(121, "لطفاً راهنمای نصب من را بررسی کنید."))
        ticket = self.store.get_ticket("ALM-000001")
        self.assertEqual(ticket["subject"], question)
        self.assertTrue(ticket["category"].startswith("سؤال‌های پرتکرار"))

    def test_faq_resolved_returns_customer_to_main_menu(self):
        self.bot.handle_message(self.msg(122, "/start"))
        self.bot.handle_message(self.msg(122, "❓ سؤال‌های پرتکرار"))
        category = self.bot.faq_categories[0]
        self.bot.handle_message(self.msg(122, category))
        question = self.bot.faq_by_category[category][0]["q"]
        self.bot.handle_message(self.msg(122, question))
        self.bot.handle_message(self.msg(122, "✅ پاسخ من را داد"))
        self.assertIn("خوشحالیم", self.client.sent[-1]["text"])
        self.assertEqual(self.store.get_state(122)[0], "")

    def test_every_active_guide_has_an_article_and_pending_ranking_is_hidden(self):
        from pathlib import Path
        project_root = Path(__file__).resolve().parents[1]
        self.assertNotIn("رتبه‌بندی و عملکرد مشتریان", [
            item.get("title") for entries in self.bot.articles_by_category.values() for item in entries
        ])
        total = 0
        for category, entries in self.bot.articles_by_category.items():
            for item in entries:
                total += 1
                self.assertTrue(self.bot._read_article_content(item), "{} / {}".format(category, item.get("title")))
        self.assertEqual(total, 63)


if __name__ == "__main__":
    unittest.main()
