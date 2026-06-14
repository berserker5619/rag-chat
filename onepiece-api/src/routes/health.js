const express = require('express');
const router  = express.Router();
const rag     = require('../services/rag');
const { cache }  = require('../middleware/cache');
const { queue }  = require('../middleware/queue');
const { store }  = require('../middleware/session');

// ── Shallow health ──────────────────────────────────────────────────────────

router.get('/', (req, res) => {
  res.json({
    status   : 'ok',
    service  : 'One Piece API',
    version  : '1.0.0',
    timestamp: new Date().toISOString()
  });
});

// ── Deep health ─────────────────────────────────────────────────────────────

router.get('/deep', async (req, res) => {
  const results = {
    status    : 'ok',
    service   : 'One Piece API',
    rag       : 'unknown',
    timestamp : new Date().toISOString()
  };

  try {
    const ragHealth  = await rag.healthDeep();
    results.rag      = ragHealth;
  } catch (err) {
    results.rag      = { status: 'error', message: err.message };
    results.status   = 'degraded';
  }

  const statusCode = results.status === 'ok' ? 200 : 503;
  res.status(statusCode).json(results);
});

// ── Stats ───────────────────────────────────────────────────────────────────

router.get('/stats', async (req, res) => {
  try {
    const ragStats = await rag.stats();
    res.json({
      rag    : ragStats,
      cache  : cache.stats(),
      queue  : queue.stats(),
      session: store.stats(),
      timestamp: new Date().toISOString()
    });
  } catch (err) {
    res.status(500).json({ error: err.message });
  }
});

module.exports = router;