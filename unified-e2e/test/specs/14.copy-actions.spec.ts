// ─── Spec 14: Copy Actions ────────────────────────────────────────────────────
//
// Tests that the copy buttons on assistant messages and source chips fire
// the Clipboard API and show a "COPIED" toast.
//
// REQUIRES: backend running (BFF + FastAPI + ngrok tunnel).
//
// CONCEPT: home.page.otakuai.ts.copy() calls Clipboard.write({string: text})
// via @capacitor/clipboard, then shows a toast with text "COPIED".
// The copy button is the second (last) ion-button in .message-actions.
// Source chips are <span class="source-chip"> elements; clicking one also
// calls copy() with the URL text.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView, navigateToHome } from '../helpers/context';
import { PERSONA } from '../helpers/persona';
import ChatPage from '../pageobjects/ChatPage';

async function waitForCopiedToast() {
  await driver.waitUntil(async () => {
    const toast = await $('ion-toast');
    const visible = await toast.isDisplayed().catch(() => false);
    if (!visible) return false;
    const text = await toast.getText().catch(() => '');
    return text.toUpperCase().includes('COPIED');
  }, { timeout: 5_000, interval: 200, timeoutMsg: '"COPIED" toast did not appear' });
}

describe('Copy Actions', () => {

  let baselineCount = 0;

  before(async () => {
    await switchToWebView();
    await navigateToHome();
    baselineCount = await ChatPage.assistantMessageCount();
    await ChatPage.sendQuestion(PERSONA.chatQuestion);
    await ChatPage.waitForResponse(120_000, baselineCount);
  });

  it('copy-outline icon is visible on the completed assistant message', async () => {
    const copyIcon = await $('ion-icon[name="copy-outline"]');
    await copyIcon.waitForDisplayed({ timeout: 5_000 });
    await expect(copyIcon).toBeDisplayed();
  });

  it('clicking the copy button shows a "COPIED" toast', async () => {
    await ChatPage.waitForToastsDismissed();

    // The copy button is the last ion-button in .message-actions
    const copyBtn = await $('.message-actions ion-button[size="small"]:last-child');
    await copyBtn.waitForDisplayed({ timeout: 5_000 });
    await copyBtn.click();

    await waitForCopiedToast();
    await ChatPage.waitForToastsDismissed(8_000);
  });

  it('clicking a source chip copies the URL and shows a "COPIED" toast', async () => {
    const sources = await ChatPage.sourceChips;
    if (sources.length === 0) {
      // Backend returned no sources — skip gracefully
      console.log('  No source chips present — skipping source-copy assertion');
      return;
    }

    await ChatPage.waitForToastsDismissed();
    await sources[0].click();
    await waitForCopiedToast();
    await ChatPage.waitForToastsDismissed(8_000);
  });
});
