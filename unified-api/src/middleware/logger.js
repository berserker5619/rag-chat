function logger(req, res, next) {
  const start = Date.now();
  res.on('finish', () => {
    const ms  = Date.now() - start;
    const id  = req.id ? ` [${req.id}]` : '';
    console.log(`[${new Date().toISOString()}]${id} ${req.method} ${req.path} → ${res.statusCode} (${ms}ms)`);
  });
  next();
}

module.exports = logger;
