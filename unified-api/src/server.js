require('dotenv').config();
const http           = require('http');
const { app, corsOptions } = require('./app');
const { initSocket } = require('./socket');
const authSession    = require('./middleware/authSession');
const { connectAll } = require('./config/db');
const { configs }    = require('./config');

const PORT = process.env.PORT || 3001;

async function start() {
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
