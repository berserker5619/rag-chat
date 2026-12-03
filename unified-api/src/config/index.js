const shared = {
  hasCache     : true,
  hasQueue     : true,
  rateLimitMax : parseInt(process.env.RATE_LIMIT_MAX_REQUESTS) || 20,
  cacheTtl     : parseInt(process.env.CACHE_TTL_SECONDS)       || 300,
  cacheMax     : parseInt(process.env.CACHE_MAX_SIZE)          || 100,
  queueMax     : parseInt(process.env.MAX_CONCURRENT_REQUESTS) || 2,
  queueTimeout : parseInt(process.env.QUEUE_TIMEOUT_MS)        || 120000,
};

const RAG_SERVICE_URL = (process.env.RAG_SERVICE_URL || 'http://127.0.0.1:8000').replace(/\/+$/, '');

const configs = {
  darkarchive: {
    ...shared,
    dbName      : process.env.DARKARCHIVE_MONGO_DB || 'foundation',
    ragUrl      : process.env.FOUNDATION_RAG_URL || process.env.DARKARCHIVE_RAG_URL || `${RAG_SERVICE_URL}/darkarchive`,
    hasUniverses: false,
  },
  otakuai: {
    ...shared,
    dbName      : process.env.OTAKUAI_MONGO_DB || 'otakuai',
    ragUrl      : process.env.ONEPIECE_RAG_URL || process.env.OTAKUAI_RAG_URL || `${RAG_SERVICE_URL}/otakuai`,
    hasUniverses: true,
    universes   : ['all', 'onepiece', 'naruto', 'bleach', 'aot', 'tokyoghoul', 'deathnote'],
  },
  omniverse: {
    ...shared,
    dbName      : process.env.OMNIVERSE_MONGO_DB || 'omniverse',
    ragUrl      : process.env.OMNIVERSE_RAG_URL || `${RAG_SERVICE_URL}/omniverse`,
    hasUniverses: true,
    universes   : ['all', 'starwars', 'marvel', 'dc'],
  },
};

const internalApiToken = process.env.INTERNAL_API_TOKEN || '';

module.exports = { configs, internalApiToken };
