import type { Config } from 'jest';

const config: Config = {
  preset: 'jest-preset-angular',
  setupFilesAfterEnv: ['<rootDir>/setup-jest.ts'],
  testMatch: ['**/src/**/*.spec.ts'],
  moduleNameMapper: {
    '^src/(.*)$': '<rootDir>/src/$1',
    // Mock Stencil/Ionic web-component loaders that use ESM-only paths Jest
    // can't resolve when running under CJS mode in jsdom.
    '^ionicons/components/(.*)$': '<rootDir>/src/__mocks__/empty.js',
    '^@stencil/core/internal/client$': '<rootDir>/src/__mocks__/empty.js',
  },
  transformIgnorePatterns: [
    'node_modules/(?!(' +
      '@ionic/angular|' +
      '@ionic/core|' +
      '@stencil/core|' +
      'ionicons|' +
      '@capacitor/.*|' +
      'rxjs|' +
      '.*\\.mjs$' +
    '))',
  ],
};

export default config;
