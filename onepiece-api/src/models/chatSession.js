const mongoose = require('mongoose');

const MAX_MESSAGES = 100; // per (userId, universe) — 50 Q&A pairs

const MessageSchema = new mongoose.Schema({
  role     : { type: String, enum: ['user', 'assistant'], required: true },
  content  : { type: String, required: true },
  timestamp: { type: Date, default: Date.now },
}, { _id: false });

const ChatSessionSchema = new mongoose.Schema({
  userId  : { type: String, required: true },   // MongoDB _id string for auth users, UUID for guests
  universe: { type: String, required: true, default: 'all' },
  isGuest : { type: Boolean, default: true },
  messages: [MessageSchema],
  createdAt: { type: Date, default: Date.now },
  updatedAt: Date,
});

ChatSessionSchema.index({ userId: 1, universe: 1 }, { unique: true });

// Upsert a Q&A pair into the session, capped at MAX_MESSAGES entries
ChatSessionSchema.statics.append = function (userId, universe = 'all', question, answer) {
  const isGuest = !mongoose.Types.ObjectId.isValid(userId);
  return this.findOneAndUpdate(
    { userId, universe },
    {
      $push: {
        messages: {
          $each : [
            { role: 'user',      content: question, timestamp: new Date() },
            { role: 'assistant', content: answer,   timestamp: new Date() },
          ],
          $slice: -MAX_MESSAGES,
        },
      },
      $set       : { isGuest, updatedAt: new Date() },
      $setOnInsert: { createdAt: new Date() },
    },
    { upsert: true }
  );
};

// Reassign all guest sessions to a real user after login
ChatSessionSchema.statics.transferGuest = function (guestId, userId) {
  return this.updateMany(
    { userId: guestId },
    { $set: { userId, isGuest: false, updatedAt: new Date() } }
  );
};

module.exports = mongoose.model('ChatSession', ChatSessionSchema);
