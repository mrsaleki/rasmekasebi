import worker from '../src/index.js';
import fs from 'node:fs/promises';

const content = await fs.readFile(new URL('../public/content.json', import.meta.url), 'utf8');
const page = await fs.readFile(new URL('../public/index.html', import.meta.url), 'utf8');
class MemoryD1 {
  constructor() { this.sessions = new Map(); this.processed = new Set(); this.tickets = new Map(); this.messages = []; }
  prepare(sql) {
    const db = this;
    const q = { sql, args: [], bind(...args) { this.args = args; return this; },
      async first() {
        if (sql.includes('COUNT(*) AS n')) return { n: db.tickets.size };
        if (sql.includes('SELECT update_id FROM processed_updates')) return db.processed.has(String(this.args[0])) ? { update_id: String(this.args[0]) } : null;
        if (sql.includes('SELECT state, data_json FROM user_sessions')) return db.sessions.get(String(this.args[0])) || null;
        if (sql.includes('SELECT status FROM support_tickets WHERE ticket_code = ? AND bale_chat_id = ?')) {
          const t = db.tickets.get(String(this.args[0]));
          return t && t.bale_chat_id === String(this.args[1]) ? { status: t.status } : null;
        }
        if (sql.includes('SELECT * FROM support_tickets WHERE ticket_code = ? AND bale_chat_id = ?')) {
          const t = db.tickets.get(String(this.args[0]));
          return t && t.bale_chat_id === String(this.args[1]) ? t : null;
        }
        if (sql.includes('SELECT * FROM support_tickets WHERE ticket_code = ?')) return db.tickets.get(String(this.args[0])) || null;
        return null;
      },
      async all() {
        if (sql.includes('SELECT * FROM support_tickets WHERE bale_chat_id = ? ORDER BY created_at DESC LIMIT ? OFFSET ?')) {
          return { results: [...db.tickets.values()].filter(t => t.bale_chat_id === String(this.args[0]))
            .sort((a,b) => b.created_at.localeCompare(a.created_at)).slice(Number(this.args[2]), Number(this.args[2]) + Number(this.args[1])) };
        }
        if (sql.includes("SELECT * FROM support_tickets WHERE status != 'closed'")) {
          return { results: [...db.tickets.values()].filter(t => t.status !== 'closed').sort((a,b) => b.updated_at.localeCompare(a.updated_at)).slice(0,15) };
        }
        if (sql.includes('FROM ticket_messages WHERE ticket_code = ?')) {
          return { results: db.messages.filter(m => m.ticket_code === String(this.args[0])).slice(-10).reverse() };
        }
        return { results: [] };
      },
      async run() {
        const a = this.args;
        if (sql.includes('INSERT OR IGNORE INTO processed_updates')) db.processed.add(String(a[0]));
        if (sql.includes('UPDATE processed_updates')) db.processed.add(String(a[0]));
        if (sql.includes('DELETE FROM processed_updates')) db.processed.delete(String(a[0]));
        if (sql.includes('INSERT INTO user_sessions')) db.sessions.set(String(a[0]), { chat_id:String(a[0]), state:a[1], data_json:a[2], updated_at:a[3] });
        if (sql.includes('INSERT INTO support_tickets')) db.tickets.set(String(a[0]), {
          ticket_code:String(a[0]), created_at:a[1], updated_at:a[2], status:'open',
          bale_chat_id:String(a[3]), bale_user_id:String(a[4]), bale_username:a[5], bale_first_name:a[6],
          company_name:a[7], application_user_name:a[8], application_username:a[9], software_version:a[10],
          license_type:a[11], license_status:a[12], license_expiry:a[13], license_days_remaining:a[14], modules_json:a[15],
          topic:a[16], description:a[17], latest_message_at:a[18]
        });
        if (sql.includes('INSERT INTO ticket_messages')) db.messages.push({ ticket_code:String(a[0]), sender_type:a[1], sender_id:String(a[2]), message_text:a[3], attachment_type:a[4], attachment_name:a[5], created_at:a[6] });
        if (sql.includes('UPDATE support_tickets SET status = \'open\'')) { const t=db.tickets.get(String(a[2])); if(t){t.status='open';t.updated_at=a[0];t.latest_message_at=a[1];} }
        if (sql.includes('UPDATE support_tickets SET status = \'answered\'')) { const t=db.tickets.get(String(a[2])); if(t){t.status='answered';t.updated_at=a[0];t.latest_message_at=a[1];} }
        if (sql.includes('UPDATE support_tickets SET status = \'closed\'')) { const t=db.tickets.get(String(a[1])); if(t){t.status='closed';t.updated_at=a[0];} }
        return { meta: { changes: 1 } };
      }
    };
    return q;
  }
}
const sent = [];
const originalFetch = globalThis.fetch;
globalThis.fetch = async (input, init = {}) => {
  const url = String(input);
  if (url.includes('https://tapi.bale.ai/bot')) {
    const method = url.split('/').pop();
    const payload = init.body ? JSON.parse(init.body) : {};
    sent.push({ method, payload });
    return new Response(JSON.stringify({ ok: true, result: { message_id: sent.length } }), { status: 200, headers: { 'content-type': 'application/json' } });
  }
  return originalFetch(input, init);
};
const db = new MemoryD1();
const env = {
  ALMAS_DB: db,
  ASSETS: {
    async fetch(request) {
      const url = new URL(request.url);
      if (url.pathname === '/content.json') return new Response(content, { headers: { 'content-type': 'application/json' } });
      if (url.pathname === '/' || url.pathname === '/index.html') return new Response(page, { headers: { 'content-type': 'text/html; charset=utf-8' } });
      return new Response('not found', { status: 404 });
    }
  },
  APP_BASE_URL: 'https://quiet-butterfly-d922.almas-service.workers.dev',
  STAFF_IDS: '99999',
  BALE_BOT_TOKEN: 'FAKE_TOKEN_FOR_LOCAL_TEST_ONLY',
  WEBHOOK_PATH_SECRET: 'test-webhook-path-secret-long-enough',
  SETUP_SECRET: 'test-setup-secret'
};
const base = env.APP_BASE_URL;

