const { Server }     = require('socket.io');
const { v4: uuidv4 } = require('uuid');
const rag            = require('../services/rag');
const ChatSession    = require('../models/chatSession');
const { config }     = require('../config');

const isProd = process.env.NODE_ENV === 'production';

const _defaultOrigins = [
  'http://localhost:8100', 'https://localhost:8100',
  'http://localhost:8101', 'https://localhost:8101',
  'capacitor://localhost', 'ionic://localhost',
];

function initSocket(server, authSession) {
  const allowedOrigins = (process.env.ALLOWED_ORIGINS || '')
    .split(',').map(o => o.trim()).filter(Boolean)
    .concat(_defaultOrigins);

  const io = new Server(server, {
    cors: {
      origin: (origin, callback) => {
        if (!origin) return callback(null, true);
        if (allowedOrigins.includes(origin)) return callback(null, true);
        if (!isProd && (origin.endsWith('.ngrok-free.app') || origin.endsWith('.trycloudflare.com'))) return callback(null, true);
        if (!isProd) return callback(null, true);
        callback(new Error(`CORS blocked: ${origin}`));
      },
      credentials: true,
    },
    pingTimeout : 60000,
    pingInterval: 25000,
  });

  if (authSession) {
    io.use((socket, next) => authSession(socket.request, socket.request.res || {}, next));
  }

  io.on('connection', (socket) => {
    const userId = socket.request.session?.userId || socket.handshake.auth.deviceId || null;
    console.log(`[Socket] Connected: ${socket.id} | ${socket.request.session?.userId ? 'User' : 'Guest'}: ${userId || 'unknown'}`);

    // ── chat ──────────────────────────────────────────────────────────────────
    socket.on('chat', async (data = {}) => {
      const requestId = uuidv4().substring(0, 8);
      const trimmed   = data.question?.trim();
      const universe  = resolveUniverse(data.universe);
      if (!trimmed) { socket.emit('stream_error', { message: 'Query required' }); return; }

      console.log(`[Socket][${requestId}] Chat${universe ? ` [${universe}]` : ''} | ${trimmed.substring(0, 60)}`);
      let fullAnswer = '';

      try {
        const sess    = userId ? await ChatSession.findSession(userId, universe) : null;
        const history = (sess?.messages || []).slice(-10).map(m => ({ role: m.role, content: m.content }));
        const stream  = await rag.chatStream(trimmed, history, universe);

        stream.on('data', chunk => {
          for (const line of chunk.toString().split('\n')) {
            if (!line.startsWith('data: ')) continue;
            try {
              const evt = JSON.parse(line.slice(6));
              if (evt.type === 'sources') socket.emit('sources', { sources: evt.sources });
              if (evt.type === 'token') {
                fullAnswer += evt.token;
                socket.emit('token', { token: evt.token });
              }
              if (evt.type === 'done') {
                if (userId && fullAnswer) ChatSession.append(userId, trimmed, fullAnswer, universe).catch(() => {});
                socket.emit('done', { requestId });
              }
              if (evt.type === 'error') socket.emit('stream_error', { message: 'Generation failed' });
            } catch { }
          }
        });

        stream.on('error', err => {
          console.error(`[Socket][${requestId}] Stream error: ${err.message}`);
          socket.emit('stream_error', { message: 'Stream failed' });
        });

      } catch (err) {
        console.error(`[Socket][${requestId}] Chat error: ${err.message}`);
        socket.emit('stream_error', { message: err.message || 'Chat failed' });
      }
    });

    // ── agent (deep scan) ────────────────────────────────────────────────────
    socket.on('agent', async (data = {}) => {
      const requestId = uuidv4().substring(0, 8);
      const trimmed   = data.question?.trim();
      const universe  = resolveUniverse(data.universe);
      if (!trimmed) { socket.emit('stream_error', { message: 'Query required' }); return; }

      console.log(`[Socket][${requestId}] DeepScan${universe ? ` [${universe}]` : ''} | ${trimmed.substring(0, 60)}`);
      let finalAnswer = '';

      try {
        const sess    = userId ? await ChatSession.findSession(userId, universe) : null;
        const history = (sess?.messages || []).slice(-10).map(m => ({ role: m.role, content: m.content }));
        const stream  = await rag.agentStream(trimmed, history, universe);

        stream.on('data', chunk => {
          for (const line of chunk.toString().split('\n')) {
            if (!line.startsWith('data: ')) continue;
            try {
              const evt = JSON.parse(line.slice(6));
              if (['thought', 'action', 'observation', 'final_answer'].includes(evt.type)) {
                if (evt.type === 'final_answer') finalAnswer = evt.content || '';
                socket.emit('step', { type: evt.type, content: evt.content, tool: evt.tool, input: evt.input });
              }
              if (evt.type === 'sources') socket.emit('sources', { sources: evt.sources });
              if (evt.type === 'done') {
                if (userId && finalAnswer) ChatSession.append(userId, trimmed, finalAnswer, universe).catch(() => {});
                socket.emit('done', { requestId });
              }
              if (evt.type === 'error') socket.emit('stream_error', { message: 'Deep scan failed' });
            } catch { }
          }
        });

        stream.on('error', () => {
          socket.emit('stream_error', { message: 'Deep scan stream failed' });
        });

      } catch (err) {
        socket.emit('stream_error', { message: err.message || 'Deep scan failed' });
      }
    });

    socket.on('disconnect', reason => {
      console.log(`[Socket] Disconnected: ${socket.id} | ${reason}`);
    });
  });

  return io;
}

// Validate and normalise universe value from untrusted client input
const VALID_UNIVERSES = new Set(
  config.hasUniverses
    ? ['all', 'onepiece', 'naruto', 'bleach', 'aot', 'tokyoghoul', 'deathnote']
    : []
);

function resolveUniverse(raw) {
  if (!config.hasUniverses) return null;
  return VALID_UNIVERSES.has(raw) ? raw : 'all';
}

module.exports = { initSocket };
