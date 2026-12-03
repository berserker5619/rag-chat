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
