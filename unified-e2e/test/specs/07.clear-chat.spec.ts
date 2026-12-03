// ─── Spec 7: Clear Chat ───────────────────────────────────────────────────────
//
// Tests the trash icon → alert → Clear flow.
// No backend required — a message is sent in the before hook and the
// response (even a network-error response) creates visible UI elements to clear.
//
// Ionic AlertController dialogs render in the WebView DOM (not native),
// but their buttons are inside the ion-alert shadow root. We click them
// via the same JS shadow-DOM injection used in spec 06 for action sheets.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView } from '../helpers/context';
import { PERSONA } from '../helpers/persona';
import ChatPage from '../pageobjects/ChatPage';

/** Click a button inside ion-alert's shadow DOM by partial text match. */
async function clickAlertButton(text: string) {
  await driver.waitUntil(async () => {
    const clicked = await driver.executeScript(
      `const alert = document.querySelector('ion-alert');
       if (!alert) return false;
       // Try shadow DOM first
       const sr = alert.shadowRoot;
       const allBtns = sr
         ? Array.from(sr.querySelectorAll('button'))
         : Array.from(document.querySelectorAll('ion-alert button'));
       const btn = allBtns.find(b => b.textContent.includes(arguments[0]));
       if (btn) { btn.click(); return true; }
       return false;`,
      [text]
    );
    return clicked === true;
  }, { timeout: 5_000, interval: 300, timeoutMsg: `Alert button "${text}" not found` });
}

describe('Clear Chat', () => {

  let msgCountBeforeSend = 0;

  before(async () => {
    await switchToWebView();

    // Send one question so we have a user message + response to clear.
    // A network-error response still creates a real assistant message.
    msgCountBeforeSend = await ChatPage.assistantMessageCount();

    await ChatPage.typeQuestion(PERSONA.sampleQuestion);
    await (await ChatPage.sendButton).click();

    // Wait for the user message bubble to appear
    await driver.waitUntil(async () => {
      return (await ChatPage.userMessages).length > 0;
    }, { timeout: 10_000, timeoutMsg: 'User message did not appear after send' });

    // Wait for any response (success or error — both produce an assistant message).
    // 120s headroom for local CPU LLM inference (Docker Model Runner ai/llama3.2).
    await ChatPage.waitForResponse(120_000, msgCountBeforeSend);
  });

  // ── Pre-conditions ────────────────────────────────────────────────────────────

  it('sent message appears in the chat thread', async () => {
    const userMsgs = await ChatPage.userMessages;
    expect(userMsgs.length).toBeGreaterThan(0);

    const text = await userMsgs[userMsgs.length - 1].getText();
    expect(text).toContain(PERSONA.sampleKeyword);
  });

  // ── Clear with Cancel (no-op) ────────────────────────────────────────────────

  it('tapping the trash icon opens the Clear Chat alert', async () => {
    await ChatPage.waitForToastsDismissed();

    const trashBtn = await ChatPage.trashButton;
    await trashBtn.waitForDisplayed({ timeout: 10_000 });
    await trashBtn.click();

    // AlertController renders inside the WebView DOM — no native switch needed
    const alert = await $('ion-alert');
    await alert.waitForDisplayed({ timeout: 5_000 });
    await expect(alert).toBeDisplayed();
  });

  it('alert header says "Clear Chat"', async () => {
    // ion-alert may use scoped styles (light DOM) or shadow DOM depending on build.
    // Try both, prefer shadow root.
    const text = await driver.executeScript(
      `const alert = document.querySelector('ion-alert');
       if (!alert) return 'NO ALERT';
       const sr = alert.shadowRoot;
       if (sr) {
         const els = [...sr.querySelectorAll('h2, h1, [class*="title"]')];
         const t = els.map(e => e.textContent.trim()).filter(Boolean).join(' | ');
         if (t) return t;
       }
       // Scoped (light DOM) fallback
       const el = alert.querySelector('h2, h1, .alert-title');
       return el ? el.textContent.trim() : 'NOT FOUND';`,
      []
    );
    expect(String(text)).toContain('Clear Chat');
  });

  it('tapping Cancel dismisses the alert and keeps messages', async () => {
    await clickAlertButton('Cancel');

    await driver.waitUntil(async () => {
      const alertEl = await $('ion-alert');
      return !(await alertEl.isDisplayed().catch(() => false));
    }, { timeout: 3_000, timeoutMsg: 'Alert did not dismiss after Cancel' });

    // User message should still be present
    const userMsgs = await ChatPage.userMessages;
    expect(userMsgs.length).toBeGreaterThan(0);
  });

  // ── Clear with confirmation ───────────────────────────────────────────────────

  it('tapping trash → Clear removes all user messages', async () => {
    await ChatPage.waitForToastsDismissed();

    const trashBtn = await ChatPage.trashButton;
    await trashBtn.click();

    const alertEl = await $('ion-alert');
    await alertEl.waitForDisplayed({ timeout: 5_000 });

    await clickAlertButton('Clear');

    // Alert closes
    await driver.waitUntil(async () => {
      const a = await $('ion-alert');
      return !(await a.isDisplayed().catch(() => false));
    }, { timeout: 3_000, timeoutMsg: 'Alert did not dismiss after Clear' });

    // All user messages gone
    await driver.waitUntil(async () => {
      const userMsgs = await $$('.user-message');
      return userMsgs.length === 0;
    }, { timeout: 5_000, timeoutMsg: 'User messages did not clear' });
  });

  it('welcome message reappears after clearing the chat', async () => {
    // clearMessages() → addWelcomeMessage() fires → .welcome-card appears (NOT .assistant-message).
    // The welcome card is a dedicated template branch: <div *ngIf="msg.id === 'welcome'" class="welcome-card">
    await driver.waitUntil(async () => {
      const card    = await $('.welcome-card');
      const visible = await card.isDisplayed().catch(() => false);
      return visible;
    }, { timeout: 8_000, timeoutMsg: 'Welcome card did not reappear after clear' });
  });
});
