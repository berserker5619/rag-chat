// ─── Spec 13: Tips Panel & Suggestion Chips ───────────────────────────────────
//
// Tests the collapsible tips/chips panel and the suggestion chip click behaviour.
// No backend required.
//
// CONCEPT: The .tips-panel starts OPEN (chipsOpen = true in home.page.otakuai.ts).
// Clicking .tips-header toggles the chipsOpen flag, adding/removing the
// .tips-body-visible class from .tips-body. Clicking a suggestion chip calls
// askChip(chip) which sets this.query = chip then immediately calls send().
// The user message appears in the thread without needing the backend.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView, navigateToHome } from '../helpers/context';
import ChatPage from '../pageobjects/ChatPage';

async function isTipsExpanded(): Promise<boolean> {
  const body    = await $('.tips-body');
  const classes = await body.getAttribute('class').catch(() => '');
  return (classes || '').includes('tips-body-visible');
}

describe('Tips Panel & Suggestion Chips', () => {

  before(async () => {
    await switchToWebView();
    await navigateToHome();

    // Scroll message list to top so the tips panel is in viewport
    await driver.executeScript(
      `const l = document.querySelector('.message-list'); if (l) l.scrollTop = 0;`, []
    );
    await driver.pause(300);

    // Ensure the panel starts collapsed for a deterministic first assertion
    if (await isTipsExpanded()) {
      await (await ChatPage.tipsHeader).click();
      await driver.pause(300);
    }
  });

  it('tips panel is rendered on the page', async () => {
    const panel = await ChatPage.tipsPanel;
    await panel.waitForDisplayed({ timeout: 10_000 });
    await expect(panel).toBeDisplayed();
  });

  it('tips body is hidden when collapsed', async () => {
    expect(await isTipsExpanded()).toBe(false);
  });

  it('clicking the tips header expands the panel', async () => {
    const header = await ChatPage.tipsHeader;
    await header.waitForDisplayed({ timeout: 5_000 });
    await header.click();
    await driver.pause(300);
    expect(await isTipsExpanded()).toBe(true);
  });

  it('suggestion chips are visible after expanding', async () => {
    const chips = await ChatPage.suggestionChips;
    expect(chips.length).toBeGreaterThan(0);
  });

  it('clicking a suggestion chip sends a message with that chip text', async () => {
    const chips    = await ChatPage.suggestionChips;
    const first    = chips[0];
    const chipText = await first.getText();

    const usersBefore = (await ChatPage.userMessages).length;
    await first.click();

    // askChip() immediately calls send() — a user message bubble appears right away
    await driver.waitUntil(async () => {
      return (await ChatPage.userMessages).length > usersBefore;
    }, { timeout: 5_000, timeoutMsg: 'User message did not appear after clicking chip' });

    const msgs = await ChatPage.userMessages;
    const text = await msgs[msgs.length - 1].getText();
    expect(text).toBe(chipText);
  });

  after(async () => {
    // Clear chat so subsequent specs start from a clean thread
    await ChatPage.waitForToastsDismissed();
    await (await ChatPage.trashButton).click();
    const alert = await $('ion-alert');
    await alert.waitForDisplayed({ timeout: 5_000 });
    await driver.executeScript(
      `const a = document.querySelector('ion-alert');
       if (!a) return;
       const sr = a.shadowRoot;
       const btns = sr
         ? Array.from(sr.querySelectorAll('button'))
         : Array.from(document.querySelectorAll('ion-alert button'));
       const btn = btns.find(b => b.textContent.includes('Clear'));
       if (btn) btn.click();`,
      []
    );
    await driver.pause(800);
  });
});
