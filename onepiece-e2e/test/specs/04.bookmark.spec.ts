// ─── Spec 4: Bookmarks ────────────────────────────────────────────────────────
//
// Tests the bookmark flow end-to-end:
//   1. Send a question (requires backend)
//   2. Tap the star icon on the response
//   3. Open the Bookmarks page via the ⋯ menu
//   4. Verify the bookmarked answer is visible
//
// CONCEPT: The Bookmarks page is a modal. Appium handles modals just like any
// other view once they're in the DOM — no special handling needed.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView } from '../helpers/context';
import ChatPage from '../pageobjects/ChatPage';

describe('Bookmarks', () => {

  before(async () => {
    await switchToWebView();
    // Send a question so there's a response to bookmark
    await ChatPage.sendQuestion('Who is Roronoa Zoro?');
    await ChatPage.waitForResponse(60_000);
  });

  it('star icon is shown on the assistant response', async () => {
    // The star button sits inside .message-actions on each assistant message
    const starBtns = await $$('.message-actions ion-button');
    expect(starBtns.length).toBeGreaterThan(0);
  });

  it('tapping the star bookmarks the message (icon turns solid)', async () => {
    // Find the star icon — it starts as 'star-outline', becomes 'star' when active
    const starIcon = await $('ion-button .star-outline, ion-button [name="star-outline"]');
    await starIcon.waitForDisplayed({ timeout: 5_000 });
    await starIcon.click();

    // After clicking, the icon should switch to filled star (.star-active class)
    await driver.waitUntil(async () => {
      const activeStars = await $$('.star-active');
      return activeStars.length > 0;
    }, { timeout: 3_000, timeoutMsg: 'Star icon did not become active after tap' });
  });

  it('opens the bookmarks modal from the ⋯ menu', async () => {
    // Tap the ⋯ (ellipsis) button
    const moreBtn = await $('ion-button ion-icon[name="ellipsis-horizontal-outline"]');
    await moreBtn.waitForDisplayed({ timeout: 5_000 });
    await moreBtn.click();

    // Action sheet appears — tap "Bookmarks"
    const bookmarksOption = await $('button.action-sheet-button*=Bookmarks');
    await bookmarksOption.waitForDisplayed({ timeout: 5_000 });
    await bookmarksOption.click();
  });

  it('bookmarks modal shows the saved answer', async () => {
    // Modal should be open — check for bookmark card
    const card = await $('.bm-card');
    await card.waitForDisplayed({ timeout: 5_000 });
    await expect(card).toBeDisplayed();
  });

  it('bookmark card shows the universe badge', async () => {
    const badge = await $('.bm-universe');
    await expect(badge).toBeDisplayed();
    const text = await badge.getText();
    expect(text.length).toBeGreaterThan(0);
  });

  it('bookmark card shows the full answer content', async () => {
    const body = await $('.bm-body');
    await expect(body).toBeDisplayed();
    const text = await body.getText();
    expect(text.length).toBeGreaterThan(20);
  });

  it('closes the bookmarks modal', async () => {
    const closeBtn = await $('ion-button ion-icon[name="close-outline"]');
    await closeBtn.waitForDisplayed({ timeout: 3_000 });
    await closeBtn.click();

    // Modal should be gone
    await driver.waitUntil(async () => {
      const cards = await $$('.bm-card');
      return cards.length === 0;
    }, { timeout: 3_000, timeoutMsg: 'Bookmarks modal did not close' });
  });
});
