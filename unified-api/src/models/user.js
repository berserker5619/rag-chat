const mongoose = require('mongoose');
const bcrypt   = require('bcrypt');

const userSchema = new mongoose.Schema({
  username        : { type: String, required: true, unique: true, trim: true, minlength: 3, maxlength: 30 },
  email           : { type: String, required: true, unique: true, lowercase: true, trim: true },
  passwordHash    : { type: String, required: true },
  avatarUrl       : { type: String, default: '' },
  favoriteUniverse: { type: String, default: 'all' },
  clearance       : { type: Number, default: 4 },
  createdAt       : { type: Date, default: Date.now },
  lastLoginAt     : { type: Date, default: Date.now },
});

userSchema.methods.checkPassword = function(plain) {
  return bcrypt.compare(plain, this.passwordHash);
};

userSchema.statics.hashPassword = function(plain) {
  return bcrypt.hash(plain, 12);
};

module.exports = function register(conn) {
  return conn.models.User || conn.model('User', userSchema);
};
