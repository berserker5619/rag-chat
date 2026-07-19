const mongoose        = require('mongoose');
const registerUser    = require('../models/user');
const registerSession = require('../models/chatSession');

const connections = {};

async function connectAll(configs) {
  const base = process.env.MONGO_URI_BASE || 'mongodb://localhost:27017';
  for (const [appId, cfg] of Object.entries(configs)) {
    const conn = mongoose.createConnection(`${base}/${cfg.dbName}`);
    await conn.asPromise();
    registerUser(conn);
    registerSession(conn);
    connections[appId] = conn;
    console.log(`[DB] ${appId} → ${cfg.dbName}`);
  }
}

function getModel(appId, name) {
  const conn = connections[appId];
  if (!conn) throw new Error(`No DB connection for persona: ${appId}`);
  return conn.models[name];
}

module.exports = { connectAll, getModel };
