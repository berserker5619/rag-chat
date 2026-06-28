// ─── Spec 6: Bookmarks ────────────────────────────────────────────────────────
//
// Tests the bookmarks modal end-to-end.
//
// Strategy: Pre-seed 2 bookmarks into localStorage before the spec runs.
// This avoids any backend dependency for reading/deleting bookmarks.
// The app's ChatService reads bookmarks from localStorage on init.
//
// CONCEPT: After injecting localStorage data and calling driver.refresh(),
// the Ionic app re-bootstraps and ChatService picks up the stored bookmarks
// exactly as if the user had saved them manually in a previous session.
//
// Action sheets in Ionic render into the NATIVE layer on Android — we must
// call switchToNative() to interact with them, then switchToWebView() after.
//
// REQUIRES (only for the last it.skip test): backend running
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView, switchToNative } from '../helpers/context';
import ChatPage from '../pageobjects/ChatPage';

// Two bookmark fixtures — format must match the Bookmark interface in ChatService
const BOOKMARK_FIXTURES = [
  {
    id       : 'bm-test-1',
    content  : 'Roronoa Zoro is a swordsman who aims to become the greatest in the world.',
    sources  : ['onepiece.fandom.com/wiki/Roronoa_Zoro'],
    universe : 'onepiece',
    timestamp: new Date(Date.now() - 3600_000).toISOString(),
  },
  {
    id       : 'bm-test-2',
    content  : 'Naruto Uzumaki is the seventh Hokage of the Hidden Leaf Village.',
    sources  : ['naruto.fandom.com/wiki/Naruto_Uzumaki'],
    universe : 'naruto',
    timestamp: new Date(Date.now() - 7200_000).toISOString(),
  },
];

describe('Bookmarks', () => {

  before(async () => {
    await switchToWebView();

    // ── Pre-seed localStorage ──────────────────────────────────────────────
    // ChatService.loadPersisted() reads the 'bookmarks' key (see chat.service.ts).
    // Injecting here bypasses the need for a live backend or a star-tap flow.
    await driver.executeScript(`
      localStorage.setItem('bookmarks', JSON.stringify(${JSON.stringify(BOOKMARK_FIXTURES)}));
    `, []);

    // Reload the app so Angular re-runs ChatService.loadBookmarks()
    await driver.refresh();

    // Wait for the WebView to come back after the refresh
    await new Promise(r => setTimeout(r, 2000));
    await switchToWebView();
  });

  // ── Opening the modal ────────────────────────────────────────────────────────

  it('opens the bookmarks modal from the ⋯ menu', async () => {
    // Tap the ellipsis toolbar button to open the action sheet
    const moreBtn = await ChatPage.moreButton;
    await moreBtn.waitForDisplayed({ timeout: 10_000 });
    await moreBtn.click();

    // Action sheet is rendered in the NATIVE layer on Android
    await switchToNative();

    const bookmarksOption = await $('android=new UiSelector().textContains("Bookmarks")');
    await bookmarksOption.waitForDisplayed({ timeout: 5_000 });
    await bookmarksOption.click();

    // Return to WebView to interact with the modal content
    await switchToWebView();
  });

  it('shows the bookmarks page header', async () => {
    // The modal renders a BookmarksPage with its own ion-header
    const header = await $('span.title-text');
    await header.waitForDisplayed({ timeout: 5_000 });
    const text = await header.getText();
    expect(text).toContain('Bookmarks');
  });

  it('shows the correct number of bookmarks (2)', async () => {
    // Wait for bookmark cards to render
    await driver.waitUntil(async () => {
      const cards = await ChatPage.bookmarkCards;
      return cards.length === 2;
    }, { timeout: 5_000, timeoutMsg: 'Expected 2 bookmark cards' });

    const cards = await ChatPage.bookmarkCards;
    expect(cards.length).toBe(2);
  });

  it('each bookmark card shows a universe badge', async () => {
    const badges = await $$('.bm-universe');
    expect(badges.length).toBe(2);

    const texts = await Promise.all(badges.map(b => b.getText()));
    // Both badges should have non-empty text
    texts.forEach(t => expect(t.length).toBeGreaterThan(0));
  });

  it('each bookmark card shows a date', async () => {
    const dates = await $$('.bm-date');
    expect(dates.length).toBe(2);

    const texts = await Promise.all(dates.map(d => d.getText()));
    texts.forEach(t => expect(t.length).toBeGreaterThan(0));
  });

  it('each bookmark card shows the answer content', async () => {
    const bodies = await $$('.bm-body');
    expect(bodies.length).toBe(2);

    // First card should contain Zoro content
    const firstText = await bodies[0].getText();
    expect(firstText.length).toBeGreaterThan(10);
  });

  // ── Deleting a bookmark ───────────────────────────────────────────────────────

  it('tapping the trash icon on a card removes it (1 card remains)', async () => {
    // Each bm-card has a trash ion-button inside .bm-actions
    const trashBtns = await $$('.bm-actions ion-button[color="danger"]');
    expect(trashBtns.length).toBe(2);

    // Delete the first bookmark
    await trashBtns[0].click();

    await driver.waitUntil(async () => {
      const cards = await ChatPage.bookmarkCards;
      return cards.length === 1;
    }, { timeout: 5_000, timeoutMsg: 'Card count did not drop to 1 after delete' });

    const remaining = await ChatPage.bookmarkCards;
    expect(remaining.length).toBe(1);
  });

  // ── Closing the modal ────────────────────────────────────────────────────────

  it('closes the bookmarks modal via the X button', async () => {
    const closeBtn = await ChatPage.bookmarkClose;
    await closeBtn.waitForDisplayed({ timeout: 5_000 });
    await closeBtn.click();

    // After closing, the bm-card elements should no longer be present
    await driver.waitUntil(async () => {
      const cards = await $$('.bm-card');
      return cards.length === 0;
    }, { timeout: 5_000, timeoutMsg: 'Bookmarks modal did not close' });
  });

  // ── Backend-required test ─────────────────────────────────────────────────────

  // REQUIRES: backend running
  // This test demonstrates bookmarking via the star icon in a real chat response.
  // Skip when backend is unavailable to keep the suite green in offline mode.
  it.skip('bookmarks a response via the star icon (backend required)', async () => {
    // 1. Send a question
    await ChatPage.sendQuestion('Who is Monkey D. Luffy?');

    // 2. Wait for response
    await ChatPage.waitForResponse(60_000);

    // 3. Tap the star icon on the last assistant message
    const starIcon = await $('[name="star-outline"]');
    await starIcon.waitForDisplayed({ timeout: 5_000 });
    await starIcon.click();

    // 4. Icon should switch to filled star (star-active class)
    await driver.waitUntil(async () => {
      const active = await $$('.star-active');
      return active.length > 0;
    }, { timeout: 3_000, timeoutMsg: 'Star icon did not activate' });
  });
});
