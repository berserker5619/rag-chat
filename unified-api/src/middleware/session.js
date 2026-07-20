const UUID_V4_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

function deviceSessionMiddleware(req, res, next) {
  const raw    = req.headers['x-device-id'];
  req.deviceId = raw && UUID_V4_RE.test(raw) ? raw : null;
  req.userId   = req.session?.userId || req.deviceId;
  next();
}

module.exports = { deviceSessionMiddleware };
