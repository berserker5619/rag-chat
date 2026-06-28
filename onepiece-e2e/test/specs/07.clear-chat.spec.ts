// ─── Spec 7: Clear Chat ───────────────────────────────────────────────────────
//
// Tests the trash icon → alert → Clear flow.
// No backend required — messages are injected directly into Angular's
// ChatService BehaviorSubject via executeScript.
//
// CONCEPT: ChatService.messagesSubject is accessible on the Angular component
// instance. We reach it through Angular's getComponent() debug helper (which
// is available in non-production builds) or by directly calling the service
// exposed on the window. As a simpler fallback we simulate a chip tap which
// calls askChip() → send() — but that requires a backend.
//
// The cleanest no-backend approach: inject the messages array directly into the
// BehaviorSubject so Angular re-renders without an HTTP call.
//
// The clear-chat alert is an Ionic AlertController dialog. On Android these
// render inside the WebView DOM (unlike action sheets), so no context switch
// is needed to interact with their buttons.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView } from '../helpers/context';
import ChatPage from '../pageobjects/ChatPage';

// Three message fixtures matching the Message interface in ChatService
const MESSAGE_FIXTURES = [
  {
    id       : 'msg-user-1',
    role     : 'user',
    content  : 'Who is Luffy?',
    sources  : [],
    timestamp: new Date(Date.now() - 60_000).toISOString(),
  },
  {
    id       : 'msg-asst-1',
    role     : 'assistant',
    content  : 'Monkey D. Luffy is the main protagonist of One Piece and the captain of the Straw Hat Pirates.',
    sources  : ['onepiece.fandom.com/wiki/Monkey_D._Luffy'],
    timestamp: new Date(Date.now() - 50_000).toISOString(),
  },
  {
    id       : 'msg-user-2',
    role     : 'user',
    content  : 'What is the One Piece?',
    sources  : [],
    timestamp: new Date(Date.now() - 40_000).toISOString(),
  },
];

describe('Clear Chat', () => {

  before(async () => {
    await switchToWebView();

    // ── Inject messages into Angular's ChatService BehaviorSubject ────────────
    // In an Ionic/Angular app the root injector is accessible via
    // getAllAngularRootElements() → the component's injector → ChatService.
    // We use the messagesSubject.next() method to push messages without HTTP.
    //
    // The script below walks Angular's component tree to find the ChatService
    // and calls messagesSubject.next() with our fixture data.
    await driver.executeScript(`
      (function() {
        const fixtures = ${JSON.stringify(MESSAGE_FIXTURES)}.map(m => ({
          ...m, timestamp: new Date(m.timestamp)
        }));

        // Angular keeps a reference to each host element's component instance.
        // '__ngContext__' holds the LView; index 8 is the component instance.
        const roots = getAllAngularRootElements();
        for (const root of roots) {
          const allEls = root.querySelectorAll('*');
          for (const el of allEls) {
            // Try to get the component instance
            const ctx = el['__ngContext__'];
            if (!ctx) continue;
            const instance = Array.isArray(ctx) ? ctx[8] : null;
            if (instance && instance.chatService && instance.chatService.messagesSubject) {
              instance.chatService.messagesSubject.next(fixtures);
              return;
            }
          }
        }
      })();
    `, []);

    // Give Angular change detection a moment to re-render the message list
    await driver.pause(1000);
  });

  // ── Pre-conditions ────────────────────────────────────────────────────────────

  it('pre-seeded messages are visible in the chat thread', async () => {
    // Wait for at least one user message to appear
    await driver.waitUntil(async () => {
      const userMsgs = await ChatPage.userMessages;
      return userMsgs.length > 0;
    }, { timeout: 10_000, timeoutMsg: 'No messages rendered after injection' });

    const userMsgs = await ChatPage.userMessages;
    expect(userMsgs.length).toBeGreaterThanOrEqual(1);
  });

  // ── Clear with Cancel (no-op) ────────────────────────────────────────────────

  it('tapping the trash icon opens the Clear Chat alert', async () => {
    const trashBtn = await ChatPage.trashButton;
    await trashBtn.waitForDisplayed({ timeout: 10_000 });
    await trashBtn.click();

    // AlertController renders inside the WebView DOM — no native switch needed
    const alert = await $('ion-alert');
    await alert.waitForDisplayed({ timeout: 5_000 });
    await expect(alert).toBeDisplayed();
  });

  it('alert header says "Clear Chat"', async () => {
    const header = await $('ion-alert .alert-title');
    await header.waitForDisplayed({ timeout: 3_000 });
    const text = await header.getText();
    expect(text).toContain('Clear Chat');
  });

  it('tapping Cancel dismisses the alert and keeps messages', async () => {
    // Find and tap the Cancel button inside the alert
    const cancelBtn = await $('ion-alert button.alert-button*=Cancel');
    await cancelBtn.waitForDisplayed({ timeout: 3_000 });
    await cancelBtn.click();

    // Alert should disappear
    await driver.waitUntil(async () => {
      const alertEl = await $('ion-alert');
      return !(await alertEl.isDisplayed().catch(() => false));
    }, { timeout: 3_000, timeoutMsg: 'Alert did not dismiss after Cancel' });

    // Messages should still be there
    const userMsgs = await ChatPage.userMessages;
    expect(userMsgs.length).toBeGreaterThan(0);
  });

  // ── Clear with confirmation ───────────────────────────────────────────────────

  it('tapping trash → Clear removes all messages', async () => {
    // Open the alert again
    const trashBtn = await ChatPage.trashButton;
    await trashBtn.click();

    const alertEl = await $('ion-alert');
    await alertEl.waitForDisplayed({ timeout: 5_000 });

    // Tap the destructive "Clear" button
    const clearBtn = await $('ion-alert button.alert-button*=Clear');
    await clearBtn.waitForDisplayed({ timeout: 3_000 });
    await clearBtn.click();

    // Alert closes and messages disappear
    await driver.waitUntil(async () => {
      const a = await $('ion-alert');
      return !(await a.isDisplayed().catch(() => false));
    }, { timeout: 3_000, timeoutMsg: 'Alert did not dismiss after Clear' });

    // User message elements should be gone
    await driver.waitUntil(async () => {
      const userMsgs = await $$('.user-message');
      return userMsgs.length === 0;
    }, { timeout: 5_000, timeoutMsg: 'Messages did not clear after tapping Clear' });
  });

  it('welcome message reappears after clearing the chat', async () => {
    // clearChat() calls showWelcome() after a 100ms timeout, which injects
    // the welcome assistant message into an otherwise empty thread.
    // Either the welcome assistant bubble OR the empty-state div is valid.
    await driver.waitUntil(async () => {
      const welcome    = await $('.assistant-message');
      const empty      = await $('.empty-state');
      const hasWelcome = await welcome.isDisplayed().catch(() => false);
      const hasEmpty   = await empty.isDisplayed().catch(() => false);
      return hasWelcome || hasEmpty;
    }, { timeout: 5_000, timeoutMsg: 'Neither welcome message nor empty state appeared after clear' });
  });
});
