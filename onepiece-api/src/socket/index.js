const { Server }     = require('socket.io');
const { createHmac } = require('crypto');
const { v4: uuidv4 } = require('uuid');
const rag            = require('../services/rag');
const ChatSession    = require('../models/chatSession');

const ALLOWED_ORIGINS = [
  'http://localhost',
  'https://localhost',
  'http://localhost:8100',
  'https://localhost:8100',
  'capacitor://localhost',
  'ionic://localhost',
  'https://precisely-nearby-foal.ngrok-free.app',
];

function deriveKey(hourOffset = 0) {
  const hour = Math.floor(Date.now() / 3_600_000) + hourOffset;
  return createHmac('sha256', process.env.APP_SECRET).update(String(hour)).digest('hex').slice(0, 32);
}

function initSocket(server, authSession) {
  const io = new Server(server, {
    cors: {
      origin: (origin, callback) => {
        if (!origin) return callback(null, true);
        if (ALLOWED_ORIGINS.includes(origin)) return callback(null, true);
        if (origin.endsWith('.ngrok-free.app')) return callback(null, true);
        if (process.env.NODE_ENV === 'development') return callback(null, true);
        callback(new Error(`CORS blocked: ${origin}`));
      },
      credentials: true,
    },
    pingTimeout : 60000,
    pingInterval: 25000,
  });

  // ── Share express-session with Socket.IO ────────────────────────────────────
  if (authSession) {
    io.use((socket, next) => authSession(socket.request, socket.request.res || {}, next));
  }

  // ── API key auth ─────────────────────────────────────────────────────────────
  io.use((socket, next) => {
    if (!process.env.APP_SECRET) return next();
    const { apiKey } = socket.handshake.auth;
    if (apiKey === deriveKey(0) || apiKey === deriveKey(-1)) return next();
    next(new Error('Unauthorized'));
  });

  // ── Connection ───────────────────────────────────────────────────────────────
  io.on('connection', (socket) => {
    // Logged-in user takes priority; fall back to guest device UUID
    const userId = socket.request.session?.userId || socket.handshake.auth.deviceId || null;

    if (socket.request.session?.userId) {
      console.log(`[Socket] Connected: ${socket.id} | User: ${userId}`);
    } else {
      console.log(`[Socket] Connected: ${socket.id} | Guest: ${userId || 'unknown'}`);
    }

    // ── chat ─────────────────────────────────────────────────────────────────
    socket.on('chat', async ({ question, universe = 'all' } = {}) => {
      const requestId = uuidv4().substring(0, 8);
      const trimmed   = question?.trim();
      if (!trimmed) { socket.emit('stream_error', { message: 'Question required' }); return; }

      console.log(
        `[Socket][${requestId}] Chat | User: ${userId || 'anon'} | Universe: ${universe} | ` +
        `Q: "${trimmed.substring(0, 60)}"`
      );

      let fullAnswer = '';

      try {
        const sess    = userId ? await ChatSession.findOne({ userId, universe }) : null;
        const history = (sess?.messages || []).slice(-10).map(m => ({ role: m.role, content: m.content }));
        const stream  = await rag.chatStream(trimmed, history, universe);

        stream.on('data', chunk => {
          for (const line of chunk.toString().split('\n')) {
            if (!line.startsWith('data: ')) continue;
            try {
              const data = JSON.parse(line.slice(6));
              if (data.type === 'sources') socket.emit('sources', { sources: data.sources });
              if (data.type === 'token') {
                fullAnswer += data.token;
                socket.emit('token', { token: data.token });
              }
              if (data.type === 'done') {
                if (userId && fullAnswer) {
                  ChatSession.append(userId, universe, trimmed, fullAnswer).catch(() => {});
                }
                socket.emit('done', { requestId });
              }
              if (data.type === 'error') socket.emit('stream_error', { message: 'Generation failed' });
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

    // ── agent ─────────────────────────────────────────────────────────────────
    socket.on('agent', async ({ question, universe = 'all' } = {}) => {
      const requestId = uuidv4().substring(0, 8);
      const trimmed   = question?.trim();
      if (!trimmed) { socket.emit('stream_error', { message: 'Question required' }); return; }

      console.log(
        `[Socket][${requestId}] Agent | User: ${userId || 'anon'} | Universe: ${universe} | ` +
        `Q: "${trimmed.substring(0, 60)}"`
      );

      let finalAnswer = '';

      try {
        const sess    = userId ? await ChatSession.findOne({ userId, universe }) : null;
        const history = (sess?.messages || []).slice(-10).map(m => ({ role: m.role, content: m.content }));
        const stream  = await rag.agentStream(trimmed, history, universe);

        stream.on('data', chunk => {
          for (const line of chunk.toString().split('\n')) {
            if (!line.startsWith('data: ')) continue;
            try {
              const data = JSON.parse(line.slice(6));
              if (['thought', 'action', 'observation', 'final_answer'].includes(data.type)) {
                if (data.type === 'final_answer') finalAnswer = data.content || '';
                socket.emit('step', {
                  type   : data.type,
                  content: data.content,
                  tool   : data.tool,
                  input  : data.input,
                });
              }
              if (data.type === 'sources') socket.emit('sources', { sources: data.sources });
              if (data.type === 'done') {
                if (userId && finalAnswer) {
                  ChatSession.append(userId, universe, trimmed, finalAnswer).catch(() => {});
                }
                socket.emit('done', { requestId });
              }
              if (data.type === 'error') socket.emit('stream_error', { message: 'Agent failed' });
            } catch { }
          }
        });

        stream.on('error', err => {
          console.error(`[Socket][${requestId}] Agent stream error: ${err.message}`);
          socket.emit('stream_error', { message: 'Agent stream failed' });
        });

      } catch (err) {
        console.error(`[Socket][${requestId}] Agent error: ${err.message}`);
        socket.emit('stream_error', { message: err.message || 'Agent failed' });
      }
    });

    socket.on('disconnect', reason => {
      console.log(`[Socket] Disconnected: ${socket.id} | Reason: ${reason}`);
    });
  });

  return io;
}

module.exports = { initSocket };
