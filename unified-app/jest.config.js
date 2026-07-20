/** @type {import('jest').Config} */
module.exports = {
  preset               : 'jest-preset-angular',
  setupFilesAfterEnv   : ['<rootDir>/setup-jest.ts'],
  testMatch            : ['**/*.spec.ts'],
  transform            : {
    '^.+\\.(ts|js|mjs|html|svg)$': [
      'jest-preset-angular',
      {
        tsconfig                 : '<rootDir>/tsconfig.spec.json',
        diagnostics              : false,
        stringifyContentPathRegex: '\\.(html|svg)$',
      },
    ],
  },
  transformIgnorePatterns: [
    'node_modules/(?!(.*\\.mjs$|marked/|ionicons/|@ionic/|@angular/common/locales/.*\\.js$))',
  ],
  moduleNameMapper: {
    '^ionicons/components/(.*)$': '<rootDir>/__mocks__/ionicons-stub.js',
  },
};
