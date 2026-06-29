const axios = require('axios');

const RAG_URL = process.env.RAG_SERVICE_URL || 'http://localhost:8000';

// ── Axios instance with defaults ───────────────────────────────────────────

const ragClient = axios.create({
  baseURL       : RAG_URL,
  timeout       : 120000,
  headers       : { 'Content-Type': 'application/json' }
});

// ── Request interceptor — log outgoing ─────────────────────────────────────

ragClient.interceptors.request.use(config => {
  config.metadata = { startTime: Date.now() };
  return config;
});

// ── Response interceptor — log timing ──────────────────────────────────────

ragClient.interceptors.response.use(
  response => {
    const duration = Date.now() - response.config.metadata.startTime;
    console.log(
      `[RAG] ${response.config.method.toUpperCase()} ` +
      `${response.config.url} → ${response.status} (${duration}ms)`
    );
    return response;
  },
  error => {
    const duration = error.config?.metadata
      ? Date.now() - error.config.metadata.startTime
      : 0;
    console.error(
      `[RAG] Error ${error.config?.url} → ` +
      `${error.response?.status || 'NO_RESPONSE'} (${duration}ms)`
    );
    return Promise.reject(error);
  }
);

// ── Health check ───────────────────────────────────────────────────────────

const health = async () => {
  const response = await ragClient.get('/health');
  return response.data;
};

const healthDeep = async () => {
  const response = await ragClient.get('/health/deep');
  return response.data;
};

// ── Stats ──────────────────────────────────────────────────────────────────

const stats = async () => {
  const response = await ragClient.get('/stats');
  return response.data;
};

// ── Simple chat ────────────────────────────────────────────────────────────

const chat = async (question, history = [], universe = 'all') => {
  const response = await ragClient.post('/chat', { question, history, universe });
  return response.data;
};

// ── Streaming chat ─────────────────────────────────────────────────────────

const chatStream = async (question, history = [], universe = 'all') => {
  const response = await ragClient.post('/chat/stream', {
    question,
    history : history.map(m => ({ role: m.role, content: m.content.slice(0, 9000) })),
    universe
  }, {
    responseType: 'stream',
    timeout     : 120000
  });
  return response.data;
};

// ── Agent (non-streaming) ────────────────────────────────────────────────────

const agentChat = async (question, history = [], universe = 'all') => {
  const response = await ragClient.post('/agent', { question, history, universe }, {
    timeout: 600000
  });
  return response.data;
};

// ── Agent stream ────────────────────────────────────────────────────────────

const agentStream = async (question, history = [], universe = 'all') => {
  const response = await ragClient.post('/agent/stream', {
    question,
    history : history.map(m => ({ role: m.role, content: m.content.slice(0, 9000) })),
    universe
  }, {
    responseType: 'stream',
    timeout     : 600000
  });
  return response.data;
};

module.exports = { health, healthDeep, stats, chat, chatStream, agentChat, agentStream };