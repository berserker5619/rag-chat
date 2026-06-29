const session              = require('express-session');
const { MongoStore }       = require('connect-mongo');

const MONGODB_URI       = process.env.MONGODB_URI       || 'mongodb://localhost:27017/otakuai';
const SESSION_SECRET    = process.env.SESSION_SECRET    || 'otakuai_session_secret_change_me';
const SESSION_MAX_AGE   = parseInt(process.env.SESSION_MAX_AGE_MS) || 30 * 24 * 60 * 60 * 1000;

const authSession = session({
  name             : 'otakuai.sid',
  secret           : SESSION_SECRET,
  store            : MongoStore.create({ mongoUrl: MONGODB_URI, collectionName: 'authSessions' }),
  resave           : false,
  saveUninitialized: false,
  cookie           : {
    httpOnly: true,
    secure  : true,       // HTTPS only (ngrok provides this)
    sameSite: 'none',     // Required for cross-origin: capacitor://localhost → ngrok
    maxAge  : SESSION_MAX_AGE,
  },
});

module.exports = authSession;
