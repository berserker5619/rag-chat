const express     = require('express');
const router      = express.Router();
const User        = require('../models/user');
const requireAuth = require('../middleware/requireAuth');
const { store }   = require('../middleware/session');

// ── Input helpers ────────────────────────────────────────────────────────────

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function validateRegister(req, res, next) {
  const { username, email, password } = req.body;
  if (!username || !email || !password)
    return res.status(400).json({ error: 'username, email and password are required' });
  if (username.trim().length < 3 || username.trim().length > 30)
    return res.status(400).json({ error: 'Username must be 3–30 characters' });
  if (!EMAIL_RE.test(email))
    return res.status(400).json({ error: 'Invalid email address' });
  if (password.length < 6)
    return res.status(400).json({ error: 'Password must be at least 6 characters' });
  next();
}

function safeUser(user) {
  return {
    id             : user._id,
    username       : user.username,
    email          : user.email,
    avatarUrl      : user.profile.avatarUrl,
    favoriteUniverse: user.profile.favoriteUniverse,
    createdAt      : user.createdAt,
  };
}

// ── POST /auth/register ──────────────────────────────────────────────────────

router.post('/register', validateRegister, async (req, res) => {
  const { username, email, password } = req.body;
  try {
    const existing = await User.findOne({ $or: [{ email: email.toLowerCase() }, { username }] });
    if (existing) {
      const field = existing.email === email.toLowerCase() ? 'Email' : 'Username';
      return res.status(409).json({ error: `${field} already in use` });
    }

    const user = new User({ username: username.trim(), email, passwordHash: password });
    await user.save();

    req.session.userId         = user._id.toString();
    req.session.username       = user.username;
    req.session.email          = user.email;
    req.session.avatarUrl      = user.profile.avatarUrl;
    req.session.favoriteUniverse = user.profile.favoriteUniverse;

    return res.status(201).json({ user: safeUser(user) });
  } catch (err) {
    console.error('[Auth] Register error:', err.message);
    return res.status(500).json({ error: 'Registration failed' });
  }
});

// ── POST /auth/login ─────────────────────────────────────────────────────────

router.post('/login', async (req, res) => {
  const { email, password } = req.body;
  if (!email || !password)
    return res.status(400).json({ error: 'Email and password are required' });

  try {
    const user = await User.findOne({ email: email.toLowerCase() });
    if (!user) return res.status(401).json({ error: 'Invalid email or password' });

    const ok = await user.comparePassword(password);
    if (!ok) return res.status(401).json({ error: 'Invalid email or password' });

    user.lastLoginAt = new Date();
    await user.save();

    req.session.userId          = user._id.toString();
    req.session.username        = user.username;
    req.session.email           = user.email;
    req.session.avatarUrl       = user.profile.avatarUrl;
    req.session.favoriteUniverse = user.profile.favoriteUniverse;

    // Return last 20 chat history entries for immediate restore
    const history = user.chatHistory.slice(-20);

    return res.json({ user: safeUser(user), history });
  } catch (err) {
    console.error('[Auth] Login error:', err.message);
    return res.status(500).json({ error: 'Login failed' });
  }
});

// ── GET /auth/me ─────────────────────────────────────────────────────────────

router.get('/me', requireAuth, (req, res) => {
  res.json({
    user: {
      id              : req.session.userId,
      username        : req.session.username,
      email           : req.session.email,
      avatarUrl       : req.session.avatarUrl,
      favoriteUniverse: req.session.favoriteUniverse,
    }
  });
});

// ── PUT /auth/profile ────────────────────────────────────────────────────────

router.put('/profile', requireAuth, async (req, res) => {
  const { username, avatarUrl, favoriteUniverse } = req.body;
  try {
    const update = {};
    if (username) {
      if (username.trim().length < 3 || username.trim().length > 30)
        return res.status(400).json({ error: 'Username must be 3–30 characters' });
      update.username = username.trim();
    }
    if (avatarUrl !== undefined)       update['profile.avatarUrl']        = avatarUrl;
    if (favoriteUniverse !== undefined) update['profile.favoriteUniverse'] = favoriteUniverse;

    const user = await User.findByIdAndUpdate(req.session.userId, { $set: update }, { new: true });
    if (!user) return res.status(404).json({ error: 'User not found' });

    // Keep session cache in sync
    if (update.username)                   req.session.username        = user.username;
    if (update['profile.avatarUrl'] !== undefined) req.session.avatarUrl = user.profile.avatarUrl;
    if (update['profile.favoriteUniverse'] !== undefined) req.session.favoriteUniverse = user.profile.favoriteUniverse;

    return res.json({ user: safeUser(user) });
  } catch (err) {
    if (err.code === 11000) return res.status(409).json({ error: 'Username already taken' });
    console.error('[Auth] Profile update error:', err.message);
    return res.status(500).json({ error: 'Update failed' });
  }
});

// ── GET /auth/history ────────────────────────────────────────────────────────

router.get('/history', requireAuth, async (req, res) => {
  try {
    const user = await User.findById(req.session.userId).select('chatHistory');
    if (!user) return res.status(404).json({ error: 'User not found' });
    return res.json({ history: user.chatHistory.slice(-50) });
  } catch (err) {
    console.error('[Auth] History error:', err.message);
    return res.status(500).json({ error: 'Failed to load history' });
  }
});

// ── POST /auth/link-session ───────────────────────────────────────────────────
// Associates the anonymous SQLite chat session (x-session-id header) with the
// logged-in MongoDB user so messages are persisted to MongoDB going forward.

router.post('/link-session', requireAuth, (req, res) => {
  const chatSessionId = req.headers['x-session-id'];
  if (chatSessionId) {
    store.linkUser(chatSessionId, req.session.userId);
    console.log(`[Auth] Linked session ${chatSessionId} → user ${req.session.userId}`);
  }
  res.json({ ok: true });
});

// ── POST /auth/logout ────────────────────────────────────────────────────────

router.post('/logout', (req, res) => {
  req.session.destroy(err => {
    if (err) console.error('[Auth] Logout error:', err.message);
    res.clearCookie('otakuai.sid');
    res.json({ message: 'Logged out' });
  });
});

module.exports = router;
