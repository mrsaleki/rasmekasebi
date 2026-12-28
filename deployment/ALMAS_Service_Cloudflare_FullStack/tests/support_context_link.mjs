import assert from 'node:assert/strict';
import worker from '../src/index.js';

class MockD1 {
  constructor() {
    this.pending = new Map();
    this.profiles = new Map();
    this.sessions = new Map();
    this.processed = new Set();
    this.tickets = new Map();
    this.messages = [];
  }
  prepare(sql) {
    const db = this;
    return {
      sql, args: [], bind(...args) { this.args = args; return this; },
      async first() {
        const a = this.args;
        if (sql.includes('SELECT COUNT(*) AS n FROM pending_support_contexts')) {
          return { n: [...db.pending.values()].filter(x => x.requester_hash === String(a[0]) && x.created_at >= a[1]).length };
        }
        if (sql.includes('SELECT payload_json FROM pending_support_contexts')) {
          const p = db.pending.get(String(a[0]));
          return p && p.consumed_at == null && p.expires_at > a[1] ? { payload_json: p.payload_json } : null;
        }
        if (sql.includes('SELECT update_id FROM processed_updates')) {
          return db.processed.has(String(a[0])) ? { update_id: String(a[0]) } : null;
        }
        if (sql.includes('SELECT state, data_json FROM user_sessions')) return db.sessions.get(String(a[0])) || null;
        if (sql.includes('SELECT * FROM support_tickets WHERE ticket_code = ?')) return db.tickets.get(String(a[0])) || null;
        if (sql.includes('SELECT * FROM customer_support_profiles WHERE bale_chat_id = ?')) {
          const profile = db.profiles.get(String(a[0]));
          return profile && profile.expires_at > a[1] ? profile : null;
        }
        return null;
      },
      async all() {
        if (sql.includes("SELECT ticket_code, topic, status FROM support_tickets WHERE bale_chat_id = ? AND status != 'closed'")) {
          return { results: [...db.tickets.values()].filter(t => t.bale_chat_id === String(this.args[0]) && t.status !== 'closed') };
        }
        if (sql.includes('FROM ticket_messages WHERE ticket_code = ?')) {
          return { results: db.messages.filter(m => m.ticket_code === String(this.args[0])) };
        }
        return { results: [] };
      },
      async run() {
        const a = this.args;
        if (sql.includes('DELETE FROM customer_support_profiles WHERE expires_at <= ?')) {
          for (const [key, value] of db.profiles) if (value.expires_at <= a[0]) db.profiles.delete(key);
        }
        if (sql.includes('DELETE FROM customer_support_profiles WHERE bale_chat_id = ?')) db.profiles.delete(String(a[0]));
        if (sql.includes('DELETE FROM pending_support_contexts WHERE expires_at <= ?')) {
          for (const [key, value] of db.pending) if (value.expires_at <= a[0] || (value.consumed_at && value.consumed_at < a[1])) db.pending.delete(key);
        }
        if (sql.includes('INSERT INTO pending_support_contexts')) {
          db.pending.set(String(a[0]), { code_hash:String(a[0]), payload_json:a[1], requester_hash:a[2], created_at:a[3], expires_at:a[4], consumed_at:null });
        }
        if (sql.includes('UPDATE pending_support_contexts SET consumed_at')) {
          const row = db.pending.get(String(a[1]));
          if (row && row.consumed_at == null && row.expires_at > a[2]) { row.consumed_at = a[0]; return { meta:{changes:1} }; }
          return { meta:{changes:0} };
        }
        if (sql.includes('INSERT INTO customer_support_profiles')) {
          db.profiles.set(String(a[0]), {
            bale_chat_id:String(a[0]), bale_user_id:String(a[1]), company_name:a[2],
            application_user_name:a[3], application_username:a[4], software_version:a[5],
            license_type:a[6], license_status:a[7], license_expiry:a[8], license_days_remaining:a[9], modules_json:a[10],
            source_schema:a[11], consented_at:a[12], expires_at:a[13], updated_at:a[14]
          });
        }
        if (sql.includes('UPDATE support_tickets SET') && sql.includes('modules_json=?')) {
          const t = db.tickets.get(String(a[10]));
          if (t && t.bale_chat_id === String(a[11]) && t.status !== 'closed') {
            t.company_name = a[0] || t.company_name;
            t.application_user_name = a[1] || t.application_user_name;
            t.application_username = a[2] || t.application_username;
            t.software_version = a[3] || t.software_version;
            t.license_type = a[4] || t.license_type;
            t.license_status = a[5] || t.license_status;
            t.license_expiry = a[6] || t.license_expiry;
            t.license_days_remaining = a[7] || t.license_days_remaining;
            t.modules_json = a[8]; t.updated_at = a[9];
            return { meta:{changes:1} };
          }
          return { meta:{changes:0} };
        }
        if (sql.includes('INSERT INTO user_sessions')) {
          db.sessions.set(String(a[0]), { chat_id:String(a[0]), state:a[1], data_json:a[2], updated_at:a[3] });
        }
        if (sql.includes('INSERT INTO support_tickets')) {
          db.tickets.set(String(a[0]), {
            ticket_code:String(a[0]), created_at:a[1], updated_at:a[2], status:'open',
            bale_chat_id:String(a[3]), bale_user_id:String(a[4]), bale_username:a[5], bale_first_name:a[6],
            company_name:a[7], application_user_name:a[8], application_username:a[9], software_version:a[10],
            license_type:a[11], license_status:a[12], license_expiry:a[13], license_days_remaining:a[14], modules_json:a[15],
            topic:a[16], description:a[17], latest_message_at:a[18]
          });
        }
        if (sql.includes('INSERT INTO ticket_messages')) {
          db.messages.push({ ticket_code:String(a[0]), sender_type:a[1], sender_id:String(a[2]), message_text:a[3], attachment_type:a[4], attachment_name:a[5], created_at:a[6] });
        }
        if (sql.includes('INSERT OR IGNORE INTO processed_updates')) db.processed.add(String(a[0]));
        if (sql.includes('UPDATE processed_updates')) db.processed.add(String(a[0]));
        if (sql.includes('DELETE FROM processed_updates')) db.processed.delete(String(a[0]));
        return { meta:{changes:1} };
      }
    };
  }
}