const siteResponse = await worker.fetch(new Request(base + '/'), env);
if (siteResponse.status !== 200) throw new Error('site route did not return 200');
const siteText = await siteResponse.text();
if (!siteText.includes('id="siteData" type="application/json"')) throw new Error('site does not embed its guide data');

const health = await worker.fetch(new Request(base + '/api/health'), env);
const healthJson = await health.json();
if (health.status !== 200 || healthJson.guideCount !== 63 || healthJson.faqCount !== 70) throw new Error('health check did not report the expected catalog');

const unauthorized = await worker.fetch(new Request(base + '/api/admin/register-webhook', { method: 'POST', body: '{}' }), env);
if (unauthorized.status !== 401) throw new Error('admin route must reject requests without setup secret');

const badHook = await worker.fetch(new Request(base + '/api/bale/webhook/not-the-secret', { method: 'POST', body: '{}' }), env);
if (badHook.status !== 404) throw new Error('webhook route must reject an incorrect path secret');

let updateId = 100;
async function postMessage(text) {
  const request = new Request(base + '/api/bale/webhook/' + env.WEBHOOK_PATH_SECRET, {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ update_id: updateId++, message: { message_id: updateId, chat: { id: 12345, type: 'private' }, from: { id: 12345, first_name: 'Test' }, text } })
  });
  const res = await worker.fetch(request, env);
  if (res.status !== 200) throw new Error('webhook message processing failed: ' + res.status + ' ' + await res.text());
}
async function postDocument(fileName, fileId, caption = "", fileSize = 1024, mimeType = "application/octet-stream") {
  const request = new Request(base + '/api/bale/webhook/' + env.WEBHOOK_PATH_SECRET, {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ update_id: updateId++, message: {
      message_id: updateId, chat: { id: 12345, type: 'private' },
      from: { id: 12345, first_name: 'Test' }, caption,
      document: { file_id: fileId, file_name: fileName, file_size: fileSize, mime_type: mimeType }
    } })
  });
  const res = await worker.fetch(request, env);
  if (res.status !== 200) throw new Error('webhook document processing failed: ' + res.status + ' ' + await res.text());
}
async function postStaffMessage(text) {
  const request = new Request(base + '/api/bale/webhook/' + env.WEBHOOK_PATH_SECRET, {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ update_id: updateId++, message: { message_id: updateId, chat: { id: 99999, type: 'private' }, from: { id: 99999, first_name: 'Staff' }, text } })
  });
  const res = await worker.fetch(request, env);
  if (res.status !== 200) throw new Error('webhook staff message processing failed: ' + res.status + ' ' + await res.text());
}
async function postStaffDocument(fileName, fileId, caption = "") {
  const request = new Request(base + '/api/bale/webhook/' + env.WEBHOOK_PATH_SECRET, {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ update_id: updateId++, message: {
      message_id: updateId, chat: { id: 99999, type: 'private' },
      from: { id: 99999, first_name: 'Staff' }, caption,
      document: { file_id: fileId, file_name: fileName, file_size: 1024, mime_type: 'application/octet-stream' }
    } })
  });
  const res = await worker.fetch(request, env);
  if (res.status !== 200) throw new Error('webhook staff document processing failed: ' + res.status + ' ' + await res.text());
}
async function postStaffCallback(data, fromId = 99999) {
  const request = new Request(base + '/api/bale/webhook/' + env.WEBHOOK_PATH_SECRET, {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ update_id: updateId++, callback_query: {
      id: `callback-${updateId}`, from: { id: fromId, first_name: 'Staff' }, data,
      message: { message_id: 777, chat: { id: 99999, type: 'private' } }
    } })
  });
  const res = await worker.fetch(request, env);
  if (res.status !== 200) throw new Error('webhook callback processing failed: ' + res.status + ' ' + await res.text());
}
async function postCustomerCallback(data, fromId = 12345, chatId = fromId) {
  const request = new Request(base + '/api/bale/webhook/' + env.WEBHOOK_PATH_SECRET, {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ update_id: updateId++, callback_query: {
      id: `customer-callback-${updateId}`, from: { id: fromId, first_name: 'Customer' }, data,
      message: { message_id: 888, chat: { id: chatId, type: 'private' } }
    } })
  });
  const res = await worker.fetch(request, env);
  if (res.status !== 200) throw new Error('customer callback processing failed: ' + res.status + ' ' + await res.text());
}
await postMessage('/start');
let startMessage = sent.findLast(x => x.method === 'sendMessage');
if (!startMessage?.payload?.text?.includes('به الماس سرویس خوش آمدید')) throw new Error('welcome message was not sent');
const menuButtons = startMessage.payload.reply_markup.keyboard.flat().map(x => x.text);
if (menuButtons.length !== 6 || !menuButtons.includes('❓ سؤال‌های پرتکرار') || !menuButtons.includes('🔗 اتصال مشخصات رسم کاسبی')) throw new Error('six-button main menu with support-profile linking was not generated');
await postMessage('📚 راهنمای نرم‌افزار');
let categoryMessage = sent.findLast(x => x.method === 'sendMessage');
if (!categoryMessage.payload.reply_markup.keyboard.flat().some(x => x.text === 'محموله‌ها')) throw new Error('guide category keyboard missing');
await postMessage('محموله‌ها');
let articleMenu = sent.findLast(x => x.method === 'sendMessage');
if (!articleMenu.payload.reply_markup.keyboard.flat().some(x => x.text === 'ثبت محموله جدید')) throw new Error('guide article keyboard missing');
await postMessage('ثبت محموله جدید');
if (!sent.some(x => x.method === 'sendMessage' && String(x.payload.text).includes('راهنمای ثبت محموله جدید'))) throw new Error('guide content was not sent');
await postMessage('🏠 منوی اصلی');
await postMessage('❓ سؤال‌های پرتکرار');
const expandedFaqMenu = sent.findLast(x => x.method === 'sendMessage' && String(x.payload.text).includes('دسته موردنظر را انتخاب کنید'));
if (!expandedFaqMenu?.payload?.reply_markup?.keyboard?.flat()?.some(x => x.text === 'کاربران و امنیت')) throw new Error('new FAQ category missing from Bale menu');
await postMessage('کاربران و امنیت');
await postMessage('چطور برای همکارم حساب جداگانه بسازم؟');
if (!sent.some(x => x.method === 'sendMessage' && String(x.payload.text).includes('حساب کاربری جداگانه'))) throw new Error('new FAQ answer was not delivered');
await postMessage('🏠 منوی اصلی');
await postMessage('📝 ثبت درخواست پشتیبانی');
await postMessage('فروش');
await postMessage('چاپ فاکتور در فروش مشکل دارد. توکن: 987654:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghij_123');
const ticket = [...db.tickets.values()][0];
if (!ticket || !ticket.ticket_code.startsWith('ALM-')) throw new Error('support ticket was not created');
if (ticket.topic !== 'فروش' || !String(ticket.description).includes('چاپ فاکتور')) throw new Error('support ticket fields were not bound to the expected columns');
if (ticket.modules_json !== '[]' || ticket.company_name !== null) throw new Error('new ticket metadata defaults are incorrect');
const staffNotification = sent.findLast(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '99999' && String(x.payload.text).includes(ticket.ticket_code));
if (!staffNotification) throw new Error('staff notification was not sent');
const actionButtons = staffNotification.payload.reply_markup?.inline_keyboard?.flat() || [];
if (!actionButtons.some(x => x.callback_data === `almas:reply:${ticket.ticket_code}`) || !actionButtons.some(x => x.callback_data === `almas:details:${ticket.ticket_code}`) || !actionButtons.some(x => x.callback_data === `almas:close:${ticket.ticket_code}`)) throw new Error('staff ticket inline action buttons missing');
if (sent.some(x => JSON.stringify(x.payload).includes('987654:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghij_123'))) throw new Error('token-shaped content was not redacted');
await postMessage('رد کردن مشخصات');
await postDocument('print-log.zip', 'ticket-attachment-test-id', 'نمونه لاگ خطای چاپ');
const forwardedDiagnostic = sent.findLast(x => x.method === 'sendDocument' && String(x.payload.chat_id) === '99999' && x.payload.document === 'ticket-attachment-test-id');
if (!forwardedDiagnostic) throw new Error('ordinary ticket attachment was not forwarded to the assigned staff account');
const attachmentCaption = String(forwardedDiagnostic.payload.caption || '');
for (const required of [ticket.ticket_code, 'فروش', 'Test', '12345', 'print-log.zip', 'application/octet-stream', '1024 بایت', 'نمونه لاگ خطای چاپ']) {
  if (!attachmentCaption.includes(required)) throw new Error('staff attachment caption is missing context: ' + required);
}
await postDocument('unknown-size.bin', 'unknown-size-test-id', 'پیوست با اندازه نامشخص', null);
const unknownSizeAttachment = sent.findLast(x => x.method === 'sendDocument' && String(x.payload.chat_id) === '99999' && x.payload.document === 'unknown-size-test-id');
if (!String(unknownSizeAttachment?.payload?.caption || '').includes('اندازه از پیام‌رسان دریافت نشد')) throw new Error('unknown attachment size was incorrectly represented as zero bytes');
await postMessage('🏠 منوی اصلی');
await postDocument('mystery.almasxfer', 'contextless-transfer-file-id', 'فایل انتقال بی‌زمینه');
if (sent.some(x => (x.method === 'sendDocument' || x.method === 'sendVideo' || x.method === 'sendPhoto') && String(x.payload.chat_id) === '99999' && String(x.payload.document || x.payload.video || x.payload.photo) === 'contextless-transfer-file-id')) throw new Error('contextless .almasxfer document was incorrectly forwarded to staff');
if (!sent.some(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '12345' && String(x.payload.text).includes('فقط از مسیر رسمی'))) throw new Error('contextless .almasxfer was not explicitly rejected');
await postDocument('mystery.zip', 'contextless-zip-file-id', 'فایل ZIP بدون تیکت');
if (sent.some(x => (x.method === 'sendDocument' || x.method === 'sendVideo' || x.method === 'sendPhoto') && String(x.payload.chat_id) === '99999' && String(x.payload.document || x.payload.video || x.payload.photo) === 'contextless-zip-file-id')) throw new Error('contextless ZIP was incorrectly forwarded to staff');
if (!sent.some(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '12345' && String(x.payload.text).includes('فایل به‌تنهایی دریافت یا برای اپراتور ارسال نشد'))) throw new Error('contextless ZIP was not explicitly rejected');
const staffUpdate = { update_id:updateId++, message:{ message_id:updateId, chat:{id:99999,type:'private'}, from:{id:99999,first_name:'Staff'}, text:`/reply ${ticket.ticket_code} پاسخ آزمایشی کارشناس` } };
const staffResponse = await worker.fetch(new Request(base + '/api/bale/webhook/' + env.WEBHOOK_PATH_SECRET, { method:'POST', headers:{'content-type':'application/json'}, body:JSON.stringify(staffUpdate) }), env);
if (staffResponse.status !== 200) throw new Error('staff reply processing failed');
if (!sent.some(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '12345' && String(x.payload.text).includes('پاسخ آزمایشی کارشناس'))) throw new Error('staff reply did not reach the customer');

