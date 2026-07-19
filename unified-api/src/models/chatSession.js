const mongoose = require('mongoose');

const messageSchema = new mongoose.Schema({
  role     : { type: String, enum: ['user', 'assistant'], required: true },
  content  : { type: String, required: true },
  timestamp: { type: Date, default: Date.now },
});

const chatSessionSchema = new mongoose.Schema({
  userId   : { type: String, required: true },
  universe : { type: String, default: null },
  messages : { type: [messageSchema], default: [] },
  updatedAt: { type: Date, default: Date.now },
});

// One session per (user, universe) — universe is null for darkarchive
chatSessionSchema.index({ userId: 1, universe: 1 }, { unique: true });

chatSessionSchema.statics.append = async function(userId, question, answer, universe = null) {
  await this.findOneAndUpdate(
    { userId, universe },
    {
      $push: { messages: { $each: [
        { role: 'user',      content: question },
        { role: 'assistant', content: answer   },
      ], $slice: -100 }},
      $set : { updatedAt: new Date() },
    },
    { upsert: true, new: true }
  );
};

chatSessionSchema.statics.findSession = function(userId, universe = null) {
  return this.findOne({ userId, universe });
};

chatSessionSchema.statics.transferGuest = async function(guestId, userId) {
  await this.updateMany({ userId: guestId }, { $set: { userId } });
};

module.exports = mongoose.model('ChatSession', chatSessionSchema);
