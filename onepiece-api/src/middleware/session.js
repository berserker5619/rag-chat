// Simple in-memory session store
// Stores conversation history server-side
// Mobile only sends sessionId — not full history

const { v4: uuidv4 } = require('uuid');

const SESSION_TTL = 30 * 60 * 1000; // 30 minutes
const MAX_HISTORY = 10;

class SessionStore {
  constructor() {
    this.sessions = new Map();

    // Cleanup expired sessions every 5 minutes
    setInterval(() => this._cleanup(), 5 * 60 * 1000);
  }

  create() {
    const id = uuidv4();
    this.sessions.set(id, {
      id        : id,
      history   : [],
      createdAt : Date.now(),
      lastActive: Date.now()
    });
    return id;
  }

  get(id) {
    const session = this.sessions.get(id);
    if (!session) return null;

    // Check TTL
    if (Date.now() - session.lastActive > SESSION_TTL) {
      this.sessions.delete(id);
      return null;
    }

    session.lastActive = Date.now();
    return session;
  }

  addMessage(id, question, answer) {
    const session = this.get(id);
    if (!session) return false;

    session.history.push(
      { role: 'user',      content: question },
      { role: 'assistant', content: answer   }
    );

    // Keep only last MAX_HISTORY exchanges
    if (session.history.length > MAX_HISTORY * 2) {
      session.history = session.history.slice(-MAX_HISTORY * 2);
    }

    return true;
  }

  clear(id) {
    const session = this.get(id);
    if (session) {
      session.history = [];
      return true;
    }
    return false;
  }

  delete(id) {
    return this.sessions.delete(id);
  }

  _cleanup() {
    const now     = Date.now();
    let   cleaned = 0;
    for (const [id, session] of this.sessions) {
      if (now - session.lastActive > SESSION_TTL) {
        this.sessions.delete(id);
        cleaned++;
      }
    }
    if (cleaned > 0) {
      console.log(`[Session] Cleaned ${cleaned} expired sessions`);
    }
  }

  stats() {
    return {
      activeSessions: this.sessions.size,
      ttlMinutes    : SESSION_TTL / 60000,
      maxHistory    : MAX_HISTORY
    };
  }
}

const store = new SessionStore();

// Session middleware — creates or validates session
const sessionMiddleware = (req, res, next) => {
  let sessionId = req.headers['x-session-id'];

  if (!sessionId || !store.get(sessionId)) {
    sessionId = store.create();
    console.log(`[Session] Created: ${sessionId}`);
  }

  req.sessionId = sessionId;
  req.session   = store.get(sessionId);

  res.setHeader('x-session-id', sessionId);
  next();
};

module.exports = { store, sessionMiddleware };