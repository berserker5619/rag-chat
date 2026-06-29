const express        = require('express');
const router         = express.Router();
const { v4: uuidv4 } = require('uuid');
const rag            = require('../services/rag');
const { cacheMiddleware } = require('../middleware/cache');
const { queueMiddleware, releaseQueue } = require('../middleware/queue');
const { store }      = require('../middleware/session');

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

  // Prompt injection guard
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
    const sessionId    = req.chatSessionId;
    const session      = req.chatSession;

    console.log(
      `[${requestId}] Chat | Session: ${sessionId} | Universe: ${universe} | ` +
      `Q: "${question.substring(0, 60)}"`
    );

    try {
      const result = await rag.chat(question, session?.history || [], universe);

      // Save to session history
      if (session) {
        store.addMessage(sessionId, question, result.answer);
      }

      releaseQueue(req);

      return res.json({
        requestId,
        sessionId,
        answer   : result.answer,
        sources  : result.sources,
        cached   : false,
        timestamp: new Date().toISOString()
      });

    } catch (err) {
      releaseQueue(req);
      console.error(`[${requestId}] Error: ${err.message}`);

      if (err.code === 'ECONNREFUSED') {
        return res.status(503).json({
          error  : 'Service unavailable',
          message: 'RAG service is not running'
        });
      }

      if (err.code === 'ECONNABORTED') {
        return res.status(504).json({
          error  : 'Timeout',
          message: 'Request took too long — try a simpler question'
        });
      }

      return res.status(500).json({
        error  : 'Internal server error',
        message: 'Something went wrong'
      });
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
    const sessionId    = req.chatSessionId;
    const session      = req.chatSession;

    console.log(
      `[${requestId}] Stream | Session: ${sessionId} | Universe: ${universe} | ` +
      `Q: "${question.substring(0, 60)}"`
    );

    // SSE headers
    res.setHeader('Content-Type',     'text/event-stream');
    res.setHeader('Cache-Control',    'no-cache');
    res.setHeader('Connection',       'keep-alive');
    res.setHeader('X-Accel-Buffering','no');
    res.setHeader('x-session-id',     sessionId);
    res.flushHeaders();

    let fullAnswer = '';

    try {
      const stream = await rag.chatStream(
        question,
        session?.history || [],
        universe
      );

      stream.on('data', chunk => {
        const lines = chunk.toString().split('\n');
        for (const line of lines) {
          if (!line.startsWith('data: ')) continue;
          try {
            const data = JSON.parse(line.slice(6));

            if (data.type === 'sources') {
              res.write(`data: ${JSON.stringify({
                type   : 'sources',
                sources: data.sources
              })}\n\n`);
            }

            if (data.type === 'token') {
              fullAnswer += data.token;
              res.write(`data: ${JSON.stringify({
                type : 'token',
                token: data.token
              })}\n\n`);
            }

            if (data.type === 'done') {
              // Save to session
              if (session && fullAnswer) {
                store.addMessage(sessionId, question, fullAnswer);
              }
              res.write(`data: ${JSON.stringify({
                type     : 'done',
                requestId: requestId
              })}\n\n`);
              releaseQueue(req);
              res.end();
            }

            if (data.type === 'error') {
              res.write(`data: ${JSON.stringify({
                type   : 'error',
                message: 'Generation failed'
              })}\n\n`);
              releaseQueue(req);
              res.end();
            }

          } catch (e) {
            // Skip malformed chunks
          }
        }
      });

      stream.on('error', err => {
        console.error(`[${requestId}] Stream error: ${err.message}`);
        res.write(`data: ${JSON.stringify({
          type   : 'error',
          message: 'Stream failed'
        })}\n\n`);
        releaseQueue(req);
        res.end();
      });

      stream.on('end', () => {
        releaseQueue(req);
        if (!res.writableEnded) res.end();
      });

      // Handle client disconnect
      req.on('close', () => {
        console.log(`[${requestId}] Client disconnected`);
        releaseQueue(req);
        stream.destroy();
      });

    } catch (err) {
      releaseQueue(req);
      console.error(`[${requestId}] Error: ${err.message}`);
      res.write(`data: ${JSON.stringify({
        type   : 'error',
        message: 'Service unavailable'
      })}\n\n`);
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
    const sessionId = req.chatSessionId;
    const session   = req.chatSession;

    console.log(`[${requestId}] Agent | Session: ${sessionId} | Universe: ${universe} | Q: "${question.substring(0, 60)}"`);

    try {
      const response = await rag.agentChat(question, session?.history || [], universe);
      if (session && response.answer) {
        store.addMessage(sessionId, question, response.answer);
      }
      res.setHeader('x-session-id', sessionId);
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
    const requestId  = uuidv4().substring(0, 8);
    const { question, universe = 'all' } = req.body;
    const sessionId    = req.chatSessionId;
    const session      = req.chatSession;

    console.log(
      `[${requestId}] Agent stream | Session: ${sessionId} | Universe: ${universe} | Q: "${question.substring(0, 60)}"`
    );

    res.setHeader('Content-Type',     'text/event-stream');
    res.setHeader('Cache-Control',    'no-cache');
    res.setHeader('Connection',       'keep-alive');
    res.setHeader('X-Accel-Buffering','no');
    res.setHeader('x-session-id',     sessionId);
    res.flushHeaders();

    let finalAnswer = '';

    try {
      const stream = await rag.agentStream(question, session?.history || [], universe);

      stream.on('data', chunk => {
        const text = chunk.toString();
        if (text.trim()) res.write(text);

        // Parse events to capture final answer for session history
        for (const line of text.split('\n')) {
          if (!line.startsWith('data: ')) continue;
          try {
            const data = JSON.parse(line.slice(6));
            if (data.type === 'final_answer') finalAnswer = data.content || '';
          } catch (e) { /* skip malformed */ }
        }
      });

      stream.on('error', err => {
        console.error(`[${requestId}] Agent stream error: ${err.message}`);
        res.write(`data: ${JSON.stringify({ type: 'error', content: 'Stream failed' })}\n\n`);
        res.end();
      });

      stream.on('end', () => {
        if (finalAnswer && session) {
          store.addMessage(sessionId, question, finalAnswer);
        }
        if (!res.writableEnded) res.end();
      });

      req.on('close', () => {
        console.log(`[${requestId}] Agent client disconnected`);
        stream.destroy();
      });

    } catch (err) {
      console.error(`[${requestId}] Agent error: ${err.message}`);
      res.write(`data: ${JSON.stringify({ type: 'error', content: 'Service unavailable' })}\n\n`);
      res.end();
    }
  }
);

// ── GET /chat/session — restore history ────────────────────────────────────

router.get('/session', (req, res) => {
  const requestedId = req.headers['x-session-id'];
  const session     = req.chatSession;

  // Only return history if the session ID matches (i.e. not expired/replaced)
  if (!requestedId || req.chatSessionId !== requestedId || !session?.history?.length) {
    return res.json({ messages: [] });
  }

  const messages = session.history.map((msg, idx) => ({
    id       : `restored-${idx}`,
    role     : msg.role,
    content  : msg.content,
    sources  : [],
    timestamp: new Date().toISOString(),
  }));

  res.json({ messages });
});

// ── DELETE /chat/session — clear history ────────────────────────────────────

router.delete('/session', (req, res) => {
  const sessionId = req.chatSessionId;
  store.clear(sessionId);
  console.log(`[Session] Cleared: ${sessionId}`);
  res.json({
    message  : 'Session cleared',
    sessionId: sessionId,
    timestamp: new Date().toISOString()
  });
});

module.exports = router;