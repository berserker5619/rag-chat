const mongoose = require('mongoose');
const bcrypt   = require('bcrypt');

const SALT_ROUNDS   = 12;
const MAX_HISTORY   = 100;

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
  chatHistory: [{
    role     : { type: String, enum: ['user', 'assistant'] },
    content  : String,
    timestamp: { type: Date, default: Date.now },
    universe : { type: String, default: 'all' },
  }],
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

// Keep chatHistory capped at MAX_HISTORY entries
UserSchema.methods.appendHistory = async function (question, answer, universe = 'all') {
  this.chatHistory.push(
    { role: 'user',      content: question, universe },
    { role: 'assistant', content: answer,   universe }
  );
  if (this.chatHistory.length > MAX_HISTORY) {
    this.chatHistory = this.chatHistory.slice(-MAX_HISTORY);
  }
  await this.save();
};

module.exports = mongoose.model('User', UserSchema);
