'use strict';

describe('config ragUrl precedence', () => {
  const ORIGINAL_ENV = process.env;

  beforeEach(() => {
    jest.resetModules();
    process.env = { ...ORIGINAL_ENV };
    delete process.env.DARKARCHIVE_RAG_URL;
    delete process.env.FOUNDATION_RAG_URL;
    delete process.env.OTAKUAI_RAG_URL;
    delete process.env.ONEPIECE_RAG_URL;
    delete process.env.RAG_SERVICE_URL;
  });

  afterAll(() => {
    process.env = ORIGINAL_ENV;
  });

  it('prefers DARKARCHIVE_RAG_URL over FOUNDATION_RAG_URL', () => {
    process.env.DARKARCHIVE_RAG_URL = 'http://canonical-dark:8000';
    process.env.FOUNDATION_RAG_URL  = 'http://legacy-foundation:8000';
    const { configs } = require('../src/config');
    expect(configs.darkarchive.ragUrl).toBe('http://canonical-dark:8000');
  });

  it('falls back to FOUNDATION_RAG_URL when DARKARCHIVE_RAG_URL is unset', () => {
    process.env.FOUNDATION_RAG_URL = 'http://legacy-foundation:8000';
    const { configs } = require('../src/config');
    expect(configs.darkarchive.ragUrl).toBe('http://legacy-foundation:8000');
  });

  it('prefers OTAKUAI_RAG_URL over ONEPIECE_RAG_URL', () => {
    process.env.OTAKUAI_RAG_URL  = 'http://canonical-otaku:8000';
    process.env.ONEPIECE_RAG_URL = 'http://legacy-onepiece:8000';
    const { configs } = require('../src/config');
    expect(configs.otakuai.ragUrl).toBe('http://canonical-otaku:8000');
  });

  it('falls back to ONEPIECE_RAG_URL when OTAKUAI_RAG_URL is unset', () => {
    process.env.ONEPIECE_RAG_URL = 'http://legacy-onepiece:8000';
    const { configs } = require('../src/config');
    expect(configs.otakuai.ragUrl).toBe('http://legacy-onepiece:8000');
  });
});
