// Reads the client-generated device ID from the x-device-id header.
// Guests store this UUID in localStorage; logged-in users keep it too
// (it is a device fingerprint, not a user identifier).
const deviceSessionMiddleware = (req, res, next) => {
  req.deviceId = req.headers['x-device-id'] || null;
  next();
};

module.exports = { deviceSessionMiddleware };
