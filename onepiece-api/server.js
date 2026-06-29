require('dotenv').config();

const app              = require('./src/app');
const { initSocket }   = require('./src/socket');
const { connectDB }    = require('./src/config/db');
const PORT             = process.env.PORT || 3000;

connectDB();

const server = app.listen(PORT, '0.0.0.0', () => {
  console.log('='.repeat(55));
  console.log('  🏴‍☠️  One Piece Expert AI — Express API');
  console.log(`  Port       : ${PORT}`);
  console.log(`  RAG Service: ${process.env.RAG_SERVICE_URL}`);
  console.log(`  Public URL : ${process.env.PUBLIC_URL}`);
  console.log(`  Environment: ${process.env.NODE_ENV}`);
  console.log('='.repeat(55));
});

const authSession = require('./src/middleware/authSession');
initSocket(server, authSession);

// ── Graceful shutdown ───────────────────────────────────────────────────────

const shutdown = (signal) => {
  console.log(`\n${signal} received — shutting down gracefully`);
  server.close(() => {
    console.log('✅ Server closed');
    process.exit(0);
  });
  setTimeout(() => {
    console.error('Forced shutdown after timeout');
    process.exit(1);
  }, 10000);
};

process.on('SIGTERM', () => shutdown('SIGTERM'));
process.on('SIGINT',  () => shutdown('SIGINT'));

process.on('unhandledRejection', (reason) => {
  console.error('Unhandled rejection:', reason);
});

process.on('uncaughtException', (err) => {
  console.error('Uncaught exception:', err);
  process.exit(1);
});