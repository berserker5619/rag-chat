const session    = require('express-session');
const MongoStore = require('connect-mongo');

const MONGO_BASE     = process.env.MONGO_URI_BASE  || 'mongodb://localhost:27017';
const SESSION_DB     = process.env.SESSION_DB       || 'unified_sessions';
const SESSION_SECRET = process.env.SESSION_SECRET   || 'unified-dev-secret-change-me';

// The mobile app (Capacitor Android WebView) reaches this API cross-site through
// the ngrok https tunnel, so the session cookie MUST be `SameSite=None; Secure`
// or the WebView silently drops it on cross-site XHR — registration succeeds but
// every later authenticated request (profile update, logout, /me) arrives with
// no cookie and returns 401. `trust proxy: 1` (see app.js) lets express-session
// read X-Forwarded-Proto: https from ngrok and emit the Secure cookie behind the
// TLS-terminating tunnel. Set COOKIE_INSECURE=1 only for pure-localhost http
// testing where there is no https proxy (SameSite=Lax, non-Secure).
const insecureCookies = process.env.COOKIE_INSECURE === '1';

const authSession = session({
  secret           : SESSION_SECRET,
  resave           : false,
  saveUninitialized: false,
  store            : MongoStore.create({
    mongoUrl      : `${MONGO_BASE}/${SESSION_DB}`,
    collectionName: 'sessions',
    ttl           : 7 * 24 * 60 * 60,
    autoRemove    : 'native',
  }),
  cookie: {
    secure  : !insecureCookies,
    httpOnly: true,
    sameSite: insecureCookies ? 'lax' : 'none',
    maxAge  : 7 * 24 * 60 * 60 * 1000,
  },
});

module.exports = authSession;