const db = new MockD1();
const sent = [];
const oldFetch = globalThis.fetch;
globalThis.fetch = async (input, init = {}) => {
  const url = String(input);
  if (url.startsWith('https://tapi.bale.ai/bot')) {
    const method = url.split('/').pop();
    const payload = init.body ? JSON.parse(init.body) : {};
    sent.push({ method, payload });
    return new Response(JSON.stringify({ ok:true, result:{ message_id:sent.length } }), { status:200, headers:{'content-type':'application/json'} });
  }
  return oldFetch(input, init);
};

const content = JSON.stringify({ categories:[], faq_categories:[] });
const env = {
  ALMAS_DB:db,
  ASSETS:{ async fetch(){ return new Response(content, {headers:{'content-type':'application/json'}}); } },
  APP_BASE_URL:'https://quiet-butterfly-d922.almas-service.workers.dev',
  STAFF_IDS:'99999', BALE_BOT_TOKEN:'TEST_TOKEN', WEBHOOK_PATH_SECRET:'webhook-secret-test', SETUP_SECRET:'setup-secret-test'
};
const base = env.APP_BASE_URL;
let updateId = 600;
async function postCustomerText(chatId, text) {
  const response = await worker.fetch(new Request(base + '/api/bale/webhook/' + env.WEBHOOK_PATH_SECRET, {
    method:'POST', headers:{'content-type':'application/json'},
    body:JSON.stringify({update_id:++updateId,message:{message_id:updateId,chat:{id:chatId,type:'private'},from:{id:chatId,first_name:'Customer'},text}})
  }), env);
  assert.equal(response.status, 200);
}

// This is an existing ticket belonging to the customer account that will claim the one-time code.
const oldTicket = {
  ticket_code:'ALM-2026-METADATA1', status:'open', bale_chat_id:'23456', bale_user_id:'23456',
  bale_first_name:'Customer', topic:'گزارش خطای چاپ', description:'شرح آزمایش', created_at:'2026-12-22T00:00:00.000Z',
  updated_at:'2026-12-22T00:00:00.000Z', latest_message_at:'2026-12-22T00:00:00.000Z', modules_json:'[]'
};
db.tickets.set(oldTicket.ticket_code, oldTicket);

