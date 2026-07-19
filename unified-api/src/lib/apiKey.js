function deriveKey(secret, hourOffset = 0) {
  const hour = Math.floor(Date.now() / 3_600_000) + hourOffset;
  const raw  = secret + ':' + hour;
  let h = 5381;
  for (let i = 0; i < raw.length; i++) h = (Math.imul(h, 33) ^ raw.charCodeAt(i)) >>> 0;
  return h.toString(16).padStart(8, '0').repeat(4);
}

module.exports = { deriveKey };
