import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import { handleOtpGatewayRequest, verifyLicenseTokens } from '../src/otp_gateway.js';

const nowMs = Date.parse('2026-12-24T00:00:00.000Z');
const { publicKey, privateKey } = crypto.generateKeyPairSync('rsa', { modulusLength: 2048, publicExponent: 0x10001 });
const jwk = publicKey.export({ format: 'jwk' });
const modulusHex = Buffer.from(jwk.n.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4-jwk.n.length%4)%4), 'base64').toString('hex');
const keyConfig = { key_id: 'test-key', modulus_hex: modulusHex, exponent: 65537 };
function stableJson(value) {
  if (value === null || typeof value !== 'object') return JSON.stringify(value);
  if (Array.isArray(value)) return '[' + value.map(stableJson).join(',') + ']';
  return '{' + Object.keys(value).sort().map(k => JSON.stringify(k) + ':' + stableJson(value[k])).join(',') + '}';
}
function b64url(buffer) { return Buffer.from(buffer).toString('base64url'); }
function makeLicense(overrides = {}) {
  const payload = {
    schema_version: 1,
    product_id: 'rasme_kasebi',
    license_id: 'test-base-001',
    organization_id: 'test-org-001',
    device_id: 'test-device-001',
    license_type: 'perpetual',
    issued_at: '2026-12-23T00:00:00.000Z',
    not_before: '2026-12-23T00:00:00.000Z',
    expires_at: null,
    modules: ['identity_verification'],
    base_license_id: null,
    key_id: 'test-key',
    ...overrides,
  };
  const raw = Buffer.from(stableJson(payload), 'utf8');
  const signature = crypto.sign('sha256', raw, { key: privateKey, padding: crypto.constants.RSA_PKCS1_PADDING });
  return 'ALMAS-LICENSE-1.' + b64url(raw) + '.' + b64url(signature);
}

class FakeD1 {
  constructor() { this.rows = new Map(); }
  prepare(sql) {
    const db = this;
    return {
      params: [],
      bind(...params) { this.params = params; return this; },
      async first() {
        const p = this.params;
        if (/SELECT created_at FROM otp_challenges WHERE challenge_key/i.test(sql)) {
          const row = db.rows.get(String(p[0])); return row ? { created_at: row.created_at } : null;
        }
        if (/SELECT COUNT\(\*\) AS n FROM otp_challenges WHERE phone_hash/i.test(sql)) {
          return { n: [...db.rows.values()].filter(r => r.phone_hash === p[0] && r.created_at >= p[1]).length };
        }
        if (/SELECT COUNT\(\*\) AS n FROM otp_challenges WHERE license_hash/i.test(sql)) {
          return { n: [...db.rows.values()].filter(r => r.license_hash === p[0] && r.created_at >= p[1]).length };
        }
        if (/SELECT COUNT\(\*\) AS n FROM otp_challenges WHERE ip_hash/i.test(sql)) {
          return { n: [...db.rows.values()].filter(r => r.ip_hash === p[0] && r.created_at >= p[1]).length };
        }
        if (/SELECT MAX\(created_at\) AS latest FROM otp_challenges/i.test(sql)) {
          const rows = [...db.rows.values()].filter(r => r.phone_hash === p[0] && r.created_at >= p[1]);
          return { latest: rows.length ? rows.map(r => r.created_at).sort().at(-1) : null };
        }
        if (/SELECT \* FROM otp_challenges WHERE challenge_key/i.test(sql)) return db.rows.get(String(p[0])) || null;
        return null;
      },
      async run() {
        const p = this.params;
        if (/INSERT INTO otp_challenges/i.test(sql)) {
          const [challenge_key, request_id, phone_hash, license_hash, organization_id, device_id, code_hash, created_at, expires_at, message_id, ip_hash] = p;
          db.rows.set(String(challenge_key), { challenge_key, request_id, phone_hash, license_hash, organization_id, device_id, code_hash, created_at, expires_at, verified_at: null, status: 'sent', attempts: 0, invite_count: 0, last_invite_at: null, message_id, ip_hash });
          return { success: true };
        }
        if (/UPDATE otp_challenges SET attempts=/i.test(sql)) {
          const row = db.rows.get(String(p[2])); if (row && row.status === 'sent') { row.attempts = p[0]; row.status = p[1]; }
          return { success: true };
        }
        if (/UPDATE otp_challenges SET status='verified'/i.test(sql)) {
          const row = db.rows.get(String(p[1])); if (row && row.status === 'sent') { row.status = 'verified'; row.verified_at = p[0]; }
          return { success: true };
        }
        if (/UPDATE otp_challenges SET invite_count=invite_count\+1/i.test(sql)) {
          const row = db.rows.get(String(p[1])); if (row && row.status === 'verified') { row.invite_count += 1; row.last_invite_at = p[0]; }
          return { success: true };
        }
        if (/DELETE FROM otp_challenges/i.test(sql)) { for (const [k,r] of db.rows) if (r.expires_at <= p[0]) db.rows.delete(k); return { success: true }; }
        throw new Error('Unmocked SQL in test: ' + sql);
      }
    };
  }
}
function asciiDigits(text) { return String(text).replace(/[۰-۹]/g, c => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(c))); }
function req(path, payload) {
  return new Request('https://unit-test.invalid' + path, { method: 'POST', headers: { 'content-type': 'application/json', 'CF-Connecting-IP': '203.0.113.44' }, body: JSON.stringify(payload) });
}