const consentedPayload = {
  schema:'ALMAS-SUPPORT/1', product:'رسم کاسبی', user_approved:true,
  software_version:'۰٫۱۷٫۳۲۳', business_name:'بنگاه آزمایشی الماس',
  login_username:'operator1', login_display_name:'کاربر آزمون',
  license_type:'دائمی', license_status:'فعال', license_expiry_jalali:'بدون انقضا', license_days_remaining:'بدون انقضا',
  modules:[{title:'فروش',state:'active'},{title:'باشگاه مشتریان',state:'readonly'}],
  password:'MUST_NOT_BE_STORED', database_path:'C:\\private\\db.sqlite', api_token:'MUST_NOT_BE_STORED'
};
const refused = await worker.fetch(new Request(base + '/api/support/context-link', {
  method:'POST', headers:{'content-type':'application/json','CF-Connecting-IP':'203.0.113.7'},
  body:JSON.stringify({...consentedPayload,user_approved:false})
}), env);
assert.equal(refused.status, 400, 'unapproved metadata must be rejected');

const linkResponse = await worker.fetch(new Request(base + '/api/support/context-link', {
  method:'POST', headers:{'content-type':'application/json','CF-Connecting-IP':'203.0.113.7'},
  body:JSON.stringify(consentedPayload)
}), env);
assert.equal(linkResponse.status, 200);
const linkData = await linkResponse.json();
assert.equal(linkData.ok, true);
assert.equal(linkData.expires_in_seconds, 600);
assert.match(linkData.start_url, /^https:\/\/ble\.ir\/almas_servicebot\?start=ac_[a-f0-9]{32}$/);
const rawCode = linkData.start_url.split('ac_')[1];
const storedPending = [...db.pending.values()][0];
assert.ok(storedPending);
assert.equal(storedPending.payload_json.includes('MUST_NOT_BE_STORED'), false, 'unapproved/unknown secret-like fields must be excluded');
assert.equal(storedPending.payload_json.includes('database_path'), false, 'local database paths must be excluded');
assert.equal(storedPending.code_hash, await (async () => {
  const bytes = new TextEncoder().encode(rawCode);
  const digest = await crypto.subtle.digest('SHA-256', bytes);
  return Array.from(new Uint8Array(digest)).map(v=>v.toString(16).padStart(2,'0')).join('');
})(), 'only hash of the one-time code should be stored');
assert.equal(storedPending.payload_json.includes(rawCode), false, 'raw one-time code must not be stored with payload');

// Existing Bale chats may open on the ordinary keyboard without delivering the
// deep-link payload. Simulate that, then pair using the app-copied /connect code.
await postCustomerText(23456, '/start');
assert.ok(sent.some(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '23456' && String(x.payload.text).includes('به الماس سرویس خوش آمدید')));
await postCustomerText(23456, '🔗 اتصال مشخصات رسم کاسبی');
assert.ok(sent.some(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '23456' && String(x.payload.text).includes('فرمان یک‌بارمصرف')));
await postCustomerText(23456, `/connect ac_${rawCode}`);
assert.equal(oldTicket.company_name, 'بنگاه آزمایشی الماس');
assert.equal(oldTicket.application_user_name, 'کاربر آزمون');
assert.equal(oldTicket.application_username, 'operator1');
assert.equal(oldTicket.software_version, '۰٫۱۷٫۳۲۳');
assert.equal(oldTicket.license_type, 'دائمی');
assert.equal(oldTicket.license_status, 'فعال');
assert.equal(oldTicket.license_days_remaining, 'بدون انقضا');
assert.equal(oldTicket.license_expiry, 'بدون انقضا');
assert.deepEqual(JSON.parse(oldTicket.modules_json), consentedPayload.modules);
assert.equal(db.pending.get(storedPending.code_hash).consumed_at != null, true, 'one-time code must be consumed');
assert.equal(db.profiles.get('23456').expires_at > new Date().toISOString(), true, 'customer profile should be stored with expiry');
assert.ok(sent.some(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '99999' && String(x.payload.text).includes('بنگاه آزمایشی الماس')),
  'staff must receive the attached support metadata');
