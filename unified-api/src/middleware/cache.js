class LRUCache {
  constructor(maxSize, ttlSeconds) {
    this.maxSize = maxSize;
    this.ttl     = ttlSeconds * 1000;
    this.cache   = new Map();
    this.hits    = 0;
    this.misses  = 0;
  }

  _isExpired(entry) { return Date.now() - entry.timestamp > this.ttl; }

  get(key) {
    const entry = this.cache.get(key);
    if (!entry) { this.misses++; return null; }
    if (this._isExpired(entry)) { this.cache.delete(key); this.misses++; return null; }
    this.cache.delete(key);
    this.cache.set(key, entry);
    this.hits++;
    return entry.value;
  }

  set(key, value) {
    if (this.cache.size >= this.maxSize) this.cache.delete(this.cache.keys().next().value);
    this.cache.set(key, { value, timestamp: Date.now() });
  }

  stats() {
    const total = this.hits + this.misses;
    return {
      size   : this.cache.size,
      maxSize: this.maxSize,
      hits   : this.hits,
      misses : this.misses,
      hitRate: total > 0 ? `${((this.hits / total) * 100).toFixed(1)}%` : '0%',
      ttl    : `${this.ttl / 1000}s`,
    };
  }

  clear() { this.cache.clear(); this.hits = 0; this.misses = 0; }
}

const cacheKey = (question, universe = 'all') =>
  `${universe}::${question.toLowerCase().trim().replace(/\s+/g, ' ')}`;

function createCache(cfg) {
  const lru = new LRUCache(cfg.cacheMax, cfg.cacheTtl);

  const middleware = (req, res, next) => {
    if (req.method !== 'POST') return next();
    const { question, history, universe = 'all' } = req.body;
    if (history && history.length > 0) return next();

    const key    = cacheKey(question, universe);
    const cached = lru.get(key);
    if (cached) {
      console.log(`[Cache] HIT — "${question.substring(0, 50)}"`);
      return res.json({ ...cached, cached: true, timestamp: new Date().toISOString() });
    }

    const originalJson = res.json.bind(res);
    res.json = (data) => {
      if (res.statusCode === 200 && data.answer) {
        lru.set(key, data);
        console.log(`[Cache] SET — "${question.substring(0, 50)}"`);
      }
      return originalJson(data);
    };
    next();
  };

  return { middleware, stats: () => lru.stats(), clear: () => lru.clear() };
}

module.exports = { createCache, cacheKey };
