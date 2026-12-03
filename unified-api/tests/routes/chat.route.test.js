'use strict';

const express = require('express');
const request = require('supertest');
const chatRouter = require('../../src/routes/chat');

describe('POST /chat — guest vs authenticated userId forwarding', () => {
  function buildApp({ sessionUserId = null, deviceId = null, appConfig = { hasUniverses: true } } = {}) {
    const app = express();
    const mockChat = jest.fn().mockResolvedValue({ answer: 'hello', sources: [] });
    app.use(express.json());
    app.use((req, _res, next) => {
      req.session = sessionUserId ? { userId: sessionUserId } : {};
      req.deviceId = deviceId;
      req.appConfig = appConfig;
      req.rag = { chat: mockChat };
      next();
    });
    app.use('/chat', chatRouter);
    return { app, mockChat };
  }

  it('forwards authenticated session.userId to req.rag.chat', async () => {
    const { app, mockChat } = buildApp({
      sessionUserId: 'user-123',
      deviceId: '550e8400-e29b-41d4-a716-446655440000',
    });

    const res = await request(app)
      .post('/chat')
      .send({ question: 'Who is Luffy?', universe: 'onepiece' });

    expect(res.status).toBe(200);
    expect(mockChat).toHaveBeenCalledWith('Who is Luffy?', [], 'onepiece', 'user-123');
  });

  it('forwards null (not deviceId) for guest requests', async () => {
    const { app, mockChat } = buildApp({
      sessionUserId: null,
      deviceId: '550e8400-e29b-41d4-a716-446655440000',
    });

    const res = await request(app)
      .post('/chat')
      .send({ question: 'Who is Luffy?', universe: 'onepiece' });

    expect(res.status).toBe(200);
    expect(mockChat).toHaveBeenCalledWith('Who is Luffy?', [], 'onepiece', null);
  });

  it('passes universe=null when appConfig.hasUniverses is false', async () => {
    const { app, mockChat } = buildApp({
      sessionUserId: null,
      appConfig: { hasUniverses: false },
    });

    const res = await request(app)
      .post('/chat')
      .send({ question: 'What is SCP-173?' });

    expect(res.status).toBe(200);
    expect(mockChat).toHaveBeenCalledWith('What is SCP-173?', [], null, null);
  });
});
