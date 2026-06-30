const mongoose = require('mongoose');
const bcrypt   = require('bcrypt');

const SALT_ROUNDS = 12;

const UserSchema = new mongoose.Schema({
  username: {
    type    : String,
    required: true,
    unique  : true,
    trim    : true,
    minlength: 3,
    maxlength: 30,
  },
  email: {
    type    : String,
    required: true,
    unique  : true,
    lowercase: true,
    trim    : true,
  },
  passwordHash: {
    type    : String,
    required: true,
  },
  profile: {
    avatarUrl       : { type: String, default: '' },
    favoriteUniverse: { type: String, default: 'all' },
  },
  createdAt  : { type: Date, default: Date.now },
  lastLoginAt: Date,
});

// Hash password before save
UserSchema.pre('save', async function () {
  if (!this.isModified('passwordHash')) return;
  this.passwordHash = await bcrypt.hash(this.passwordHash, SALT_ROUNDS);
});

UserSchema.methods.comparePassword = function (plain) {
  return bcrypt.compare(plain, this.passwordHash);
};

module.exports = mongoose.model('User', UserSchema);
