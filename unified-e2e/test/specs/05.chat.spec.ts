// ─── Spec 5: Chat Flow ────────────────────────────────────────────────────────
//
// Tests the core send → receive flow end-to-end.
//
// REQUIRES: backend running
//   - BFF (Node/Express) on port 3000 — proxies requests to FastAPI
//   - FastAPI RAG server on port 8000 — provides AI responses
//   - Ngrok or equivalent tunnel so the Android device/emulator can reach these
//
// CONCEPT: After sending, the app appends a user message and starts streaming
// from the SSE endpoint. The assistant message carries class="streaming" until
// all tokens have been received. We poll until streaming stops before asserting
// on response content.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView } from '../helpers/context';
import { PERSONA } from '../helpers/persona';
import ChatPage from '../pageobjects/ChatPage';

describe('Chat Flow', () => {

  before(async () => {
    await switchToWebView();
  });

  // Snapshot the baseline BEFORE any questions are sent.
  // The welcome message is already an assistant message — we need to wait for count+1.
  let baselineCount = 0;

  // ── Sending a message ────────────────────────────────────────────────────────

  it('send button enables after typing a question', async () => {
    // Capture baseline before we trigger any new response
    baselineCount = await ChatPage.assistantMessageCount();

    await ChatPage.typeQuestion(PERSONA.sampleQuestion);

    await driver.waitUntil(async () => {
      const btn      = await ChatPage.sendButton;
      const disabled = await btn.getAttribute('disabled');
      return disabled === null;
    }, { timeout: 5_000, timeoutMsg: 'Send button did not enable after typing' });
  });

  it('user message bubble appears immediately after sending', async () => {
    const btn = await ChatPage.sendButton;
    await btn.click();

    await driver.waitUntil(async () => {
      const userMsgs = await ChatPage.userMessages;
      return userMsgs.length > 0;
    }, { timeout: 5_000, timeoutMsg: 'User message bubble did not appear' });

    const userMsgs = await ChatPage.userMessages;
    const last     = userMsgs[userMsgs.length - 1];
    const text     = await last.getText();
    expect(text).toContain(PERSONA.sampleKeyword);
  });

  it('input is cleared immediately after send', async () => {
    const value = await (await ChatPage.chatInput).getValue();
    expect(value).toBe('');
  });

  it('send button is disabled while response is loading', async () => {
    const btn      = await ChatPage.sendButton;
    const disabled = await btn.getAttribute('disabled');
    expect(disabled).not.toBeNull();
  });

  // ── Receiving the response ───────────────────────────────────────────────────

  it('receives and displays an assistant response (wait up to 120 s)', async () => {
    // REQUIRES: backend running
    // baselineCount is the count before we sent, so we wait for count+1
    await ChatPage.waitForResponse(120_000, baselineCount);

    const msgs = await ChatPage.assistantMessages;
    const last = msgs[msgs.length - 1];
    await last.waitForDisplayed({ timeout: 5_000 });

    const text = await last.getText();
    expect(text.length).toBeGreaterThan(20);
    console.log(`  Response received (${text.length} chars): ${text.slice(0, 80)}…`);
  });

  it('assistant message shows a timestamp', async () => {
    // Rendered in .assistant-header for completed assistant messages
    const timeSpans = await $$('.assistant-message .time');
    expect(timeSpans.length).toBeGreaterThan(0);

    const time = await timeSpans[timeSpans.length - 1].getText();
    expect(time).toMatch(/\d{1,2}:\d{2}/);
  });

  it('assistant message has action buttons visible', async () => {
    const actionBtns = await $$('.message-actions ion-button[size="small"]');
    expect(actionBtns.length).toBeGreaterThanOrEqual(2);
  });

  it('star (bookmark) button is visible on the assistant message', async () => {
    // ion-icon inside the star button — not in shadow DOM, so a standard selector works
    const starIcon = await $('ion-icon[name="star-outline"]');
    await starIcon.waitForDisplayed({ timeout: 5_000 });
    await expect(starIcon).toBeDisplayed();
  });

  // ── Multi-turn conversation ───────────────────────────────────────────────────

  it('sending a second question appends to the thread', async () => {
    const userMsgsBefore      = (await ChatPage.userMessages).length;
    const assistantMsgsBefore = await ChatPage.assistantMessageCount();

    await ChatPage.typeQuestion(PERSONA.chatQuestion);
    const btn = await ChatPage.sendButton;
    await btn.click();

    await driver.waitUntil(async () => {
      const msgs = await ChatPage.userMessages;
      return msgs.length > userMsgsBefore;
    }, { timeout: 5_000, timeoutMsg: 'Second user message did not appear' });

    expect((await ChatPage.userMessages).length).toBe(userMsgsBefore + 1);

    await ChatPage.waitForResponse(120_000, assistantMsgsBefore);

    expect(await ChatPage.assistantMessageCount()).toBeGreaterThanOrEqual(assistantMsgsBefore + 1);
  });
});
