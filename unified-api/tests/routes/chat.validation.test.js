'use strict';

const { chatSchema } = require('../../src/routes/chat');

const OPTS = { abortEarly: false, stripUnknown: true };

describe('chatSchema', () => {
  // ── Valid cases ─────────────────────────────────────────────────────────────

  it('accepts a minimal valid request', () => {
    const { error, value } = chatSchema.validate({ question: 'What is One Piece?' }, OPTS);
    expect(error).toBeUndefined();
    expect(value.history).toEqual([]);
    expect(value.universe).toBe('all');
  });

  it('accepts a full valid request', () => {
    const { error } = chatSchema.validate({
      question: 'Who is Luffy?',
      history : [{ role: 'user', content: 'hi' }, { role: 'assistant', content: 'hello' }],
      universe: 'onepiece',
    }, OPTS);
    expect(error).toBeUndefined();
  });

  it('defaults history to [] when omitted', () => {
    const { value } = chatSchema.validate({ question: 'q?' }, OPTS);
    expect(value.history).toEqual([]);
  });

  it('defaults universe to "all" when omitted', () => {
    const { value } = chatSchema.validate({ question: 'q?' }, OPTS);
    expect(value.universe).toBe('all');
  });

  // ── question validation ────────────────────────────────────────────────────

  it('rejects missing question', () => {
    const { error } = chatSchema.validate({}, OPTS);
    expect(error?.details.map(d => d.message).join()).toMatch(/question/i);
  });

  it('rejects empty string question', () => {
    const { error } = chatSchema.validate({ question: '' }, OPTS);
    expect(error).toBeDefined();
  });

  it('rejects whitespace-only question', () => {
    const { error } = chatSchema.validate({ question: '   ' }, OPTS);
    expect(error).toBeDefined();
  });

  it('rejects question longer than 500 chars', () => {
    const { error } = chatSchema.validate({ question: 'a'.repeat(501) }, OPTS);
    expect(error).toBeDefined();
  });

  it('trims the question', () => {
    const { value } = chatSchema.validate({ question: '  hello  ' }, OPTS);
    expect(value.question).toBe('hello');
  });

  // ── history validation ─────────────────────────────────────────────────────

  it('rejects history with invalid role', () => {
    const { error } = chatSchema.validate({
      question: 'q?',
      history : [{ role: 'system', content: 'hack' }],
    }, OPTS);
    expect(error).toBeDefined();
  });

  it('rejects history items with missing content', () => {
    const { error } = chatSchema.validate({
      question: 'q?',
      history : [{ role: 'user' }],
    }, OPTS);
    expect(error).toBeDefined();
  });

  it('rejects more than 20 history items', () => {
    const history = Array.from({ length: 21 }, (_, i) => ({
      role: i % 2 === 0 ? 'user' : 'assistant',
      content: `msg ${i}`,
    }));
    const { error } = chatSchema.validate({ question: 'q?', history }, OPTS);
    expect(error).toBeDefined();
  });

  it('rejects a history item with content exceeding 9000 chars', () => {
    const { error } = chatSchema.validate({
      question: 'q?',
      history : [{ role: 'user', content: 'x'.repeat(9001) }],
    }, OPTS);
    expect(error).toBeDefined();
  });

  // ── unknown fields ─────────────────────────────────────────────────────────

  it('strips unknown top-level fields', () => {
    const { value } = chatSchema.validate({ question: 'q?', evil: 'injection' }, OPTS);
    expect(value.evil).toBeUndefined();
  });
});
