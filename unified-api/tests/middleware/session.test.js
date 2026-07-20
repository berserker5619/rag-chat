'use strict';

const { deviceSessionMiddleware } = require('../../src/middleware/session');

const VALID_UUID = '550e8400-e29b-41d4-a716-446655440000';

function req(overrides = {}) {
  return { headers: {}, session: {}, ...overrides };
}

describe('deviceSessionMiddleware', () => {
  // ── deviceId ────────────────────────────────────────────────────────────────

  it('accepts a valid UUID v4 in x-device-id', () => {
    const r = req({ headers: { 'x-device-id': VALID_UUID } });
    deviceSessionMiddleware(r, {}, () => {});
    expect(r.deviceId).toBe(VALID_UUID);
  });

  it('rejects a UUID with wrong version nibble (v3)', () => {
    const r = req({ headers: { 'x-device-id': '550e8400-e29b-31d4-a716-446655440000' } });
    deviceSessionMiddleware(r, {}, () => {});
    expect(r.deviceId).toBeNull();
  });

  it('rejects a UUID with wrong variant nibble', () => {
    // variant nibble must be [89ab]; 'c' is invalid
    const r = req({ headers: { 'x-device-id': '550e8400-e29b-41d4-c716-446655440000' } });
    deviceSessionMiddleware(r, {}, () => {});
    expect(r.deviceId).toBeNull();
  });

  it('rejects an arbitrary string', () => {
    const r = req({ headers: { 'x-device-id': 'not-a-uuid' } });
    deviceSessionMiddleware(r, {}, () => {});
    expect(r.deviceId).toBeNull();
  });

  it('sets deviceId to null when header is absent', () => {
    const r = req();
    deviceSessionMiddleware(r, {}, () => {});
    expect(r.deviceId).toBeNull();
  });

  it('accepts UUIDs with uppercase hex digits', () => {
    const r = req({ headers: { 'x-device-id': VALID_UUID.toUpperCase() } });
    deviceSessionMiddleware(r, {}, () => {});
    expect(r.deviceId).toBe(VALID_UUID.toUpperCase());
  });

  // ── userId fallback ─────────────────────────────────────────────────────────

  it('sets userId from session.userId when present', () => {
    const r = req({ headers: { 'x-device-id': VALID_UUID }, session: { userId: 'sess-user' } });
    deviceSessionMiddleware(r, {}, () => {});
    expect(r.userId).toBe('sess-user');
  });

  it('falls back to deviceId when session has no userId', () => {
    const r = req({ headers: { 'x-device-id': VALID_UUID }, session: {} });
    deviceSessionMiddleware(r, {}, () => {});
    expect(r.userId).toBe(VALID_UUID);
  });

  it('sets userId to null when both session and deviceId are absent', () => {
    const r = req();
    deviceSessionMiddleware(r, {}, () => {});
    expect(r.userId).toBeNull();
  });

  it('prefers session.userId over deviceId', () => {
    const r = req({
      headers: { 'x-device-id': VALID_UUID },
      session: { userId: 'override-user' },
    });
    deviceSessionMiddleware(r, {}, () => {});
    expect(r.userId).toBe('override-user');
    expect(r.deviceId).toBe(VALID_UUID);
  });

  // ── next() ──────────────────────────────────────────────────────────────────

  it('always calls next()', () => {
    const next = jest.fn();
    deviceSessionMiddleware(req({ headers: { 'x-device-id': VALID_UUID } }), {}, next);
    expect(next).toHaveBeenCalledTimes(1);
  });

  it('calls next() even when header is invalid', () => {
    const next = jest.fn();
    deviceSessionMiddleware(req({ headers: { 'x-device-id': 'bad' } }), {}, next);
    expect(next).toHaveBeenCalledTimes(1);
  });
});
