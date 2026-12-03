// ─── Spec 15: Bookmark Toggle on Message ─────────────────────────────────────
//
// Tests starring and un-starring an assistant message directly via the action
// button row, and verifies that localStorage is updated accordingly.
//
// REQUIRES: backend running (BFF + FastAPI + ngrok tunnel) for the chat response.
// If the backend is unavailable the before hook sets responseReceived = false and
// all tests inside the inner describe are skipped cleanly via this.skip().
//
// CONCEPT: .message-actions has two ion-button[size="small"] elements:
//   [0] = star/bookmark   [1] = copy
// Clicking [0] calls toggleBookmark(msg) → chatService.toggleBookmark() →
// updates bookmarks in memory + localStorage + shows toast "BOOKMARKED"/"REMOVED".
// The icon switches between 'star-outline' (not bookmarked) and 'star' (bookmarked).
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView, navigateToHome } from '../helpers/context';
import { PERSONA } from '../helpers/persona';
import ChatPage from '../pageobjects/ChatPage';

async function getBookmarkCount(): Promise<number> {
  const count = await driver.executeScript(
    `const bm = JSON.parse(localStorage.getItem('bookmarks') || '[]');
     return Array.isArray(bm) ? bm.length : 0;`,
    []
  );
  return Number(count);
}

/** Layout: <span class="time"> | star-button [0] | copy-button [1] (first-child is a span, not a button) */
const starButton = () => $$('.message-actions ion-button[size="small"]')[0];

describe('Bookmark Toggle on Message', () => {

  let baselineCount = 0;
  let responseReceived = false;

  before(async () => {
    await switchToWebView();

    // Clear bookmarks BEFORE navigating so the reload re-inits ChatService with
    // empty state — clearing after navigateToHome leaves the in-memory
    // bookmarksSubject populated from whatever a prior spec left behind.
    await driver.executeScript(`localStorage.removeItem('bookmarks');`, []);
    await navigateToHome();
    await driver.executeScript(`localStorage.removeItem('bookmarks');`, []);

    baselineCount = await ChatPage.assistantMessageCount();
    await ChatPage.sendQuestion(PERSONA.chatQuestion);

    // Catch backend unavailability without throwing — inner describe will skip
    responseReceived = await ChatPage.waitForResponse(120_000, baselineCount)
      .then(() => true)
      .catch((e: Error) => {
        console.log(`  RAG backend unavailable: ${e.message} — bookmark tests will be skipped`);
        return false;
      });
  });

  after(async () => {
    await driver.executeScript(`localStorage.removeItem('bookmarks');`, []);
  });

  // ── Backend-dependent tests — skipped as a block if response didn't arrive ──

  describe('bookmark actions', function () {

    // this.skip() is called synchronously (before any await) so Mocha handles it correctly
    before(async function () {
      if (!responseReceived) this.skip();
    });

    it('star-outline icon is visible on the response (not yet bookmarked)', async () => {
      const outline = await $('ion-icon[name="star-outline"]');
      await outline.waitForDisplayed({ timeout: 5_000 });
      await expect(outline).toBeDisplayed();
    });

    it('clicking the star button bookmarks the message', async () => {
      await ChatPage.waitForToastsDismissed();

      const btn = await starButton();
      await btn.waitForDisplayed({ timeout: 5_000 });
      await btn.click();

      await driver.waitUntil(async () => {
        const filled = await $('ion-icon[name="star"]');
        return filled.isDisplayed().catch(() => false);
      }, { timeout: 5_000, timeoutMsg: 'Star icon did not fill after bookmarking' });
    });

    it('localStorage contains one bookmark after starring', async () => {
      await ChatPage.waitForToastsDismissed();
      expect(await getBookmarkCount()).toBe(1);
    });

    it('clicking the star button again removes the bookmark', async () => {
      await ChatPage.waitForToastsDismissed();

      const btn = await starButton();
      await btn.click();

      await driver.waitUntil(async () => {
        const outline = await $('ion-icon[name="star-outline"]');
        return outline.isDisplayed().catch(() => false);
      }, { timeout: 5_000, timeoutMsg: 'Star icon did not revert to outline after un-bookmarking' });
    });

    it('localStorage bookmark count is back to zero after un-starring', async () => {
      await ChatPage.waitForToastsDismissed();
      expect(await getBookmarkCount()).toBe(0);
    });

  });
});
