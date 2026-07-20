const express = require('express');
const Joi     = require('joi');
const router  = express.Router();

const UUID_V4_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

const registerSchema = Joi.object({
  username: Joi.string().trim().min(1).max(50).required(),
  email   : Joi.string().email({ tlds: { allow: false } }).required(),
  password: Joi.string().min(6).max(128).required(),
});

const loginSchema = Joi.object({
  email   : Joi.string().email({ tlds: { allow: false } }).required(),
  password: Joi.string().required(),
});

const profileSchema = Joi.object({
  username        : Joi.string().trim().min(1).max(50),
  avatarUrl       : Joi.string().uri().allow('').max(500),
  favoriteUniverse: Joi.string().max(50),
}).min(1);

const linkSessionSchema = Joi.object({
  deviceId: Joi.string().pattern(UUID_V4_RE).required(),
});

function validate(schema) {
  return (req, res, next) => {
    const { error, value } = schema.validate(req.body, { abortEarly: false, stripUnknown: true });
    if (error) return res.status(400).json({ error: error.details.map(d => d.message).join('; ') });
    req.body = value;
    next();
  };
}

async function userHistory(ChatSession, userId, limit = 100) {
  const sessions = await ChatSession.find({ userId });
  return sessions
    .flatMap(s => s.messages.map(m => ({ ...m.toObject(), universe: s.universe })))
    .sort((a, b) => new Date(a.timestamp) - new Date(b.timestamp))
    .slice(-limit);
}

function toAuthUser(user) {
  return {
    id              : user._id.toString(),
    username        : user.username,
    email           : user.email,
    avatarUrl       : user.avatarUrl        || '',
    favoriteUniverse: user.favoriteUniverse || 'all',
  };
}

router.post('/register', validate(registerSchema), async (req, res) => {
  const { username, email, password } = req.body;
  try {
    const passwordHash = await req.User.hashPassword(password);
    const user         = await req.User.create({ username, email: email.toLowerCase(), passwordHash });

    req.session.regenerate((err) => {
      if (err) return res.status(500).json({ error: 'Session error' });
      req.session.userId = user._id.toString();
      res.status(201).json({ user: toAuthUser(user) });
    });
  } catch (err) {
    if (err.code === 11000) return res.status(409).json({ error: 'Username or email already taken' });
    console.error(`[Auth][${req.id}] register failed: ${err.message}`);
    res.status(500).json({ error: 'Registration failed' });
  }
});

router.post('/login', validate(loginSchema), async (req, res) => {
  const { email, password } = req.body;
  try {
    const user = await req.User.findOne({ email: email.toLowerCase() });
    if (!user || !(await user.checkPassword(password)))
      return res.status(401).json({ error: 'Invalid credentials' });

    user.lastLoginAt = new Date();
    await user.save();

    req.session.regenerate(async (err) => {
      if (err) return res.status(500).json({ error: 'Session error' });
      req.session.userId = user._id.toString();
      try {
        const history = await userHistory(req.ChatSession, user._id.toString(), 50);
        res.json({ user: toAuthUser(user), history });
      } catch {
        res.json({ user: toAuthUser(user), history: [] });
      }
    });
  } catch (err) {
    console.error(`[Auth][${req.id}] login failed: ${err.message}`);
    res.status(500).json({ error: 'Login failed' });
  }
});

router.get('/me', async (req, res) => {
  if (!req.session?.userId) return res.status(401).json({ error: 'Not authenticated' });
  try {
    const user = await req.User.findById(req.session.userId);
    if (!user) return res.status(401).json({ error: 'User not found' });
    res.json({ user: toAuthUser(user) });
  } catch {
    res.status(500).json({ error: 'Session check failed' });
  }
});

router.put('/profile', validate(profileSchema), async (req, res) => {
  if (!req.session?.userId) return res.status(401).json({ error: 'Not authenticated' });
  const { username, avatarUrl, favoriteUniverse } = req.body;

  try {
    const update = {};
    if (username               !== undefined) update.username         = username.trim();
    if (avatarUrl              !== undefined) update.avatarUrl        = avatarUrl;
    if (favoriteUniverse       !== undefined) update.favoriteUniverse = favoriteUniverse;

    const user = await req.User.findByIdAndUpdate(
      req.session.userId,
      { $set: update },
      { new: true, runValidators: true }
    );
    if (!user) return res.status(404).json({ error: 'User not found' });
    res.json({ user: toAuthUser(user) });
  } catch (err) {
    if (err.code === 11000) return res.status(409).json({ error: 'Username already taken' });
    console.error(`[Auth][${req.id}] profile update failed: ${err.message}`);
    res.status(500).json({ error: 'Profile update failed' });
  }
});

router.post('/link-session', validate(linkSessionSchema), async (req, res) => {
  if (!req.session?.userId) return res.status(401).json({ error: 'Not authenticated' });
  const { deviceId } = req.body;
  try {
    await req.ChatSession.transferGuest(deviceId, req.session.userId);
    const history = await userHistory(req.ChatSession, req.session.userId, 50);
    res.json({ ok: true, history });
  } catch {
    res.status(500).json({ error: 'Session link failed' });
  }
});

router.get('/history', async (req, res) => {
  const userId = req.session?.userId || req.deviceId;
  if (!userId) return res.status(401).json({ error: 'Not authenticated' });
  const limit = Math.min(parseInt(req.query.limit) || 100, 200);
  try {
    const history = await userHistory(req.ChatSession, userId, limit);
    res.json({ history });
  } catch {
    res.status(500).json({ error: 'Failed to load history' });
  }
});

router.post('/logout', (req, res) => {
  req.session?.destroy(() => {});
  res.clearCookie('connect.sid');
  res.json({ ok: true });
});

module.exports = router;
module.exports.registerSchema   = registerSchema;
module.exports.loginSchema      = loginSchema;
module.exports.profileSchema    = profileSchema;
module.exports.linkSessionSchema = linkSessionSchema;
