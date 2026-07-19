const { Server }     = require('socket.io');
const { v4: uuidv4 } = require('uuid');
const { configs }    = require('../config');
const { getModel }   = require('../config/db');
const rag            = require('../services/rag');

const VALID_UNIVERSES = new Set(['all', 'onepiece', 'naruto', 'bleach', 'aot', 'tokyoghoul', 'deathnote']);

function resolveUniverse(cfg, raw) {
  if (!cfg.hasUniverses) return null;
  return VALID_UNIVERSES.has(raw) ? raw : 'all';
}

function createPersonaSocket(server, appId, cfg, authSession, corsOptions) {
  const ChatSession = getModel(appId, 'ChatSession');

  const io = new Server(server, {
    path        : `/${appId}/socket.io`,
    cors        : corsOptions,
    pingTimeout : 60000,
    pingInterval: 25000,
  });

  io.use((socket, next) => authSession(socket.request, socket.request.res || {}, next));

  io.on('connection', (socket) => {
    const userId = socket.request.session?.userId || socket.handshake.auth.deviceId || null;
    console.log(`[Socket][${appId}] Connected: ${socket.id} | ${userId || 'unknown'}`);

    async function handleStream(data, streamFn, label) {
      const requestId = uuidv4().substring(0, 8);
      const trimmed   = data.question?.trim();
      const universe  = resolveUniverse(cfg, data.universe);
      if (!trimmed) { socket.emit('stream_error', { message: 'Query required' }); return; }

      console.log(`[Socket][${appId}][${requestId}] ${label}${universe ? ` [${universe}]` : ''} | ${trimmed.substring(0, 60)}`);
      let answer = '';

      try {
        const sess    = userId ? await ChatSession.findSession(userId, universe) : null;
        const history = (sess?.messages || []).slice(-10).map(m => ({ role: m.role, content: m.content }));
        const stream  = await streamFn(trimmed, history, universe);

        stream.on('data', chunk => {
          for (const line of chunk.toString().split('\n')) {
            if (!line.startsWith('data: ')) continue;
            try {
              const evt = JSON.parse(line.slice(6));
              if (evt.type === 'sources')      socket.emit('sources', { sources: evt.sources });
              if (evt.type === 'token')        { answer += evt.token; socket.emit('token', { token: evt.token }); }
              if (evt.type === 'final_answer') answer = evt.content || '';
              if (['thought', 'action', 'observation', 'final_answer'].includes(evt.type))
                socket.emit('step', { type: evt.type, content: evt.content, tool: evt.tool, input: evt.input });
              if (evt.type === 'done') {
                if (userId && answer) ChatSession.append(userId, trimmed, answer, universe).catch(() => {});
                socket.emit('done', { requestId });
              }
              if (evt.type === 'error') socket.emit('stream_error', { message: 'Generation failed' });
            } catch { }
          }
        });

        stream.on('error', () => socket.emit('stream_error', { message: 'Stream failed' }));

      } catch (err) {
        socket.emit('stream_error', { message: err.message || `${label} failed` });
      }
    }

    socket.on('chat',  data => handleStream(data, (q, h, u) => rag.chatStream(cfg.ragUrl, q, h, u),  'Chat'));
    socket.on('agent', data => handleStream(data, (q, h, u) => rag.agentStream(cfg.ragUrl, q, h, u), 'DeepScan'));
    socket.on('disconnect', reason => console.log(`[Socket][${appId}] Disconnected: ${socket.id} | ${reason}`));
  });

  return io;
}

function initSocket(server, authSession, corsOptions) {
  for (const [appId, cfg] of Object.entries(configs)) {
    createPersonaSocket(server, appId, cfg, authSession, corsOptions);
    console.log(`[Socket] ${appId} → path /${appId}/socket.io`);
  }
}

module.exports = { initSocket };
