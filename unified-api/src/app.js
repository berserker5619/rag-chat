const express      = require('express');
const helmet       = require('helmet');
const cors         = require('cors');
const compression  = require('compression');
const rateLimit    = require('express-rate-limit');
const { v4: uuidv4 } = require('uuid');

const { configs }                 = require('./config');
const { getModel }                = require('./config/db');
const logger                      = require('./middleware/logger');
const { deviceSessionMiddleware } = require('./middleware/session');
const authSession                 = require('./middleware/authSession');
const { createCache }             = require('./middleware/cache');
const { createQueue }             = require('./middleware/queue');
const healthRoutes                = require('./routes/health');
const chatRoutes                  = require('./routes/chat');
const authRoutes                  = require('./routes/auth');
const rag                         = require('./services/rag');

const app    = express();
const isProd = process.env.NODE_ENV === 'production';

app.set('trust proxy', 1);

app.use(helmet({
  crossOriginResourcePolicy: { policy: 'cross-origin' },
  crossOriginOpenerPolicy  : { policy: 'unsafe-none' },
  crossOriginEmbedderPolicy: false,
}));

const _defaultOrigins = [
  'http://localhost', 'https://localhost',
  'http://localhost:8100', 'https://localhost:8100',
  'http://localhost:8101', 'https://localhost:8101',
  'capacitor://localhost', 'ionic://localhost',
];

const allowedOrigins = (process.env.ALLOWED_ORIGINS || '')
  .split(',').map(o => o.trim()).filter(Boolean)
  .concat(_defaultOrigins);

const corsOptions = {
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
};

app.use(cors(corsOptions));
app.options('/{*path}', cors(corsOptions));
app.use(compression());
app.use(express.json({ limit: '10kb' }));

app.use((req, res, next) => {
  req.id = uuidv4().substring(0, 8);
  res.setHeader('x-request-id', req.id);
  if (!isProd) res.setHeader('ngrok-skip-browser-warning', 'true');
  next();
});

app.use(logger);
app.use(authSession);
app.use(deviceSessionMiddleware);

// ── Per-persona cache + queue instances (created once at startup) ─────────────
const personaInstances = {};
for (const [appId, cfg] of Object.entries(configs)) {
  personaInstances[appId] = {
    rateLimiter: rateLimit({
      windowMs       : parseInt(process.env.RATE_LIMIT_WINDOW_MS) || 60000,
      max            : cfg.rateLimitMax,
      standardHeaders: true,
      legacyHeaders  : false,
      skip           : (req) => req.path === '/health' || req.path === '/health/',
      message        : { error: 'Too many requests' },
    }),
    cache: createCache(cfg),
    queue: createQueue(cfg),
  };
}

// ── Persona router — mounted at /:persona ─────────────────────────────────────
const personaRouter = express.Router({ mergeParams: true });

personaRouter.use((req, res, next) => {
  const appId     = req.params.persona;
  req.appId       = appId;
  req.appConfig   = configs[appId];
  req.ChatSession = getModel(appId, 'ChatSession');
  req.User        = getModel(appId, 'User');

  const ragUrl = req.appConfig.ragUrl;
  req.rag = {
    health    : ()          => rag.health(ragUrl),
    healthDeep: ()          => rag.healthDeep(ragUrl),
    stats     : ()          => rag.stats(ragUrl),
    chat      : (q, h, u)  => rag.chat(ragUrl, q, h, u),
    chatStream: (q, h, u)  => rag.chatStream(ragUrl, q, h, u),
    agentStream: (q, h, u) => rag.agentStream(ragUrl, q, h, u),
  };
  next();
});

personaRouter.use((req, res, next) => personaInstances[req.params.persona].rateLimiter(req, res, next));

personaRouter.use('/auth/register', rateLimit({ windowMs: 60000, max: 5,  message: { error: 'Too many attempts' } }));
personaRouter.use('/auth/login',    rateLimit({ windowMs: 60000, max: 10, message: { error: 'Too many attempts' } }));

personaRouter.use('/chat', (req, res, next) => personaInstances[req.params.persona].cache.middleware(req, res, next));
personaRouter.use('/chat', (req, res, next) => personaInstances[req.params.persona].queue.middleware(req, res, next));

personaRouter.use('/health', healthRoutes);
personaRouter.use('/auth',   authRoutes);
personaRouter.use('/chat',   chatRoutes);

app.use('/:persona(otakuai|darkarchive)', personaRouter);

app.get('/', (req, res) => res.json({
  service : 'unified-api',
  personas: Object.keys(configs),
  routes  : Object.keys(configs).map(id => `/${id}`),
}));

app.use((req, res) => {
  console.warn(`[404] [${req.id}] ${req.method} ${req.path}`);
  res.status(404).json({ error: 'Not found', path: req.path });
});

app.use((err, req, res, _next) => {
  console.error(`[Error] [${req.id}] ${req.method} ${req.path} — ${err.message}`);
  if (err.message?.startsWith('CORS blocked'))
    return res.status(403).json({ error: 'CORS error', message: err.message });
  res.status(err.status || 500).json({
    error  : 'Internal server error',
    message: isProd ? 'Something went wrong' : err.message,
  });
});

module.exports = { app, corsOptions };