assert.ok(sent.some(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '23456' && String(x.payload.text).includes('اطلاعات رسم کاسبی به درخواست')),
  'customer should receive pairing confirmation');
assert.equal(JSON.stringify(sent).includes('MUST_NOT_BE_STORED'), false, 'secret-like fields must not be sent to Bale');

// The same 30-day profile must automatically populate the customer's next support ticket.
oldTicket.status = 'closed';
await postCustomerText(23456, '/start');
await postCustomerText(23456, '📝 ثبت درخواست پشتیبانی');
await postCustomerText(23456, 'سایر موضوعات');
await postCustomerText(23456, 'در نسخه جدید گزارش فروش نیاز به بررسی دارد.');
const futureTicket = [...db.tickets.values()].find(t => t.ticket_code !== oldTicket.ticket_code);
assert.ok(futureTicket, 'new support ticket should be created');
assert.equal(futureTicket.company_name, 'بنگاه آزمایشی الماس');
assert.equal(futureTicket.application_user_name, 'کاربر آزمون');
assert.equal(futureTicket.application_username, 'operator1');
assert.equal(futureTicket.software_version, '۰٫۱۷٫۳۲۳');
assert.equal(futureTicket.license_days_remaining, 'بدون انقضا');
assert.deepEqual(JSON.parse(futureTicket.modules_json), consentedPayload.modules);
assert.equal(db.sessions.get('23456').state, 'ticket_followup', 'linked profile should skip manual metadata input');
assert.ok(sent.some(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '99999' && String(x.payload.text).includes('روزهای باقی‌مانده: بدون انقضا')),
  'operator support summary must include remaining license duration');
assert.ok(sent.some(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '99999' && String(x.payload.text).includes('امکانات مجاز: فروش (فعال)')),
  'staff notification must include module details');
assert.ok(sent.some(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '23456' && String(x.payload.text).includes('درخواست شما را در اسرع وقت بررسی می‌کنند')),
  'new ticket must send the customer acknowledgement');

// Replaying the same deep link must not overwrite or relink the profile.
await postCustomerText(23456, `/connect ac_${rawCode}`);
assert.ok(sent.some(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '23456' && String(x.payload.text).includes('منقضی شده یا قبلاً استفاده شده')),
  'a one-time link must be rejected after use');

// First-time Bale accounts may still use the standard deep-link /start payload.
const secondLinkResponse = await worker.fetch(new Request(base + '/api/support/context-link', {
  method:'POST', headers:{'content-type':'application/json','CF-Connecting-IP':'203.0.113.8'},
  body:JSON.stringify(consentedPayload)
}), env);
assert.equal(secondLinkResponse.status, 200);
const secondLinkData = await secondLinkResponse.json();
const secondRawCode = secondLinkData.start_url.split('ac_')[1];
await postCustomerText(34567, `/start ac_${secondRawCode}`);
assert.equal(db.profiles.has('34567'), true, 'first-time deep-link /start payload must still pair successfully');
const firstTimeMetadataTicket = [...db.tickets.values()].find(t => t.bale_chat_id === '34567' && t.topic === 'مشخصات نرم‌افزار مشتری');
assert.ok(firstTimeMetadataTicket, 'first-time context connection without an open ticket must create an operator-visible metadata ticket');
assert.equal(firstTimeMetadataTicket.software_version, '۰٫۱۷٫۳۲۳');
assert.ok(sent.some(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '99999' && String(x.payload.text).includes(firstTimeMetadataTicket.ticket_code) && String(x.payload.text).includes('مشخصات نرم‌افزار مشتری')),
  'operator must receive the new metadata ticket notification');
assert.ok(sent.some(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '99999' && String(x.payload.text).includes(firstTimeMetadataTicket.ticket_code) && String(x.payload.text).includes('روزهای باقی‌مانده: بدون انقضا')),
  'first-time metadata ticket notice must include remaining license days');

