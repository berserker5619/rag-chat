// Simple LRU cache — no external dependency needed

class LRUCache {
  constructor(maxSize, ttlSeconds) {
    this.maxSize    = maxSize;
    this.ttl        = ttlSeconds * 1000;
    this.cache      = new Map();
    this.hits       = 0;
    this.misses     = 0;
  }

  _isExpired(entry) {
    return Date.now() - entry.timestamp > this.ttl;
  }

  get(key) {
    const entry = this.cache.get(key);
    if (!entry) {
      this.misses++;
      return null;
    }
    if (this._isExpired(entry)) {
      this.cache.delete(key);
      this.misses++;
      return null;
    }
    // Move to end (most recently used)
    this.cache.delete(key);
    this.cache.set(key, entry);
    this.hits++;
    return entry.value;
  }

  set(key, value) {
    // Evict oldest if full
    if (this.cache.size >= this.maxSize) {
      const firstKey = this.cache.keys().next().value;
      this.cache.delete(firstKey);
    }
    this.cache.set(key, { value, timestamp: Date.now() });
  }

  stats() {
    const total    = this.hits + this.misses;
    const hitRate  = total > 0 ? ((this.hits / total) * 100).toFixed(1) : 0;
    return {
      size    : this.cache.size,
      maxSize : this.maxSize,
      hits    : this.hits,
      misses  : this.misses,
      hitRate : `${hitRate}%`,
      ttl     : `${this.ttl / 1000}s`
    };
  }

  clear() {
    this.cache.clear();
    this.hits   = 0;
    this.misses = 0;
  }
}

// Singleton cache instance
const cache = new LRUCache(
  parseInt(process.env.CACHE_MAX_SIZE)    || 100,
  parseInt(process.env.CACHE_TTL_SECONDS) || 300
);

// Cache key — normalize question + scope by universe
const cacheKey = (question, universe = 'all') =>
  `${universe}::${question.toLowerCase().trim().replace(/\s+/g, ' ')}`;

// Cache middleware — only caches GET-equivalent chat requests
const cacheMiddleware = (req, res, next) => {
  if (req.method !== 'POST') return next();

  const { question, history, universe = 'all' } = req.body;

  // Don't cache if conversation has history
  if (history && history.length > 0) return next();

  const key    = cacheKey(question, universe);
  const cached = cache.get(key);

  if (cached) {
    console.log(`[Cache] HIT — "${question.substring(0, 50)}"`);
    return res.json({
      ...cached,
      cached   : true,
      timestamp: new Date().toISOString()
    });
  }

  // Intercept res.json to cache the response
  const originalJson = res.json.bind(res);
  res.json = (data) => {
    if (res.statusCode === 200 && data.answer) {
      cache.set(key, data);
      console.log(`[Cache] SET — "${question.substring(0, 50)}"`);
    }
    return originalJson(data);
  };

  next();
};

module.exports = { cache, cacheMiddleware, cacheKey };