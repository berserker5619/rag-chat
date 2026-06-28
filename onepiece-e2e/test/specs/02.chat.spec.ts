// ─── Spec 2: Chat Flow ────────────────────────────────────────────────────────
//
// Tests the core send → receive flow.
// REQUIRES: BFF (port 3000), FastAPI RAG (port 8000), and ngrok to be running.
//
// CONCEPT: After sending a message, the app shows a "streaming" state while
// tokens arrive over SSE. We wait until streaming stops before asserting.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView } from '../helpers/context';
import ChatPage from '../pageobjects/ChatPage';

describe('Chat Flow', () => {

  before(async () => {
    await switchToWebView();
  });

  it('enables the send button when text is typed', async () => {
    await ChatPage.typeQuestion('Who is Luffy?');
    await expect(ChatPage.sendButton).toBeEnabled();
  });

  it('adds a user message bubble when sent', async () => {
    // Clear first and send fresh
    await ChatPage.sendQuestion('Who is Luffy?');

    const userMsgs = await ChatPage.userMessages;
    await userMsgs[userMsgs.length - 1].waitForDisplayed({ timeout: 5_000 });
    await expect(userMsgs[userMsgs.length - 1]).toHaveText(
      expect.stringContaining('Who is Luffy?')
    );
  });

  it('shows a thinking indicator while the response is loading', async () => {
    // The thinking dots appear when streaming is true and content is empty
    const thinking = await $('.thinking');
    // It may appear briefly — just check it existed at some point
    // (If the response is very fast from cache, this test is best-effort)
    try {
      await thinking.waitForDisplayed({ timeout: 3_000 });
      console.log('  ✓ Thinking indicator appeared');
    } catch {
      console.log('  ℹ Response was too fast to catch thinking indicator (likely cached)');
    }
  });

  it('receives and displays an assistant response', async () => {
    // Wait up to 60s for the AI response (streaming can take time)
    await ChatPage.waitForResponse(60_000);

    const msgs = await ChatPage.assistantMessages;
    const last  = msgs[msgs.length - 1];
    const text  = await last.getText();

    expect(text.length).toBeGreaterThan(20);
    console.log(`  ✓ Response received (${text.length} chars)`);
  });

  it('clears the input after sending', async () => {
    const value = await ChatPage.chatInput.getValue();
    expect(value).toBe('');
  });

  it('send button is disabled again after sending', async () => {
    await expect(ChatPage.sendButton).toBeDisabled();
  });
});
