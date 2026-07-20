'use strict';

const {
  registerSchema,
  loginSchema,
  profileSchema,
  linkSessionSchema,
} = require('../../src/routes/auth');

const OPTS = { abortEarly: false, stripUnknown: true };
const VALID_UUID = '550e8400-e29b-41d4-a716-446655440000';

// ── registerSchema ─────────────────────────────────────────────────────────────

describe('registerSchema', () => {
  it('accepts valid data', () => {
    const { error } = registerSchema.validate(
      { username: 'alice', email: 'alice@example.com', password: 'secret123' }, OPTS
    );
    expect(error).toBeUndefined();
  });

  it('rejects missing username', () => {
    const { error } = registerSchema.validate(
      { email: 'a@b.com', password: 'secret123' }, OPTS
    );
    expect(error?.details.map(d => d.message).join()).toMatch(/username/i);
  });

  it('rejects empty username', () => {
    const { error } = registerSchema.validate(
      { username: '', email: 'a@b.com', password: 'secret123' }, OPTS
    );
    expect(error).toBeDefined();
  });

  it('rejects username longer than 50 chars', () => {
    const { error } = registerSchema.validate(
      { username: 'a'.repeat(51), email: 'a@b.com', password: 'secret123' }, OPTS
    );
    expect(error).toBeDefined();
  });

  it('rejects invalid email', () => {
    const { error } = registerSchema.validate(
      { username: 'alice', email: 'not-an-email', password: 'secret123' }, OPTS
    );
    expect(error?.details.map(d => d.message).join()).toMatch(/email/i);
  });

  it('rejects password shorter than 6 chars', () => {
    const { error } = registerSchema.validate(
      { username: 'alice', email: 'a@b.com', password: '12345' }, OPTS
    );
    expect(error?.details.map(d => d.message).join()).toMatch(/password/i);
  });

  it('rejects password longer than 128 chars', () => {
    const { error } = registerSchema.validate(
      { username: 'alice', email: 'a@b.com', password: 'a'.repeat(129) }, OPTS
    );
    expect(error).toBeDefined();
  });

  it('strips unknown fields', () => {
    const { value } = registerSchema.validate(
      { username: 'alice', email: 'a@b.com', password: '123456', role: 'admin' }, OPTS
    );
    expect(value.role).toBeUndefined();
  });

  it('trims the username', () => {
    const { value } = registerSchema.validate(
      { username: '  alice  ', email: 'a@b.com', password: '123456' }, OPTS
    );
    expect(value.username).toBe('alice');
  });
});

// ── loginSchema ────────────────────────────────────────────────────────────────

describe('loginSchema', () => {
  it('accepts valid credentials', () => {
    const { error } = loginSchema.validate({ email: 'a@b.com', password: 'pw' }, OPTS);
    expect(error).toBeUndefined();
  });

  it('rejects missing email', () => {
    const { error } = loginSchema.validate({ password: 'pw' }, OPTS);
    expect(error).toBeDefined();
  });

  it('rejects invalid email', () => {
    const { error } = loginSchema.validate({ email: 'bad', password: 'pw' }, OPTS);
    expect(error?.details.map(d => d.message).join()).toMatch(/email/i);
  });

  it('rejects missing password', () => {
    const { error } = loginSchema.validate({ email: 'a@b.com' }, OPTS);
    expect(error).toBeDefined();
  });

  it('strips unknown fields', () => {
    const { value } = loginSchema.validate({ email: 'a@b.com', password: 'pw', extra: 'x' }, OPTS);
    expect(value.extra).toBeUndefined();
  });
});

// ── profileSchema ──────────────────────────────────────────────────────────────

describe('profileSchema', () => {
  it('accepts a valid username update', () => {
    const { error } = profileSchema.validate({ username: 'newname' }, OPTS);
    expect(error).toBeUndefined();
  });

  it('accepts a valid avatarUrl', () => {
    const { error } = profileSchema.validate({ avatarUrl: 'https://example.com/img.png' }, OPTS);
    expect(error).toBeUndefined();
  });

  it('accepts empty avatarUrl (clear avatar)', () => {
    const { error } = profileSchema.validate({ avatarUrl: '' }, OPTS);
    expect(error).toBeUndefined();
  });

  it('accepts a valid favoriteUniverse', () => {
    const { error } = profileSchema.validate({ favoriteUniverse: 'naruto' }, OPTS);
    expect(error).toBeUndefined();
  });

  it('rejects an invalid URI for avatarUrl', () => {
    const { error } = profileSchema.validate({ avatarUrl: 'not-a-url' }, OPTS);
    expect(error).toBeDefined();
  });

  it('requires at least one field', () => {
    const { error } = profileSchema.validate({}, OPTS);
    expect(error).toBeDefined();
  });

  it('accepts all three fields at once', () => {
    const { error } = profileSchema.validate(
      { username: 'bob', avatarUrl: 'https://img.com/a.png', favoriteUniverse: 'bleach' }, OPTS
    );
    expect(error).toBeUndefined();
  });
});

// ── linkSessionSchema ──────────────────────────────────────────────────────────

describe('linkSessionSchema', () => {
  it('accepts a valid UUID v4', () => {
    const { error } = linkSessionSchema.validate({ deviceId: VALID_UUID }, OPTS);
    expect(error).toBeUndefined();
  });

  it('rejects a non-UUID string', () => {
    const { error } = linkSessionSchema.validate({ deviceId: 'not-a-uuid' }, OPTS);
    expect(error).toBeDefined();
  });

  it('rejects missing deviceId', () => {
    const { error } = linkSessionSchema.validate({}, OPTS);
    expect(error).toBeDefined();
  });

  it('rejects a UUID v3', () => {
    const { error } = linkSessionSchema.validate(
      { deviceId: '550e8400-e29b-31d4-a716-446655440000' }, OPTS
    );
    expect(error).toBeDefined();
  });
});
