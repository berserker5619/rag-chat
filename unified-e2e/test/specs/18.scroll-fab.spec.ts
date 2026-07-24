// ─── Spec 18: Scroll FAB ──────────────────────────────────────────────────────
//
// Tests the floating scroll-to-bottom button (.scroll-fab).
// No backend required.
//
// CONCEPT: showScrollFab becomes true when onScroll() reads
// (el.scrollHeight - el.scrollTop - el.clientHeight) > 200 from
// this.messageList.nativeElement (the @ViewChild reference).
//
// We inject a 3 000 px spacer into .messages-inner to create overflow, then
// set scrollTop = 0 and dispatch a native 'scroll' event.  Angular's zone.js
// intercepts the event, runs onScroll(), and the FAB appears via *ngIf.
// Clicking the FAB calls scrollToBottom() which sets scrollTop = scrollHeight,
// triggering another scroll event → showScrollFab = false → FAB removed.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView, navigateToHome } from '../helpers/context';
import ChatPage from '../pageobjects/ChatPage';

const SPACER_ID = '__e2e-scroll-spacer__';

async function addScrollOverflow() {
  await driver.executeScript(
    `const list  = document.querySelector('.message-list');
     if (!list) return;
     // OtakuAI wraps messages in .messages-inner; Dark Archive appends directly
     // to .message-list — fall back to the list itself.
     const inner = list.querySelector('.messages-inner') || list;
     // Remove any existing spacer from a previous run
     const old = document.getElementById(arguments[0]);
     if (old) old.remove();
     const spacer    = document.createElement('div');
     spacer.id       = arguments[0];
     // flexShrink:0 + minHeight so the spacer keeps its height inside a flex
     // column (Dark Archive's .message-list is display:flex).
     spacer.style.height     = '3000px';
     spacer.style.minHeight  = '3000px';
     spacer.style.flexShrink = '0';
     inner.prepend(spacer);
     list.scrollTop  = 0;
     list.dispatchEvent(new Event('scroll'));`,
    [SPACER_ID]
  );
}

async function removeScrollOverflow() {
  await driver.executeScript(
    `const spacer = document.getElementById(arguments[0]);
     if (spacer) spacer.remove();
     const list = document.querySelector('.message-list');
     if (list) {
       list.scrollTop = list.scrollHeight;
       list.dispatchEvent(new Event('scroll'));
     }`,
    [SPACER_ID]
  );
}

describe('Scroll FAB', () => {

  before(async () => {
    await switchToWebView();
    await navigateToHome();
    // Ensure the list is scrolled to the bottom (FAB hidden) before we start
    await removeScrollOverflow().catch(() => { /* no spacer present, fine */ });
    await driver.pause(300);
  });

  it('scroll FAB is hidden when the message list is at the bottom', async () => {
    const fab     = await ChatPage.scrollFab;
    const visible = await fab.isDisplayed().catch(() => false);
    expect(visible).toBe(false);
  });

  it('FAB appears after scrolling more than 200 px above the bottom', async () => {
    await addScrollOverflow();
    await driver.pause(400); // allow zone.js + Angular change detection

    const fab = await ChatPage.scrollFab;
    await fab.waitForDisplayed({ timeout: 5_000 });
    await expect(fab).toBeDisplayed();
  });

  it('FAB contains the down-arrow icon', async () => {
    const icon = await $('ion-icon[name="arrow-down-circle-outline"]');
    await expect(icon).toBeDisplayed();
  });

  it('clicking the FAB scrolls back to bottom and hides the FAB', async () => {
    const fab = await ChatPage.scrollFab;
    await fab.click();
    await driver.pause(400);

    await driver.waitUntil(async () => {
      const f = await ChatPage.scrollFab;
      return !(await f.isDisplayed().catch(() => false));
    }, { timeout: 5_000, timeoutMsg: 'Scroll FAB did not hide after tapping it' });
  });

  after(async () => {
    // Clean up any leftover spacer so subsequent specs see the real DOM
    await removeScrollOverflow().catch(() => {});
  });
});
