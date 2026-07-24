// ─── Spec 19: Welcome Card ────────────────────────────────────────────────────
//
// Tests the welcome card that appears when the message list is empty.
// No backend required.
//
// CONCEPT: addWelcomeMessage() inserts a Message with id='welcome'.  The home
// template renders this through a dedicated branch:
//   <div *ngIf="msg.id === 'welcome'" class="welcome-card">
//     <div class="welcome-body" [innerHTML]="msg.content | markdown"></div>
//   </div>
// This is NOT the same element as .assistant-message, which is used only for
// regular (non-welcome) responses.  The welcome card has no action buttons
// (.message-actions), no timestamp, and no sources section.
//
// After clearMessages(), the messages$ BehaviorSubject emits [] and — because
// historyLoaded is already true from startup — addWelcomeMessage() is called
// immediately, so the card reappears without needing the backend.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView, navigateToHome } from '../helpers/context';
import ChatPage from '../pageobjects/ChatPage';

async function clearChatViaAlert() {
  await ChatPage.waitForToastsDismissed();
  await (await ChatPage.trashButton).click();

  const alert = await $('ion-alert');
  await alert.waitForDisplayed({ timeout: 5_000 });

  await driver.waitUntil(async () => {
    return driver.executeScript(
      `const a = document.querySelector('ion-alert');
       if (!a) return false;
       const sr   = a.shadowRoot;
       const btns = sr
         ? Array.from(sr.querySelectorAll('button'))
         : Array.from(document.querySelectorAll('ion-alert button'));
       const btn  = btns.find(b => b.textContent.includes('Clear'));
       if (btn) { btn.click(); return true; }
       return false;`,
      []
    );
  }, { timeout: 5_000, interval: 300, timeoutMsg: 'Clear button not found in alert' });

  await driver.pause(800);
}

describe('Welcome Card', () => {

  before(async () => {
    await switchToWebView();
    await navigateToHome();
    // Clear chat so only the welcome card is in the message list
    await clearChatViaAlert();
  });

  it('.welcome-card element is displayed after clearing chat', async () => {
    const card = await $('.welcome-card');
    await card.waitForDisplayed({ timeout: 8_000 });
    await expect(card).toBeDisplayed();
  });

  it('.welcome-body contains rendered text content', async () => {
    const body = await $('.welcome-card .welcome-body');
    await body.waitForDisplayed({ timeout: 5_000 });
    const text = await body.getText();
    expect(text.trim().length).toBeGreaterThan(0);
  });

  it('welcome card has no .message-actions buttons (decorative only)', async () => {
    // Regular assistant messages show star/copy/timestamp in .message-actions.
    // The welcome card is a static banner — it must NOT have those controls.
    const actions = await $$('.welcome-card .message-actions');
    expect(actions.length).toBe(0);
  });
});
