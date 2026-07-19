const session    = require('express-session');
const MongoStore = require('connect-mongo');

const MONGO_BASE     = process.env.MONGO_URI_BASE  || 'mongodb://localhost:27017';
const SESSION_DB     = process.env.SESSION_DB       || 'unified_sessions';
const SESSION_SECRET = process.env.SESSION_SECRET   || 'unified-dev-secret-change-me';
const isProd         = process.env.NODE_ENV === 'production';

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
    secure  : isProd,
    httpOnly: true,
    sameSite: isProd ? 'none' : 'lax',
    maxAge  : 7 * 24 * 60 * 60 * 1000,
  },
});

module.exports = authSession;