// Clicking Reply must select the correct ticket without typing its code.
await postStaffCallback(`almas:reply:${ticket.ticket_code}`);
if (db.sessions.get('99999')?.state !== 'staff_reply' || JSON.parse(db.sessions.get('99999').data_json).ticket_code !== ticket.ticket_code) throw new Error('inline reply did not arm the selected ticket');
await postStaffMessage('پاسخ با دکمه ثبت شد');
if (!sent.some(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '12345' && String(x.payload.text).includes('پاسخ با دکمه ثبت شد'))) throw new Error('inline-selected reply did not reach the correct customer');

// Details and close actions must operate on the ticket carried by callback_data.
await postStaffCallback(`almas:details:${ticket.ticket_code}`);
if (!sent.some(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '99999' && String(x.payload.text).includes('آخرین مکاتبات:') && String(x.payload.text).includes(ticket.ticket_code))) throw new Error('inline details action did not send ticket details');
await postStaffCallback(`almas:close:${ticket.ticket_code}`);
if (ticket.status !== 'closed') throw new Error('inline close action did not close the ticket');
if (!sent.some(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '12345' && String(x.payload.text).includes('توسط پشتیبانی بسته شد'))) throw new Error('inline close action did not notify the customer');

// Unapproved users cannot use a copied callback payload.
await postStaffCallback(`almas:reply:${ticket.ticket_code}`, 77777);
if (db.sessions.get('77777')?.state === 'staff_reply') throw new Error('non-staff callback unexpectedly selected a ticket');

