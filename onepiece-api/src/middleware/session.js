// Session store with SQLite persistence.
// History survives server restarts; in-memory Map keeps lookups fast.

const { v4: uuidv4 } = require('uuid');
const Database       = require('better-sqlite3');
const path           = require('path');
const fs             = require('fs');

const SESSION_TTL  = 30 * 60 * 1000; // 30 minutes
const MAX_HISTORY  = 10;
const DB_PATH      = path.join(__dirname, '../../sessions.db');

// ── SQLite setup ──────────────────────────────────────────────────────────────

const db = new Database(DB_PATH);

db.exec(`
  CREATE TABLE IF NOT EXISTS sessions (
    id          TEXT PRIMARY KEY,
    history     TEXT NOT NULL DEFAULT '[]',
    created_at  INTEGER NOT NULL,
    last_active INTEGER NOT NULL,
    user_id     TEXT
  )
`);
// Add user_id column to existing DBs that predate this migration
try {
  db.exec(`ALTER TABLE sessions ADD COLUMN user_id TEXT`);
} catch { /* column already exists */ }

// Fast cleanup of expired rows on startup
db.prepare(`DELETE FROM sessions WHERE last_active < ?`)
  .run(Date.now() - SESSION_TTL);

const stmtInsert = db.prepare(
  `INSERT OR IGNORE INTO sessions (id, history, created_at, last_active) VALUES (?, '[]', ?, ?)`
);
const stmtSelect = db.prepare(
  `SELECT * FROM sessions WHERE id = ?`
);
const stmtUpdate = db.prepare(
  `UPDATE sessions SET history = ?, last_active = ? WHERE id = ?`
);
const stmtTouch = db.prepare(
  `UPDATE sessions SET last_active = ? WHERE id = ?`
);
const stmtDelete = db.prepare(
  `DELETE FROM sessions WHERE id = ?`
);
const stmtDeleteExpired = db.prepare(
  `DELETE FROM sessions WHERE last_active < ?`
);
const stmtLinkUser = db.prepare(
  `UPDATE sessions SET user_id = ? WHERE id = ?`
);

// ── SessionStore ──────────────────────────────────────────────────────────────

class SessionStore {
  constructor() {
    this.cache = new Map();    // id → session object (fast in-memory access)
    this._loadFromDB();

    // Cleanup expired sessions every 5 minutes
    setInterval(() => this._cleanup(), 5 * 60 * 1000);
  }

  _loadFromDB() {
    const rows = db.prepare(`SELECT * FROM sessions`).all();
    const now  = Date.now();
    for (const row of rows) {
      if (now - row.last_active > SESSION_TTL) continue; // skip stale
      this.cache.set(row.id, {
        id        : row.id,
        history   : JSON.parse(row.history),
        createdAt : row.created_at,
        lastActive: row.last_active,
      });
    }
    console.log(`[Session] Loaded ${this.cache.size} sessions from DB`);
  }

  create() {
    const id  = uuidv4();
    const now = Date.now();
    const session = { id, history: [], createdAt: now, lastActive: now };
    this.cache.set(id, session);
    stmtInsert.run(id, now, now);
    return id;
  }

  get(id) {
    const session = this.cache.get(id);
    if (!session) return null;

    if (Date.now() - session.lastActive > SESSION_TTL) {
      this.cache.delete(id);
      stmtDelete.run(id);
      return null;
    }

    const now = Date.now();
    session.lastActive = now;
    stmtTouch.run(now, id);
    return session;
  }

  addMessage(id, question, answer, universe = 'all') {
    const session = this.get(id);
    if (!session) return false;

    session.history.push(
      { role: 'user',      content: question },
      { role: 'assistant', content: answer   }
    );

    if (session.history.length > MAX_HISTORY * 2) {
      session.history = session.history.slice(-MAX_HISTORY * 2);
    }

    stmtUpdate.run(JSON.stringify(session.history), Date.now(), id);

    // Fire-and-forget: persist to MongoDB user history if session is linked to a user
    if (session.userId) {
      try {
        const User = require('../models/user');
        User.findById(session.userId).then(user => {
          if (user) user.appendHistory(question, answer, universe).catch(() => {});
        }).catch(() => {});
      } catch { /* mongoose not yet ready */ }
    }

    return true;
  }

  linkUser(id, userId) {
    const session = this.get(id);
    if (!session) return false;
    session.userId = userId;
    stmtLinkUser.run(userId, id);
    return true;
  }

  clear(id) {
    const session = this.get(id);
    if (!session) return false;
    session.history = [];
    stmtUpdate.run('[]', Date.now(), id);
    return true;
  }

  delete(id) {
    this.cache.delete(id);
    stmtDelete.run(id);
  }

  _cleanup() {
    const cutoff = Date.now() - SESSION_TTL;
    let cleaned  = 0;
    for (const [id, session] of this.cache) {
      if (session.lastActive < cutoff) {
        this.cache.delete(id);
        cleaned++;
      }
    }
    stmtDeleteExpired.run(cutoff);
    if (cleaned > 0) {
      console.log(`[Session] Cleaned ${cleaned} expired sessions`);
    }
  }

  stats() {
    return {
      activeSessions: this.cache.size,
      ttlMinutes    : SESSION_TTL / 60000,
      maxHistory    : MAX_HISTORY,
    };
  }
}

const store = new SessionStore();

// ── Middleware ────────────────────────────────────────────────────────────────

const sessionMiddleware = (req, res, next) => {
  let sessionId = req.headers['x-session-id'];

  if (!sessionId || !store.get(sessionId)) {
    sessionId = store.create();
    console.log(`[Session] Created: ${sessionId}`);
  }

  req.sessionId   = sessionId;
  req.chatSession = store.get(sessionId);

  res.setHeader('x-session-id', sessionId);
  next();
};

module.exports = { store, sessionMiddleware };
