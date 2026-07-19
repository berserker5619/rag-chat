const express      = require('express');
const helmet       = require('helmet');
const cors         = require('cors');
const compression  = require('compression');
const rateLimit    = require('express-rate-limit');
const { v4: uuidv4 } = require('uuid');

const { APP_ID, config }          = require('./config');
const logger                       = require('./middleware/logger');
const { deviceSessionMiddleware }  = require('./middleware/session');
const authSession                  = require('./middleware/authSession');
const { cacheMiddleware }          = require('./middleware/cache');
const { queueMiddleware }          = require('./middleware/queue');
const healthRoutes                 = require('./routes/health');
const chatRoutes                   = require('./routes/chat');
const authRoutes                   = require('./routes/auth');

const app  = express();
const isProd = process.env.NODE_ENV === 'production';

app.set('trust proxy', 1);

app.use(helmet({
  crossOriginResourcePolicy: { policy: 'cross-origin' },
  crossOriginOpenerPolicy  : { policy: 'unsafe-none' },
  crossOriginEmbedderPolicy: false,
}));

const _defaultOrigins = [
  'http://localhost',
  'https://localhost',
  'http://localhost:8100',
  'https://localhost:8100',
  'http://localhost:8101',
  'https://localhost:8101',
  'capacitor://localhost',
  'ionic://localhost',
];
const allowedOrigins = (process.env.ALLOWED_ORIGINS || '')
  .split(',').map(o => o.trim()).filter(Boolean)
  .concat(_defaultOrigins);

app.use(cors({
  origin: (origin, callback) => {
    if (!origin) return callback(null, true);
    if (allowedOrigins.includes(origin)) return callback(null, true);
    if (!isProd && (origin.endsWith('.ngrok-free.app') || origin.endsWith('.trycloudflare.com'))) return callback(null, true);
    if (!isProd) return callback(null, true);
    callback(new Error(`CORS blocked: ${origin}`));
  },
  methods            : ['GET', 'POST', 'PUT', 'DELETE', 'OPTIONS', 'HEAD'],
  allowedHeaders     : ['Content-Type', 'Authorization', 'x-device-id', 'x-request-id', 'ngrok-skip-browser-warning'],
  exposedHeaders     : ['x-device-id', 'x-request-id', 'set-cookie'],
  credentials        : true,
  preflightContinue  : false,
  optionsSuccessStatus: 204,
}));

app.options('/{*path}', cors());
app.use(compression());
app.use(express.json({ limit: '10kb' }));

app.use((req, res, next) => {
  req.id = uuidv4().substring(0, 8);
  res.setHeader('x-request-id', req.id);
  if (!isProd) res.setHeader('ngrok-skip-browser-warning', 'true');
  next();
});

app.use(logger);

app.use(rateLimit({
  windowMs       : parseInt(process.env.RATE_LIMIT_WINDOW_MS) || 60000,
  max            : config.rateLimitMax,
  standardHeaders: true,
  legacyHeaders  : false,
  skip           : (req) => req.path === '/health',
  message        : { error: 'Too many requests', message: 'Rate limit exceeded' },
}));

app.use(authSession);
app.use(deviceSessionMiddleware);

if (config.hasCache) app.use('/chat', cacheMiddleware);
if (config.hasQueue) app.use('/chat', queueMiddleware);

app.use('/auth/register', rateLimit({ windowMs: 60000, max: 5,  message: { error: 'Too many attempts' } }));
app.use('/auth/login',    rateLimit({ windowMs: 60000, max: 10, message: { error: 'Too many attempts' } }));

app.use('/health', healthRoutes);
app.use('/auth',   authRoutes);
app.use('/chat',   chatRoutes);

app.get('/', (req, res) => {
  res.json({ name: 'Unified RAG API', appId: APP_ID, version: '1.0.0', status: 'running' });
});

app.use((req, res) => {
  res.status(404).json({ error: 'Not found', path: req.path });
});

app.use((err, req, res, next) => {
  console.error(`[Error] ${err.message}`);
  if (err.message?.startsWith('CORS blocked')) {
    return res.status(403).json({ error: 'CORS error', message: err.message });
  }
  res.status(err.status || 500).json({
    error  : 'Internal server error',
    message: isProd ? 'Something went wrong' : err.message,
  });
});

module.exports = app;
