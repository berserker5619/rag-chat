const axios = require('axios');

const clients = {};

function getClient(ragUrl) {
  if (clients[ragUrl]) return clients[ragUrl];

  const client = axios.create({
    baseURL: ragUrl,
    timeout: 120000,
    headers: { 'Content-Type': 'application/json' },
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

const trim = hist => hist.map(m => ({ role: m.role, content: m.content.slice(0, 9000) }));
const withUniverse = (body, u) => u ? { ...body, universe: u } : body;

module.exports = {
  health    : (ragUrl)                    => getClient(ragUrl).get('/health').then(r => r.data),
  healthDeep: (ragUrl)                    => getClient(ragUrl).get('/health/deep').then(r => r.data),
  stats     : (ragUrl)                    => getClient(ragUrl).get('/stats').then(r => r.data),
  chat      : (ragUrl, q, hist, u = null) => getClient(ragUrl).post('/chat', withUniverse({ question: q, history: trim(hist) }, u)).then(r => r.data),

  chatStream: async (ragUrl, q, hist = [], u = null) => {
    const res = await getClient(ragUrl).post(
      '/chat/stream',
      withUniverse({ question: q, history: trim(hist) }, u),
      { responseType: 'stream', timeout: 120000 }
    );
    return res.data;
  },

  agentStream: async (ragUrl, q, hist = [], u = null) => {
    const res = await getClient(ragUrl).post(
      '/agent/stream',
      withUniverse({ question: q, history: trim(hist) }, u),
      { responseType: 'stream', timeout: 600000 }
    );
    return res.data;
  },
};
