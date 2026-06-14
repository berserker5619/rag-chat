const morgan = require('morgan');

// Custom token — request ID
morgan.token('reqId', req => req.id || '-');

// Custom token — response time colored
morgan.token('statusColor', (req, res) => {
  const status = res.statusCode;
  if (status >= 500) return `\x1b[31m${status}\x1b[0m`; // red
  if (status >= 400) return `\x1b[33m${status}\x1b[0m`; // yellow
  if (status >= 300) return `\x1b[36m${status}\x1b[0m`; // cyan
  return `\x1b[32m${status}\x1b[0m`;                     // green
});

const format =
  '[:reqId] :method :url :statusColor :response-time ms — :res[content-length] bytes';

const logger = morgan(format, {
  skip: (req) => req.url === '/health' // skip health check spam
});

module.exports = logger;