const db = new FakeD1();
const sentMessages = [];
const env = { ALMAS_DB: db, SAFIR_API_KEY: 'test-secret-only-in-process', OTP_HASH_SECRET: 'test-hmac-secret-long-enough-1234567890' };
const originalFetch = globalThis.fetch;
globalThis.fetch = async (url, init) => {
  assert.equal(String(url), 'https://safir.bale.ai/api/v3/send_message');
  assert.equal(init.headers['api-access-key'], env.SAFIR_API_KEY);
  const body = JSON.parse(init.body);
  sentMessages.push(body.message_data.message.text);
  return new Response(JSON.stringify({ ok: true, message_id: 'msg-' + sentMessages.length }), { status: 200, headers: { 'content-type': 'application/json' } });
};
try {
  const validToken = makeLicense();
  const verified = await verifyLicenseTokens([validToken], nowMs, keyConfig);
  assert.equal(verified.organization_id, 'test-org-001');
  await assert.rejects(() => verifyLicenseTokens([makeLicense({ product_id: 'other_product' })], nowMs, keyConfig));
  await assert.rejects(() => verifyLicenseTokens([makeLicense({ expires_at: '2026-12-23T23:59:59.000Z', license_type: 'subscription' })], nowMs, keyConfig));

  const common = { request_id: 'otp-test-001', phone_number: '09120000000', license_tokens: [validToken] };
  const sent = await handleOtpGatewayRequest(req('/v1/otp/send', common), env, { nowMs, publicKey: keyConfig });
  assert.equal(sent.status, 200);
  const sentBody = await sent.json();
  assert.equal(sentBody.status, 'sent');
  assert.ok(!JSON.stringify(sentBody).match(/\b\d{6}\b/), 'API response must not expose OTP');
  assert.equal(db.rows.size, 1);
  const row = [...db.rows.values()][0];
  assert.ok(!('phone_number' in row) && !('otp' in row), 'raw phone and OTP must not be stored');
  assert.ok(!Object.values(row).some(v => typeof v === 'string' && v === '09120000000'));
  const codeMatch = sentMessages[0].match(/رمز یک‌بارمصرف ورود شما: ([۰-۹]{6})/);
  assert.ok(codeMatch, 'Safir message should contain a six-digit OTP');
  const code = asciiDigits(codeMatch[1]);

  const bad = await handleOtpGatewayRequest(req('/v1/otp/verify', { ...common, otp: '111111' }), env, { nowMs, publicKey: keyConfig });
  assert.equal(bad.status, 401);
  assert.equal(db.rows.get(row.challenge_key).attempts, 1);
  const verifiedResponse = await handleOtpGatewayRequest(req('/v1/otp/verify', { ...common, otp: code }), env, { nowMs, publicKey: keyConfig });
  assert.equal(verifiedResponse.status, 200);
  assert.equal((await verifiedResponse.json()).status, 'verified');

  const invite = await handleOtpGatewayRequest(req('/v1/invite/send', {
    ...common,
    verification_request_id: 'otp-test-001',
    invitation_code: 'abcD1234',
    bot_username: 'rasmebot',
    party_name: 'مشتری آزمایشی',
    bot_title: 'باشگاه مشتریان'
  }), env, { nowMs: nowMs + 1000, publicKey: keyConfig });
  assert.equal(invite.status, 200);
  assert.equal((await invite.json()).status, 'sent');
  assert.equal(sentMessages.length, 2);
  assert.ok(sentMessages[1].includes('abcD1234'));

  const duplicate = await handleOtpGatewayRequest(req('/v1/otp/send', common), env, { nowMs: nowMs + 2000, publicKey: keyConfig });
  assert.equal(duplicate.status, 429, 'same challenge cannot bypass rate limits');

  const tokenParts = validToken.split('.');
  const changedSignature = Buffer.from(tokenParts[2], 'base64url');
  changedSignature[0] ^= 0x01;
  const tampered = tokenParts[0] + '.' + tokenParts[1] + '.' + changedSignature.toString('base64url');
  const invalid = await handleOtpGatewayRequest(req('/v1/otp/send', { ...common, request_id: 'otp-test-tampered', license_tokens: [tampered] }), env, { nowMs, publicKey: keyConfig });
  assert.equal(invalid.status, 401, 'invalid signature must fail as unauthorized rather than server error');
  console.log('otp_gateway: PASS — license verification, OTP send/verify, invitation delivery, rate-limit, and no raw OTP/phone storage');
} finally {
  globalThis.fetch = originalFetch;
}
