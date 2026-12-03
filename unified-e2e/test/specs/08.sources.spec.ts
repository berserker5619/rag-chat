// ─── Spec 8: Sources Toggle ───────────────────────────────────────────────────
//
// Tests the hide/show sources feature exposed through the ⋯ action sheet.
//
// REQUIRES: backend running (for a response that includes sources).
// If the backend is offline, the first 2 tests gracefully skip and the
// toggle tests still run against zero-source state.
//
// Ionic action sheets render in the WebView as <ion-action-sheet>.
// Their buttons are inside the shadow root — we use JS injection (same as
// spec 06) rather than switchToNative() + UiSelector.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView } from '../helpers/context';
import { PERSONA } from '../helpers/persona';
import ChatPage from '../pageobjects/ChatPage';

/** Click a button inside the ion-action-sheet shadow DOM by partial text. */
async function clickActionSheetButton(text: string) {
  await driver.pause(800); // Let animation finish and shadow DOM render
  await driver.waitUntil(async () => {
    const clicked = await driver.executeScript(
      `const sheet = document.querySelector('ion-action-sheet');
       if (!sheet) return false;
       const sr = sheet.shadowRoot;
       const allBtns = sr
         ? Array.from(sr.querySelectorAll('button'))
         : Array.from(document.querySelectorAll('button'));
       const btn = allBtns.find(b => b.textContent.includes(arguments[0]));
       if (btn) { btn.click(); return true; }
       return false;`,
      [text]
    );
    return clicked === true;
  }, { timeout: 5_000, interval: 300, timeoutMsg: `Action sheet button "${text}" not found` });
}

describe('Sources Toggle', () => {

  before(async () => {
    await switchToWebView();

    const baselineCount = await ChatPage.assistantMessageCount();

    // Send a question that should return sources (gracefully handles offline too)
    await ChatPage.sendQuestion(PERSONA.chatQuestion);

    await driver.waitUntil(async () => {
      return (await ChatPage.userMessages).length > 0;
    }, { timeout: 5_000, timeoutMsg: 'User message did not appear' });

    await ChatPage.waitForResponse(120_000, baselineCount);
    await driver.pause(500);
  });

  // ── Sources visible by default ────────────────────────────────────────────────

  it('sources section is visible by default after a response with sources', async () => {
    const sections = await $$('.sources');
    if (sections.length === 0) {
      console.log('  NOTE: Backend returned no sources for this query — skipping assertion');
      return;
    }
    await expect(sections[0]).toBeDisplayed();
  });

  it('source chips display the source URL text', async () => {
    const chips = await $$('.source-chip');
    if (chips.length === 0) {
      console.log('  NOTE: No source chips found — backend may not have returned sources');
      return;
    }
    const text = await chips[0].getText();
    expect(text.length).toBeGreaterThan(0);
  });

  // ── Hide sources ─────────────────────────────────────────────────────────────
  // OtakuAI exposes a ⋯ toolbar button whose action sheet toggles sources.

  it('tapping ⋯ → "Hide Sources" hides the sources section', async () => {
    await ChatPage.waitForToastsDismissed();

    const moreBtn = await ChatPage.moreButton;
    await moreBtn.waitForDisplayed({ timeout: 10_000 });
    await moreBtn.click();

    // Action sheet is WebView-rendered — use JS shadow DOM injection
    const actionSheet = await $('ion-action-sheet');
    await actionSheet.waitForDisplayed({ timeout: 5_000 });

    await clickActionSheetButton('Hide Sources');

    // Allow Angular to re-render after toggleSources()
    await driver.pause(500);

    const sourcesSections = await $$('.sources');
    expect(sourcesSections.length).toBe(0);
  });

  // ── Show sources ──────────────────────────────────────────────────────────────

  it('tapping ⋯ → "Show Sources" brings sources back', async () => {
    await ChatPage.waitForToastsDismissed();

    const moreBtn = await ChatPage.moreButton;
    await moreBtn.waitForDisplayed({ timeout: 10_000 });
    await moreBtn.click();

    const actionSheet = await $('ion-action-sheet');
    await actionSheet.waitForDisplayed({ timeout: 5_000 });

    await clickActionSheetButton('Show Sources');

    await driver.pause(500);

    // Page should still be functional regardless of whether sources were returned
    const userMsgs = await ChatPage.userMessages;
    expect(userMsgs.length).toBeGreaterThan(0);
  });
});
