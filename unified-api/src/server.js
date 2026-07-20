require('dotenv').config();
const http           = require('http');
const { app, corsOptions } = require('./app');
const { initSocket } = require('./socket');
const authSession    = require('./middleware/authSession');
const { connectAll } = require('./config/db');
const { configs }    = require('./config');

const PORT = process.env.PORT || 3001;

function assertEnv() {
  if (!process.env.SESSION_SECRET) {
    console.error('[Startup] SESSION_SECRET env var is not set — refusing to start');
    process.exit(1);
  }
  for (const [appId, cfg] of Object.entries(configs)) {
    if (cfg.hasUniverses && (!cfg.universes || cfg.universes.length === 0)) {
      console.error(`[Startup] ${appId} has hasUniverses=true but no universes defined in config`);
      process.exit(1);
    }
  }
}

async function start() {
  assertEnv();
  await connectAll(configs);

  const server = http.createServer(app);
  initSocket(server, authSession, corsOptions);

  server.listen(PORT, () => {
    console.log(`[Unified API] Listening on :${PORT}`);
    for (const [appId, cfg] of Object.entries(configs)) {
      console.log(`  /${appId}  db=${cfg.dbName}  rag=${cfg.ragUrl}`);
    }
  });
}

start().catch(err => {
  console.error('[Startup] Fatal:', err.message);
  process.exit(1);
});
