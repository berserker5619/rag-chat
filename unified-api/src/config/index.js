const APP_ID = process.env.APP_ID || 'darkarchive';

if (!['darkarchive', 'otakuai'].includes(APP_ID)) {
  console.error(`[Config] Unknown APP_ID: "${APP_ID}". Valid values: darkarchive, otakuai`);
  process.exit(1);
}

// Shared features — both personas get cache, queue, and the same rate limit
const shared = {
  hasCache     : true,
  hasQueue     : true,
  rateLimitMax : parseInt(process.env.RATE_LIMIT_MAX_REQUESTS) || 20,
  cacheTtl     : parseInt(process.env.CACHE_TTL_SECONDS)       || 300,
  cacheMax     : parseInt(process.env.CACHE_MAX_SIZE)          || 100,
  queueMax     : parseInt(process.env.MAX_CONCURRENT_REQUESTS) || 2,
  queueTimeout : parseInt(process.env.QUEUE_TIMEOUT_MS)        || 120000,
};

// Only db, RAG endpoint, and universe dimension differ
const configs = {
  darkarchive: {
    ...shared,
    dbName      : process.env.MONGO_DB        || 'foundation',
    ragUrl      : process.env.RAG_SERVICE_URL || 'http://localhost:8001',
    hasUniverses: false,
  },
  otakuai: {
    ...shared,
    dbName      : process.env.MONGO_DB        || 'otakuai',
    ragUrl      : process.env.RAG_SERVICE_URL || 'http://localhost:8000',
    hasUniverses: true,
  },
};

const config = configs[APP_ID];

console.log(`[Config] APP_ID=${APP_ID} | db=${config.dbName} | rag=${config.ragUrl}`);

module.exports = { APP_ID, config };
