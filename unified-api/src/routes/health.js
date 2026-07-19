const express = require('express');
const router  = express.Router();

router.get('/', (req, res) => res.json({ status: 'ok', service: 'unified-api', appId: req.appId }));

router.get('/deep', async (req, res) => {
  try {
    const ragHealth = await req.rag.healthDeep();
    res.json({ status: 'ok', rag: ragHealth });
  } catch (err) {
    res.status(503).json({ status: 'degraded', error: err.message });
  }
});

router.get('/stats', async (req, res) => {
  try {
    const s = await req.rag.stats();
    res.json(s);
  } catch (err) {
    res.status(503).json({ error: err.message });
  }
});

module.exports = router;
