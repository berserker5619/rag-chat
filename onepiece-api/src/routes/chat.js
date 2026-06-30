const express        = require('express');
const router         = express.Router();
const { v4: uuidv4 } = require('uuid');
const rag            = require('../services/rag');
const ChatSession    = require('../models/chatSession');
const { cacheMiddleware } = require('../middleware/cache');
const { queueMiddleware, releaseQueue } = require('../middleware/queue');

// Resolve the user identifier: auth user takes priority over device UUID
function resolveUserId(req) {
  return req.session?.userId || req.deviceId || null;
}

async function getHistory(userId, universe) {
  if (!userId) return [];
  const sess = await ChatSession.findOne({ userId, universe });
  return (sess?.messages || []).slice(-10).map(m => ({ role: m.role, content: m.content }));
}

// ── Input validation ────────────────────────────────────────────────────────

const validateQuestion = (req, res, next) => {
  const { question } = req.body;

  if (!question || typeof question !== 'string') {
    return res.status(400).json({
      error  : 'Invalid request',
      message: 'Question is required'
    });
  }

  const trimmed = question.trim();

  if (trimmed.length < 2) {
    return res.status(400).json({
      error  : 'Invalid request',
      message: 'Question too short'
    });
  }

  if (trimmed.length > 500) {
    return res.status(400).json({
      error  : 'Invalid request',
      message: 'Question too long — max 500 characters'
    });
  }

  const dangerous = [
    'ignore previous instructions',
    'ignore all instructions',
    'forget everything',
    'act as',
    'jailbreak'
  ];

  const lower = trimmed.toLowerCase();
  for (const phrase of dangerous) {
    if (lower.includes(phrase)) {
      return res.status(400).json({
        error  : 'Invalid input',
        message: 'Invalid question format'
      });
    }
  }

  req.body.question = trimmed;
  next();
};

// ── POST /chat — simple (no streaming) ─────────────────────────────────────

router.post(
  '/',
  validateQuestion,
  cacheMiddleware,
  queueMiddleware,
  async (req, res) => {
    const requestId = uuidv4().substring(0, 8);
    const { question, universe = 'all' } = req.body;
    const userId = resolveUserId(req);

    console.log(
      `[${requestId}] Chat | User: ${userId || 'anon'} | Universe: ${universe} | ` +
      `Q: "${question.substring(0, 60)}"`
    );

    try {
      const history = await getHistory(userId, universe);
      const result  = await rag.chat(question, history, universe);

      if (userId && result.answer) {
        ChatSession.append(userId, universe, question, result.answer).catch(() => {});
      }

      releaseQueue(req);

      return res.json({
        requestId,
        answer   : result.answer,
        sources  : result.sources,
        cached   : false,
        timestamp: new Date().toISOString()
      });

    } catch (err) {
      releaseQueue(req);
      console.error(`[${requestId}] Error: ${err.message}`);

      if (err.code === 'ECONNREFUSED') {
        return res.status(503).json({ error: 'Service unavailable', message: 'RAG service is not running' });
      }
      if (err.code === 'ECONNABORTED') {
        return res.status(504).json({ error: 'Timeout', message: 'Request took too long — try a simpler question' });
      }

      return res.status(500).json({ error: 'Internal server error', message: 'Something went wrong' });
    }
  }
);

// ── POST /chat/stream — streaming ──────────────────────────────────────────

router.post(
  '/stream',
  validateQuestion,
  queueMiddleware,
  async (req, res) => {
    const requestId = uuidv4().substring(0, 8);
    const { question, universe = 'all' } = req.body;
    const userId = resolveUserId(req);

    console.log(
      `[${requestId}] Stream | User: ${userId || 'anon'} | Universe: ${universe} | ` +
      `Q: "${question.substring(0, 60)}"`
    );

    res.setHeader('Content-Type',     'text/event-stream');
    res.setHeader('Cache-Control',    'no-cache');
    res.setHeader('Connection',       'keep-alive');
    res.setHeader('X-Accel-Buffering','no');
    res.flushHeaders();

    let fullAnswer = '';

    try {
      const history = await getHistory(userId, universe);
      const stream  = await rag.chatStream(question, history, universe);

      stream.on('data', chunk => {
        const lines = chunk.toString().split('\n');
        for (const line of lines) {
          if (!line.startsWith('data: ')) continue;
          try {
            const data = JSON.parse(line.slice(6));

            if (data.type === 'sources') {
              res.write(`data: ${JSON.stringify({ type: 'sources', sources: data.sources })}\n\n`);
            }
            if (data.type === 'token') {
              fullAnswer += data.token;
              res.write(`data: ${JSON.stringify({ type: 'token', token: data.token })}\n\n`);
            }
            if (data.type === 'done') {
              if (userId && fullAnswer) {
                ChatSession.append(userId, universe, question, fullAnswer).catch(() => {});
              }
              res.write(`data: ${JSON.stringify({ type: 'done', requestId })}\n\n`);
              releaseQueue(req);
              res.end();
            }
            if (data.type === 'error') {
              res.write(`data: ${JSON.stringify({ type: 'error', message: 'Generation failed' })}\n\n`);
              releaseQueue(req);
              res.end();
            }
          } catch { }
        }
      });

      stream.on('error', err => {
        console.error(`[${requestId}] Stream error: ${err.message}`);
        res.write(`data: ${JSON.stringify({ type: 'error', message: 'Stream failed' })}\n\n`);
        releaseQueue(req);
        res.end();
      });

      stream.on('end', () => {
        releaseQueue(req);
        if (!res.writableEnded) res.end();
      });

      req.on('close', () => {
        releaseQueue(req);
        stream.destroy();
      });

    } catch (err) {
      releaseQueue(req);
      console.error(`[${requestId}] Error: ${err.message}`);
      res.write(`data: ${JSON.stringify({ type: 'error', message: 'Service unavailable' })}\n\n`);
      res.end();
    }
  }
);

