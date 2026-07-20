const mongoose        = require('mongoose');
const registerUser    = require('../models/user');
const registerSession = require('../models/chatSession');

const connections = {};

async function connectAll(configs) {
  const base = process.env.MONGO_URI_BASE || 'mongodb://localhost:27017';
  for (const [appId, cfg] of Object.entries(configs)) {
    const uri  = `${base}/${cfg.dbName}`;
    const conn = mongoose.createConnection(uri);
    await conn.asPromise();
    registerUser(conn);
    registerSession(conn);
    connections[appId] = conn;
    console.log(`[DB] ${appId} → ${cfg.dbName}`);

    conn.on('error',        err => console.error(`[DB][${appId}] Error: ${err.message}`));
    conn.on('disconnected', ()  => console.warn(`[DB][${appId}] Disconnected — MongoDB unreachable`));
    conn.on('reconnected',  ()  => console.log(`[DB][${appId}] Reconnected`));
  }
}

function getModel(appId, name) {
  const conn = connections[appId];
  if (!conn) throw new Error(`No DB connection for persona: ${appId}`);
  const model = conn.models[name];
  if (!model) throw new Error(`Model "${name}" not registered for persona: ${appId}`);
  return model;
}

module.exports = { connectAll, getModel };
