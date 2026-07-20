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
      this.active < this.maxConcurrent ? this._run(task) : this.queue.push(task);
    });
  }

  async _run(task) {
    this.active++;
    const elapsed   = Date.now() - task.enqueued;
    const remaining = this.timeoutMs - elapsed;
    if (remaining <= 0) {
      this.active--; this.rejected++;
      task.reject(new Error('Request timed out in queue'));
      this._next();
      return;
    }
    try {
      const result = await Promise.race([
        task.fn(),
        new Promise((_, rej) => setTimeout(() => rej(new Error('Request timed out')), remaining)),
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
    if (this.queue.length > 0 && this.active < this.maxConcurrent) this._run(this.queue.shift());
  }

  stats() {
    return { active: this.active, waiting: this.queue.length, maxConcurrent: this.maxConcurrent, processed: this.processed, rejected: this.rejected };
  }
}

function createQueue(cfg) {
  const q = new RequestQueue(cfg.queueMax, cfg.queueTimeout);

  const middleware = async (req, res, next) => {
    try {
      await q.add(() => new Promise(resolve => {
        res.on('finish', resolve);
        res.on('close',  resolve);
        next();
      }));
    } catch (err) {
      if (err.message.includes('timed out')) {
        return res.status(503).json({ error: 'Service busy', message: 'Too many requests — please try again shortly', waiting: q.stats().waiting });
      }
      next(err);
    }
  };

  return { middleware, stats: () => q.stats() };
}

module.exports = { createQueue };
