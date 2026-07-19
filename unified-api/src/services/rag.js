const axios        = require('axios');
const { config }   = require('../config');

const ragClient = axios.create({
  baseURL : config.ragUrl,
  timeout : 120000,
  headers : { 'Content-Type': 'application/json' },
});

ragClient.interceptors.request.use(config => {
  config.metadata = { startTime: Date.now() };
  return config;
});

ragClient.interceptors.response.use(
  response => {
    const duration = Date.now() - response.config.metadata.startTime;
    console.log(`[RAG] ${response.config.method.toUpperCase()} ${response.config.url} → ${response.status} (${duration}ms)`);
    return response;
  },
  error => {
    console.error(`[RAG] Error ${error.config?.url} → ${error.response?.status || 'NO_RESPONSE'}`);
    return Promise.reject(error);
  }
);

const trimHistory = (history) =>
  history.map(m => ({ role: m.role, content: m.content.slice(0, 9000) }));

const withUniverse = (body, universe) =>
  universe ? { ...body, universe } : body;

const health     = async ()                          => (await ragClient.get('/health')).data;
const healthDeep = async ()                          => (await ragClient.get('/health/deep')).data;
const stats      = async ()                          => (await ragClient.get('/stats')).data;
const chat       = async (q, history, universe=null) =>
  (await ragClient.post('/chat', withUniverse({ question: q, history: trimHistory(history) }, universe))).data;

const chatStream = async (question, history = [], universe = null) => {
  const response = await ragClient.post(
    '/chat/stream',
    withUniverse({ question, history: trimHistory(history) }, universe),
    { responseType: 'stream', timeout: 120000 }
  );
  return response.data;
};

const agentStream = async (question, history = [], universe = null) => {
  const response = await ragClient.post(
    '/agent/stream',
    withUniverse({ question, history: trimHistory(history) }, universe),
    { responseType: 'stream', timeout: 600000 }
  );
  return response.data;
};

module.exports = { health, healthDeep, stats, chat, chatStream, agentStream };
