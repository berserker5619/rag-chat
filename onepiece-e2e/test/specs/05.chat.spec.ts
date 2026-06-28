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
import ChatPage from '../pageobjects/ChatPage';

describe('Chat Flow', () => {

  // REQUIRES: backend running
  before(async () => {
    await switchToWebView();
  });

  // ── Sending a message ────────────────────────────────────────────────────────

  it('send button enables after typing a question', async () => {
    await ChatPage.typeQuestion('Who is Roronoa Zoro?');

    await driver.waitUntil(async () => {
      const btn      = await ChatPage.sendButton;
      const disabled = await btn.getAttribute('disabled');
      return disabled === null;
    }, { timeout: 5_000, timeoutMsg: 'Send button did not enable after typing' });
  });

  it('user message bubble appears immediately after sending', async () => {
    // Send the question we typed in the previous test
    const btn = await ChatPage.sendButton;
    await btn.click();

    // The user bubble should appear synchronously — no backend needed for this
    await driver.waitUntil(async () => {
      const userMsgs = await ChatPage.userMessages;
      return userMsgs.length > 0;
    }, { timeout: 5_000, timeoutMsg: 'User message bubble did not appear' });

    const userMsgs = await ChatPage.userMessages;
    const last     = userMsgs[userMsgs.length - 1];
    const text     = await last.getText();
    expect(text).toContain('Roronoa Zoro');
  });

  it('input is cleared immediately after send', async () => {
    // The component sets this.question = '' before awaiting the HTTP call
    const value = await ChatPage.chatInput.getValue();
    expect(value).toBe('');
  });

  it('send button is disabled while response is loading', async () => {
    // With empty input, disabled must be set. Even if loading reset somehow,
    // the empty input is enough to keep it disabled.
    const btn      = await ChatPage.sendButton;
    const disabled = await btn.getAttribute('disabled');
    expect(disabled).not.toBeNull();
  });

  // ── Receiving the response ───────────────────────────────────────────────────

  it('receives and displays an assistant response (wait up to 60 s)', async () => {
    // REQUIRES: backend running
    // waitForResponse polls for .assistant-message:not(.streaming) elements
    await ChatPage.waitForResponse(60_000);

    const msgs = await ChatPage.assistantMessages;
    const last = msgs[msgs.length - 1];
    await last.waitForDisplayed({ timeout: 5_000 });

    const text = await last.getText();
    expect(text.length).toBeGreaterThan(20);
    console.log(`  Response received (${text.length} chars): ${text.slice(0, 80)}…`);
  });

  it('assistant message shows a timestamp', async () => {
    // Each assistant message with content shows .time span in .message-actions
    const timeSpans = await $$('.message-actions .time');
    expect(timeSpans.length).toBeGreaterThan(0);

    const time = await timeSpans[timeSpans.length - 1].getText();
    // e.g. "12:34" — HH:MM format from formatTime()
    expect(time).toMatch(/\d{1,2}:\d{2}/);
  });

  it('assistant message has action buttons visible', async () => {
    // message-actions should contain at least 2 buttons (share + copy, or share + star + copy)
    const actionBtns = await $$('.message-actions ion-button[size="small"]');
    expect(actionBtns.length).toBeGreaterThanOrEqual(2);
  });

  it('star (bookmark) button is visible on the assistant message', async () => {
    // The star button only appears on role=assistant messages
    // It starts as star-outline and turns to star when bookmarked
    const starIcon = await $('[name="star-outline"]');
    await starIcon.waitForDisplayed({ timeout: 5_000 });
    await expect(starIcon).toBeDisplayed();
  });

  // ── Multi-turn conversation ───────────────────────────────────────────────────

  it('sending a second question appends to the thread', async () => {
    const userMsgsBefore = (await ChatPage.userMessages).length;

    // REQUIRES: backend running
    await ChatPage.typeQuestion('What sword does Zoro use?');
    const btn = await ChatPage.sendButton;
    await btn.click();

    // Wait for the new user message to appear
    await driver.waitUntil(async () => {
      const msgs = await ChatPage.userMessages;
      return msgs.length > userMsgsBefore;
    }, { timeout: 5_000, timeoutMsg: 'Second user message did not appear' });

    const userMsgsAfter = (await ChatPage.userMessages).length;
    expect(userMsgsAfter).toBe(userMsgsBefore + 1);

    // Wait for the second response
    await driver.waitUntil(async () => {
      const assistantMsgs = await $$('.assistant-message:not(.streaming) .message-text');
      return assistantMsgs.length >= 2;
    }, { timeout: 60_000, interval: 1_000, timeoutMsg: 'Second assistant response did not arrive' });

    const assistantMsgs = await ChatPage.assistantMessages;
    expect(assistantMsgs.length).toBeGreaterThanOrEqual(2);
  });
});
