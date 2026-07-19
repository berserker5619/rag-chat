const session    = require('express-session');
const MongoStore = require('connect-mongo');
const { config } = require('../config');

const MONGO_BASE     = process.env.MONGO_URI_BASE || 'mongodb://localhost:27017';
const SESSION_SECRET = process.env.SESSION_SECRET || 'unified-dev-secret-change-me';

const authSession = session({
  secret           : SESSION_SECRET,
  resave           : false,
  saveUninitialized: false,
  store            : MongoStore.create({
    mongoUrl         : `${MONGO_BASE}/${config.dbName}`,
    collectionName   : 'sessions',
    ttl              : 7 * 24 * 60 * 60,
    autoRemove       : 'native',
  }),
  cookie: {
    secure  : process.env.NODE_ENV === 'production',
    httpOnly: true,
    sameSite: 'none',
    maxAge  : 7 * 24 * 60 * 60 * 1000,
  },
});

module.exports = authSession;