// ── POST /agent — agent (non-streaming) ───────────────────────────────────

router.post(
  '/agent',
  validateQuestion,
  async (req, res) => {
    const requestId = uuidv4().substring(0, 8);
    const { question, universe = 'all' } = req.body;
    const userId = resolveUserId(req);

    console.log(`[${requestId}] Agent | User: ${userId || 'anon'} | Universe: ${universe} | Q: "${question.substring(0, 60)}"`);

    try {
      const history  = await getHistory(userId, universe);
      const response = await rag.agentChat(question, history, universe);
      if (userId && response.answer) {
        ChatSession.append(userId, universe, question, response.answer).catch(() => {});
      }
      return res.json(response);
    } catch (err) {
      console.error(`[${requestId}] Agent error: ${err.message}`);
      return res.status(503).json({ error: 'Agent unavailable', message: err.message });
    }
  }
);

// ── POST /agent/stream — agent SSE ─────────────────────────────────────────

router.post(
  '/agent/stream',
  validateQuestion,
  async (req, res) => {
    const requestId = uuidv4().substring(0, 8);
    const { question, universe = 'all' } = req.body;
    const userId = resolveUserId(req);

    console.log(
      `[${requestId}] Agent stream | User: ${userId || 'anon'} | Universe: ${universe} | Q: "${question.substring(0, 60)}"`
    );

    res.setHeader('Content-Type',     'text/event-stream');
    res.setHeader('Cache-Control',    'no-cache');
    res.setHeader('Connection',       'keep-alive');
    res.setHeader('X-Accel-Buffering','no');
    res.flushHeaders();

    let finalAnswer = '';

    try {
      const history = await getHistory(userId, universe);
      const stream  = await rag.agentStream(question, history, universe);

      stream.on('data', chunk => {
        const text = chunk.toString();
        if (text.trim()) res.write(text);

        for (const line of text.split('\n')) {
          if (!line.startsWith('data: ')) continue;
          try {
            const data = JSON.parse(line.slice(6));
            if (data.type === 'final_answer') finalAnswer = data.content || '';
          } catch { }
        }
      });

      stream.on('error', err => {
        console.error(`[${requestId}] Agent stream error: ${err.message}`);
        res.write(`data: ${JSON.stringify({ type: 'error', content: 'Stream failed' })}\n\n`);
        res.end();
      });

      stream.on('end', () => {
        if (userId && finalAnswer) {
          ChatSession.append(userId, universe, question, finalAnswer).catch(() => {});
        }
        if (!res.writableEnded) res.end();
      });

      req.on('close', () => stream.destroy());

    } catch (err) {
      console.error(`[${requestId}] Agent error: ${err.message}`);
      res.write(`data: ${JSON.stringify({ type: 'error', content: 'Service unavailable' })}\n\n`);
      res.end();
    }
  }
);

// ── GET /chat/session — restore history (all universes) ────────────────────

router.get('/session', async (req, res) => {
  const userId = resolveUserId(req);
  if (!userId) return res.json({ history: [] });

  try {
    const sessions = await ChatSession.find({ userId });
    const history  = sessions
      .flatMap(s => s.messages.map(m => ({
        role     : m.role,
        content  : m.content,
        universe : s.universe,
        timestamp: m.timestamp,
      })))
      .sort((a, b) => new Date(a.timestamp) - new Date(b.timestamp));

    res.json({ history });
  } catch (err) {
    console.error('[Chat] Session restore error:', err.message);
    res.json({ history: [] });
  }
});

// ── DELETE /chat/session — clear history ────────────────────────────────────

router.delete('/session', async (req, res) => {
  const userId = resolveUserId(req);
  if (userId) {
    await ChatSession.deleteMany({ userId }).catch(() => {});
    console.log(`[Session] Cleared: ${userId}`);
  }
  res.json({ message: 'Session cleared', timestamp: new Date().toISOString() });
});

module.exports = router;
