import json, pathlib, re, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
class SiteTests(unittest.TestCase):
    def test_standalone_page_contains_embedded_data_and_script(self):
        html = (ROOT / "public" / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="siteData" type="application/json"', html)
        self.assertIn("JSON.parse(document.getElementById('siteData').textContent)", html)
        self.assertNotIn('src="app.js"', html)
        self.assertNotIn('href="styles.css"', html)
    def test_catalog_counts(self):
        data=json.loads((ROOT/"public"/"content.json").read_text(encoding="utf-8"))
        self.assertEqual(sum(len(c["articles"]) for c in data["categories"]), 63)
        self.assertEqual(sum(len(c["questions"]) for c in data["faq_categories"]), 70)
        self.assertEqual(len(data["faq_categories"]), 9)
    def test_website_embedded_faq_matches_bot_catalog(self):
        import re
        data=json.loads((ROOT/"public"/"content.json").read_text(encoding="utf-8"))
        html=(ROOT/"public"/"index.html").read_text(encoding="utf-8")
        match=re.search(r'<script id="siteData" type="application/json">(.*?)</script>', html, re.S)
        self.assertIsNotNone(match)
        embedded=json.loads(match.group(1))
        self.assertEqual(embedded["faq_categories"], data["faq_categories"])
    def test_worker_has_customer_ticket_ownership_guard(self):
        code=(ROOT/"src"/"index.js").read_text(encoding="utf-8")
        self.assertIn("almas:customer:reply", code)
        self.assertIn("bale_chat_id = ?", code)
        self.assertIn("customer_ticket_reply", code)
    def test_worker_has_safe_api_routes_and_secrets_not_in_source(self):
        code=(ROOT/"src"/"index.js").read_text(encoding="utf-8")
        self.assertIn("/api/bale/webhook/", code)
        self.assertIn("/api/admin/register-webhook", code)
        self.assertIn("env.BALE_BOT_TOKEN", code)
        self.assertNotRegex(code, r"\d{8,}:[A-Za-z0-9_-]{20,}")
    def test_schema_tables(self):
        sql=(ROOT/"schema.sql").read_text(encoding="utf-8")
        for table in ("support_tickets", "ticket_messages", "user_sessions", "processed_updates"):
            self.assertIn("CREATE TABLE IF NOT EXISTS " + table, sql)
if __name__ == "__main__": unittest.main()
