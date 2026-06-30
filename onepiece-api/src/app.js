const express      = require('express');
const helmet       = require('helmet');
const cors         = require('cors');
const compression  = require('compression');
const rateLimit    = require('express-rate-limit');
const { v4: uuidv4 } = require('uuid');

const logger                      = require('./middleware/logger');
const { deviceSessionMiddleware } = require('./middleware/session');
const authSession                 = require('./middleware/authSession');
const healthRoutes          = require('./routes/health');
const chatRoutes            = require('./routes/chat');
const authRoutes            = require('./routes/auth');

const app = express();

// Trust the first proxy (ngrok / reverse proxy) so express-rate-limit can
// read X-Forwarded-For and identify clients correctly.
app.set('trust proxy', 1);

// ── Security headers ────────────────────────────────────────────────────────
app.use(helmet({
  crossOriginResourcePolicy : { policy: "cross-origin" },
  crossOriginOpenerPolicy   : { policy: "unsafe-none" },
  crossOriginEmbedderPolicy : false,
}));

// ── CORS — allow Ionic + Capacitor + ngrok ──────────────────────────────────
const allowedOrigins = [
  'http://localhost',
  'https://localhost',
  'http://localhost:8100',
  'https://localhost:8100',
  'capacitor://localhost',      // Capacitor Android
  'ionic://localhost',          // Ionic native
  'https://precisely-nearby-foal.ngrok-free.app',
  null,                         // some native requests have null origin
  undefined
];

app.use(cors({
  origin: (origin, callback) => {
    // Allow requests with no origin (mobile apps, curl, Postman)
    if (!origin) return callback(null, true);
    if (allowedOrigins.includes(origin)) return callback(null, true);
    // Allow all ngrok subdomains
    if (origin.endsWith('.ngrok-free.app')) return callback(null, true);
    // Allow in development
    if (process.env.NODE_ENV === 'development') return callback(null, true);
    callback(new Error(`CORS blocked: ${origin}`));
  },
  methods      : ['GET', 'POST', 'PUT', 'DELETE', 'OPTIONS', 'HEAD'],
  allowedHeaders: [
    'Content-Type',
    'Authorization',
    'x-device-id',
    'x-request-id',
    'x-api-key',
    'ngrok-skip-browser-warning',
    'Access-Control-Allow-Origin'
  ],
  exposedHeaders: ['x-device-id', 'x-request-id', 'set-cookie'],
  credentials  : true,
  preflightContinue: false,
  optionsSuccessStatus: 204
}));

// ── Handle preflight for all routes ────────────────────────────────────────
app.options('/{*path}', cors());

// ── Compression ─────────────────────────────────────────────────────────────
app.use(compression());

// ── Body parsing ────────────────────────────────────────────────────────────
app.use(express.json({ limit: '10kb' }));

// ── Request ID ──────────────────────────────────────────────────────────────
app.use((req, res, next) => {
  req.id = uuidv4().substring(0, 8);
  res.setHeader('x-request-id', req.id);
  // Always add ngrok header to responses
  res.setHeader('ngrok-skip-browser-warning', 'true');
  next();
});

// ── Request logging ─────────────────────────────────────────────────────────
app.use(logger);

// ── Global rate limit ───────────────────────────────────────────────────────
app.use(rateLimit({
  windowMs       : parseInt(process.env.RATE_LIMIT_WINDOW_MS)    || 60000,
  max            : parseInt(process.env.RATE_LIMIT_MAX_REQUESTS) || 20,
  standardHeaders: true,
  legacyHeaders  : false,
  skip           : (req) => {
    // Skip rate limit for health checks
    return req.path === '/health';
  },
  message: {
    error  : 'Too many requests',
    message: 'Rate limit exceeded — please wait before trying again'
  }
}));

// ── Time-rotating API key guard ─────────────────────────────────────────────
// Key = HMAC-SHA256(APP_SECRET, currentHour). Rotates every hour automatically.
// Both BFF and app derive the same key independently — no server roundtrip needed.
const { createHmac } = require('crypto');

const APP_SECRET = process.env.APP_SECRET;
if (!APP_SECRET) console.warn('[warn] APP_SECRET not set — /chat is unprotected');

function deriveKey(hourOffset = 0) {
  const hour = Math.floor(Date.now() / 3_600_000) + hourOffset;
  return createHmac('sha256', APP_SECRET).update(String(hour)).digest('hex').slice(0, 32);
}

app.use('/chat', (req, res, next) => {
  if (!APP_SECRET) return next();
  const incoming = req.headers['x-api-key'];
  // Accept current hour and previous hour to handle rotation boundary edge cases
  if (incoming === deriveKey(0) || incoming === deriveKey(-1)) return next();
  res.status(401).json({ error: 'Unauthorized' });
});

// ── Auth session (MongoDB, HttpOnly cookie) ──────────────────────────────────
app.use(authSession);

// ── Device session (reads x-device-id header from client) ────────────────────
app.use(deviceSessionMiddleware);

// ── Stricter rate limit for auth endpoints ───────────────────────────────────
app.use('/auth/register', rateLimit({ windowMs: 60000, max: 5,  message: { error: 'Too many attempts' } }));
app.use('/auth/login',    rateLimit({ windowMs: 60000, max: 10, message: { error: 'Too many attempts' } }));

// ── Routes ──────────────────────────────────────────────────────────────────
app.use('/health', healthRoutes);
app.use('/auth',   authRoutes);
app.use('/chat',   chatRoutes);

// ── Root ────────────────────────────────────────────────────────────────────
app.get('/', (req, res) => {
  res.json({
    name     : 'One Piece Expert AI — Express API',
    version  : '1.0.0',
    status   : 'running',
    endpoints: {
      health      : 'GET  /health',
      healthDeep  : 'GET  /health/deep',
      stats       : 'GET  /health/stats',
      chat        : 'POST /chat',
      chatStream  : 'POST /chat/stream',
      clearSession: 'DELETE /chat/session'
    },
    timestamp: new Date().toISOString()
  });
});

// ── 404 handler ─────────────────────────────────────────────────────────────
app.use((req, res) => {
  res.status(404).json({
    error    : 'Not found',
    path     : req.path,
    timestamp: new Date().toISOString()
  });
});

// ── Global error handler ────────────────────────────────────────────────────
app.use((err, req, res, next) => {
  console.error(`[Error] ${err.message}`);

  // Handle CORS errors specifically
  if (err.message?.startsWith('CORS blocked')) {
    return res.status(403).json({
      error    : 'CORS error',
      message  : err.message,
      timestamp: new Date().toISOString()
    });
  }

  res.status(err.status || 500).json({
    error    : 'Internal server error',
    message  : process.env.NODE_ENV === 'development'
      ? err.message
      : 'Something went wrong',
    timestamp: new Date().toISOString()
  });
});

module.exports = app;