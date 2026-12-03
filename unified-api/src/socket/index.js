const { Server }     = require('socket.io');
const { v4: uuidv4 } = require('uuid');
const { configs }    = require('../config');
const { getModel }   = require('../config/db');
const rag            = require('../services/rag');

function resolveUniverse(cfg, raw) {
  if (!cfg.hasUniverses) return null;
  const valid = new Set(cfg.universes || ['all']);
  return valid.has(raw) ? raw : 'all';
}

async function appendWithRetry(ChatSession, appId, userId, question, answer, universe, retries = 2) {
  for (let attempt = 0; attempt <= retries; attempt++) {
    try {
      await ChatSession.append(userId, question, answer, universe);
      return;
    } catch (err) {
      if (attempt === retries)
        console.error(`[Socket][${appId}] Append failed after ${retries + 1} attempts: ${err.message}`);
    }
  }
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
    const userId = socket.request.session?.userId || null;
    console.log(`[Socket][${appId}] Connected: ${socket.id} | ${userId || 'guest'}`);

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
        const stream  = await streamFn(trimmed, history, universe, userId);

        // Emit 'done' + persist exactly once. The /chat/stream endpoint sends an
        // explicit {type:'done'} event; the /agent/stream endpoint does NOT — it
        // just closes the stream after the final_answer step. Without treating
        // stream end as completion, agent responses never clear their streaming
        // state on the client and are never saved to history.
        let finished = false;
        const finish = () => {
          if (finished) return;
          finished = true;
          if (userId && answer) appendWithRetry(ChatSession, appId, userId, trimmed, answer, universe);
          socket.emit('done', { requestId });
        };

        stream.on('data', chunk => {
          for (const line of chunk.toString().split('\n')) {
            if (!line.startsWith('data: ')) continue;
            try {
              const evt = JSON.parse(line.slice(6));
              if (evt.type === 'sources')      socket.emit('sources', { sources: evt.sources });
              // Chat stream emits 'token'; agent stream emits 'answer_token' — forward both.
              if (evt.type === 'token' || evt.type === 'answer_token') {
                answer += evt.token || '';
                socket.emit('token', { token: evt.token || '' });
              }
              if (evt.type === 'final_answer') answer = evt.content || '';
              if (['thought', 'action', 'observation', 'final_answer'].includes(evt.type))
                socket.emit('step', { type: evt.type, content: evt.content, tool: evt.tool, input: evt.input });
              if (evt.type === 'done') finish();
              if (evt.type === 'error') socket.emit('stream_error', { message: 'Generation failed' });
            } catch { }
          }
        });

        // Agent stream has no 'done' event — its close IS the completion signal.
        stream.on('end', finish);
        stream.on('error', () => socket.emit('stream_error', { message: 'Stream failed' }));

      } catch (err) {
        const msg = err.message?.includes('open') ? 'RAG service unavailable — try again shortly' : (err.message || `${label} failed`);
        socket.emit('stream_error', { message: msg });
      }
    }

    socket.on('chat',  data => handleStream(data, (q, h, u, uid) => rag.chatStream(cfg.ragUrl, q, h, u, uid),  'Chat'));
    socket.on('agent', data => handleStream(data, (q, h, u, uid) => rag.agentStream(cfg.ragUrl, q, h, u, uid), 'DeepScan'));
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
