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
// Ionic action sheets render in the WebView DOM as <ion-action-sheet>.
// Their buttons are inside the shadow DOM — we use shadow$() to click them.
// Ionic modals also render in the WebView — no native context switch needed.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView, navigateToHome, appHasUniverses } from '../helpers/context';
import { PERSONA } from '../helpers/persona';
import ChatPage from '../pageobjects/ChatPage';

const BOOKMARK_FIXTURES = [
  {
    id       : 'bm-test-1',
    content  : PERSONA.bookmarkFixture.content,
    sources  : PERSONA.bookmarkFixture.sources,
    universe : PERSONA.bookmarkFixture.universe,
    timestamp: new Date(Date.now() - 3600_000).toISOString(),
  },
  {
    id       : 'bm-test-2',
    content  : `${PERSONA.bookmarkFixture.question} — ${PERSONA.bookmarkFixture.content}`,
    sources  : PERSONA.bookmarkFixture.sources,
    universe : PERSONA.bookmarkFixture.universe,
    timestamp: new Date(Date.now() - 7200_000).toISOString(),
  },
];

describe('Bookmarks', () => {

  before(async () => {
    await switchToWebView();
    await navigateToHome();

    // Pre-seed localStorage so ChatService loads 2 bookmarks on restart
    await driver.executeScript(
      `localStorage.setItem('bookmarks', JSON.stringify(arguments[0]));`,
      [BOOKMARK_FIXTURES]
    );

    // Reload so Angular re-bootstraps and picks up the localStorage data
    await driver.executeScript(`window.location.replace('/home');`, []);
    await driver.pause(2500);
    await switchToWebView();
  });

  after(async () => {
    // Clear the seeded bookmarks AND reload so ChatService's in-memory
    // bookmarksSubject resets — otherwise the leftover bookmark pollutes later
    // specs (e.g. 15) that clear localStorage but not the in-memory state.
    await driver.executeScript(`localStorage.removeItem('bookmarks');`, []);
    await driver.executeScript(`window.location.replace('/home');`, []);
    await driver.pause(2000);
  });

  // ── Opening the modal ────────────────────────────────────────────────────────

  it('opens the bookmarks modal from the toolbar button', async () => {
    // OtakuAI exposes bookmarks via a toolbar button that presents BookmarksPage
    // as an ion-modal (see home.page.otakuai.ts openBookmarks()).
    const btn = await ChatPage.bookmarksButton;
    await btn.waitForDisplayed({ timeout: 10_000 });
    await btn.click();

    // Wait for the bookmarks modal to open
    const modal = await $('ion-modal');
    await modal.waitForDisplayed({ timeout: 5_000 });
  });

  it('shows the bookmarks page header', async () => {
    // BookmarksPage title is a .title-wrap containing the label "BOOKMARKS"
    const modal  = await $('ion-modal');
    const header = await modal.$('.title-wrap');
    await header.waitForDisplayed({ timeout: 5_000 });
    const text = await header.getText();
    expect(text.toLowerCase()).toContain('bookmark');
  });

  it('shows the correct number of bookmarks (2)', async () => {
    await driver.waitUntil(async () => {
      const cards = await ChatPage.bookmarkCards;
      return cards.length === 2;
    }, { timeout: 5_000, timeoutMsg: 'Expected 2 bookmark cards' });

    expect((await ChatPage.bookmarkCards).length).toBe(2);
  });

  it('each bookmark card shows a universe badge', async function () {
    if (!(await appHasUniverses())) this.skip(); // .bm-universe renders only when persona.hasUniverses
    const badges = await $$('.bm-universe');
    expect(badges.length).toBe(2);
    // Spread into a plain array so Promise.all gets a standard Promise[]
    const texts = await Promise.all([...badges].map(b => b.getText()));
    texts.forEach(t => expect(t.length).toBeGreaterThan(0));
  });

  it('each bookmark card shows a date', async () => {
    const dates = await $$('.bm-date');
    expect(dates.length).toBe(2);
    const texts = await Promise.all([...dates].map(d => d.getText()));
    texts.forEach(t => expect(t.length).toBeGreaterThan(0));
  });

  it('each bookmark card shows the answer content', async () => {
    const bodies = await $$('.bm-body');
    expect(bodies.length).toBe(2);
    const firstText = await bodies[0].getText();
    expect(firstText.length).toBeGreaterThan(10);
  });

  // ── Deleting a bookmark ───────────────────────────────────────────────────────

  it('tapping the trash icon on a card removes it (1 card remains)', async () => {
    const trashBtns = await $$('.bm-actions ion-button[color="danger"]');
    expect(trashBtns.length).toBe(2);

    await trashBtns[0].click();

    await driver.waitUntil(async () => {
      const cards = await ChatPage.bookmarkCards;
      return cards.length === 1;
    }, { timeout: 5_000, timeoutMsg: 'Card count did not drop to 1 after delete' });

    expect((await ChatPage.bookmarkCards).length).toBe(1);
  });

  // ── Closing the modal ────────────────────────────────────────────────────────

  it('closes the bookmarks modal via the X button', async () => {
    const closeBtn = await ChatPage.bookmarkClose;
    await closeBtn.waitForDisplayed({ timeout: 5_000 });
    await closeBtn.click();

    await driver.waitUntil(async () => {
      const cards = await $$('.bm-card');
      return cards.length === 0;
    }, { timeout: 5_000, timeoutMsg: 'Bookmarks modal did not close' });
  });
});