// Customer tracking shows only tickets belonging to the same private Bale account.
await postMessage('🏠 منوی اصلی');
await postMessage('📝 ثبت درخواست پشتیبانی');
await postMessage('فروش');
await postMessage('سؤال تکمیلی مشتری برای آزمایش دکمه‌ها');
if (!sent.some(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '12345' && String(x.payload.text).includes('درخواست شما را در اسرع وقت بررسی می‌کنند'))) throw new Error('initial customer acknowledgement missing');
const customerTicket = [...db.tickets.values()].find(t => t.ticket_code !== ticket.ticket_code && t.bale_chat_id === '12345');
if (!customerTicket) throw new Error('second customer ticket was not created');
await postMessage('رد کردن مشخصات');
await postMessage('🔎 پیگیری درخواست');
const customerCard = sent.findLast(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '12345' && String(x.payload.text).includes(customerTicket.ticket_code));
if (!customerCard) throw new Error('customer ticket did not appear in tracking list');
const customerButtons = customerCard.payload.reply_markup?.inline_keyboard?.flat() || [];
if (!customerButtons.some(x => x.callback_data === `almas:customer:reply:${customerTicket.ticket_code}`) || !customerButtons.some(x => x.callback_data === `almas:customer:details:${customerTicket.ticket_code}`) || !customerButtons.some(x => x.callback_data === `almas:customer:close:${customerTicket.ticket_code}`)) throw new Error('customer inline action buttons missing');
await postCustomerCallback(`almas:customer:reply:${customerTicket.ticket_code}`);
if (db.sessions.get('12345')?.state !== 'customer_ticket_reply') throw new Error('customer reply button did not select ticket');
await postMessage('🏠 منوی اصلی');
if (db.sessions.get('12345')?.state !== 'menu') throw new Error('customer main-menu action was not treated as cancel');
await postCustomerCallback(`almas:customer:reply:${customerTicket.ticket_code}`);
await postMessage('پیام تکمیلی مشتری از دکمه');
if (!db.messages.some(m => m.ticket_code === customerTicket.ticket_code && m.sender_type === 'customer' && m.message_text.includes('پیام تکمیلی مشتری از دکمه'))) throw new Error('customer inline reply was not stored in the selected ticket');
if (!sent.some(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '99999' && String(x.payload.text).includes(customerTicket.ticket_code))) throw new Error('customer follow-up did not notify staff');
if (!sent.some(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '12345' && String(x.payload.text).includes('درخواست ALM-') && String(x.payload.text).includes('در اسرع وقت بررسی می‌کنند'))) throw new Error('customer follow-up acknowledgement missing');
await postCustomerCallback(`almas:customer:details:${customerTicket.ticket_code}`);
if (!sent.some(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '12345' && String(x.payload.text).includes('گفت‌وگو:') && String(x.payload.text).includes(customerTicket.ticket_code))) throw new Error('customer details button did not show conversation');
await postCustomerCallback(`almas:customer:close:${customerTicket.ticket_code}`);
const closePrompt = sent.findLast(x => x.method === 'sendMessage' && String(x.payload.text).includes('آیا مطمئن هستید درخواست'));
if (!closePrompt?.payload?.reply_markup?.inline_keyboard?.flat()?.some(x => x.callback_data === `almas:customer:closeyes:${customerTicket.ticket_code}`)) throw new Error('customer close confirmation was not displayed');
if (customerTicket.status === 'closed') throw new Error('customer ticket was closed without confirmation');
await postCustomerCallback(`almas:customer:closeyes:${customerTicket.ticket_code}`);
if (customerTicket.status !== 'closed') throw new Error('customer confirmation did not close own ticket');
if (!db.messages.some(m => m.ticket_code === customerTicket.ticket_code && m.sender_type === 'system' && m.message_text.includes('مشتری درخواست را بست'))) throw new Error('customer closure was not recorded in ticket history');

