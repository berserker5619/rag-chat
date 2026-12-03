const axios          = require('axios');
const CircuitBreaker = require('opossum');
const config         = require('../config');

const clients = {};
const breakers = {};

function buildHeaders(extraHeaders = {}) {
  const headers = { 'Content-Type': 'application/json', ...extraHeaders };
  if (config.internalApiToken) {
    headers['X-Internal-Token'] = config.internalApiToken;
  }
  return headers;
}

const BREAKER_OPTIONS = {
  errorThresholdPercentage: 50,
  resetTimeout            : 30000,
  volumeThreshold         : 3,
  timeout                 : false,  // axios manages its own timeouts
};

function getBreaker(ragUrl) {
  if (breakers[ragUrl]) return breakers[ragUrl];
  const cb = new CircuitBreaker(fn => fn(), { ...BREAKER_OPTIONS, name: ragUrl });
  cb.on('open',     () => console.warn(`[RAG][CB] OPEN — ${ragUrl} — fast-failing requests`));
  cb.on('halfOpen', () => console.log(`[RAG][CB] HALF-OPEN — ${ragUrl} — probing`));
  cb.on('close',    () => console.log(`[RAG][CB] CLOSED — ${ragUrl} — recovered`));
  breakers[ragUrl] = cb;
  return cb;
}

function getClient(ragUrl) {
  if (clients[ragUrl]) return clients[ragUrl];

  const client = axios.create({
    baseURL: ragUrl,
    timeout: 120000,
    headers: buildHeaders(),
  });

  client.interceptors.request.use(cfg => { cfg.metadata = { startTime: Date.now() }; return cfg; });
  client.interceptors.response.use(
    res => {
      console.log(`[RAG] ${res.config.method.toUpperCase()} ${res.config.url} → ${res.status} (${Date.now() - res.config.metadata.startTime}ms)`);
      return res;
    },
    err => {
      console.error(`[RAG] Error ${err.config?.url} → ${err.response?.status || 'NO_RESPONSE'}`);
      return Promise.reject(err);
    }
  );

  clients[ragUrl] = client;
  return client;
}

const trim        = hist => hist.map(m => ({ role: m.role, content: m.content.slice(0, 9000) }));
const buildBody   = (q, hist, u, userId) => {
  const body = { question: q, history: trim(hist) };
  if (u) body.universe = u;
  if (userId) body.user_id = String(userId);
  return body;
};
const call        = (ragUrl, fn) => getBreaker(ragUrl).fire(fn);

module.exports = {
  buildHeaders,
  health    : (ragUrl)                    => call(ragUrl, () => getClient(ragUrl).get('/health').then(r => r.data)),
  healthDeep: (ragUrl)                    => call(ragUrl, () => getClient(ragUrl).get('/health/deep').then(r => r.data)),
  stats     : (ragUrl)                    => call(ragUrl, () => getClient(ragUrl).get('/stats').then(r => r.data)),
  chat      : (ragUrl, q, hist, u = null, userId = null) =>
    call(ragUrl, () => getClient(ragUrl).post('/chat', buildBody(q, hist, u, userId)).then(r => r.data)),

  chatStream: (ragUrl, q, hist = [], u = null, userId = null) =>
    call(ragUrl, () =>
      getClient(ragUrl).post(
        '/chat/stream',
        buildBody(q, hist, u, userId),
        { responseType: 'stream', timeout: 120000 }
      ).then(r => r.data)
    ),

  agentStream: (ragUrl, q, hist = [], u = null, userId = null) =>
    call(ragUrl, () =>
      getClient(ragUrl).post(
        '/agent/stream',
        buildBody(q, hist, u, userId),
        { responseType: 'stream', timeout: 600000 }
      ).then(r => r.data)
    ),
};
