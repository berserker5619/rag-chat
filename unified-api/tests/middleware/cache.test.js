'use strict';

const { createCache, cacheKey } = require('../../src/middleware/cache');

beforeAll(() => jest.spyOn(console, 'log').mockImplementation(() => {}));
afterAll(()  => jest.restoreAllMocks());

// ── cacheKey ──────────────────────────────────────────────────────────────────

describe('cacheKey', () => {
  it('lowercases the question', () => {
    expect(cacheKey('HELLO WORLD', 'all')).toBe('all::hello world');
  });

  it('trims and collapses whitespace', () => {
    expect(cacheKey('  hello   world  ', 'all')).toBe('all::hello world');
  });

  it('prefixes with the universe', () => {
    expect(cacheKey('question?', 'naruto')).toBe('naruto::question?');
  });

  it('defaults universe to "all" when omitted', () => {
    expect(cacheKey('test')).toBe('all::test');
  });
});

// ── LRU cache behaviour ───────────────────────────────────────────────────────

describe('LRU cache (via createCache)', () => {
  function makeCache(maxSize = 3, ttlSeconds = 60) {
    return createCache({ cacheMax: maxSize, cacheTtl: ttlSeconds });
  }

  function makeReq(question, universe = 'all', history = []) {
    return { method: 'POST', body: { question, universe, history } };
  }

  function makeRes() {
    const res = { statusCode: 200 };
    res.json = jest.fn(data => data);
    return res;
  }

  it('calls next() for non-POST requests (no cache involvement)', () => {
    const cache = makeCache();
    const next  = jest.fn();
    cache.middleware({ method: 'GET', body: {} }, makeRes(), next);
    expect(next).toHaveBeenCalled();
  });

  it('calls next() when history is non-empty', () => {
    const cache = makeCache();
    const next  = jest.fn();
    cache.middleware(
      { method: 'POST', body: { question: 'q', universe: 'all', history: [{ role: 'user', content: 'hi' }] } },
      makeRes(), next
    );
    expect(next).toHaveBeenCalled();
  });

  it('returns a cache HIT with cached:true', () => {
    const cache = makeCache();
    const question = 'what is luffy?';

    // First request — populates the cache via the patched res.json
    const res1 = makeRes();
    cache.middleware(makeReq(question), res1, () => {
      res1.json({ answer: 'Luffy is a pirate', sources: ['wiki'] });
    });

    // Second request — should hit cache
    const res2 = makeRes();
    const next2 = jest.fn();
    cache.middleware(makeReq(question), res2, next2);

    expect(next2).not.toHaveBeenCalled();
    expect(res2.json).toHaveBeenCalledWith(expect.objectContaining({ cached: true }));
  });

  it('does not cache a response without an "answer" field', () => {
    const cache = makeCache();
    const question = 'no-answer-q';

    const res1 = makeRes();
    cache.middleware(makeReq(question), res1, () => {
      res1.json({ error: 'something went wrong' });
    });

    const res2 = makeRes();
    const next2 = jest.fn();
    cache.middleware(makeReq(question), res2, next2);

    expect(next2).toHaveBeenCalled();
  });

  it('does not cache non-200 responses', () => {
    const cache = makeCache();
    const question = 'error-q';

    const res1 = makeRes();
    res1.statusCode = 500;
    cache.middleware(makeReq(question), res1, () => {
      res1.json({ answer: 'should not cache' });
    });

    const res2 = makeRes();
    const next2 = jest.fn();
    cache.middleware(makeReq(question), res2, next2);

    expect(next2).toHaveBeenCalled();
  });

  it('evicts the LRU entry when maxSize is reached', () => {
    const cache = makeCache(2);

    // Fill cache with two entries
    for (const q of ['q1', 'q2']) {
      const res = makeRes();
      cache.middleware(makeReq(q), res, () => { res.json({ answer: q }); });
    }

    // Access q1 to make it recently-used; q2 becomes LRU
    const resHit = makeRes();
    cache.middleware(makeReq('q1'), resHit, jest.fn());
    expect(resHit.json).toHaveBeenCalledWith(expect.objectContaining({ cached: true }));

    // Add q3 — should evict q2 (LRU)
    const res3 = makeRes();
    cache.middleware(makeReq('q3'), res3, () => { res3.json({ answer: 'q3' }); });

    // q2 should now be a miss
    const resQ2 = makeRes();
    const nextQ2 = jest.fn();
    cache.middleware(makeReq('q2'), resQ2, nextQ2);
    expect(nextQ2).toHaveBeenCalled();
  });

  it('reports hit/miss stats correctly', () => {
    const cache = makeCache(5);
    const question = 'stat-q';

    // Miss
    const res1 = makeRes();
    cache.middleware(makeReq(question), res1, () => { res1.json({ answer: 'A' }); });

    // Hit
    const res2 = makeRes();
    cache.middleware(makeReq(question), res2, jest.fn());

    const stats = cache.stats();
    expect(stats.hits).toBe(1);
    expect(stats.misses).toBe(1);
    expect(stats.hitRate).toBe('50.0%');
  });

  it('clear() resets hit/miss counters', () => {
    const cache = makeCache(5);
    const res = makeRes();
    cache.middleware(makeReq('x'), res, () => { res.json({ answer: 'A' }); });
    cache.middleware(makeReq('x'), makeRes(), jest.fn());

    cache.clear();
    expect(cache.stats().hits).toBe(0);
    expect(cache.stats().misses).toBe(0);
    expect(cache.stats().size).toBe(0);
  });

  it('TTL expiry turns a HIT into a MISS', async () => {
    const cache = makeCache(5, 0.05); // 50 ms TTL
    const question = 'ttl-q';

    const res1 = makeRes();
    cache.middleware(makeReq(question), res1, () => { res1.json({ answer: 'A' }); });

    await new Promise(r => setTimeout(r, 100));

    const res2 = makeRes();
    const next2 = jest.fn();
    cache.middleware(makeReq(question), res2, next2);
    expect(next2).toHaveBeenCalled();
  });
});
