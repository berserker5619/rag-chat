'use strict';

describe('rag service — X-Internal-Token forwarding', () => {
  const ORIGINAL_TOKEN = process.env.INTERNAL_API_TOKEN;

  afterEach(() => {
    if (ORIGINAL_TOKEN === undefined) {
      delete process.env.INTERNAL_API_TOKEN;
    } else {
      process.env.INTERNAL_API_TOKEN = ORIGINAL_TOKEN;
    }
    jest.resetModules();
    jest.clearAllMocks();
  });

  function loadWithMockAxios(token) {
    if (token === undefined) {
      delete process.env.INTERNAL_API_TOKEN;
    } else {
      process.env.INTERNAL_API_TOKEN = token;
    }

    const mockClient = {
      get: jest.fn().mockResolvedValue({ data: { ok: true } }),
      post: jest.fn().mockResolvedValue({ data: { answer: 'ok' } }),
      interceptors: {
        request: { use: jest.fn() },
        response: { use: jest.fn() },
      },
    };
    const mockCreate = jest.fn(() => mockClient);

    jest.doMock('axios', () => ({ create: mockCreate }));

    const config = require('../../src/config');
    const rag = require('../../src/services/rag');
    return { config, rag, mockCreate, mockClient };
  }

  it('exposes empty internalApiToken and omits X-Internal-Token when unset', async () => {
    const { config, rag, mockCreate } = loadWithMockAxios(undefined);
    expect(config.internalApiToken).toBe('');
    expect(rag.buildHeaders()).toEqual({ 'Content-Type': 'application/json' });

    await rag.health('http://localhost:8001');
    expect(mockCreate).toHaveBeenCalledWith(
      expect.objectContaining({
        baseURL: 'http://localhost:8001',
        headers: { 'Content-Type': 'application/json' },
      })
    );
  });

  it('exposes internalApiToken and attaches X-Internal-Token to all RAG calls when set', async () => {
    const { config, rag, mockCreate, mockClient } = loadWithMockAxios('super-secret-token');
    expect(config.internalApiToken).toBe('super-secret-token');
    expect(rag.buildHeaders()).toEqual({
      'Content-Type': 'application/json',
      'X-Internal-Token': 'super-secret-token',
    });

    const url = 'http://localhost:8001';
    await rag.health(url);
    await rag.healthDeep(url);
    await rag.stats(url);
    await rag.chat(url, 'hi', [], 'all', 'user-1');
    await rag.chatStream(url, 'hi', [], 'all', 'user-1');
    await rag.agentStream(url, 'hi', [], 'all', 'user-1');

    expect(mockCreate).toHaveBeenCalledTimes(1);
    expect(mockCreate).toHaveBeenCalledWith(
      expect.objectContaining({
        baseURL: url,
        headers: {
          'Content-Type': 'application/json',
          'X-Internal-Token': 'super-secret-token',
        },
      })
    );
    expect(mockClient.get).toHaveBeenCalledWith('/health');
    expect(mockClient.get).toHaveBeenCalledWith('/health/deep');
    expect(mockClient.get).toHaveBeenCalledWith('/stats');
    expect(mockClient.post).toHaveBeenCalledWith('/chat', expect.objectContaining({ question: 'hi', user_id: 'user-1' }));
    expect(mockClient.post).toHaveBeenCalledWith('/chat/stream', expect.objectContaining({ question: 'hi', user_id: 'user-1' }), expect.any(Object));
    expect(mockClient.post).toHaveBeenCalledWith('/agent/stream', expect.objectContaining({ question: 'hi', user_id: 'user-1' }), expect.any(Object));
  });
});

describe('rag service — unified rag-service URL routing', () => {
  const ENV_KEYS = [
    'RAG_SERVICE_URL',
    'FOUNDATION_RAG_URL',
    'DARKARCHIVE_RAG_URL',
    'ONEPIECE_RAG_URL',
    'OTAKUAI_RAG_URL',
    'OMNIVERSE_RAG_URL',
  ];
  const savedEnv = {};

  beforeEach(() => {
    for (const k of ENV_KEYS) {
      savedEnv[k] = process.env[k];
      delete process.env[k];
    }
    jest.resetModules();
  });

  afterEach(() => {
    for (const k of ENV_KEYS) {
      if (savedEnv[k] === undefined) {
        delete process.env[k];
      } else {
        process.env[k] = savedEnv[k];
      }
    }
    jest.resetModules();
  });

  it('routes all three personas to http://127.0.0.1:8000/{persona} by default', () => {
    const { configs } = require('../../src/config');
    expect(configs.darkarchive.ragUrl).toBe('http://127.0.0.1:8000/darkarchive');
    expect(configs.otakuai.ragUrl).toBe('http://127.0.0.1:8000/otakuai');
    expect(configs.omniverse.ragUrl).toBe('http://127.0.0.1:8000/omniverse');
  });

  it('strips trailing slashes from RAG_SERVICE_URL and respects per-persona overrides', () => {
    process.env.RAG_SERVICE_URL = 'http://10.0.0.5:9000///';
    process.env.FOUNDATION_RAG_URL = 'http://custom-dark:8111';
    const { configs } = require('../../src/config');
    expect(configs.darkarchive.ragUrl).toBe('http://custom-dark:8111');
    expect(configs.otakuai.ragUrl).toBe('http://10.0.0.5:9000/otakuai');
    expect(configs.omniverse.ragUrl).toBe('http://10.0.0.5:9000/omniverse');
  });

  it('axios preserves the /{persona} baseURL path when calling relative endpoints like /chat', () => {
    const axios = jest.requireActual('axios');
    const client = axios.create({ baseURL: 'http://127.0.0.1:8000/omniverse' });

    expect(client.getUri({ url: '/chat' })).toBe('http://127.0.0.1:8000/omniverse/chat');
    expect(client.getUri({ url: '/chat/stream' })).toBe('http://127.0.0.1:8000/omniverse/chat/stream');
    expect(client.getUri({ url: '/agent/stream' })).toBe('http://127.0.0.1:8000/omniverse/agent/stream');
    expect(client.getUri({ url: '/health' })).toBe('http://127.0.0.1:8000/omniverse/health');
    expect(client.getUri({ url: '/stats' })).toBe('http://127.0.0.1:8000/omniverse/stats');
  });
});
