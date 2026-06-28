import { setupZoneTestEnv } from 'jest-preset-angular/setup-env/zone';

// jsdom doesn't expose crypto.subtle — polyfill with Node's Web Crypto implementation
if (!globalThis.crypto?.subtle) {
  // eslint-disable-next-line @typescript-eslint/no-require-imports
  const { webcrypto } = require('crypto');
  Object.defineProperty(globalThis, 'crypto', { value: webcrypto, writable: true });
}

setupZoneTestEnv();
