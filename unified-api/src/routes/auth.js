const express     = require('express');
const User        = require('../models/user');
const ChatSession = require('../models/chatSession');
const router      = express.Router();

async function userHistory(userId, limit = 100) {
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
    avatarUrl       : user.avatarUrl       || '',
    favoriteUniverse: user.favoriteUniverse || 'all',
  };
}

// ── POST /auth/register ───────────────────────────────────────────────────────
router.post('/register', async (req, res) => {
  const { username, email, password } = req.body;
  if (!username || !email || !password)
    return res.status(400).json({ error: 'username, email, and password required' });
  if (password.length < 6)
    return res.status(400).json({ error: 'Password must be at least 6 characters' });

  try {
    const passwordHash = await User.hashPassword(password);
    const user         = await User.create({ username, email, passwordHash });

    req.session.regenerate((err) => {
      if (err) return res.status(500).json({ error: 'Session error' });
      req.session.userId = user._id.toString();
      res.status(201).json({ user: toAuthUser(user) });
    });
  } catch (err) {
    if (err.code === 11000) return res.status(409).json({ error: 'Username or email already taken' });
    res.status(500).json({ error: 'Registration failed' });
  }
});

// ── POST /auth/login ──────────────────────────────────────────────────────────
router.post('/login', async (req, res) => {
  const { email, password } = req.body;
  if (!email || !password) return res.status(400).json({ error: 'email and password required' });

  try {
    const user = await User.findOne({ email: email.toLowerCase() });
    if (!user || !(await user.checkPassword(password)))
      return res.status(401).json({ error: 'Invalid credentials' });

    user.lastLoginAt = new Date();
    await user.save();

    req.session.regenerate(async (err) => {
      if (err) return res.status(500).json({ error: 'Session error' });
      req.session.userId = user._id.toString();
      try {
        const history = await userHistory(user._id.toString(), 50);
        res.json({ user: toAuthUser(user), history });
      } catch {
        res.json({ user: toAuthUser(user), history: [] });
      }
    });
  } catch (err) {
    res.status(500).json({ error: 'Login failed' });
  }
});

// ── GET /auth/me ──────────────────────────────────────────────────────────────
router.get('/me', async (req, res) => {
  if (!req.session?.userId) return res.status(401).json({ error: 'Not authenticated' });
  try {
    const user = await User.findById(req.session.userId);
    if (!user) return res.status(401).json({ error: 'User not found' });
    res.json({ user: toAuthUser(user) });
  } catch {
    res.status(500).json({ error: 'Session check failed' });
  }
});

// ── PUT /auth/profile ─────────────────────────────────────────────────────────
router.put('/profile', async (req, res) => {
  if (!req.session?.userId) return res.status(401).json({ error: 'Not authenticated' });
  const { username, avatarUrl, favoriteUniverse } = req.body;

  try {
    const update = {};
    if (username             ) update.username          = username.trim();
    if (avatarUrl !== undefined) update.avatarUrl       = avatarUrl;
    if (favoriteUniverse     ) update.favoriteUniverse  = favoriteUniverse;

    const user = await User.findByIdAndUpdate(
      req.session.userId,
      { $set: update },
      { new: true, runValidators: true }
    );
    if (!user) return res.status(404).json({ error: 'User not found' });
    res.json({ user: toAuthUser(user) });
  } catch (err) {
    if (err.code === 11000) return res.status(409).json({ error: 'Username already taken' });
    res.status(500).json({ error: 'Profile update failed' });
  }
});

// ── POST /auth/link-session ───────────────────────────────────────────────────
router.post('/link-session', async (req, res) => {
  if (!req.session?.userId) return res.status(401).json({ error: 'Not authenticated' });
  const { deviceId } = req.body;
  if (deviceId) await ChatSession.transferGuest(deviceId, req.session.userId);
  const history = await userHistory(req.session.userId, 50);
  res.json({ ok: true, history });
});

// ── GET /auth/history ─────────────────────────────────────────────────────────
router.get('/history', async (req, res) => {
  const userId = req.session?.userId || req.deviceId;
  if (!userId) return res.status(401).json({ error: 'Not authenticated' });
  try {
    const history = await userHistory(userId, 100);
    res.json({ history });
  } catch {
    res.status(500).json({ error: 'Failed to load history' });
  }
});

// ── POST /auth/logout ─────────────────────────────────────────────────────────
router.post('/logout', (req, res) => {
  req.session?.destroy(() => {});
  res.clearCookie('connect.sid');
  res.json({ ok: true });
});

module.exports = router;
