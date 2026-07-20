'use strict';

const { createQueue } = require('../../src/middleware/queue');

describe('RequestQueue', () => {
  // ── Normal flow ─────────────────────────────────────────────────────────────

  it('calls next() when capacity is available', done => {
    const q = createQueue({ queueMax: 2, queueTimeout: 5000 });
    const res = {
      on: (event, cb) => { if (event === 'finish') setImmediate(cb); },
    };
    q.middleware({}, res, () => done());
  });

  it('stats reports correct maxConcurrent', () => {
    const q = createQueue({ queueMax: 3, queueTimeout: 5000 });
    expect(q.stats().maxConcurrent).toBe(3);
  });

  it('stats.processed increments after a request completes', done => {
    const q = createQueue({ queueMax: 2, queueTimeout: 5000 });
    const res = { on: (ev, cb) => { if (ev === 'finish') setImmediate(cb); } };
    q.middleware({}, res, () => {
      setImmediate(() => {
        expect(q.stats().processed).toBe(1);
        done();
      });
    });
  });

  // ── Concurrency ─────────────────────────────────────────────────────────────

  it('queues tasks beyond maxConcurrent', done => {
    const q = createQueue({ queueMax: 1, queueTimeout: 5000 });
    let finishFirst;

    // First request blocks the single slot (never resolves until we call finishFirst)
    const res1 = {
      on: (ev, cb) => { if (ev === 'finish') finishFirst = cb; },
    };
    q.middleware({}, res1, () => {});

    // Second request — should be pushed to the waiting queue
    const res2 = { on: () => {} };
    q.middleware({}, res2, () => {});

    setImmediate(() => {
      expect(q.stats().waiting).toBe(1);
      expect(q.stats().active).toBe(1);

      // Release the first slot → second task should be dequeued
      finishFirst();
      setImmediate(() => {
        expect(q.stats().waiting).toBe(0);
        done();
      });
    });
  });

  // ── Timeout ─────────────────────────────────────────────────────────────────

  it('returns 503 when a queued task exceeds the timeout', done => {
    const q = createQueue({ queueMax: 1, queueTimeout: 50 });
    let res2Status = 0;

    // res1 blocks the slot; give it a proper response interface so its own
    // timeout (which also fires at 50 ms) doesn't throw
    const res1 = {
      on    : () => {},
      status: () => res1,
      json  : () => {},
    };
    q.middleware({}, res1, () => {});

    // res2 is queued and will time out waiting
    const res2 = {
      on    : () => {},
      status: code => { res2Status = code; return res2; },
      json  : () => {},
    };
    q.middleware({}, res2, jest.fn());

    setTimeout(() => {
      expect(res2Status).toBe(503);
      done();
    }, 250);
  });

  it('remaining execution window shrinks by queue-wait time', done => {
    // timeout = 80 ms; task1 holds the slot for 50 ms; task2 starts with ≈30 ms left
    // task2 completes in 5 ms → should succeed, not timeout
    const q = createQueue({ queueMax: 1, queueTimeout: 80 });
    let finishFirst;

    const res1 = {
      on: (ev, cb) => { if (ev === 'finish') finishFirst = cb; },
    };
    q.middleware({}, res1, () => {});

    setTimeout(() => { if (finishFirst) finishFirst(); }, 50);

    let task2Resolved = false;
    const res2 = {
      on: (ev, cb) => {
        if (ev === 'finish') setTimeout(cb, 5);
      },
      status: () => res2, json: () => {},
    };
    q.middleware({}, res2, () => { task2Resolved = true; });

    setTimeout(() => {
      expect(task2Resolved).toBe(true);
      done();
    }, 200);
  });
});
