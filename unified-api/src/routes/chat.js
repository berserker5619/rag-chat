const express = require('express');
const router  = express.Router();

router.post('/', async (req, res) => {
  const { question, history = [] } = req.body;
  if (!question?.trim()) return res.status(400).json({ error: 'Question required' });
  try {
    const result = await req.rag.chat(question, history);
    res.json(result);
  } catch (err) {
    res.status(502).json({ error: 'RAG service error', message: err.message });
  }
});

router.delete('/session', async (req, res) => {
  const userId   = req.session?.userId || req.deviceId;
  const universe = req.query.universe  || null;
  if (userId) {
    await req.ChatSession.findOneAndUpdate(
      { userId, universe },
      { $set: { messages: [], updatedAt: new Date() } }
    ).catch(() => {});
  }
  res.json({ ok: true });
});

module.exports = router;