// With multiple open tickets, choosing the standalone option must still create a visible ticket.
for (const [code, topic] of [['ALM-2026-MULTI01', 'درخواست اول'], ['ALM-2026-MULTI02', 'درخواست دوم']]) {
  db.tickets.set(code, { ticket_code:code, status:'open', bale_chat_id:'45678', bale_user_id:'45678', bale_first_name:'Customer', bale_username:'multi_customer', topic, description:'آزمون چند تیکت', created_at:new Date().toISOString(), updated_at:new Date().toISOString(), latest_message_at:new Date().toISOString(), modules_json:'[]' });
}
const multiLinkResponse = await worker.fetch(new Request(base + '/api/support/context-link', {
  method:'POST', headers:{'content-type':'application/json','CF-Connecting-IP':'203.0.113.9'}, body:JSON.stringify(consentedPayload)
}), env);
assert.equal(multiLinkResponse.status, 200);
const multiRawCode = (await multiLinkResponse.json()).start_url.split('ac_')[1];
await postCustomerText(45678, `/start ac_${multiRawCode}`);
const multipleOpenPrompt = sent.findLast(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '45678' && String(x.payload.text).includes('چند درخواست باز'));
assert.ok(multipleOpenPrompt?.payload?.reply_markup?.inline_keyboard?.flat()?.some(x => x.callback_data === 'almas:customer:attachmeta:future'), 'multiple-open-ticket prompt must offer a standalone metadata ticket');
const standaloneCallback = await worker.fetch(new Request(base + '/api/bale/webhook/' + env.WEBHOOK_PATH_SECRET, {
  method:'POST', headers:{'content-type':'application/json'},
  body:JSON.stringify({update_id:++updateId, callback_query:{id:`multi-callback-${updateId}`, from:{id:45678, first_name:'Customer', username:'multi_customer'}, data:'almas:customer:attachmeta:future', message:{message_id:updateId, chat:{id:45678,type:'private'}}}})
}), env);
assert.equal(standaloneCallback.status, 200);
const standaloneMetadataTicket = [...db.tickets.values()].find(t => t.bale_chat_id === '45678' && t.topic === 'مشخصات نرم‌افزار مشتری');
assert.ok(standaloneMetadataTicket, 'standalone option for multiple open tickets must create a visible metadata ticket');
assert.equal(standaloneMetadataTicket.software_version, '۰٫۱۷٫۳۲۳');
assert.equal(standaloneMetadataTicket.license_days_remaining, 'بدون انقضا');
assert.ok(sent.some(x => x.method === 'sendMessage' && String(x.payload.chat_id) === '99999' && String(x.payload.text).includes(standaloneMetadataTicket.ticket_code)), 'standalone metadata ticket must notify staff');

// Customer may remove the reusable profile; historical ticket metadata is preserved.
const deleteResponse = await worker.fetch(new Request(base + '/api/bale/webhook/' + env.WEBHOOK_PATH_SECRET, {
  method:'POST', headers:{'content-type':'application/json'},
  body:JSON.stringify({update_id:503,message:{message_id:3,chat:{id:23456,type:'private'},from:{id:23456,first_name:'Customer'},text:'/delete_support_info'}})
}), env);
assert.equal(deleteResponse.status, 200);
assert.equal(db.profiles.has('23456'), false);
assert.equal(oldTicket.company_name, 'بنگاه آزمایشی الماس', 'deleting reusable profile must not erase ticket history');
assert.equal(futureTicket.company_name, 'بنگاه آزمایشی الماس', 'deleting reusable profile must not erase future ticket history');

// Staff accounts can also remove reusable app metadata without deleting archived ticket history.
db.profiles.set('99999', { bale_chat_id:'99999', expires_at:'2099-01-01T00:00:00.000Z' });
await postCustomerText(99999, '/delete_support_info');
assert.equal(db.profiles.has('99999'), false, 'staff users must be able to remove their own reusable support profile');

// Scheduled cleanup removes expired reusable profiles.
db.profiles.set('expired-chat', { bale_chat_id:'expired-chat', expires_at:'2000-01-01T00:00:00.000Z' });
await worker.scheduled({}, env, { waitUntil(p){ return p; } });
assert.equal(db.profiles.has('expired-chat'), false, 'daily scheduled cleanup must remove expired support profiles');

globalThis.fetch = oldFetch;
console.log('Support context handoff tests passed: consent enforcement, whitelist filtering, deep-link and existing-chat /connect fallback, code hashing, profile expiry, ticket metadata attachment, staff notification, replay rejection, customer/staff profile deletion, historical ticket retention, and scheduled cleanup.');
