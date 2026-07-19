const express = require('express');
const rag     = require('../services/rag');
const router  = express.Router();

const { APP_ID } = require('../config');

router.get('/', (req, res) => res.json({ status: 'ok', service: 'unified-api', appId: APP_ID }));

router.get('/deep', async (req, res) => {
  try {
    const ragHealth = await rag.healthDeep();
    res.json({ status: 'ok', rag: ragHealth });
  } catch (err) {
    res.status(503).json({ status: 'degraded', error: err.message });
  }
});

router.get('/stats', async (req, res) => {
  try {
    const s = await rag.stats();
    res.json(s);
  } catch (err) {
    res.status(503).json({ error: err.message });
  }
});

module.exports = router;