// Pagination spans the complete customer history and excludes other users' tickets.
for (let i = 1; i <= 7; i++) {
  const code = `ALM-2026-PAGE000${i}`;
  db.tickets.set(code, { ticket_code:code, created_at:`2026-12-${String(10+i).padStart(2,'0')}T00:00:00.000Z`, updated_at:`2026-12-${String(10+i).padStart(2,'0')}T00:00:00.000Z`, status:'open', bale_chat_id:'12345', bale_user_id:'12345', bale_first_name:'Customer', topic:`موضوع صفحه ${i}`, description:'آزمایش صفحه‌بندی', latest_message_at:`2026-12-${String(10+i).padStart(2,'0')}T00:00:00.000Z` });
}
db.tickets.set('ALM-2026-OTHER001', { ticket_code:'ALM-2026-OTHER001', created_at:'2026-12-31T00:00:00.000Z', updated_at:'2026-12-31T00:00:00.000Z', status:'open', bale_chat_id:'77777', bale_user_id:'77777', bale_first_name:'Other', topic:'نباید دیده شود', description:'حساب دیگر', latest_message_at:'2026-12-31T00:00:00.000Z' });
await postMessage('🔎 پیگیری درخواست');
const nextPage = sent.findLast(x => x.method === 'sendMessage' && x.payload.reply_markup?.inline_keyboard?.flat()?.some(b => b.callback_data === 'almas:customerlist:8'));
if (!nextPage) throw new Error('customer ticket pagination next button missing');
if (sent.some(x => String(x.payload?.text || '').includes('نباید دیده شود') && String(x.payload?.chat_id) === '12345')) throw new Error('customer tracking exposed another user ticket');
await postCustomerCallback('almas:customerlist:8');
if (!sent.some(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '12345' && String(x.payload.text).includes('صفحه 2'))) throw new Error('customer tracking next page did not load');
await postCustomerCallback(`almas:customer:reply:${customerTicket.ticket_code}`, 77777, 77777);
if (db.sessions.get('77777')?.state === 'customer_ticket_reply') throw new Error('another Bale account accessed customer ticket reply');

