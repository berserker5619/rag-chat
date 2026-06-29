const requireAuth = (req, res, next) => {
  if (req.session?.userId) return next();
  res.status(401).json({ error: 'Unauthorized', message: 'Please log in' });
};

module.exports = requireAuth;
