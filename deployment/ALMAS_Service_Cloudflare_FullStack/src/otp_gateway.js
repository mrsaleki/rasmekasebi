// Server-side OTP gateway for Rasme Kasebi. All Safir credentials stay in Worker Secrets.
// This module never returns the OTP or the Safir credential to the desktop client.
const PRODUCT_ID = "rasme_kasebi";
const PUBLIC_KEY = {
  key_id: '6f7948ca72734ff5829b6f0067114fb5',
  modulus_hex: 'a1949334ab4560a664a2c3cec3d8fa6716a28f9ecb770c80a3874a948289361472c05bd3cb12366fc69c5f81c4be2e21c3e8bfd1ef5bac6e0f37e56d3bd65e3c48d68346a9d46a6d25ba6724a7029d4707d6cbdb37f5899a1103874bad20b8edadfb833ae542ac56d6404b3072cd1ae7ebe39b8985416c21d73c0926c4f1f4c81645110aaf631a31ef59be02f43c71083ce8e1e63bcc46b4fc41e7c1d5db4b5fc53dafb896b4518c773a705cbb21457dc822f285abf78b4a0cc4c4e7e9ecfcf7584120c1bf856533b3c731e74bd81f53a45dbfe0ac08be13f003e350d5edf8311949820dfa86b5e60f716dab682045c9cb815b202cb35f604ce4a864dde9bdfee2e690e4e3c3b47a1d70fff1a0f2860ec13f2e7e2b52a171f7be2ccb080fc9a32afd1971c53cb1fc37278feaafedd3f6a58aa07fe9a2b40aa0d0b0cfc9e5b4f31cf9567fa51b783fe6f252fa58fb6fe89bb918780bfaa9368102c5d6ffff7242b5cef83d3e5a172a944204299638fc56c2840a8f76a6aa42b785837741c51477',
  exponent: 65537,
};
const SAFIR_URL = "https://safir.bale.ai/api/v3/send_message";
const SAFIR_BOT_ID = 1017381874;
const OTP_TTL_SECONDS = 300;
const MAX_OTP_ATTEMPTS = 5;
const encoder = new TextEncoder();
const response = (data, status = 200) => new Response(JSON.stringify(data), {
  status,
  headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", "x-content-type-options": "nosniff" },
});
function b64urlBytes(text) {
  if (!/^[A-Za-z0-9_-]+$/.test(String(text || ""))) throw new Error("bad base64url");
  const b64 = String(text).replace(/-/g, "+").replace(/_/g, "/") + "=".repeat((4 - String(text).length % 4) % 4);
  const raw = atob(b64); const out = new Uint8Array(raw.length);
  for (let i=0;i<raw.length;i++) out[i] = raw.charCodeAt(i);
  return out;
}
function hexBytes(hex) {
  if (!/^(?:[0-9a-f]{2})+$/i.test(hex)) throw new Error("bad hex");
  const out = new Uint8Array(hex.length / 2);
  for (let i=0;i<out.length;i++) out[i] = parseInt(hex.slice(i*2,i*2+2),16);
  return out;
}
function bytesB64url(bytes) {
  let raw = ""; for (const b of bytes) raw += String.fromCharCode(b);
  return btoa(raw).replace(/=+$/g, "").replace(/\+/g, "-").replace(/\//g, "_");
}
function stableJson(value) {
  if (value === null || typeof value === "string" || typeof value === "boolean") return JSON.stringify(value);
  if (typeof value === "number") { if (!Number.isFinite(value)) throw new Error("nonfinite number"); return JSON.stringify(value); }
  if (Array.isArray(value)) return "[" + value.map(stableJson).join(",") + "]";
  if (typeof value === "object") return "{" + Object.keys(value).sort().map(k => JSON.stringify(k) + ":" + stableJson(value[k])).join(",") + "}";
  throw new Error("unsupported JSON value");
}
function parseTime(value) {
  if (typeof value !== "string" || !value.trim() || !/(Z|[+-]\d{2}:?\d{2})$/i.test(value)) throw new Error("bad timestamp");
  const time = Date.parse(value);
  if (!Number.isFinite(time)) throw new Error("bad timestamp");
  return time;
}
const keyCache = new Map();
async function getVerifyKey(prefix, keyConfig) {
  const alg = prefix === "ALMAS1" ? "RSA-PSS" : "RSASSA-PKCS1-v1_5";
  const cacheKey = alg + ":" + keyConfig.key_id + ":" + keyConfig.modulus_hex;
  if (keyCache.has(cacheKey)) return keyCache.get(cacheKey);
  const promise = crypto.subtle.importKey("jwk", {
    kty: "RSA", n: bytesB64url(hexBytes(keyConfig.modulus_hex)), e: "AQAB", ext: true, key_ops: ["verify"],
  }, { name: alg, hash: "SHA-256" }, false, ["verify"]);
  keyCache.set(cacheKey, promise);
  return promise;
}
function b64urlText(bytes) { return new TextDecoder("utf-8", { fatal: true }).decode(bytes); }
export async function verifyLicenseTokens(tokens, nowMs = Date.now(), keyConfig = PUBLIC_KEY) {
  if (!Array.isArray(tokens) || tokens.length < 1 || tokens.length > 8) throw new Error("license_invalid");
  const payloads = [];
  for (const tokenValue of tokens) {
    const token = String(tokenValue || "").trim();
    if (!token || token.length > 25000) throw new Error("license_invalid");
    const parts = token.split(".");
    if (parts.length !== 3 || !["ALMAS-LICENSE-1", "ALMAS1"].includes(parts[0])) throw new Error("license_invalid");
    const prefix = parts[0];
    const raw = b64urlBytes(parts[1]);
    const sig = b64urlBytes(parts[2]);
    if (raw.length > 16384) throw new Error("license_invalid");
    const text = b64urlText(raw);
    const payload = JSON.parse(text);
    if (!payload || Array.isArray(payload) || typeof payload !== "object" || stableJson(payload) !== text) throw new Error("license_invalid");
    if (payload.key_id && payload.key_id !== keyConfig.key_id) throw new Error("license_invalid");
    const key = await getVerifyKey(prefix, keyConfig);
    const algorithm = prefix === "ALMAS1" ? { name: "RSA-PSS", saltLength: 32 } : { name: "RSASSA-PKCS1-v1_5" };
    if (!(await crypto.subtle.verify(algorithm, key, sig, raw))) throw new Error("license_invalid");
    const required = ["schema_version", "product_id", "license_id", "organization_id", "device_id", "license_type", "issued_at", "not_before", "expires_at", "modules", "base_license_id"];
    if (required.some(k => !(k in payload)) || payload.schema_version !== 1 || payload.product_id !== PRODUCT_ID) throw new Error("license_invalid");
    if (!["perpetual", "subscription", "trial", "addon"].includes(payload.license_type)) throw new Error("license_invalid");
    if (![payload.license_id, payload.organization_id, payload.device_id].every(v => typeof v === "string" && v.trim().length > 0)) throw new Error("license_invalid");
    if (!Array.isArray(payload.modules) || !payload.modules.length || payload.modules.some(v => typeof v !== "string") || new Set(payload.modules).size !== payload.modules.length) throw new Error("license_invalid");
    const issued = parseTime(payload.issued_at), notBefore = parseTime(payload.not_before);
    if (notBefore < issued || nowMs < notBefore) throw new Error("license_invalid");
    if (payload.license_type === "perpetual" && payload.expires_at !== null) throw new Error("license_invalid");
    if (["trial", "subscription"].includes(payload.license_type) && payload.expires_at === null) throw new Error("license_invalid");
    let expires = null;
    if (payload.expires_at !== null) { expires = parseTime(payload.expires_at); if (expires <= notBefore || nowMs >= expires) throw new Error("license_invalid"); }
    if (payload.license_type === "addon" && (typeof payload.base_license_id !== "string" || !payload.base_license_id.trim())) throw new Error("license_invalid");
    if (payload.license_type !== "addon" && payload.base_license_id !== null) throw new Error("license_invalid");
    payloads.push(payload);
  }
  const bases = payloads.filter(p => p.license_type !== "addon");
  const addons = payloads.filter(p => p.license_type === "addon");
  if (bases.length !== 1) throw new Error("license_invalid");
  const base = bases[0];
  if (payloads.some(p => p.organization_id !== base.organization_id || p.device_id !== base.device_id || p.product_id !== base.product_id)) throw new Error("license_invalid");
  const baseExpires = base.expires_at === null ? null : parseTime(base.expires_at);
  const granted = new Set(base.modules);
  for (const addon of addons) {
    if (addon.base_license_id !== base.license_id) throw new Error("license_invalid");
    if (baseExpires !== null && (addon.expires_at === null || parseTime(addon.expires_at) > baseExpires)) throw new Error("license_invalid");
    for (const moduleName of addon.modules) granted.add(moduleName);
  }
  if (!granted.has("identity_verification")) throw new Error("license_invalid");
  return { organization_id: base.organization_id, device_id: base.device_id, license_id: base.license_id,
    license_hash: await sha256Hex(payloads.map(p => p.license_id).sort().join("|")), modules: [...granted] };
}
async function sha256Hex(value) {
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", encoder.encode(String(value))));
  return Array.from(digest, b => b.toString(16).padStart(2, "0")).join("");
}
async function hmacHex(secret, value) {
  const key = await crypto.subtle.importKey("raw", encoder.encode(String(secret)), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = new Uint8Array(await crypto.subtle.sign("HMAC", key, encoder.encode(String(value))));
  return Array.from(sig, b => b.toString(16).padStart(2, "0")).join("");
}
function safeEqual(a, b) {
  a = String(a || ""); b = String(b || ""); if (a.length !== b.length) return false;
  let diff = 0; for (let i=0;i<a.length;i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i); return diff === 0;
}
function digitsAscii(value) {
  const fa = "۰۱۲۳۴۵۶۷۸۹", ar = "٠١٢٣٤٥٦٧٨٩";
  return String(value || "").replace(/[۰-۹٠-٩]/g, c => { const i = fa.indexOf(c); return String(i >= 0 ? i : ar.indexOf(c)); });
}
function digitsPersian(value) { return String(value).replace(/[0-9]/g, c => "۰۱۲۳۴۵۶۷۸۹"[Number(c)]); }
function normalizePhone(value) {
  let digits = digitsAscii(value).replace(/\D/g, "");
  if (digits.startsWith("0098")) digits = digits.slice(4);
  else if (digits.startsWith("98") && digits.length === 12) digits = digits.slice(2);
  else if (digits.startsWith("0") && digits.length === 11) digits = digits.slice(1);
  return digits.length === 10 && digits.startsWith("9") ? "98" + digits : "";
}
async function readJson(request) {
  const type = request.headers.get("content-type") || "";
  if (type && !type.toLowerCase().includes("application/json")) return { error: "content_type_must_be_json", status: 415 };
  const size = Number(request.headers.get("content-length") || 0);
  if (size > 16000) return { error: "payload_too_large", status: 413 };
  try { const text = await request.text(); if (text.length > 16000) return { error: "payload_too_large", status: 413 }; return { body: JSON.parse(text || "{}") }; }
  catch (_) { return { error: "invalid_json", status: 400 }; }
}
async function validateRequest(body, env, nowMs, keyConfig) {
  if (!env.ALMAS_DB || !env.SAFIR_API_KEY || String(env.OTP_HASH_SECRET || "").length < 32) throw Object.assign(new Error("gateway_not_configured"), { httpStatus: 503 });
  const requestId = String(body.request_id || "").trim();
  const phone = normalizePhone(body.phone_number);
  if (!requestId || requestId.length > 100 || !/^[A-Za-z0-9._:-]+$/.test(requestId) || !phone || !Array.isArray(body.license_tokens)) throw Object.assign(new Error("invalid_request"), { httpStatus: 400 });
  const license = await verifyLicenseTokens(body.license_tokens, nowMs, keyConfig);
  return { requestId, phone, phoneHash: await hmacHex(env.OTP_HASH_SECRET, "phone|" + phone), license,
    licenseHash: await hmacHex(env.OTP_HASH_SECRET, "license|" + license.organization_id + "|" + license.device_id + "|" + license.license_hash) };
}
async function sendSafir(env, phone, message) {
  let responseFromSafir;
  try {
    responseFromSafir = await fetch(SAFIR_URL, { method: "POST", headers: { "api-access-key": String(env.SAFIR_API_KEY), "content-type": "application/json", "accept": "application/json", "user-agent": "ALMAS-Service-OTP/1" },
      body: JSON.stringify({ bot_id: SAFIR_BOT_ID, phone_number: phone, message_data: { message: { text: message } } }) });
  } catch (_) { throw Object.assign(new Error("safir_unavailable"), { httpStatus: 502 }); }
  let data = null; try { data = await responseFromSafir.json(); } catch (_) {}
  const messageId = data?.message_id ?? data?.data?.message_id ?? data?.result?.message_id;
  if (!responseFromSafir.ok || !data || data.ok === false || data.error_data || messageId == null || String(messageId) === "") {
    throw Object.assign(new Error("safir_send_failed"), { httpStatus: responseFromSafir.status === 429 ? 429 : 502 });
  }
  return String(messageId);
}
async function challengeIdentity(requestId, phoneHash) { return sha256Hex(requestId + "|" + phoneHash); }
async function rateLimit(env, phoneHash, licenseHash, ipHash, nowText, challengeKey) {
  const since15 = new Date(Date.parse(nowText) - 15 * 60 * 1000).toISOString();
  const since10 = new Date(Date.parse(nowText) - 10 * 60 * 1000).toISOString();
  const since60 = new Date(Date.parse(nowText) - 60 * 1000).toISOString();
  const existing = await env.ALMAS_DB.prepare("SELECT created_at FROM otp_challenges WHERE challenge_key=?").bind(challengeKey).first();
  if (existing?.created_at && existing.created_at >= since15) throw Object.assign(new Error("rate_limited"), { httpStatus: 429 });
  const phoneCount = await env.ALMAS_DB.prepare("SELECT COUNT(*) AS n FROM otp_challenges WHERE phone_hash=? AND created_at>=?").bind(phoneHash, since15).first();
  const licenseCount = await env.ALMAS_DB.prepare("SELECT COUNT(*) AS n FROM otp_challenges WHERE license_hash=? AND created_at>=?").bind(licenseHash, since15).first();
  const ipCount = await env.ALMAS_DB.prepare("SELECT COUNT(*) AS n FROM otp_challenges WHERE ip_hash=? AND created_at>=?").bind(ipHash, since10).first();
  const recent = await env.ALMAS_DB.prepare("SELECT MAX(created_at) AS latest FROM otp_challenges WHERE phone_hash=? AND created_at>=?").bind(phoneHash, since60).first();
  if (Number(phoneCount?.n || 0) >= 3 || Number(licenseCount?.n || 0) >= 3 || Number(ipCount?.n || 0) >= 15 || recent?.latest) throw Object.assign(new Error("rate_limited"), { httpStatus: 429 });
}
async function sendOtp(request, env, body, nowMs, keyConfig) {
  const v = await validateRequest(body, env, nowMs, keyConfig);
  const nowText = new Date(nowMs).toISOString();
  const ipHash = await hmacHex(env.OTP_HASH_SECRET, "ip|" + (request.headers.get("CF-Connecting-IP") || "unknown"));
  const key = await challengeIdentity(v.requestId, v.phoneHash);
  await rateLimit(env, v.phoneHash, v.licenseHash, ipHash, nowText, key);
  const random = new Uint32Array(1); crypto.getRandomValues(random);
  const code = String(random[0] % 1000000).padStart(6, "0");
  const codeHash = await hmacHex(env.OTP_HASH_SECRET, key + "|" + v.phoneHash + "|" + code);
  const message = "به رسم کاسبی خوش آمدید! 🌹\n\nرمز یک‌بارمصرف ورود شما: " + digitsPersian(code) + "\n\nاین پیام از طرف گروه تجاری الماس، ارائه‌دهنده نرم‌افزار رسم کاسبی، برای شما ارسال شده است.\n\nرسم کاسبی؛ همراه مطمئن کسب‌وکار شما";
  const messageId = await sendSafir(env, v.phone, message);
  const expiresAt = new Date(nowMs + OTP_TTL_SECONDS * 1000).toISOString();
  await env.ALMAS_DB.prepare(`INSERT INTO otp_challenges(challenge_key,request_id,phone_hash,license_hash,organization_id,device_id,code_hash,created_at,expires_at,verified_at,status,attempts,invite_count,last_invite_at,message_id,ip_hash)
    VALUES(?,?,?,?,?,?,?,?,?,NULL,'sent',0,0,NULL,?,?)
    ON CONFLICT(challenge_key) DO UPDATE SET code_hash=excluded.code_hash,created_at=excluded.created_at,expires_at=excluded.expires_at,verified_at=NULL,status='sent',attempts=0,invite_count=0,last_invite_at=NULL,message_id=excluded.message_id,ip_hash=excluded.ip_hash,license_hash=excluded.license_hash,organization_id=excluded.organization_id,device_id=excluded.device_id`)
    .bind(key, v.requestId, v.phoneHash, v.licenseHash, v.license.organization_id, v.license.device_id, codeHash, nowText, expiresAt, messageId, ipHash).run();
  return response({ ok: true, status: "sent", request_id: v.requestId, expires_in: OTP_TTL_SECONDS });
}
async function verifyOtp(request, env, body, nowMs, keyConfig) {
  const v = await validateRequest(body, env, nowMs, keyConfig);
  const otp = digitsAscii(body.otp);
  if (!/^\d{6}$/.test(otp)) return response({ ok: false, status: "invalid_code" }, 400);
  const key = await challengeIdentity(v.requestId, v.phoneHash);
  const nowText = new Date(nowMs).toISOString();
  const row = await env.ALMAS_DB.prepare("SELECT * FROM otp_challenges WHERE challenge_key=?").bind(key).first();
  if (!row || row.phone_hash !== v.phoneHash || row.license_hash !== v.licenseHash) return response({ ok: false, status: "invalid_challenge" }, 401);
  if (row.expires_at <= nowText) return response({ ok: false, status: "expired" }, 410);
  if (row.status === "locked" || Number(row.attempts || 0) >= MAX_OTP_ATTEMPTS) return response({ ok: false, status: "locked" }, 429);
  if (row.status === "verified" && row.verified_at) return response({ ok: true, status: "verified", verified_at: row.verified_at });
  if (row.status !== "sent") return response({ ok: false, status: "not_sent" }, 409);
  const supplied = await hmacHex(env.OTP_HASH_SECRET, key + "|" + v.phoneHash + "|" + otp);
  if (!safeEqual(supplied, row.code_hash)) {
    const nextAttempts = Number(row.attempts || 0) + 1;
    const status = nextAttempts >= MAX_OTP_ATTEMPTS ? "locked" : "sent";
    await env.ALMAS_DB.prepare("UPDATE otp_challenges SET attempts=?,status=? WHERE challenge_key=? AND status='sent'").bind(nextAttempts, status, key).run();
    return response({ ok: false, status: status === "locked" ? "locked" : "invalid_code" }, status === "locked" ? 429 : 401);
  }
  await env.ALMAS_DB.prepare("UPDATE otp_challenges SET status='verified',verified_at=? WHERE challenge_key=? AND status='sent'").bind(nowText, key).run();
  return response({ ok: true, status: "verified", verified_at: nowText });
}
async function sendInvite(request, env, body, nowMs, keyConfig) {
  const v = await validateRequest(body, env, nowMs, keyConfig);
  const verificationRequestId = String(body.verification_request_id || "").trim();
  const invitationCode = String(body.invitation_code || "").trim();
  const username = String(body.bot_username || "").trim().replace(/^@/, "");
  const partyName = String(body.party_name || "مشتری").trim().slice(0, 100) || "مشتری";
  const botTitle = String(body.bot_title || "ربات اطلاع‌رسانی").trim().slice(0, 60) || "ربات اطلاع‌رسانی";
  if (!verificationRequestId || verificationRequestId.length > 100 || !/^[A-Za-z0-9._:-]+$/.test(verificationRequestId) || !/^[A-Za-z0-9_-]{4,64}$/.test(invitationCode) || !/^[A-Za-z0-9_]{3,64}$/.test(username)) return response({ ok: false, status: "invalid_request" }, 400);
  const key = await challengeIdentity(verificationRequestId, v.phoneHash);
  const nowText = new Date(nowMs).toISOString();
  const row = await env.ALMAS_DB.prepare("SELECT * FROM otp_challenges WHERE challenge_key=?").bind(key).first();
  if (!row || row.phone_hash !== v.phoneHash || row.license_hash !== v.licenseHash) return response({ ok: false, status: "invalid_challenge" }, 401);
  if (row.expires_at <= nowText) return response({ ok: false, status: "expired" }, 410);
  if (row.status !== "verified" || !row.verified_at) return response({ ok: false, status: "verification_required" }, 403);
  if (Number(row.invite_count || 0) >= 3 || (row.last_invite_at && Date.parse(nowText) - Date.parse(row.last_invite_at) < 60_000)) return response({ ok: false, status: "invite_rate_limited" }, 429);
  const message = "سلام " + partyName + " گرامی، به رسم کاسبی خوش آمدید!\n\n" +
    "برای اتصال امن، لینک ربات را باز کنید و «شروع» را بزنید؛ سپس کد همین ربات را در گفت‌وگوی آن بفرستید.\n" +
    botTitle + ": https://ble.ir/" + username + "\nکد اتصال این ربات: " + invitationCode;
  const messageId = await sendSafir(env, v.phone, message);
  await env.ALMAS_DB.prepare("UPDATE otp_challenges SET invite_count=invite_count+1,last_invite_at=? WHERE challenge_key=? AND status='verified'").bind(nowText, key).run();
  return response({ ok: true, status: "sent", request_id: v.requestId, message_id: messageId });
}
export async function handleOtpGatewayRequest(request, env, options = {}) {
  const url = new URL(request.url);
  if (!url.pathname.startsWith("/v1/otp/") && url.pathname !== "/v1/invite/send") return response({ ok: false, status: "not_found" }, 404);
  if (request.method !== "POST") return response({ ok: false, status: "method_not_allowed" }, 405);
  const parsed = await readJson(request);
  if (parsed.error) return response({ ok: false, status: parsed.error }, parsed.status);
  const body = parsed.body;
  try {
    const nowMs = typeof options.nowMs === "number" ? options.nowMs : Date.now();
    const keyConfig = options.publicKey || PUBLIC_KEY;
    if (url.pathname === "/v1/otp/send") return await sendOtp(request, env, body, nowMs, keyConfig);
    if (url.pathname === "/v1/otp/verify") return await verifyOtp(request, env, body, nowMs, keyConfig);
    if (url.pathname === "/v1/invite/send") return await sendInvite(request, env, body, nowMs, keyConfig);
    return response({ ok: false, status: "not_found" }, 404);
  } catch (error) {
    const code = String(error?.message || "gateway_error");
    const fallbackStatus = ({ gateway_not_configured: 503, invalid_request: 400, license_invalid: 401, rate_limited: 429, safir_unavailable: 502, safir_send_failed: 502 })[code] || 500;
    const status = Number(error?.httpStatus || fallbackStatus);
    const known = new Set(["gateway_not_configured", "invalid_request", "license_invalid", "rate_limited", "safir_unavailable", "safir_send_failed"]);
    return response({ ok: false, status: known.has(code) ? code : "gateway_error" }, status >= 400 && status <= 599 ? status : 500);
  }
}
export async function purgeExpiredOtpChallenges(db, now = new Date().toISOString()) {
  await db.prepare("DELETE FROM otp_challenges WHERE expires_at <= ? OR (status IN ('locked','verified') AND created_at < ?)")
    .bind(now, new Date(Date.parse(now) - 24 * 60 * 60 * 1000).toISOString()).run();
}