// Dedicated license-transfer intake: one signed file only, explicit consent,
// no customer backup/database, and issuer-side cryptographic verification.
const transferIdWithoutStaff = 'cccccccccccccccccccccccccccccccc';
const originalStaffIds = env.STAFF_IDS;
env.STAFF_IDS = '';
await postMessage('/start lt_' + transferIdWithoutStaff);
if (db.sessions.get('12345')?.state !== 'menu' || sent.some(x => x.method === 'sendMessage' && String(x.payload.text).includes('رضایت می‌دهید'))) throw new Error('transfer intake started without configured staff recipients');
env.STAFF_IDS = originalStaffIds;

const cancelBeforeUploadId = 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa';
const ticketsBeforeCancel = db.tickets.size;
await postMessage('/start lt_' + cancelBeforeUploadId);
await postMessage('لغو انتقال');
if (db.tickets.size !== ticketsBeforeCancel || db.sessions.get('12345')?.state !== 'menu') throw new Error('transfer cancellation before upload did not safely return to menu');

const transferId = '0123456789abcdef0123456789abcdef';
await postMessage('/start lt_' + transferId);
if (db.sessions.get('12345')?.state !== 'license_transfer_consent') throw new Error('license-transfer deep link did not enter consent state');
const consentPrompt = sent.findLast(x => x.method === 'sendMessage' && String(x.payload.text).includes('درخواست انتقال مجوز رسم کاسبی'));
if (!consentPrompt?.payload?.text?.includes('هیچ نسخهٔ پشتیبان حسابداری') || consentPrompt.payload.text.includes('سه فایل') || !consentPrompt?.payload?.reply_markup?.keyboard?.flat()?.some(x => x.text === '✅ موافقم و ادامه می‌دهم')) throw new Error('single-file transfer privacy consent was not presented');
const ticketsBeforeTransfer = db.tickets.size;
await postDocument('wrong.pdf', 'wrong-file-id');
if (db.tickets.size !== ticketsBeforeTransfer || db.sessions.get('12345')?.state !== 'license_transfer_consent') throw new Error('transfer intake accepted files before customer consent');
await postMessage('✅ موافقم و ادامه می‌دهم');
if (db.sessions.get('12345')?.state !== 'license_transfer_manifest') throw new Error('transfer consent did not advance to single manifest stage');
await postDocument('wrong.zip', 'wrong-manifest-id');
if (db.tickets.size !== ticketsBeforeTransfer || db.sessions.get('12345')?.state !== 'license_transfer_manifest') throw new Error('single-file transfer intake accepted a backup ZIP');
await postDocument('Activation.almasreq', 'wrong-target-request-id');
if (db.tickets.size !== ticketsBeforeTransfer || db.sessions.get('12345')?.state !== 'license_transfer_manifest') throw new Error('single-file transfer intake accepted a separate target request');
await postDocument('RasmeKasebi_Transfer_' + transferId + '.almasxfer', 'transfer-manifest-file-id');
const transferTicket = [...db.tickets.values()].find(t => t.topic === 'انتقال مجوز به رایانه دیگر');
if (!transferTicket || !String(transferTicket.description).includes(transferId)) throw new Error('single-file license-transfer ticket was not created with its transfer ID');
if (db.sessions.get('12345')?.state !== 'ticket_followup') throw new Error('single-file transfer intake did not complete');
const transferStaffFile = sent.findLast(x => x.method === 'sendDocument' && String(x.payload.chat_id) === '99999' && x.payload.document === 'transfer-manifest-file-id');
if (!transferStaffFile) throw new Error('single transfer manifest was not forwarded to authorized staff');
const transferCaption = String(transferStaffFile.payload.caption || '');
for (const required of [transferTicket.ticket_code, 'انتقال مجوز به رایانه دیگر', 'Test', '12345', 'RasmeKasebi_Transfer_' + transferId + '.almasxfer', 'application/octet-stream', '1024 بایت']) {
  if (!transferCaption.includes(required)) throw new Error('transfer attachment caption is missing context: ' + required);
}
const transferStaffSummaries = sent.filter(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '99999' && String(x.payload.text).includes(transferTicket.ticket_code) && String(x.payload.text).includes('انتقال مجوز به رایانه دیگر'));
if (transferStaffSummaries.length !== 1) throw new Error('license-transfer ticket should create one staff summary notification only');
if (!db.messages.some(m => m.ticket_code === transferTicket.ticket_code && m.sender_type === 'system' && m.message_text.includes('دریافت بک‌آپ یا دیتابیس مشتری ممنوع و غیرلازم است'))) throw new Error('single-file transfer audit does not state that no customer backup was received');
if (!sent.some(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '12345' && String(x.payload.text).includes('هیچ بک‌آپ یا اطلاعات حسابداری ارسال نشده است'))) throw new Error('customer was not told that no business backup is required');
if (db.messages.filter(m => m.ticket_code === transferTicket.ticket_code && m.sender_type === 'customer' && m.attachment_type === 'document').length !== 1) throw new Error('transfer ticket did not contain exactly one customer document');

