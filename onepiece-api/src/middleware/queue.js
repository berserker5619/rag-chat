// Request queue — prevents overwhelming Ollama
// Ollama handles one request at a time on CPU

class RequestQueue {
  constructor(maxConcurrent, timeoutMs) {
    this.maxConcurrent = maxConcurrent;
    this.timeoutMs     = timeoutMs;
    this.active        = 0;
    this.queue         = [];
    this.processed     = 0;
    this.rejected      = 0;
  }

  async add(fn) {
    return new Promise((resolve, reject) => {
      const task = { fn, resolve, reject, enqueued: Date.now() };

      if (this.active < this.maxConcurrent) {
        this._run(task);
      } else {
        console.log(
          `[Queue] Queued — active: ${this.active} | ` +
          `waiting: ${this.queue.length}`
        );
        this.queue.push(task);
      }
    });
  }

  async _run(task) {
    this.active++;
    const waited = Date.now() - task.enqueued;

    if (waited > this.timeoutMs) {
      this.active--;
      this.rejected++;
      task.reject(new Error('Request timed out in queue'));
      this._next();
      return;
    }

    try {
      const result = await Promise.race([
        task.fn(),
        new Promise((_, reject) =>
          setTimeout(
            () => reject(new Error('Request timed out')),
            this.timeoutMs
          )
        )
      ]);
      this.processed++;
      task.resolve(result);
    } catch (err) {
      task.reject(err);
    } finally {
      this.active--;
      this._next();
    }
  }

  _next() {
    if (this.queue.length > 0 && this.active < this.maxConcurrent) {
      const next = this.queue.shift();
      this._run(next);
    }
  }

  stats() {
    return {
      active       : this.active,
      waiting      : this.queue.length,
      maxConcurrent: this.maxConcurrent,
      processed    : this.processed,
      rejected     : this.rejected
    };
  }
}

// Singleton queue
const queue = new RequestQueue(
  parseInt(process.env.MAX_CONCURRENT_REQUESTS) || 2,
  parseInt(process.env.QUEUE_TIMEOUT_MS)        || 120000
);

// Queue middleware
const queueMiddleware = async (req, res, next) => {
  try {
    await queue.add(() => new Promise((resolve) => {
      req._queueResolve = resolve;
      next();
    }));
  } catch (err) {
    if (err.message.includes('timed out')) {
      return res.status(503).json({
        error  : 'Service busy',
        message: 'Too many requests — please try again shortly',
        waiting: queue.stats().waiting
      });
    }
    next(err);
  }
};

// Call this at end of request to release queue slot
const releaseQueue = (req) => {
  if (req._queueResolve) {
    req._queueResolve();
  }
};

module.exports = { queue, queueMiddleware, releaseQueue };