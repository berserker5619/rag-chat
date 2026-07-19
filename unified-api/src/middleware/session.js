function deviceSessionMiddleware(req, res, next) {
  req.deviceId = req.headers['x-device-id'] || null;
  req.userId   = req.session?.userId || req.deviceId;
  next();
}

module.exports = { deviceSessionMiddleware };
