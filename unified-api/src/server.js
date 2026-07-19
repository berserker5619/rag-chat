require('dotenv').config();
const http           = require('http');
const app            = require('./app');
const { initSocket } = require('./socket');
const authSession    = require('./middleware/authSession');
const mongoose       = require('mongoose');
const { config }     = require('./config');

const PORT       = process.env.PORT           || 3001;
const MONGO_BASE = process.env.MONGO_URI_BASE || 'mongodb://localhost:27017';
const MONGO_URI  = process.env.MONGO_URI      || `${MONGO_BASE}/${config.dbName}`;

mongoose.connect(MONGO_URI)
  .then(() => console.log(`[MongoDB] Connected -> ${config.dbName}`))
  .catch(err => console.error('[MongoDB] Connection failed:', err.message));

const server = http.createServer(app);
initSocket(server, authSession);

server.listen(PORT, () => {
  console.log(`[Unified API] Listening on port ${PORT}`);
});
