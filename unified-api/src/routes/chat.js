const express = require('express');
const Joi     = require('joi');
const router  = express.Router();

const chatSchema = Joi.object({
  question: Joi.string().trim().min(1).max(500).required(),
  history : Joi.array().items(Joi.object({
    role   : Joi.string().valid('user', 'assistant').required(),
    content: Joi.string().max(9000).required(),
  })).max(20).default([]),
  universe: Joi.string().max(50).default('all'),
});

router.post('/', async (req, res) => {
  const { error, value } = chatSchema.validate(req.body, { abortEarly: false, stripUnknown: true });
  if (error) return res.status(400).json({ error: error.details.map(d => d.message).join('; ') });

  const { question, history, universe } = value;
  const effectiveUniverse = req.appConfig && !req.appConfig.hasUniverses ? null : universe;
  const userId = req.session?.userId || null;
  try {
    const result = await req.rag.chat(question, history, effectiveUniverse, userId);
    res.json(result);
  } catch (err) {
    const isOpen = err.message?.includes('open');
    res.status(isOpen ? 503 : 502).json({
      error  : isOpen ? 'RAG service unavailable' : 'RAG service error',
      message: isOpen ? 'Service is temporarily unavailable — try again shortly' : err.message,
    });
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
module.exports.chatSchema = chatSchema;