// Staff can return the newly issued signed license file through the same Bale ticket.
await postStaffMessage('/reply ' + transferTicket.ticket_code);
await postStaffDocument('Replacement.almaslic', 'replacement-license-file-id', 'فایل مجوز جایگزین');
if (!sent.some(x => x.method === 'sendDocument' && String(x.payload.chat_id) === '12345' && x.payload.document === 'replacement-license-file-id')) throw new Error('replacement .almaslic file was not delivered to customer');
if (transferTicket.status !== 'answered') throw new Error('delivery of replacement license did not mark ticket answered');
if (!db.messages.some(m => m.ticket_code === transferTicket.ticket_code && m.sender_type === 'staff' && m.attachment_name === 'Replacement.almaslic')) throw new Error('replacement license file was not recorded in ticket history');

// Legacy interrupted multi-file sessions are closed without requesting backups.
const legacyCode = 'ALM-2026-LEGACY01';
db.sessions.set('12345', { state: 'license_transfer_backup', data_json: JSON.stringify({ transfer_id: 'eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee', ticket_code: legacyCode }) });
await postMessage('ادامه');
if (db.sessions.get('12345')?.state !== 'ticket_followup') throw new Error('legacy multi-file transfer session was not migrated to follow-up');
if (!sent.some(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '12345' && String(x.payload.text).includes('هیچ نسخهٔ پشتیبان جدیدی نفرستید'))) throw new Error('legacy transfer session did not warn against sending a backup');

 globalThis.fetch = originalFetch;
console.log('Customer/staff ticket workflows, single-file license-transfer deep-link consent and routing, extension validation, staff forwarding, ownership checks, pagination, guides, health, and secret-redaction smoke checks passed.');
