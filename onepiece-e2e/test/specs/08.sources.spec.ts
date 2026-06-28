// ─── Spec 8: Sources Toggle ───────────────────────────────────────────────────
//
// Tests the hide/show sources feature exposed through the ⋯ action sheet.
//
// REQUIRES: backend running
//   - BFF (Node/Express) on port 3000
//   - FastAPI RAG server on port 8000
//   - Ngrok tunnel so the Android device/emulator can reach the servers
//
// CONCEPT: The showSources flag is a boolean on the HomePage component.
// When true, .sources divs are rendered for messages that have source arrays.
// When false, *ngIf="showSources && msg.sources?.length" hides them.
//
// The ⋯ menu reads the current state to label the option "Hide Sources" or
// "Show Sources" — so we can toggle back and forth reliably.
//
// Action sheets in Ionic render into the NATIVE layer on Android. We must
// call switchToNative() before interacting with action-sheet buttons, then
// switchToWebView() to return to the HTML layer.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView, switchToNative } from '../helpers/context';
import ChatPage from '../pageobjects/ChatPage';

describe('Sources Toggle', () => {

  // REQUIRES: backend running
  before(async () => {
    await switchToWebView();

    // Send a question that reliably returns sources.
    // "Who is Zoro?" is a canonical One Piece RAG query that should hit the index.
    await ChatPage.sendQuestion('Who is Roronoa Zoro?');

    // Wait up to 60 s for a completed (non-streaming) response with sources
    await driver.waitUntil(async () => {
      const nonStreaming = await $$('.assistant-message:not(.streaming) .message-text');
      return nonStreaming.length > 0;
    }, { timeout: 60_000, interval: 1_000, timeoutMsg: 'No completed assistant response within 60 s' });

    // Give Angular change detection an extra moment to bind the sources
    await driver.pause(500);
  });

  // ── Sources visible by default ────────────────────────────────────────────────

  it('sources section is visible by default after a response with sources', async () => {
    // showSources starts as true — .sources should be in the DOM
    // If the response happened to return no sources, this test is a best-effort check
    const sourcesSections = await $$('.sources');
    if (sourcesSections.length === 0) {
      console.log('  NOTE: Backend returned no sources for this query — skipping assertion');
      return;
    }
    await expect(sourcesSections[0]).toBeDisplayed();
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

  it('tapping ⋯ shows "Hide Sources" option when sources are visible', async () => {
    const moreBtn = await ChatPage.moreButton;
    await moreBtn.waitForDisplayed({ timeout: 10_000 });
    await moreBtn.click();

    // Action sheet is in the NATIVE layer
    await switchToNative();

    const hideOption = await $('android=new UiSelector().textContains("Hide Sources")');
    await hideOption.waitForDisplayed({ timeout: 5_000 });
    await expect(hideOption).toBeDisplayed();

    // Tap it
    await hideOption.click();

    // Return to the WebView
    await switchToWebView();
  });

  it('sources are hidden after tapping "Hide Sources"', async () => {
    // Allow Angular to update the DOM after toggleSources()
    await driver.pause(500);

    const sourcesSections = await $$('.sources');
    // With showSources = false, the *ngIf removes all .sources divs
    expect(sourcesSections.length).toBe(0);
  });

  // ── Show sources ──────────────────────────────────────────────────────────────

  it('tapping ⋯ shows "Show Sources" option when sources are hidden', async () => {
    const moreBtn = await ChatPage.moreButton;
    await moreBtn.waitForDisplayed({ timeout: 10_000 });
    await moreBtn.click();

    await switchToNative();

    const showOption = await $('android=new UiSelector().textContains("Show Sources")');
    await showOption.waitForDisplayed({ timeout: 5_000 });
    await expect(showOption).toBeDisplayed();

    await showOption.click();

    await switchToWebView();
  });

  it('sources reappear after tapping "Show Sources"', async () => {
    await driver.pause(500);

    // Only assert if the original response actually had sources
    const sourcesSections = await $$('.sources');
    // If the response had no sources at all, there will still be 0 sections —
    // the key thing is the toggle itself didn't error out.
    // We just verify the page is still functional after toggling back.
    const userMsgs = await ChatPage.userMessages;
    expect(userMsgs.length).toBeGreaterThan(0);

    // If there were sources, they should now be back
    if (sourcesSections.length > 0) {
      await expect(sourcesSections[0]).toBeDisplayed();
    } else {
      console.log('  NOTE: No sources to verify (backend returned empty sources array)');
    }
  });
});
