import { handleOtpGatewayRequest, purgeExpiredOtpChallenges } from "./otp_gateway.js";
// ALMAS Service Cloudflare Worker — guide site + Bale webhook + D1 tickets.
// Secrets are supplied through Cloudflare Worker Secrets; never place them in source files.
const MAIN_MENU = [
  ["📚 راهنمای نرم‌افزار", "❓ سؤال‌های پرتکرار"],
  ["📝 ثبت درخواست پشتیبانی", "🔎 پیگیری درخواست"],
  ["🔗 اتصال مشخصات رسم کاسبی", "ℹ️ درباره الماس سرویس"]
];
const MAIN_ACTIONS = new Set(MAIN_MENU.flat());
const BACK_LABELS = new Set(["🏠 منوی اصلی", "منوی اصلی", "لغو", "لغو درخواست", "↩️ بازگشت", "بازگشت"]);
const MAX_TEXT = 3500;
const CUSTOMER_SUPPORT_ACKNOWLEDGEMENT = "کارشناسان ما درخواست شما را در اسرع وقت بررسی می‌کنند و پاسخ را از همین ربات برایتان می‌فرستند. از شکیبایی شما سپاسگزاریم.";

function jsonResponse(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", "x-content-type-options": "nosniff" }
  });
}
function keyboard(rows) {
  const normalized = rows.map(row => Array.isArray(row) ? row : [row]).map(row => row.map(text => ({ text })));
  return { keyboard: normalized, resize_keyboard: true, one_time_keyboard: false, is_persistent: true };
}
function rowsOf(items, size = 2) {
  const rows = [];
  for (let i = 0; i < items.length; i += size) rows.push(items.slice(i, i + size));
  return rows;
}
function menuMarkup() { return MAIN_MENU; }
function menuText() {
  return "💎 به الماس سرویس خوش آمدید!\nگروه تجاری الماس؛ همراه هوشمند تجارت امروز\n\nبرای دریافت راهنما یا ثبت درخواست، یکی از گزینه‌های زیر را انتخاب کنید.";
}
function shortString(value, max = 2000) { return String(value ?? "").slice(0, max); }
function getStaffIds(env) {
  return String(env.STAFF_IDS || "").split(/[\s,;]+/).map(x => x.trim()).filter(x => /^-?\d+$/.test(x));
}
function constantTimeEqual(a, b) {
  a = String(a || ""); b = String(b || "");
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}
async function baleCall(env, method, payload) {
  if (!env.BALE_BOT_TOKEN) throw new Error("Bale token is not configured");
  const response = await fetch(`https://tapi.bale.ai/bot${env.BALE_BOT_TOKEN}/${method}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(payload)
  });
  const data = await response.json().catch(() => null);
  if (!response.ok || !data || data.ok !== true) {
    const code = data && data.error_code ? data.error_code : response.status;
    throw new Error(`Bale API ${method} failed (${code})`);
  }
  return data.result;
}
async function sendMessage(env, chatId, text, markup = null) {
  const payload = { chat_id: chatId, text: shortString(text, 4090) };
  if (markup) payload.reply_markup = Array.isArray(markup) ? keyboard(markup) : markup;
  return baleCall(env, "sendMessage", payload);
}
function staffTicketMarkup(code, status = "open") {
  const normalized = String(code || "").toUpperCase();
  const rows = [[
    { text: "💬 پاسخ به مشتری", callback_data: `almas:reply:${normalized}`, style: "primary" },
    { text: "📋 مشاهده جزئیات", callback_data: `almas:details:${normalized}` }
  ]];
  if (status !== "closed") rows.push([{ text: "✅ بستن درخواست", callback_data: `almas:close:${normalized}`, style: "danger" }]);
  return { inline_keyboard: rows };
}

// Customer actions are deliberately distinct from staff actions. Every callback is
// checked against the private chat and the ticket's bale_chat_id before any data/action.
const CUSTOMER_TICKET_PAGE_SIZE = 8;
function ticketStatusLabel(status) {
  return ({ open: "در انتظار بررسی", answered: "پاسخ از پشتیبانی دریافت شده", closed: "بسته شده" })[status] || status || "نامشخص";
}
function customerTicketMarkup(code, status = "open") {
  const normalized = String(code || "").toUpperCase();
  const rows = [[
    { text: "📋 مشاهده جزئیات", callback_data: `almas:customer:details:${normalized}` }
  ]];
  if (status !== "closed") {
    rows[0].unshift({ text: "💬 ارسال پیام تکمیلی", callback_data: `almas:customer:reply:${normalized}`, style: "primary" });
    rows.push([{ text: "✅ بستن درخواست", callback_data: `almas:customer:close:${normalized}`, style: "danger" }]);
  }
  return { inline_keyboard: rows };
}
function customerTicketListText(ticket) {
  return `📄 درخواست پشتیبانی شما\nکد پیگیری: ${ticket.ticket_code}\nموضوع: ${ticket.topic}\nوضعیت: ${ticketStatusLabel(ticket.status)}\nثبت: ${ticket.created_at}\nآخرین تغییر: ${ticket.updated_at}\n\nبرای مشاهده یا ادامه همین درخواست، دکمه زیر را انتخاب کنید.`;
}
function customerTicketDetailsText(ticket, messages) {
  const history = (messages || []).slice().reverse().map(m => {
    const who = m.sender_type === "staff" ? "کارشناس الماس" : m.sender_type === "system" ? "سامانه" : "شما";
    const body = m.message_text || "";
    const attachment = m.attachment_type ? `\nپیوست: ${m.attachment_name || m.attachment_type}` : "";
    return `${who} · ${m.created_at}\n${body}${attachment}`;
  }).join("\n\n— — —\n\n");
  return `📋 جزئیات درخواست شما\nکد پیگیری: ${ticket.ticket_code}\nموضوع: ${ticket.topic}\nوضعیت: ${ticketStatusLabel(ticket.status)}\nتاریخ ثبت: ${ticket.created_at}\nآخرین تغییر: ${ticket.updated_at}\n\nگفت‌وگو:\n${history || "هنوز پیامی در این پرونده ثبت نشده است."}`;
}
async function showCustomerTickets(env, db, chatId, offset = 0) {
  const safeOffset = Math.max(0, Math.min(10000, Number.isFinite(Number(offset)) ? Math.floor(Number(offset)) : 0));
  const result = await db.prepare(`SELECT * FROM support_tickets WHERE bale_chat_id = ? ORDER BY created_at DESC LIMIT ? OFFSET ?`)
    .bind(String(chatId), CUSTOMER_TICKET_PAGE_SIZE + 1, safeOffset).all();
  const fetched = result.results || [];
  const items = fetched.slice(0, CUSTOMER_TICKET_PAGE_SIZE);
  if (!items.length && safeOffset > 0) {
    await setSession(db, chatId, "customer_ticket_list", { offset: Math.max(0, safeOffset - CUSTOMER_TICKET_PAGE_SIZE) });
    await showCustomerTickets(env, db, chatId, Math.max(0, safeOffset - CUSTOMER_TICKET_PAGE_SIZE));
    return;
  }
  if (!items.length) {
    await setSession(db, chatId, "menu", {});
    await sendMessage(env, chatId, "📭 در حساب بله شما هنوز درخواستی ثبت نشده است.\n\nبرای ثبت درخواست تازه از گزینه «ثبت درخواست پشتیبانی» استفاده کنید. اگر کد پیگیری قدیمی دارید، می‌توانید آن را هم جداگانه وارد کنید.", [["📝 ثبت درخواست پشتیبانی"], ["⌨️ وارد کردن کد پیگیری", "🏠 منوی اصلی"]]);
    return;
  }
  await setSession(db, chatId, "customer_ticket_list", { offset: safeOffset });
  const pageNumber = Math.floor(safeOffset / CUSTOMER_TICKET_PAGE_SIZE) + 1;
  await sendMessage(env, chatId, `📂 درخواست‌های پشتیبانی شما\nصفحه ${pageNumber} · ${items.length} درخواست\n\nدرخواست‌های باز و بسته‌شده متعلق به همین حساب بله نمایش داده می‌شوند. برای هر درخواست از دکمه‌های زیر استفاده کنید.`);
  for (const ticket of items) {
    await sendMessage(env, chatId, customerTicketListText(ticket), customerTicketMarkup(ticket.ticket_code, ticket.status));
  }
  const navigation = [];
  if (safeOffset > 0) navigation.push({ text: "⬅️ صفحه قبل", callback_data: `almas:customerlist:${Math.max(0, safeOffset - CUSTOMER_TICKET_PAGE_SIZE)}` });
  if (fetched.length > CUSTOMER_TICKET_PAGE_SIZE) navigation.push({ text: "صفحه بعد ➡️", callback_data: `almas:customerlist:${safeOffset + CUSTOMER_TICKET_PAGE_SIZE}` });
  const rows = [];
  if (navigation.length) rows.push(navigation);
  rows.push([{ text: "🏠 منوی اصلی", callback_data: "almas:customerlist:menu" }]);
  await sendMessage(env, chatId, "برای جابه‌جایی بین صفحه‌های درخواست‌ها از دکمه‌های زیر استفاده کنید.", { inline_keyboard: rows });
}
function staffTicketListText(ticket) {
  const statuses = { open: "باز", answered: "پاسخ داده شده", closed: "بسته" };
  return `📥 درخواست پشتیبانی
کد پیگیری: ${ticket.ticket_code}
موضوع: ${ticket.topic}
مشتری: ${ticket.bale_first_name || "—"}
وضعیت: ${statuses[ticket.status] || ticket.status}
آخرین تغییر: ${ticket.updated_at || "—"}

برای انجام کار، یکی از دکمه‌های زیر را انتخاب کنید.`;
}
function splitMessage(text, max = MAX_TEXT) {
  const chunks = [];
  let remaining = String(text || "");
  while (remaining.length > max) {
    let cut = remaining.lastIndexOf("\n", max);
    if (cut < Math.floor(max * 0.55)) cut = max;
    chunks.push(remaining.slice(0, cut));
    remaining = remaining.slice(cut).replace(/^\n+/, "");
  }
  if (remaining.length || !chunks.length) chunks.push(remaining);
  return chunks;
}
async function sendLong(env, chatId, text, finalRows = null) {
  const chunks = splitMessage(text);
  for (let i = 0; i < chunks.length; i++) {
    await sendMessage(env, chatId, chunks[i], i === chunks.length - 1 ? finalRows : null);
  }
}
async function loadContent(env, requestUrl) {
  const assetUrl = new URL("/content.json", requestUrl);
  const res = await env.ASSETS.fetch(new Request(assetUrl.toString(), { method: "GET" }));
  if (!res.ok) throw new Error("Help content asset unavailable");
  return res.json();
}
async function getSession(db, chatId) {
  const row = await db.prepare("SELECT state, data_json FROM user_sessions WHERE chat_id = ?").bind(String(chatId)).first();
  if (!row) return { state: "menu", data: {} };
  let data = {};
  try { data = JSON.parse(row.data_json || "{}"); } catch (_) { data = {}; }
  return { state: row.state || "menu", data };
}
async function setSession(db, chatId, state, data = {}) {
  await db.prepare(`INSERT INTO user_sessions(chat_id, state, data_json, updated_at)
    VALUES(?, ?, ?, ?)
    ON CONFLICT(chat_id) DO UPDATE SET state=excluded.state, data_json=excluded.data_json, updated_at=excluded.updated_at`)
    .bind(String(chatId), state, JSON.stringify(data), new Date().toISOString()).run();
}
async function addTicketMessage(db, ticketCode, senderType, senderId, text, attachmentType = null, attachmentName = null) {
  await db.prepare(`INSERT INTO ticket_messages(ticket_code, sender_type, sender_id, message_text, attachment_type, attachment_name, created_at)
    VALUES(?, ?, ?, ?, ?, ?, ?)`)
    .bind(ticketCode, senderType, String(senderId), shortString(text, 8000), attachmentType, attachmentName, new Date().toISOString()).run();
}
function safeSupportText(value) {
  return String(value || "")
    .replace(/\b\d{5,}:[A-Za-z0-9_-]{20,}\b/g, "[توکن حذف شد]")
    .replace(/(^|\n)\s*(?:رمز(?:\s*عبور)?|password|passwd|token|توکن)\s*[:=]\s*[^\n]+/gim, "$1[مقدار محرمانه حذف شد]")
    .slice(0, 8000);
}
async function sendAttachment(env, chatId, attachment, caption = "") {
  if (!attachment || !attachment.file_id) throw new Error("Attachment missing");
  const methods = { photo: ["sendPhoto", "photo"], document: ["sendDocument", "document"], video: ["sendVideo", "video"], audio: ["sendAudio", "audio"], voice: ["sendVoice", "voice"], animation: ["sendAnimation", "animation"] };
  const cfg = methods[attachment.type];
  if (!cfg) throw new Error("Unsupported attachment type");
  const payload = { chat_id: chatId, [cfg[1]]: attachment.file_id };
  if (caption) payload.caption = shortString(safeSupportText(caption), 900);
  return baleCall(env, cfg[0], payload);
}
function extractAttachment(msg) {
  if (Array.isArray(msg.photo) && msg.photo.length) {
    const photo = msg.photo[msg.photo.length - 1];
    return { type: "photo", name: null, file_id: photo.file_id, mime_type: "image/jpeg", file_size: photo.file_size ?? null };
  }
  if (msg.document) return { type: "document", name: msg.document.file_name || null, file_id: msg.document.file_id, mime_type: msg.document.mime_type || null, file_size: msg.document.file_size ?? null };
  if (msg.video) return { type: "video", name: msg.video.file_name || null, file_id: msg.video.file_id, mime_type: msg.video.mime_type || "video/*", file_size: msg.video.file_size ?? null };
  if (msg.audio) return { type: "audio", name: msg.audio.file_name || null, file_id: msg.audio.file_id, mime_type: msg.audio.mime_type || "audio/*", file_size: msg.audio.file_size ?? null };
  if (msg.voice) return { type: "voice", name: null, file_id: msg.voice.file_id, mime_type: msg.voice.mime_type || "audio/ogg", file_size: msg.voice.file_size ?? null };
  if (msg.animation) return { type: "animation", name: msg.animation.file_name || null, file_id: msg.animation.file_id, mime_type: msg.animation.mime_type || "animation/*", file_size: msg.animation.file_size ?? null };
  return null;
}
function supportReceivedTime(msg) {
  const rawDate = Number(msg?.date || 0);
  const date = rawDate > 0 ? new Date(rawDate * 1000) : new Date();
  try {
    return new Intl.DateTimeFormat("fa-IR-u-ca-persian-nu-arabext", {
      timeZone: "Asia/Tehran", dateStyle: "short", timeStyle: "medium"
    }).format(date);
  } catch (_) {
    return date.toISOString() + " (UTC)";
  }
}
function attachmentStaffCaption(ticket, msg, attachment) {
  const safeName = cleanContextField(attachment?.name || "نام اصلی در پیام‌رسان مشخص نشده", 100).replace(/[\\/]/g, "_");
  const sender = cleanContextField(ticket?.bale_first_name || "ثبت نشده", 60);
  const username = ticket?.bale_username ? "@" + cleanContextField(ticket.bale_username, 60) : "ندارد";
  const userId = cleanContextField(ticket?.bale_user_id || ticket?.bale_chat_id || "نامشخص", 40);
  const hasSize = attachment?.file_size !== null && attachment?.file_size !== undefined
    && String(attachment.file_size).trim() !== ""
    && Number.isFinite(Number(attachment.file_size)) && Number(attachment.file_size) >= 0;
  const size = hasSize ? `${Number(attachment.file_size)} بایت` : "اندازه از پیام‌رسان دریافت نشد";
  const mime = cleanContextField(attachment?.mime_type || "نوع MIME اعلام نشده", 60);
  const reason = cleanContextField(msg?.caption || msg?.text || ticket?.description || "شرح جداگانه‌ای همراه فایل نبود", 120);
  return `📎 پیوست پشتیبانی رسم کاسبی\nکد تیکت: ${ticket?.ticket_code || "نامشخص"}\nموضوع: ${cleanContextField(ticket?.topic || "ثبت نشده", 100)}\nفرستنده: ${sender}\nنام کاربری بله: ${username}\nشناسه بله: ${userId}\nنام فایل: ${safeName}\nنوع فایل: ${cleanContextField(attachment?.type || "نامشخص", 24)}\nMIME: ${mime}\nحجم: ${size}\nزمان دریافت: ${supportReceivedTime(msg)}\nعلت/شرح: ${reason}`;
}
function metadataFromText(text) {
  const output = { company_name: null, application_user_name: null, application_username: null, software_version: null, license_type: null, license_status: null, license_expiry: null, license_days_remaining: null };
  const patterns = [
    ["company_name", /^(?:نام\s*(?:بنگاه|کسب‌وکار|مشتری(?:\/بنگاه)?)|نام شرکت)\s*[:：-]\s*(.+)$/mi],
    ["application_user_name", /^(?:نام کاربر برنامه|نام نمایش کاربر برنامه|نام نمایشی کاربر)\s*[:：-]\s*(.+)$/mi],
    ["application_username", /^(?:نام کاربری برنامه|کاربری برنامه|نام کاربری درخواست‌دهنده)\s*[:：-]\s*(.+)$/mi],
    ["software_version", /^(?:نسخه(?:ی|‌ی)?\s*(?:نرم‌افزار|رسم کاسبی)?|ورژن)\s*[:：-]\s*(.+)$/mi],
    ["license_type", /^(?:نوع مجوز|مجوز)\s*[:：-]\s*(.+)$/mi],
    ["license_status", /^(?:وضعیت مجوز)\s*[:：-]\s*(.+)$/mi],
    ["license_expiry", /^(?:تاریخ (?:انقضا|پایان اعتبار)|پایان اعتبار)\s*[:：-]\s*(.+)$/mi],
    ["license_days_remaining", /^(?:روزهای باقی‌مانده|روز باقی‌مانده|مدت باقی‌مانده)\s*[:：-]\s*(.+)$/mi]
  ];
  for (const [key, pattern] of patterns) { const m = String(text || "").match(pattern); if (m) output[key] = shortString(m[1].trim(), 150); }
  return output;
}
function cleanContextField(value, max = 160) {
  return String(value ?? "").replace(/[\x00-\x1f\x7f]/g, " ").replace(/[\r\n\t]+/g, " ").replace(/\s+/g, " ").trim().slice(0, max);
}
function normalizeSupportContext(body) {
  if (!body || body.schema !== "ALMAS-SUPPORT/1" || body.user_approved !== true || body.product !== "رسم کاسبی") return null;
  const modules = [];
  for (const item of Array.isArray(body.modules) ? body.modules : []) {
    if (!item || typeof item !== "object") continue;
    const title = cleanContextField(item.title, 80);
    const state = String(item.state || "").toLowerCase();
    if (!title || !["active", "readonly"].includes(state)) continue;
    modules.push({ title, state });
    if (modules.length >= 40) break;
  }
  const softwareVersion = cleanContextField(body.software_version, 40);
  if (!softwareVersion) return null;
  return {
    company_name: cleanContextField(body.business_name, 120),
    application_user_name: cleanContextField(body.login_display_name, 80),
    application_username: cleanContextField(body.login_username, 80),
    software_version: softwareVersion,
    license_type: cleanContextField(body.license_type, 50),
    license_status: cleanContextField(body.license_status, 70),
    license_expiry: cleanContextField(body.license_expiry_jalali, 40),
    license_days_remaining: cleanContextField(body.license_days_remaining, 40),
    modules,
    source_schema: "ALMAS-SUPPORT/1"
  };
}
async function sha256Hex(value) {
  const bytes = new TextEncoder().encode(String(value || ""));
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest)).map(x => x.toString(16).padStart(2, "0")).join("");
}
function supportProfileExpiry(now = Date.now()) {
  return new Date(now + 30 * 24 * 60 * 60 * 1000).toISOString();
}
async function loadSupportProfile(db, chatId) {
  return db.prepare("SELECT * FROM customer_support_profiles WHERE bale_chat_id = ? AND expires_at > ?")
    .bind(String(chatId), new Date().toISOString()).first();
}
async function saveSupportProfile(db, chatId, userId, context) {
  const now = new Date().toISOString();
  const expires = supportProfileExpiry();
  await db.prepare(`INSERT INTO customer_support_profiles(
      bale_chat_id, bale_user_id, company_name, application_user_name, application_username,
      software_version, license_type, license_status, license_expiry, license_days_remaining, modules_json,
      source_schema, consented_at, expires_at, updated_at
    ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ON CONFLICT(bale_chat_id) DO UPDATE SET
      bale_user_id=excluded.bale_user_id, company_name=excluded.company_name,
      application_user_name=excluded.application_user_name, application_username=excluded.application_username,
      software_version=excluded.software_version, license_type=excluded.license_type,
      license_status=excluded.license_status, license_expiry=excluded.license_expiry,
      license_days_remaining=excluded.license_days_remaining,
      modules_json=excluded.modules_json, source_schema=excluded.source_schema,
      consented_at=excluded.consented_at, expires_at=excluded.expires_at, updated_at=excluded.updated_at`)
    .bind(String(chatId), String(userId), context.company_name, context.application_user_name,
      context.application_username, context.software_version, context.license_type,
      context.license_status, context.license_expiry, context.license_days_remaining,
      JSON.stringify(context.modules || []), context.source_schema, now, expires, now).run();
}
async function applySupportProfileToTicket(db, chatId, ticketCodeValue, profile) {
  if (!profile) return false;
  const now = new Date().toISOString();
  const result = await db.prepare(`UPDATE support_tickets SET
      company_name=COALESCE(NULLIF(?, ''), company_name),
      application_user_name=COALESCE(NULLIF(?, ''), application_user_name),
      application_username=COALESCE(NULLIF(?, ''), application_username),
      software_version=COALESCE(NULLIF(?, ''), software_version),
      license_type=COALESCE(NULLIF(?, ''), license_type),
      license_status=COALESCE(NULLIF(?, ''), license_status),
      license_expiry=COALESCE(NULLIF(?, ''), license_expiry),
      license_days_remaining=COALESCE(NULLIF(?, ''), license_days_remaining),
      modules_json=?, updated_at=?
    WHERE ticket_code=? AND bale_chat_id=? AND status != 'closed'`)
    .bind(profile.company_name || "", profile.application_user_name || "", profile.application_username || "",
      profile.software_version || "", profile.license_type || "", profile.license_status || "",
      profile.license_expiry || "", profile.license_days_remaining || "", profile.modules_json || "[]",
      now, ticketCodeValue, String(chatId)).run();
  return Number(result?.meta?.changes ?? 0) > 0;
}
function supportModulesText(ticket) {
  let modules = [];
  try { modules = JSON.parse(ticket?.modules_json || "[]"); } catch (_) { modules = []; }
  if (!Array.isArray(modules) || !modules.length) return "";
  return "\nامکانات مجاز: " + modules.slice(0, 40).map(x =>
    `${cleanContextField(x.title, 80)} (${x.state === "active" ? "فعال" : "فقط‌خواندنی"})`
  ).join("، ").slice(0, 800);
}
async function consumeSupportContextStart(env, db, msg, token) {
  const chatId = String(msg.chat.id);
  const fromId = String(msg.from?.id ?? chatId);
  if (String(msg.chat.type) !== "private" || chatId !== fromId) {
    await sendMessage(env, chatId, "اتصال اطلاعات فقط در گفت‌وگوی خصوصی همان حساب بله انجام می‌شود.", menuMarkup());
    return;
  }
  const hash = await sha256Hex(token);
  const now = new Date().toISOString();
  const pending = await db.prepare("SELECT payload_json FROM pending_support_contexts WHERE code_hash = ? AND consumed_at IS NULL AND expires_at > ?")
    .bind(hash, now).first();
  if (!pending) {
    await setSession(db, chatId, "menu", {});
    await sendMessage(env, chatId, "این کد اتصال منقضی شده یا قبلاً استفاده شده است. از صفحه «درباره نرم‌افزار» رسم کاسبی دوباره ارسال اطلاعات را انجام دهید.", menuMarkup());
    return;
  }
  const claimed = await db.prepare("UPDATE pending_support_contexts SET consumed_at = ? WHERE code_hash = ? AND consumed_at IS NULL AND expires_at > ?")
    .bind(now, hash, now).run();
  if (Number(claimed?.meta?.changes ?? 0) !== 1) {
    await sendMessage(env, chatId, "این کد اتصال قبلاً استفاده شده است. از داخل رسم کاسبی یک کد تازه بسازید.", menuMarkup());
    return;
  }
  let context;
  try { context = JSON.parse(pending.payload_json || "{}"); } catch (_) { context = null; }
  if (!context || !context.company_name && !context.software_version && !context.application_username) {
    await sendMessage(env, chatId, "اطلاعات دریافتی کامل نبود. لطفاً از صفحه درباره نرم‌افزار دوباره ارسال کنید.", menuMarkup());
    return;
  }
  await saveSupportProfile(db, chatId, fromId, context);
  const active = await db.prepare("SELECT ticket_code, topic, status FROM support_tickets WHERE bale_chat_id = ? AND status != 'closed' ORDER BY updated_at DESC LIMIT 6")
    .bind(chatId).all();
  const tickets = active.results || [];
  if (tickets.length === 1) {
    const ok = await applySupportProfileToTicket(db, chatId, tickets[0].ticket_code, {
      ...context, modules_json: JSON.stringify(context.modules || [])
    });
    if (ok) {
      await addTicketMessage(db, tickets[0].ticket_code, "system", fromId, "اطلاعات نسخه و مجوز رسم کاسبی با تأیید مشتری به پرونده پیوست شد.");
      await notifyStaff(env, db, tickets[0].ticket_code, null);
      await setSession(db, chatId, "ticket_followup", { ticket_code: tickets[0].ticket_code });
      const staff = getStaffIds(env).includes(fromId);
      await sendMessage(env, chatId, `✅ اطلاعات رسم کاسبی به درخواست ${tickets[0].ticket_code} پیوست شد.\n\n📨 ${CUSTOMER_SUPPORT_ACKNOWLEDGEMENT}`, staff ? [["/tickets"]] : menuMarkup());
      return;
    }
  }
  if (tickets.length > 1) {
    const rows = tickets.map(ticket => [{
      text: `${ticket.ticket_code} · ${cleanContextField(ticket.topic, 35)}`,
      callback_data: `almas:customer:attachmeta:${ticket.ticket_code}`
    }]);
    rows.push([{ text: "ثبت تیکت مستقل مشخصات", callback_data: "almas:customer:attachmeta:future" }]);
    await sendMessage(env, chatId,
      "✅ اطلاعات برنامه به حساب بله شما متصل و برای ۳۰ روز ذخیره شد. چند درخواست باز دارید؛ مشخص کنید اطلاعات به کدام پرونده فعلی پیوست شود:",
      { inline_keyboard: rows });
    return;
  }
  const independentMessage = {
    chat: { id: chatId, type: "private" },
    from: { id: fromId, username: msg.from?.username || "", first_name: msg.from?.first_name || "" },
    text: ""
  };
  await createTicket(
    env, db, independentMessage, "مشخصات نرم‌افزار مشتری",
    "مشتری با تأیید صریح، مشخصات نرم‌افزار و مجوز رسم کاسبی را متصل کرده است. برای قابل مشاهده بودن اطلاعات، این تیکت مستقل ایجاد شد؛ در زمان ثبت، تیکت بازی برای پیوست‌کردن اطلاعات وجود نداشت. شرح خطا یا درخواست فنی جداگانه‌ای همراه این اتصال ارائه نشده است."
  );
}
function ticketCode() {
  const now = new Date();
  const random = crypto.randomUUID().replaceAll("-", "").slice(0, 8).toUpperCase();
  return `ALM-${now.getUTCFullYear()}-${random}`;
}
function supportSummary(ticket) {
  return `📝 درخواست جدید الماس سرویس\nکد پیگیری: ${ticket.ticket_code}\nموضوع: ${ticket.topic}\nنام نمایشی بله: ${ticket.bale_first_name || "ثبت نشده"}\nنام کاربری بله: ${ticket.bale_username ? "@" + ticket.bale_username : "ندارد"}\nشناسه بله: ${ticket.bale_user_id}\nنام بنگاه: ${ticket.company_name || "هنوز دریافت نشده"}\nنام کاربر برنامه: ${ticket.application_user_name || "هنوز دریافت نشده"}\nنام کاربری برنامه: ${ticket.application_username || "هنوز دریافت نشده"}\nنسخه رسم کاسبی: ${ticket.software_version || "هنوز دریافت نشده"}\nنوع مجوز: ${ticket.license_type || "هنوز دریافت نشده"}\nوضعیت مجوز: ${ticket.license_status || "هنوز دریافت نشده"}\nپایان اعتبار: ${ticket.license_expiry || "هنوز دریافت نشده"}\nروزهای باقی‌مانده: ${ticket.license_days_remaining || "هنوز دریافت نشده"}${supportModulesText(ticket)}\n\nشرح: ${ticket.description || "—"}\n\nبرای پاسخ، مشاهده جزئیات یا بستن درخواست، دکمه‌های زیر را انتخاب کنید.\nدستورهای متنی /reply، /ticket و /close نیز همچنان فعال هستند.`;
}
async function notifyStaff(env, db, ticketCodeValue, customerMessage = null) {
  const staffIds = getStaffIds(env);
  if (!staffIds.length) return;
  const ticket = await db.prepare("SELECT * FROM support_tickets WHERE ticket_code = ?").bind(ticketCodeValue).first();
  if (!ticket) return;
  const msg = customerMessage;
  for (const id of staffIds) {
    try {
      await sendMessage(env, id, supportSummary(ticket), staffTicketMarkup(ticket.ticket_code, ticket.status));
      if (msg && extractAttachment(msg)) {
        const attachment = extractAttachment(msg);
        const caption = attachmentStaffCaption(ticket, msg, attachment);
        try {
          await sendAttachment(env, id, attachment, caption);
        } catch (_) {
          // Even if forwarding the binary fails, preserve the identity and intake context for staff.
          await sendMessage(env, id, `${caption}\n\n⚠️ فایل در پرونده ثبت شد اما انتقال فایل به حساب کارشناس ناموفق بود؛ از مشتری بخواهید از همین تیکت دوباره ارسال کند.`);
        }
      }
    } catch (err) {
      // Do not log chat contents or credentials. The request remains stored in D1.
      console.error("Staff notification failed", String(id), String(err && err.message || "error"));
    }
  }
}
async function createTicket(env, db, msg, topic, description, options = {}) {
  const from = msg.from || {};
  const chatId = String(msg.chat.id);
  const attachment = extractAttachment(msg);
  let code = ticketCode();
  const now = new Date().toISOString();
  const descriptionText = shortString(safeSupportText(description || msg.caption || (attachment ? "پیام دارای پیوست است." : "شرح ارائه نشده")), 8000);
  const profile = await loadSupportProfile(db, chatId);
  await db.prepare(`INSERT INTO support_tickets(
      ticket_code, created_at, updated_at, status, bale_chat_id, bale_user_id, bale_username, bale_first_name,
      company_name, application_user_name, application_username, software_version, license_type, license_status,
      license_expiry, license_days_remaining, modules_json, topic, description, latest_message_at
    ) VALUES(?, ?, ?, 'open', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`)
    .bind(code, now, now, chatId, String(from.id ?? chatId), shortString(from.username || "", 120),
      shortString(from.first_name || "", 200), profile?.company_name || null, profile?.application_user_name || null,
      profile?.application_username || null, profile?.software_version || null, profile?.license_type || null,
      profile?.license_status || null, profile?.license_expiry || null, profile?.license_days_remaining || null,
      profile?.modules_json || "[]", shortString(topic, 300), descriptionText, now).run();
  await addTicketMessage(db, code, "customer", from.id ?? chatId, descriptionText, attachment?.type || null, attachment?.name || null);
  const ticket = await db.prepare("SELECT * FROM support_tickets WHERE ticket_code = ?").bind(code).first();
  const safeMsg = { ...msg, text: safeSupportText(msg.text || ""), caption: safeSupportText(msg.caption || "") };
  if (!(options && options.suppressStaffNotification === true)) await notifyStaff(env, db, code, safeMsg);
  if (options && options.suppressCustomerNotice === true) return ticket;
  await setSession(db, chatId, profile ? "ticket_followup" : "awaiting_ticket_metadata", { ticket_code: code });
  const profileNotice = profile ? "\n\nاطلاعات نسخه و مجوزی که قبلاً با تأیید شما ارسال شده بود به این درخواست پیوست شد." : "";
  let notice = `✅ درخواست شما ثبت شد.\nکد پیگیری: ${code}\nموضوع: ${topic}\n\n📨 ${CUSTOMER_SUPPORT_ACKNOWLEDGEMENT}\n\nاین کد را برای پیگیری نگه دارید.${profileNotice}`;
  if (!profile) notice += `\n\nبرای ارسال خودکار مشخصات دقیق رسم کاسبی، در برنامه به «دربارهٔ نرم‌افزار» بروید و «ارسال خودکار مشخصات به پشتیبانی» را انتخاب کنید. پس از تأیید، بله باز می‌شود؛ دکمه «شروع» را بزنید تا اطلاعات به همین حساب متصل شود.\n\nاگر این امکان را ندارید، می‌توانید اطلاعات را دستی در یک پیام بفرستید. رمز، توکن، فایل دیتابیس یا اطلاعات مالی ارسال نکنید.`;
  if (!getStaffIds(env).length) notice += "\n\nتوجه: درخواست ذخیره شده، اما هنوز شناسه کارشناس در تنظیمات سرویس ثبت نشده است؛ بنابراین اعلان خودکار برای کارشناس فعال نیست.";
  await sendLong(env, chatId, notice, profile ? [["🔎 پیگیری درخواست", "🏠 منوی اصلی"]] : [["رد کردن مشخصات", "🏠 منوی اصلی"]]);
  return ticket;
}
async function appendCustomerMessage(env, db, msg, ticketCodeValue, text) {
  const attachment = extractAttachment(msg);
  await addTicketMessage(db, ticketCodeValue, "customer", msg.from?.id ?? msg.chat.id, safeSupportText(text || (attachment ? "پیوست جدید ارسال شد." : "پیام جدید")), attachment?.type || null, attachment?.name || null);
  await db.prepare("UPDATE support_tickets SET status = 'open', updated_at = ?, latest_message_at = ? WHERE ticket_code = ? AND status != 'closed'")
    .bind(new Date().toISOString(), new Date().toISOString(), ticketCodeValue).run();
  const safeMsg = { ...msg, text: safeSupportText(msg.text || ""), caption: safeSupportText(msg.caption || "") };
  await notifyStaff(env, db, ticketCodeValue, safeMsg);
}
async function showTicketStatus(env, db, chatId, code) {
  const ticket = await db.prepare("SELECT * FROM support_tickets WHERE ticket_code = ? AND bale_chat_id = ?").bind(code, String(chatId)).first();
  if (!ticket) {
    await sendMessage(env, chatId, "درخواستی با این کد در حساب بله شما پیدا نشد. کد را دقیق و بدون فاصله وارد کنید یا برای بازگشت به منو /start بفرستید.");
    return;
  }
  const statuses = { open: "در انتظار بررسی", answered: "پاسخ داده شده", closed: "بسته شده" };
  await sendMessage(env, chatId, `📄 وضعیت درخواست ${ticket.ticket_code}\nموضوع: ${ticket.topic}\nوضعیت: ${statuses[ticket.status] || ticket.status}\nثبت: ${ticket.created_at}\nآخرین تغییر: ${ticket.updated_at}\n\nبرای مشاهده جزئیات، ارسال پیام تکمیلی یا بستن درخواست از دکمه‌های زیر استفاده کنید.`, customerTicketMarkup(ticket.ticket_code, ticket.status));
  const replies = await db.prepare("SELECT message_text, created_at, attachment_type, attachment_name FROM ticket_messages WHERE ticket_code = ? AND sender_type = 'staff' ORDER BY id DESC LIMIT 5").bind(code).all();
  const rows = (replies.results || []).reverse();
  if (rows.length) {
    const text = rows.map(r => `پاسخ کارشناس (${r.created_at}):\n${r.message_text || ""}${r.attachment_type ? `\nپیوست: ${r.attachment_name || r.attachment_type}` : ""}`).join("\n\n—\n\n");
    await sendLong(env, chatId, "آخرین پاسخ‌ها:\n\n" + text);
  }
  await setSession(db, chatId, "ticket_followup", { ticket_code: code });
}
async function handleStaffMessage(env, db, msg, session) {
  const chatId = String(msg.chat.id);
  const text = String(msg.text || msg.caption || "").trim();
  const media = extractAttachment(msg);
  if (session.state === "staff_reply" && session.data?.ticket_code && !text.startsWith("/")) {
    const code = session.data.ticket_code;
    const ticket = await db.prepare("SELECT * FROM support_tickets WHERE ticket_code = ?").bind(code).first();
    if (!ticket) { await sendMessage(env, chatId, "کد پیگیری پیدا نشد. دوباره /tickets یا /ticket را استفاده کنید."); await setSession(db, chatId, "menu", {}); return; }
    if (media) {
        await sendAttachment(env, ticket.bale_chat_id, media, `💎 پیوست پاسخ کارشناس درباره ${code}${text ? "\n" + safeSupportText(text) : ""}`);
      await addTicketMessage(db, code, "staff", msg.from?.id ?? chatId, safeSupportText(text || "پیوست از طرف کارشناس ارسال شد."), media.type, media.name);
    } else {
      await sendMessage(env, ticket.bale_chat_id, `💎 پاسخ کارشناس گروه تجاری الماس\nکد پیگیری: ${code}\n\n${text}`);
      await addTicketMessage(db, code, "staff", msg.from?.id ?? chatId, safeSupportText(text));
    }
    await db.prepare("UPDATE support_tickets SET status = 'answered', updated_at = ?, latest_message_at = ? WHERE ticket_code = ?")
      .bind(new Date().toISOString(), new Date().toISOString(), code).run();
    await sendMessage(env, chatId, `پاسخ شما برای مشتری ارسال شد. (${code})`, [["/tickets", "🏠 منوی اصلی"]]);
    await setSession(db, chatId, "menu", {});
    return;
  }
  if (text === "/myid") {
    await sendMessage(env, chatId, `شناسه کاربری بله شما: ${msg.from?.id ?? chatId}\nاین شناسه را فقط در تنظیمات خصوصی سرویس شرکت ثبت کنید؛ در گروه عمومی منتشر نکنید.`); return;
  }
  if (text === "/delete_support_info") {
    await db.prepare("DELETE FROM customer_support_profiles WHERE bale_chat_id = ?").bind(chatId).run();
    await setSession(db, chatId, "menu", {});
    await sendMessage(env, chatId, "پروفایل اطلاعات رسم کاسبی از حساب پشتیبانی شما حذف شد. اطلاعاتی که قبلاً به درخواست‌های ثبت‌شده پیوست شده‌اند، برای حفظ سابقه همان درخواست در تاریخچه باقی می‌مانند.", [["/tickets", "🏠 منوی اصلی"]]);
    return;
  }
  if (text === "/staff" || text === "/tickets") {
    const rows = await db.prepare("SELECT * FROM support_tickets WHERE status != 'closed' ORDER BY updated_at DESC LIMIT 15").all();
    const items = rows.results || [];
    if (!items.length) { await sendMessage(env, chatId, "درخواست بازی وجود ندارد.", [["🏠 منوی اصلی"]]); return; }
    await sendMessage(env, chatId, `📥 ${items.length} درخواست باز یا پاسخ‌داده‌شده\nبرای هر درخواست، دکمه اقدام مربوط به همان پرونده را انتخاب کنید.`);
    for (const item of items) {
      await sendMessage(env, chatId, staffTicketListText(item), staffTicketMarkup(item.ticket_code, item.status));
    }
    return;
  }
  const ticketMatch = text.match(/^\/ticket\s+(ALM-[A-Z0-9-]+)$/i);
  if (ticketMatch) {
    const code = ticketMatch[1].toUpperCase();
    const t = await db.prepare("SELECT * FROM support_tickets WHERE ticket_code = ?").bind(code).first();
    if (!t) { await sendMessage(env, chatId, "کد درخواست پیدا نشد."); return; }
    const msgs = await db.prepare("SELECT sender_type, message_text, attachment_type, attachment_name, created_at FROM ticket_messages WHERE ticket_code = ? ORDER BY id DESC LIMIT 10").bind(code).all();
    const details = `${supportSummary(t)}\n\nآخرین مکاتبات:\n` + (msgs.results || []).reverse().map(m => `[${m.sender_type} · ${m.created_at}] ${m.message_text || ""}${m.attachment_type ? ` (پیوست ${m.attachment_name || m.attachment_type})` : ""}`).join("\n\n");
    await sendLong(env, chatId, details, staffTicketMarkup(t.ticket_code, t.status)); return;
  }
  const replyMatch = text.match(/^\/reply\s+(ALM-[A-Z0-9-]+)(?:\s+([\s\S]+))?$/i);
  if (replyMatch) {
    const code = replyMatch[1].toUpperCase();
    const body = safeSupportText((replyMatch[2] || "").trim());
    const ticket = await db.prepare("SELECT * FROM support_tickets WHERE ticket_code = ?").bind(code).first();
    if (!ticket) { await sendMessage(env, chatId, "کد درخواست پیدا نشد."); return; }
    if (!body) {
      await setSession(db, chatId, "staff_reply", { ticket_code: code });
      await sendMessage(env, chatId, `💬 پاسخ برای درخواست ${code} آماده است.\nمتن، عکس یا فایل را در پیام بعدی بفرستید. برای لغو، دکمه /cancel را بزنید.`, [["/cancel"]]); return;
    }
    await sendMessage(env, ticket.bale_chat_id, `💎 پاسخ کارشناس گروه تجاری الماس\nکد پیگیری: ${code}\n\n${body}`);
    await addTicketMessage(db, code, "staff", msg.from?.id ?? chatId, body);
    await db.prepare("UPDATE support_tickets SET status = 'answered', updated_at = ?, latest_message_at = ? WHERE ticket_code = ?")
      .bind(new Date().toISOString(), new Date().toISOString(), code).run();
    await sendMessage(env, chatId, `پاسخ برای مشتری ارسال شد. (${code})`); return;
  }
  const closeMatch = text.match(/^\/close\s+(ALM-[A-Z0-9-]+)$/i);
  if (closeMatch) {
    const code = closeMatch[1].toUpperCase();
    const ticket = await db.prepare("SELECT * FROM support_tickets WHERE ticket_code = ?").bind(code).first();
    if (!ticket) { await sendMessage(env, chatId, "کد درخواست پیدا نشد."); return; }
    await db.prepare("UPDATE support_tickets SET status = 'closed', updated_at = ? WHERE ticket_code = ?").bind(new Date().toISOString(), code).run();
    await sendMessage(env, ticket.bale_chat_id, `درخواست ${code} توسط پشتیبانی بسته شد. اگر مشکل ادامه دارد، از منوی اصلی درخواست جدید ثبت کنید.`, [["🏠 منوی اصلی"]]);
    await sendMessage(env, chatId, `درخواست ${code} بسته شد.`); return;
  }
  if (text === "/cancel") { await setSession(db, chatId, "menu", {}); await sendMessage(env, chatId, "پاسخ لغو شد.", menuMarkup()); return; }
  await sendMessage(env, chatId, "منوی کارشناس:\n/tickets — فهرست درخواست‌ها\n/ticket ALM-YYYY-XXXXXXXX — جزئیات\n/reply ALM-YYYY-XXXXXXXX متن پاسخ — ارسال پاسخ\n/reply ALM-YYYY-XXXXXXXX — پاسخ بعدی می‌تواند متن یا فایل باشد\n/close ALM-YYYY-XXXXXXXX — بستن درخواست\n/myid — نمایش شناسه بله", [["/tickets", "🏠 منوی اصلی"]]);
}
async function startTicketPrompt(env, db, chatId, topic = null) {
  if (topic) {
    await setSession(db, chatId, "awaiting_ticket_description", { topic });
    await sendMessage(env, chatId, `برای ثبت درخواست درباره «${topic}»، شرح مشکل را در پیام بعدی بنویسید. می‌توانید همراه همان پیام عکس یا فایل خطا هم بفرستید.`, [["لغو درخواست", "🏠 منوی اصلی"]]);
    return;
  }
  const content = await loadContent(env, env.APP_BASE_URL || "https://quiet-butterfly-d922.almas-service.workers.dev");
  const topics = content.categories.map(c => c.title).filter(t => !["صفحه اصلی", "باشگاه مشتریان"].includes(t));
  topics.push("سایر موضوعات");
  await setSession(db, chatId, "awaiting_ticket_topic", {});
  await sendMessage(env, chatId, "موضوع درخواست را انتخاب کنید؛ سپس شرح مشکل را می‌پرسیم.\n\nبا ثبت درخواست، نام نمایشی و شناسه بله، متن پیام، پیوست‌ها و اطلاعاتی که برای پشتیبانی وارد می‌کنید ذخیره می‌شوند. رمز عبور، توکن، فایل دیتابیس یا اطلاعات مالی محرمانه را ارسال نکنید.", [...rowsOf(topics, 2), ["لغو درخواست", "🏠 منوی اصلی"]]);
}
function isTransferDocument(attachment, extension) {
  if (!attachment || attachment.type !== "document" || !attachment.name) return false;
  const name = String(attachment.name).replace(/\\/g, "/").split("/").pop();
  return name.toLowerCase().endsWith(extension.toLowerCase());
}

async function startLicenseTransferIntake(env, db, msg, transferId) {
  const chatId = String(msg.chat.id);
  if (!getStaffIds(env).length) {
    await setSession(db, chatId, "menu", {});
    await sendMessage(env, chatId, "در حال حاضر مسیر دریافت پرونده انتقال برای کارشناس پیکربندی نشده است. هیچ فایلی ارسال نکنید و با پشتیبانی گروه تجاری الماس هماهنگ کنید.", menuMarkup());
    return;
  }
  await setSession(db, chatId, "license_transfer_consent", { transfer_id: transferId });
  await sendMessage(
    env,
    chatId,
    `📦 درخواست انتقال مجوز رسم کاسبی\nشناسه انتقال: ${transferId}\n\nشناسه داخل لینک فقط برای مسیریابی این گفتگو است؛ اعتبار واقعی فقط از روی پروندهٔ امضاشده در مدیر مجوز بررسی می‌شود.\n\nبرای انتقال جدید فقط یک فایل لازم است: پروندهٔ واحد انتقال با پسوند ‎.almasxfer‎. این پرونده، گواهی امضاشدهٔ رایانهٔ قبلی و درخواست امضاشدهٔ رایانهٔ مقصد را در خود دارد.\n\n🔒 هیچ نسخهٔ پشتیبان حسابداری، دیتابیس، فاکتور، سند مالی یا توکن مشتری برای صادرکننده ارسال نمی‌شود. اطلاعات کسب‌وکار فقط روی رایانه‌های خود مشتری باقی می‌ماند.\n\nبا تأیید، اجازه می‌دهید همین یک پرونده از طریق بله برای کارشناسان مجاز گروه تجاری الماس ارسال شود. دریافت فایل به معنی تأیید خودکار انتقال یا صدور مجوز نیست؛ امضا و سابقهٔ مجوز باید در مدیر مجوز بررسی شود.\n\nکلید خصوصی صادرکننده، رمز آن، توکن ربات یا رمزهای ورود را ارسال نکنید.`,
    [["✅ موافقم و ادامه می‌دهم", "لغو انتقال"]]
  );
}

async function handleCustomerMessage(env, db, requestUrl, msg, session) {
  const chatId = String(msg.chat.id);
  const userText = String(msg.text || msg.caption || "").trim();
  const attachment = extractAttachment(msg);
  const content = await loadContent(env, requestUrl);

  // Current transfer protocol is deliberately one-file and data-minimal.
  // Legacy three-file states are recognized only so an interrupted old intake
  // can be safely closed without asking the customer to upload a database.
  const transferIntakeStates = new Set(["license_transfer_consent", "license_transfer_manifest", "license_transfer_backup", "license_transfer_request"]);
  if (transferIntakeStates.has(session.state) && ["لغو انتقال", "لغو", "/cancel", "/start", "/menu", "🏠 منوی اصلی", "منوی اصلی"].includes(userText)) {
    const transferTicketCode = String(session.data?.ticket_code || "");
    if (transferTicketCode) {
      await addTicketMessage(db, transferTicketCode, "system", msg.from?.id ?? chatId,
        "مشتری دریافت انتقال را متوقف کرد؛ فایل‌های ارسال‌شده حذف نشده‌اند و ادامه نیازمند هماهنگی با کارشناس است. هیچ نسخهٔ پشتیبان حسابداری درخواست یا دریافت نمی‌شود.");
      await notifyStaff(env, db, transferTicketCode, null);
      await setSession(db, chatId, "ticket_followup", { ticket_code: transferTicketCode });
      await sendMessage(env, chatId, `دریافت انتقال متوقف شد. فایل‌هایی که قبلاً فرستاده‌اید در پرونده ${transferTicketCode} باقی می‌مانند؛ برای ادامه یا لغو کامل با کارشناس هماهنگ کنید.`, customerTicketMarkup(transferTicketCode, "open"));
      return;
    }
    await setSession(db, chatId, "menu", {});
    await sendMessage(env, chatId, "فرایند انتقال لغو شد؛ چون هنوز فایلی ارسال نشده بود، پرونده‌ای ساخته نشد.", menuMarkup());
    return;
  }
  if (userText === "/start" || userText === "/menu" || userText === "🏠 منوی اصلی" || userText === "منوی اصلی") {
    await setSession(db, chatId, "menu", {});
    await sendMessage(env, chatId, menuText(), menuMarkup()); return;
  }
  if (session.state === "license_transfer_consent") {
    if (userText !== "✅ موافقم و ادامه می‌دهم") {
      await sendMessage(env, chatId, "برای ادامه، تأیید ارسال فقط پروندهٔ امضاشدهٔ انتقال را از دکمه زیر انتخاب کنید؛ در غیر این صورت «لغو انتقال» را بزنید.", [["✅ موافقم و ادامه می‌دهم", "لغو انتقال"]]);
      return;
    }
    await setSession(db, chatId, "license_transfer_manifest", { transfer_id: session.data?.transfer_id || "" });
    await sendMessage(env, chatId, "فقط یک فایل ارسال کنید: پروندهٔ واحد انتقال با پسوند ‎.almasxfer‎. این فایل هم هویت امضاشدهٔ رایانهٔ قبلی و هم درخواست امضاشدهٔ رایانهٔ مقصد را دارد. فایل ZIP پشتیبان و فایل ‎.almasreq‎ جداگانه ارسال نکنید؛ اطلاعات حسابداری دریافت نمی‌شود.", [["لغو انتقال", "🏠 منوی اصلی"]]);
    return;
  }
  if (session.state === "license_transfer_manifest") {
    if (!isTransferDocument(attachment, ".almasxfer")) {
      await sendMessage(env, chatId, "فایل دریافت نشد. فقط پروندهٔ اصلی ‎.almasxfer‎ را به‌صورت فایل (Document) بفرستید. ZIP پشتیبان، تصویر یا فایل ‎.almasreq‎ جداگانه پذیرفته نمی‌شود.");
      return;
    }
    const transferId = String(session.data?.transfer_id || "");
    const ticket = await createTicket(
      env, db, msg, "انتقال مجوز به رایانه دیگر",
      `درخواست انتقال مجوز با شناسه ${transferId}. پروندهٔ واحد .almasxfer دریافت شد؛ اعتبار امضا و سابقهٔ مجوز هنوز باید در مدیر مجوز بررسی شود. هیچ نسخهٔ پشتیبان یا دادهٔ حسابداری دریافت نشده است.`,
      { suppressCustomerNotice: true, suppressStaffNotification: true }
    );
    await addTicketMessage(db, ticket.ticket_code, "system", msg.from?.id ?? chatId,
      "فقط پروندهٔ واحد انتقال دریافت شد. Worker صرفاً فایل را به کارشناس مجاز می‌رساند؛ اعتبار رمزنگاری‌شده باید در مدیر مجوز تأیید شود. دریافت بک‌آپ یا دیتابیس مشتری ممنوع و غیرلازم است.");
    // Notify only once, after the audit note is stored, and include the uploaded file context.
    await notifyStaff(env, db, ticket.ticket_code, msg);
    await setSession(db, chatId, "ticket_followup", { ticket_code: ticket.ticket_code });
    await sendMessage(env, chatId,
      `✅ پروندهٔ واحد انتقال به درخواست ${ticket.ticket_code} پیوست و برای کارشناس مجاز ارسال شد.\n\nفقط همین یک فایل دریافت شد؛ هیچ بک‌آپ یا اطلاعات حسابداری ارسال نشده است. اعتبار امضا و مجوز مبدأ باید توسط مدیر مجوز بررسی شود. پس از تأیید و صدور، فایل مجوز جدید از همین ربات برای شما ارسال می‌شود.\n\nکد پیگیری را نگه دارید.`,
      customerTicketMarkup(ticket.ticket_code, "open"));
    return;
  }
  // Safely close legacy interrupted multi-file sessions; never ask for a backup.
  if (session.state === "license_transfer_backup" || session.state === "license_transfer_request") {
    const code = String(session.data?.ticket_code || "");
    if (code) {
      await addTicketMessage(db, code, "system", msg.from?.id ?? chatId,
        "فرایند قدیمی چندفایلی به مسیر جدید تک‌فایلی منتقل شد؛ نسخهٔ پشتیبان حسابداری دیگر دریافت نمی‌شود.");
      await notifyStaff(env, db, code, null);
      await setSession(db, chatId, "ticket_followup", { ticket_code: code });
      await sendMessage(env, chatId, `این درخواست از مسیر قدیمی انتقال باقی مانده بود. لطفاً برای ادامه از کارشناس با کد ${code} هماهنگ کنید؛ هیچ نسخهٔ پشتیبان جدیدی نفرستید.`, customerTicketMarkup(code, "open"));
    } else {
      await setSession(db, chatId, "menu", {});
      await sendMessage(env, chatId, "مسیر انتقال قبلی منقضی شده است. پیوند تازهٔ انتقال را از داخل رسم کاسبی باز کنید.", menuMarkup());
    }
    return;
  }
  if (attachment?.type === "document" && /\.almasxfer$/i.test(String(attachment.name || "")) && session.state !== "license_transfer_manifest") {
    await sendMessage(env, chatId, "پروندهٔ ‎.almasxfer‎ فقط از مسیر رسمی «انتقال مجوز به رایانه دیگر» پذیرفته می‌شود. این فایل در این پیام برای اپراتور ارسال یا به تیکت عادی پیوست نشد؛ از داخل رسم کاسبی مسیر رسمی انتقال را آغاز کنید.", menuMarkup());
    return;
  }
  if (attachment && session.state === "menu") {
    await sendMessage(env, chatId, "فایل به‌تنهایی دریافت یا برای اپراتور ارسال نشد؛ برای بررسی فایل، ابتدا «ثبت درخواست پشتیبانی» را انتخاب کنید تا فایل همراه تیکت مشخص دریافت شود. فایل ‎.almasxfer‎ فقط از مسیر رسمی انتقال مجوز پذیرفته می‌شود.", menuMarkup());
    return;
  }
  if (userText === "/myid") {
    await sendMessage(env, chatId, `شناسه کاربری بله شما: ${msg.from?.id ?? chatId}\nاین شناسه را برای ثبت در تنظیمات پشتیبانی شرکت به مسئول سامانه بدهید؛ توکن ربات را ارسال نکنید.`); return;
  }
  if (userText === "/delete_support_info") {
    await db.prepare("DELETE FROM customer_support_profiles WHERE bale_chat_id = ?").bind(chatId).run();
    await setSession(db, chatId, "menu", {});
    await sendMessage(env, chatId, "پروفایل اطلاعات رسم کاسبی از حساب پشتیبانی شما حذف شد. اطلاعاتی که قبلاً به درخواست‌های ثبت‌شده پیوست شده‌اند، برای حفظ سابقه همان درخواست در تاریخچه باقی می‌مانند.", menuMarkup());
    return;
  }
  if (userText === "🔗 اتصال مشخصات رسم کاسبی") {
    await setSession(db, chatId, "menu", {});
    await sendMessage(env, chatId, "برای اتصال اطلاعات، در رسم کاسبی گزینه «ارسال خودکار مشخصات به پشتیبانی» را بزنید. برنامه یک فرمان یک‌بارمصرف را در حافظهٔ کپی قرار می‌دهد. سپس همان فرمان را در همین گفت‌وگو جای‌گذاری و ارسال کنید. این فرمان فقط تا ۱۰ دقیقه معتبر است و شامل اطلاعات حسابداری، رمز یا کلید دستگاه نیست.", menuMarkup());
    return;
  }
  if (userText === "📚 راهنمای نرم‌افزار") {
    await setSession(db, chatId, "guide_categories", {});
    await sendMessage(env, chatId, "📚 بخش راهنمای رسم کاسبی\nموضوع موردنظر را انتخاب کنید.", [...rowsOf(content.categories.map(c => c.title), 2), ["🏠 منوی اصلی"]]); return;
  }
  if (userText === "❓ سؤال‌های پرتکرار") {
    await setSession(db, chatId, "faq_categories", {});
    await sendMessage(env, chatId, "❓ سؤال‌های پرتکرار\nدسته موردنظر را انتخاب کنید.", [...rowsOf(content.faq_categories.map(c => c.title), 2), ["🏠 منوی اصلی"]]); return;
  }
  if (userText === "📝 ثبت درخواست پشتیبانی") { await startTicketPrompt(env, db, chatId); return; }
  if (userText === "🔎 پیگیری درخواست") {
    await showCustomerTickets(env, db, chatId, 0); return;
  }
  if (userText === "⌨️ وارد کردن کد پیگیری") {
    await setSession(db, chatId, "awaiting_ticket_code", {});
    await sendMessage(env, chatId, "کد پیگیری درخواست را وارد کنید؛ نمونه: ALM-2026-1A2B3C4D", [["لغو", "🏠 منوی اصلی"]]); return;
  }
  if ((userText === "/cancel" || userText === "لغو پاسخ" || userText === "🏠 منوی اصلی" || userText === "لغو") && session.state === "customer_ticket_reply") {
    await setSession(db, chatId, "menu", {});
    await sendMessage(env, chatId, "ارسال پیام تکمیلی لغو شد.", menuMarkup()); return;
  }
  if (session.state === "customer_ticket_reply") {
    if (!userText && !attachment) {
      await sendMessage(env, chatId, "لطفاً متن پیام را بنویسید یا عکس/فایل موردنظر را ارسال کنید. برای انصراف، «لغو پاسخ» را بفرستید."); return;
    }
    const code = String(session.data?.ticket_code || "").toUpperCase();
    const ticket = await db.prepare("SELECT * FROM support_tickets WHERE ticket_code = ? AND bale_chat_id = ?").bind(code, chatId).first();
    if (!ticket) {
      await setSession(db, chatId, "menu", {});
      await sendMessage(env, chatId, "این درخواست در حساب شما پیدا نشد. از منوی پیگیری دوباره انتخاب کنید.", menuMarkup()); return;
    }
    if (ticket.status === "closed") {
      await setSession(db, chatId, "menu", {});
      await sendMessage(env, chatId, "این درخواست بسته شده است و پیام تازه‌ای به آن اضافه نمی‌شود. برای مشکل جدید یک درخواست تازه ثبت کنید.", menuMarkup()); return;
    }
    await appendCustomerMessage(env, db, msg, code, userText || msg.caption || "پیام/پیوست تکمیلی مشتری");
    await setSession(db, chatId, "menu", {});
    await sendMessage(env, chatId, `✅ پیام شما به درخواست ${code} اضافه شد و برای کارشناس ارسال شد.\n\n📨 ${CUSTOMER_SUPPORT_ACKNOWLEDGEMENT}`, customerTicketMarkup(code, "open")); return;
  }
  if (userText === "ℹ️ درباره الماس سرویس") {
    await sendMessage(env, chatId, "💎 گروه تجاری الماس؛ همراه هوشمند تجارت امروز\n\nرسم کاسبی؛ فراتر از حسابداری، همراه کسب‌وکار شما.\n\nابتدا راهنماها و سؤال‌های پرتکرار را بررسی کنید؛ اگر مشکل حل نشد، از همین ربات درخواست پشتیبانی ثبت کنید.", menuMarkup()); return;
  }
  if (userText === "لغو درخواست" || userText === "لغو") {
    await setSession(db, chatId, "menu", {}); await sendMessage(env, chatId, "عملیات فعلی لغو شد.", menuMarkup()); return;
  }

  if (session.state === "guide_categories") {
    const cat = content.categories.find(c => c.title === userText);
    if (!cat) { await sendMessage(env, chatId, "لطفاً یک دسته از دکمه‌ها انتخاب کنید."); return; }
    await setSession(db, chatId, "guide_articles", { categoryTitle: cat.title });
    await sendMessage(env, chatId, `📚 ${cat.title}\nموضوع آموزشی را انتخاب کنید.`, [...rowsOf(cat.articles.map(a => a.title), 2), ["🏠 منوی اصلی"]]); return;
  }
  if (session.state === "guide_articles") {
    const cat = content.categories.find(c => c.title === session.data.categoryTitle);
    const article = cat?.articles.find(a => a.title === userText);
    if (!article) { await sendMessage(env, chatId, "لطفاً یکی از موضوعات نمایش‌داده‌شده را انتخاب کنید."); return; }
    await setSession(db, chatId, "guide_viewing", { topic: article.title, categoryTitle: cat.title, articleId: article.id });
    const caution = `\n\nنسخه مرجع: ${article.reference_version || content.reference_version}\nاین راهنما بر اساس نسخه مرجع است؛ اگر نام یا ترتیب گزینه‌ها در نسخه شما متفاوت است، قبل از انجام عملیات مالی یا قطعی از پشتیبانی راهنمایی بگیرید.`;
    await sendLong(env, chatId, article.content + caution, [["✅ راهنما مفید بود", "📝 این مشکل حل نشد"], ["↩️ بازگشت به فهرست", "🏠 منوی اصلی"]]); return;
  }
  if (session.state === "guide_viewing") {
    if (userText === "✅ راهنما مفید بود") { await setSession(db, chatId, "menu", {}); await sendMessage(env, chatId, "خوشحالیم که راهنما مفید بود. 💎", menuMarkup()); return; }
    if (userText === "📝 این مشکل حل نشد") { await startTicketPrompt(env, db, chatId, session.data.topic); return; }
    if (userText === "↩️ بازگشت به فهرست") {
      const cat = content.categories.find(c => c.title === session.data.categoryTitle);
      if (cat) { await setSession(db, chatId, "guide_articles", { categoryTitle: cat.title }); await sendMessage(env, chatId, `📚 ${cat.title}\nموضوع آموزشی را انتخاب کنید.`, [...rowsOf(cat.articles.map(a => a.title), 2), ["🏠 منوی اصلی"]]); }
      else { await setSession(db, chatId, "guide_categories", {}); await sendMessage(env, chatId, "موضوع را انتخاب کنید.", [...rowsOf(content.categories.map(c => c.title), 2), ["🏠 منوی اصلی"]]); }
      return;
    }
  }
  if (session.state === "faq_categories") {
    const cat = content.faq_categories.find(c => c.title === userText);
    if (!cat) { await sendMessage(env, chatId, "لطفاً یک دسته سؤال انتخاب کنید."); return; }
    await setSession(db, chatId, "faq_questions", { categoryTitle: cat.title });
    await sendMessage(env, chatId, `❓ ${cat.title}\nسؤال را انتخاب کنید.`, [...rowsOf(cat.questions.map(q => q.q), 1), ["↩️ بازگشت به دسته‌ها", "🏠 منوی اصلی"]]); return;
  }
  if (session.state === "faq_questions") {
    if (userText === "↩️ بازگشت به دسته‌ها") {
      await setSession(db, chatId, "faq_categories", {}); await sendMessage(env, chatId, "دسته سؤال را انتخاب کنید.", [...rowsOf(content.faq_categories.map(c => c.title), 2), ["🏠 منوی اصلی"]]); return;
    }
    const cat = content.faq_categories.find(c => c.title === session.data.categoryTitle);
    const item = cat?.questions.find(q => q.q === userText);
    if (!item) { await sendMessage(env, chatId, "لطفاً سؤال را از دکمه‌های نمایش‌داده‌شده انتخاب کنید."); return; }
    await setSession(db, chatId, "faq_viewing", { topic: item.q, categoryTitle: cat.title, question: item.q });
    await sendLong(env, chatId, `❓ ${item.q}\n\n${item.a}`, [["✅ پاسخ مفید بود", "📝 هنوز مشکل دارم"], ["↩️ بازگشت به سؤال‌ها", "🏠 منوی اصلی"]]); return;
  }
  if (session.state === "faq_viewing") {
    if (userText === "✅ پاسخ مفید بود") { await setSession(db, chatId, "menu", {}); await sendMessage(env, chatId, "ممنون از بازخورد شما. 💎", menuMarkup()); return; }
    if (userText === "📝 هنوز مشکل دارم") { await startTicketPrompt(env, db, chatId, session.data.topic); return; }
    if (userText === "↩️ بازگشت به سؤال‌ها") {
      const cat = content.faq_categories.find(c => c.title === session.data.categoryTitle);
      if (cat) { await setSession(db, chatId, "faq_questions", { categoryTitle: cat.title }); await sendMessage(env, chatId, `❓ ${cat.title}\nسؤال را انتخاب کنید.`, [...rowsOf(cat.questions.map(q => q.q), 1), ["↩️ بازگشت به دسته‌ها", "🏠 منوی اصلی"]]); }
      return;
    }
  }
  if (session.state === "awaiting_ticket_topic") {
    const topic = userText || (attachment ? `پیوست (${attachment.type})` : "سایر موضوعات");
    await setSession(db, chatId, "awaiting_ticket_description", { topic: shortString(topic, 300) });
    await sendMessage(env, chatId, `موضوع انتخاب شد: ${topic}\n\nشرح مشکل را در پیام بعدی بنویسید. می‌توانید عکس یا فایل خطا را همراه پیام بفرستید.`, [["لغو درخواست", "🏠 منوی اصلی"]]); return;
  }
  if (session.state === "awaiting_ticket_description") {
    if (!userText && !attachment) { await sendMessage(env, chatId, "لطفاً شرح مشکل را بنویسید یا عکس/فایل خطا را ارسال کنید."); return; }
    await createTicket(env, db, msg, session.data.topic || "سایر موضوعات", userText || msg.caption || "پیام دارای پیوست است."); return;
  }
  if (session.state === "awaiting_ticket_metadata") {
    const code = session.data.ticket_code;
    if (userText === "رد کردن مشخصات") { await setSession(db, chatId, "ticket_followup", { ticket_code: code }); await sendMessage(env, chatId, `باشه؛ پرونده ${code} ثبت شد. برای افزودن توضیح یا فایل، همین‌جا پیام بفرستید.`, menuMarkup()); return; }
    if (userText && !attachment) {
      const meta = metadataFromText(safeSupportText(userText));
      const any = Object.values(meta).some(Boolean);
      await db.prepare(`UPDATE support_tickets SET company_name=COALESCE(?, company_name), application_user_name=COALESCE(?, application_user_name), application_username=COALESCE(?, application_username), software_version=COALESCE(?, software_version), license_type=COALESCE(?, license_type), license_status=COALESCE(?, license_status), license_expiry=COALESCE(?, license_expiry), license_days_remaining=COALESCE(?, license_days_remaining), metadata_note=CASE WHEN ? != '' THEN ? ELSE metadata_note END, updated_at=? WHERE ticket_code=?`)
        .bind(meta.company_name, meta.application_user_name, meta.application_username, meta.software_version, meta.license_type, meta.license_status, meta.license_expiry, meta.license_days_remaining, any ? "" : userText, any ? "" : userText, new Date().toISOString(), code).run();
      await addTicketMessage(db, code, "customer", msg.from?.id ?? chatId, any ? "اطلاعات تکمیلی مجوز/نرم‌افزار ثبت شد." : `یادداشت اطلاعاتی مشتری: ${safeSupportText(userText)}`);
      await notifyStaff(env, db, code, null);
      await setSession(db, chatId, "ticket_followup", { ticket_code: code });
      await sendMessage(env, chatId, `اطلاعات تکمیلی به پرونده ${code} اضافه شد.\n\n📨 ${CUSTOMER_SUPPORT_ACKNOWLEDGEMENT}`, menuMarkup()); return;
    }
    await setSession(db, chatId, "ticket_followup", { ticket_code: code });
  }
  if (session.state === "awaiting_ticket_code") {
    const code = userText.toUpperCase().replace(/\s+/g, "");
    await showTicketStatus(env, db, chatId, code); return;
  }
  if (session.state === "ticket_followup" && session.data.ticket_code && (userText || attachment)) {
    const existingTicket = await db.prepare("SELECT status FROM support_tickets WHERE ticket_code = ? AND bale_chat_id = ?").bind(session.data.ticket_code, chatId).first();
    if (!existingTicket) { await setSession(db, chatId, "menu", {}); await sendMessage(env, chatId, "پرونده موردنظر پیدا نشد. از منوی اصلی یک درخواست جدید ثبت کنید.", menuMarkup()); return; }
    if (existingTicket.status === "closed") { await setSession(db, chatId, "menu", {}); await sendMessage(env, chatId, `درخواست ${session.data.ticket_code} بسته شده است. اگر مشکل ادامه دارد، یک درخواست جدید ثبت کنید.`, menuMarkup()); return; }
    await appendCustomerMessage(env, db, msg, session.data.ticket_code, userText || msg.caption || "پیام/پیوست جدید مشتری");
    await sendMessage(env, chatId, `✅ پیام شما به درخواست ${session.data.ticket_code} اضافه شد و برای کارشناس ارسال شد.\n\n📨 ${CUSTOMER_SUPPORT_ACKNOWLEDGEMENT}`, menuMarkup()); return;
  }
  if (MAIN_ACTIONS.has(userText)) { await sendMessage(env, chatId, menuText(), menuMarkup()); return; }
  await sendMessage(env, chatId, "برای ادامه یکی از گزینه‌های منوی اصلی را انتخاب کنید یا /start را بفرستید.", menuMarkup());
}
async function answerStaffCallback(env, query, text = "", showAlert = false) {
  const callbackId = String(query?.id || "");
  // Bale documents that callback IDs beginning with "1" belong to older clients
  // that do not support answerCallbackQuery. The action still works; feedback is sent as a message.
  if (!callbackId || callbackId.startsWith("1")) return;
  try {
    await baleCall(env, "answerCallbackQuery", {
      callback_query_id: callbackId,
      ...(text ? { text: shortString(text, 200) } : {}),
      ...(showAlert ? { show_alert: true } : {})
    });
  } catch (err) {
    console.warn("Callback acknowledgement unavailable", String(err && err.message || "error"));
  }
}
async function handleStaffCallback(env, db, query) {
  const fromId = String(query?.from?.id ?? "");
  const message = query?.message || {};
  const chatId = String(message.chat?.id ?? "");
  const staffIds = getStaffIds(env);
  if (!staffIds.includes(fromId) || !chatId || message.chat?.type !== "private" || chatId !== fromId) {
    await answerStaffCallback(env, query, "این دکمه فقط برای کارشناس مجاز است.", true);
    return;
  }

  const match = String(query?.data || "").match(/^almas:(reply|details|close):(ALM-[A-Z0-9-]+)$/i);
  if (!match) {
    await answerStaffCallback(env, query, "دکمه معتبر نیست. پیام جدید درخواست را بررسی کنید.", true);
    return;
  }
  const action = match[1].toLowerCase();
  const code = match[2].toUpperCase();
  const ticket = await db.prepare("SELECT * FROM support_tickets WHERE ticket_code = ?").bind(code).first();
  if (!ticket) {
    await answerStaffCallback(env, query, "این درخواست پیدا نشد یا در دسترس نیست.", true);
    return;
  }

  if (action === "reply") {
    if (ticket.status === "closed") {
      await answerStaffCallback(env, query, "این درخواست قبلاً بسته شده است. ابتدا درخواست را دوباره باز کنید یا درخواست تازه بسازید.", true);
      return;
    }
    await answerStaffCallback(env, query, "آماده پاسخ‌گویی هستید.");
    await setSession(db, chatId, "staff_reply", { ticket_code: code });
    await sendMessage(env, chatId, `💬 پاسخ برای درخواست ${code} آماده است.\nمتن، عکس یا فایل را در پیام بعدی بفرستید.\nبرای لغو، /cancel را ارسال کنید.`, [["/cancel"]]);
    return;
  }

  if (action === "details") {
    await answerStaffCallback(env, query, "جزئیات درخواست ارسال شد.");
    const msgs = await db.prepare("SELECT sender_type, message_text, attachment_type, attachment_name, created_at FROM ticket_messages WHERE ticket_code = ? ORDER BY id DESC LIMIT 10").bind(code).all();
    const details = `${supportSummary(ticket)}\n\nآخرین مکاتبات:\n` + (msgs.results || []).reverse().map(m => `[${m.sender_type} · ${m.created_at}] ${m.message_text || ""}${m.attachment_type ? ` (پیوست ${m.attachment_name || m.attachment_type})` : ""}`).join("\n\n");
    await sendLong(env, chatId, details, staffTicketMarkup(ticket.ticket_code, ticket.status));
    return;
  }

  if (action === "close") {
    if (ticket.status === "closed") {
      await answerStaffCallback(env, query, "این درخواست قبلاً بسته شده است.");
      return;
    }
    const now = new Date().toISOString();
    await db.prepare("UPDATE support_tickets SET status = 'closed', updated_at = ? WHERE ticket_code = ?").bind(now, code).run();
    await answerStaffCallback(env, query, "درخواست بسته شد.");
    await sendMessage(env, ticket.bale_chat_id, `درخواست ${code} توسط پشتیبانی بسته شد. اگر مشکل ادامه دارد، از منوی اصلی درخواست جدید ثبت کنید.`, [["🏠 منوی اصلی"]]);
    await sendMessage(env, chatId, `✅ درخواست ${code} بسته شد.`, [["/tickets", "🏠 منوی اصلی"]]);
    if (message.message_id != null) {
      try {
        await baleCall(env, "editMessageReplyMarkup", { chat_id: chatId, message_id: message.message_id, reply_markup: { inline_keyboard: [] } });
      } catch (_) { /* Removing old buttons is optional; repeated clicks are safely rejected above. */ }
    }
  }
}
async function handleCustomerCallback(env, db, query) {
  const fromId = String(query?.from?.id ?? "");
  const message = query?.message || {};
  const chatId = String(message.chat?.id ?? "");
  if (!fromId || !chatId || message.chat?.type !== "private" || fromId !== chatId) {
    await answerStaffCallback(env, query, "این دکمه فقط در گفت‌وگوی خصوصی صاحب حساب قابل استفاده است.", true);
    return;
  }

  const data = String(query?.data || "");
  const metaAttach = data.match(/^almas:customer:attachmeta:(ALM-[A-Z0-9-]+|future)$/i);
  if (metaAttach) {
    if (metaAttach[1].toLowerCase() === "future") {
      const independentMessage = {
        chat: { id: chatId, type: "private" },
        from: { id: fromId, username: query.from?.username || "", first_name: query.from?.first_name || "" },
        text: ""
      };
      await createTicket(
        env, db, independentMessage, "مشخصات نرم‌افزار مشتری",
        "مشتری مشخص کرده است که اطلاعات به هیچ‌یک از تیکت‌های باز موجود متصل نشود. تیکت مستقل برای مشاهده و پیگیری اپراتور ساخته شد؛ مشخصات با تأیید صریح ذخیره می‌ماند و تا ۳۰ روز به درخواست‌های جدید نیز پیوست می‌شود. شرح خطا یا درخواست فنی جداگانه‌ای در اتصال مشخصات ارائه نشده است."
      );
      await answerStaffCallback(env, query, "تیکت مستقل مشخصات ساخته شد.");
      return;
    }
    const code = metaAttach[1].toUpperCase();
    const profile = await loadSupportProfile(db, chatId);
    const ticket = await db.prepare("SELECT * FROM support_tickets WHERE ticket_code = ? AND bale_chat_id = ? AND status != 'closed'")
      .bind(code, chatId).first();
    if (!profile || !ticket) {
      await answerStaffCallback(env, query, "درخواست یا اطلاعات ذخیره‌شده پیدا نشد.", true); return;
    }
    const ok = await applySupportProfileToTicket(db, chatId, code, profile);
    if (!ok) { await answerStaffCallback(env, query, "این درخواست قابل به‌روزرسانی نیست.", true); return; }
    await addTicketMessage(db, code, "system", fromId, "اطلاعات نسخه و مجوز رسم کاسبی با تأیید مشتری به پرونده پیوست شد.");
    await setSession(db, chatId, "ticket_followup", { ticket_code: code });
    await answerStaffCallback(env, query, "اطلاعات به پرونده پیوست شد.");
    await notifyStaff(env, db, code, null);
    await sendMessage(env, chatId, `✅ اطلاعات رسم کاسبی به درخواست ${code} پیوست شد.\n\n📨 ${CUSTOMER_SUPPORT_ACKNOWLEDGEMENT}`, menuMarkup());
    return;
  }
  const listMatch = data.match(/^almas:customerlist:(\d+|menu)$/i);
  if (listMatch) {
    if (listMatch[1].toLowerCase() === "menu") {
      await answerStaffCallback(env, query, "بازگشت به منوی اصلی");
      await setSession(db, chatId, "menu", {});
      await sendMessage(env, chatId, menuText(), menuMarkup());
      return;
    }
    const offset = Number(listMatch[1]);
    if (!Number.isSafeInteger(offset) || offset < 0 || offset > 10000 || offset % CUSTOMER_TICKET_PAGE_SIZE !== 0) {
      await answerStaffCallback(env, query, "صفحه درخواست معتبر نیست.", true); return;
    }
    await answerStaffCallback(env, query, "در حال نمایش درخواست‌های شما...");
    await showCustomerTickets(env, db, chatId, offset);
    return;
  }

  const match = data.match(/^almas:customer:(reply|details|close|closeyes|closecancel):(ALM-[A-Z0-9-]+)$/i);
  if (!match) {
    await answerStaffCallback(env, query, "دکمه معتبر نیست. از منوی پیگیری دوباره وارد شوید.", true); return;
  }
  const action = match[1].toLowerCase();
  const code = match[2].toUpperCase();
  const ticket = await db.prepare("SELECT * FROM support_tickets WHERE ticket_code = ? AND bale_chat_id = ?")
    .bind(code, chatId).first();
  if (!ticket) {
    await answerStaffCallback(env, query, "این درخواست در حساب بله شما پیدا نشد.", true); return;
  }

  if (action === "details") {
    const rows = await db.prepare("SELECT sender_type, message_text, attachment_type, attachment_name, created_at FROM ticket_messages WHERE ticket_code = ? ORDER BY id DESC LIMIT 10").bind(code).all();
    await answerStaffCallback(env, query, "جزئیات درخواست ارسال شد.");
    await sendLong(env, chatId, customerTicketDetailsText(ticket, rows.results || []), customerTicketMarkup(code, ticket.status));
    return;
  }

  if (action === "reply") {
    if (ticket.status === "closed") {
      await answerStaffCallback(env, query, "این درخواست بسته شده است؛ امکان ارسال پیام تازه وجود ندارد.", true); return;
    }
    await setSession(db, chatId, "customer_ticket_reply", { ticket_code: code });
    await answerStaffCallback(env, query, "آماده دریافت پیام شما هستیم.");
    await sendMessage(env, chatId, `💬 پیام تکمیلی برای درخواست ${code}\nمتن، عکس یا فایل را در پیام بعدی بفرستید.\nبرای انصراف، «لغو پاسخ» را ارسال کنید.`, [["لغو پاسخ", "🏠 منوی اصلی"]]);
    return;
  }

  if (action === "close") {
    if (ticket.status === "closed") {
      await answerStaffCallback(env, query, "این درخواست قبلاً بسته شده است."); return;
    }
    await answerStaffCallback(env, query, "برای بستن درخواست، تأیید کنید.");
    await sendMessage(env, chatId, `آیا مطمئن هستید درخواست ${code} بسته شود؟\nپس از بستن، امکان ارسال پیام تکمیلی در همین پرونده وجود ندارد.`, {
      inline_keyboard: [[
        { text: "بله، درخواست بسته شود", callback_data: `almas:customer:closeyes:${code}`, style: "danger" },
        { text: "انصراف", callback_data: `almas:customer:closecancel:${code}` }
      ]]
    });
    return;
  }

  if (action === "closecancel") {
    await answerStaffCallback(env, query, "بستن درخواست لغو شد.");
    await sendMessage(env, chatId, `درخواست ${code} همچنان باز می‌ماند.`, customerTicketMarkup(code, ticket.status));
    return;
  }

  if (action === "closeyes") {
    if (ticket.status === "closed") {
      await answerStaffCallback(env, query, "این درخواست قبلاً بسته شده است."); return;
    }
    const now = new Date().toISOString();
    await db.prepare("UPDATE support_tickets SET status = 'closed', updated_at = ? WHERE ticket_code = ? AND bale_chat_id = ? AND status != 'closed'")
      .bind(now, code, chatId).run();
    await addTicketMessage(db, code, "system", fromId, "مشتری درخواست را بست.");
    await answerStaffCallback(env, query, "درخواست شما بسته شد.");
    await sendMessage(env, chatId, `✅ درخواست ${code} بسته شد. از همراهی شما سپاسگزاریم. اگر مشکل تازه‌ای داشتید، درخواست جدید ثبت کنید.`, customerTicketMarkup(code, "closed"));
    await notifyStaff(env, db, code, null);
    if (message.message_id != null) {
      try { await baleCall(env, "editMessageReplyMarkup", { chat_id: chatId, message_id: message.message_id, reply_markup: { inline_keyboard: [] } }); } catch (_) { /* Optional cleanup only. */ }
    }
  }
}

async function processUpdate(env, requestUrl, update) {
  if (update?.callback_query) {
    const callbackData = String(update.callback_query.data || "");
    if (callbackData.startsWith("almas:customer")) await handleCustomerCallback(env, env.ALMAS_DB, update.callback_query);
    else await handleStaffCallback(env, env.ALMAS_DB, update.callback_query);
    return;
  }
  if (!update || !update.message) return;
  const msg = update.message;
  if (!msg.chat || msg.chat.type !== "private") return;
  const chatId = String(msg.chat.id);
  const session = await getSession(env.ALMAS_DB, chatId);
  const fromId = String(msg.from?.id ?? chatId);
  const staffIds = getStaffIds(env);
  const text = String(msg.text || msg.caption || "").trim();
  const licenseTransferStart = text.match(/^\/start(?:@\w+)?\s+lt_([a-f0-9]{32})$/i);
  if (licenseTransferStart) {
    await startLicenseTransferIntake(env, env.ALMAS_DB, msg, licenseTransferStart[1].toLowerCase());
    return;
  }
  // A deep link works for first-time chats. In an already-started Bale chat,
  // the app may simply display the normal keyboard and omit the start payload.
  // Accept the copied /connect command (or the bare one-time code) as a safe fallback.
  const supportCode = text.match(/^(?:\/(?:start|connect)(?:@\w+)?\s+)?ac_([a-f0-9]{32})$/i);
  if (supportCode) {
    await consumeSupportContextStart(env, env.ALMAS_DB, msg, supportCode[1].toLowerCase());
    return;
  }
  if (staffIds.includes(fromId)) {
    // A worker's explicit start displays the private staff command guide, not the customer menu.
    if (text === "/start" || text === "/staff") {
      await setSession(env.ALMAS_DB, chatId, "menu", {});
      await sendMessage(env, chatId, "🔐 منوی کارشناس الماس سرویس\n/tickets — نمایش درخواست‌ها همراه دکمه‌های پاسخ، جزئیات و بستن\n/myid — نمایش شناسه کاربری\n\nبرای هر درخواست، دکمه‌های زیر همان پیام را انتخاب کنید. دستورهای /ticket، /reply و /close نیز برای استفاده دستی همچنان فعال هستند.", [["/tickets"]]);
      return;
    }
    await handleStaffMessage(env, env.ALMAS_DB, msg, session); return;
  }
  await handleCustomerMessage(env, env.ALMAS_DB, requestUrl, msg, session);
}
async function purgeExpiredSupportData(db, now = new Date().toISOString()) {
  await db.prepare("DELETE FROM customer_support_profiles WHERE expires_at <= ?").bind(now).run();
  await db.prepare("DELETE FROM pending_support_contexts WHERE expires_at <= ? OR (consumed_at IS NOT NULL AND consumed_at < ?)")
    .bind(now, new Date(Date.parse(now) - 24 * 60 * 60 * 1000).toISOString()).run();
}
async function createSupportContextLink(request, env) {
  if (request.headers.get("content-type") && !request.headers.get("content-type").toLowerCase().includes("application/json")) {
    return jsonResponse({ ok: false, error: "content_type_must_be_json" }, 415);
  }
  const declaredLength = Number(request.headers.get("content-length") || 0);
  if (declaredLength > 10000) return jsonResponse({ ok: false, error: "payload_too_large" }, 413);
  let body;
  try {
    const raw = await request.text();
    if (raw.length > 10000) return jsonResponse({ ok: false, error: "payload_too_large" }, 413);
    body = JSON.parse(raw || "{}");
  } catch (_) { return jsonResponse({ ok: false, error: "invalid_json" }, 400); }
  const context = normalizeSupportContext(body);
  if (!context) return jsonResponse({ ok: false, error: "invalid_or_unapproved_support_context" }, 400);

  const now = new Date();
  const nowText = now.toISOString();
  const ip = request.headers.get("CF-Connecting-IP") || "unknown";
  const ipHash = await sha256Hex(ip);
  const since = new Date(now.getTime() - 10 * 60 * 1000).toISOString();
  await purgeExpiredSupportData(env.ALMAS_DB, nowText);
  const rate = await env.ALMAS_DB.prepare("SELECT COUNT(*) AS n FROM pending_support_contexts WHERE requester_hash = ? AND created_at >= ?")
    .bind(ipHash, since).first();
  if (Number(rate?.n || 0) >= 10) return jsonResponse({ ok: false, error: "rate_limited_try_later" }, 429);

  const random = new Uint8Array(16);
  crypto.getRandomValues(random);
  const token = Array.from(random).map(x => x.toString(16).padStart(2, "0")).join("");
  const tokenHash = await sha256Hex(token);
  const expires = new Date(now.getTime() + 10 * 60 * 1000).toISOString();
  await env.ALMAS_DB.prepare(`INSERT INTO pending_support_contexts(code_hash, payload_json, requester_hash, created_at, expires_at, consumed_at)
    VALUES(?, ?, ?, ?, ?, NULL)`)
    .bind(tokenHash, JSON.stringify(context), ipHash, nowText, expires).run();
  return jsonResponse({ ok: true, start_url: `https://ble.ir/almas_servicebot?start=ac_${token}`, expires_in_seconds: 600 });
}

async function apiHandler(request, env) {
  const url = new URL(request.url);
  if (url.pathname === "/api/support/context-link" && request.method === "POST") {
    return createSupportContextLink(request, env);
  }
  if (url.pathname === "/api/health" && request.method === "GET") {
    let dbOk = false, tickets = null;
    try { const row = await env.ALMAS_DB.prepare("SELECT COUNT(*) AS n FROM support_tickets").first(); dbOk = true; tickets = row?.n ?? 0; } catch (_) { dbOk = false; }
    let guideCount = null, faqCount = null;
    try {
      const content = await loadContent(env, request.url);
      guideCount = content.categories.reduce((n, c) => n + c.articles.length, 0);
      faqCount = content.faq_categories.reduce((n, c) => n + c.questions.length, 0);
    } catch (_) {}
    return jsonResponse({ ok: dbOk, service: "ALMAS Service", mode: "cloudflare-worker", tokenConfigured: Boolean(env.BALE_BOT_TOKEN), webhookSecretConfigured: Boolean(env.WEBHOOK_PATH_SECRET), staffConfigured: getStaffIds(env).length > 0, database: dbOk ? "ok" : "unavailable", storedTickets: tickets, guideCount, faqCount, time: new Date().toISOString() }, dbOk ? 200 : 503);
  }
  if (url.pathname === "/api/admin/register-webhook" && request.method === "POST") {
    const auth = request.headers.get("authorization") || "";
    if (!env.SETUP_SECRET || !constantTimeEqual(auth, `Bearer ${env.SETUP_SECRET}`)) return jsonResponse({ ok: false, error: "unauthorized" }, 401);
    if (!env.BALE_BOT_TOKEN || !env.WEBHOOK_PATH_SECRET) return jsonResponse({ ok: false, error: "missing_required_secrets", required: ["BALE_BOT_TOKEN", "WEBHOOK_PATH_SECRET"] }, 503);
    const base = String(env.APP_BASE_URL || url.origin).replace(/\/$/, "");
    const hook = `${base}/api/bale/webhook/${encodeURIComponent(env.WEBHOOK_PATH_SECRET)}`;
    try {
      const result = await baleCall(env, "setWebhook", { url: hook });
      return jsonResponse({ ok: true, message: "Webhook registered", webhookUrlConfigured: true, result: result ?? true });
    } catch (err) { return jsonResponse({ ok: false, error: String(err && err.message || "Bale webhook registration failed") }, 502); }
  }
  if (url.pathname === "/api/admin/delete-webhook" && request.method === "POST") {
    const auth = request.headers.get("authorization") || "";
    if (!env.SETUP_SECRET || !constantTimeEqual(auth, `Bearer ${env.SETUP_SECRET}`)) return jsonResponse({ ok: false, error: "unauthorized" }, 401);
    try { const result = await baleCall(env, "deleteWebhook", {}); return jsonResponse({ ok: true, message: "Webhook deleted; local polling can be restored", result: result ?? true }); }
    catch (err) { return jsonResponse({ ok: false, error: String(err && err.message || "Bale webhook removal failed") }, 502); }
  }
  if (url.pathname.startsWith("/api/bale/webhook/") && request.method === "POST") {
    const incomingSecret = decodeURIComponent(url.pathname.slice("/api/bale/webhook/".length));
    if (!env.WEBHOOK_PATH_SECRET || !constantTimeEqual(incomingSecret, env.WEBHOOK_PATH_SECRET)) return jsonResponse({ ok: false, error: "not_found" }, 404);
    let update;
    try { update = await request.json(); } catch (_) { return jsonResponse({ ok: false, error: "invalid_json" }, 400); }
    const updateId = update && update.update_id != null ? String(update.update_id) : null;
    if (updateId) {
      const existing = await env.ALMAS_DB.prepare("SELECT update_id FROM processed_updates WHERE update_id = ?").bind(updateId).first();
      if (existing) return jsonResponse({ ok: true, duplicate: true });
      await env.ALMAS_DB.prepare("INSERT OR IGNORE INTO processed_updates(update_id, status, created_at) VALUES(?, 'processing', ?)").bind(updateId, new Date().toISOString()).run();
    }
    try {
      await processUpdate(env, request.url, update);
      if (updateId) await env.ALMAS_DB.prepare("UPDATE processed_updates SET status='done' WHERE update_id = ?").bind(updateId).run();
      return jsonResponse({ ok: true });
    } catch (err) {
      if (updateId) await env.ALMAS_DB.prepare("DELETE FROM processed_updates WHERE update_id = ? AND status='processing'").bind(updateId).run().catch(() => {});
      console.error("Bale update handling failed", updateId || "no-update-id", String(err && err.message || "error"));
      return jsonResponse({ ok: false, error: "update_processing_failed" }, 500);
    }
  }
  return jsonResponse({ ok: false, error: "not_found" }, 404);
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (url.pathname.startsWith("/v1/")) return handleOtpGatewayRequest(request, env);
    if (url.pathname.startsWith("/api/")) return apiHandler(request, env);
    return env.ASSETS.fetch(request);
  },
  async scheduled(controller, env, ctx) {
    ctx.waitUntil(purgeExpiredSupportData(env.ALMAS_DB));
    ctx.waitUntil(purgeExpiredOtpChallenges(env.ALMAS_DB).catch(() => {}));
  }
};
