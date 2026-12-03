// ─── Page Object Model ────────────────────────────────────────────────────────
//
// A Page Object centralises all CSS selectors in one place.
// Tests call page methods instead of hardcoding selectors.
// If the HTML changes, you update the selector here — not in every test.
// ─────────────────────────────────────────────────────────────────────────────

export class ChatPage {

  // ── Selectors ───────────────────────────────────────────────────────────────
  // CSS selectors work in the WebView context, just like in a browser.

  get title()           { return $('.title-text'); }
  get tipsPanel()       { return $('.tips-panel'); }
  get tipsHeader()      { return $('.tips-header'); }
  get messageList()     { return $('.message-list'); }
  get chatInput()       { return $('ion-textarea textarea'); }
  get sendButton()      { return $('.send-button'); }

  // Agent mode controls
  // XPath targets the ion-button whose icon carries class="icon-agent" (OtakuAI template)
  get agentToggle()     { return $('//ion-toolbar//ion-button[.//ion-icon[contains(@class,"icon-agent")]]'); }
  get agentBar()        { return $('.agent-bar'); }

  // Theme toggle (OtakuAI only) — match by icon name attribute (class bindings don't survive XPath in Appium WebView)
  get themeToggle()     { return $('//ion-toolbar//ion-button[.//ion-icon[@name="moon-outline" or @name="sunny-outline"]]'); }

  // Character counter — shown when input > 400 chars
  get charCounter()     { return $('.char-counter'); }

  // Toolbar action buttons — target the ion-button, not the icon inside it.
  // Clicking the inner ion-icon is intercepted by the shadow DOM button element.
  get moreButton()  { return $('//ion-toolbar//ion-button[.//ion-icon[@name="ellipsis-horizontal-outline"]]'); }
  get trashButton() { return $('//ion-toolbar//ion-button[.//ion-icon[@name="trash-outline"]]'); }

  // Message UI
  get messageActions()  { return $('.message-actions'); }
  get sources()         { return $('.sources'); }
  get sourceChips()     { return $$('.source-chip'); }

  // Network/state banners
  get offlineBanner()   { return $('.offline-banner'); }

  // Scroll-to-bottom FAB
  get scrollFab()       { return $('.scroll-fab'); }

  // Profile icon in toolbar — navigates to /profile (logged in) or /login (guest)
  get profileButton() {
    return $('//ion-toolbar//ion-button[.//ion-icon[@name="person-circle-outline"]]');
  }

  // Bookmarks icon in toolbar — opens the bookmarks modal (BookmarksPage)
  get bookmarksButton() {
    return $('//ion-toolbar//ion-button[.//ion-icon[@name="bookmark-outline"]]');
  }

  // Bookmarks modal elements
  get bookmarkCard()    { return $('.bm-card'); }
  get bookmarkCards()   { return $$('.bm-card'); }
  // Close button inside the bookmarks modal — target ion-button, not the icon inside
  get bookmarkClose()   { return $('//ion-modal//ion-button[.//ion-icon[@name="close-outline"]]'); }

  // Returns all universe chips
  get universeChips()   { return $$('.universe-chip'); }

  // Returns the chip matching a label (e.g. 'Naruto')
  // Chips are <div class="universe-chip"> with a <span class="universe-label"> child.
  universeChip(label: string) {
    return $(`//div[contains(@class,"universe-chip")][.//span[contains(@class,"universe-label") and contains(text(),"${label}")]]`);
  }

  // Returns all non-streaming assistant messages (have rendered content)
  get assistantMessages() { return $$('.assistant-message .message-text'); }

  // Returns all user messages
  get userMessages() { return $$('.user-message .message-text'); }

  // Star/bookmark button on a specific message (by index, 0 = first assistant message)
  // Layout is: share | star | copy → index * 3 + 1
  bookmarkButton(index = 0) {
    return $$('.message-actions ion-button[size="small"]')[index * 3 + 1];
  }

  // Empty state suggestion chips (shown before any messages)
  get suggestionChips() { return $$('.chip'); }

  // Action sheet button matched by visible text (partial match).
  // IMPORTANT: Action sheet elements live in the NATIVE layer on Android —
  // call switchToNative() before using this selector, then switchToWebView() after.
  actionSheetButton(text: string) {
    return $('button.action-sheet-button*=' + text);
  }

  // ── Actions ────────────────────────────────────────────────────────────────

  async typeQuestion(text: string) {
    const input = await this.chatInput;
    await input.waitForDisplayed({ timeout: 10_000 });
    await this.clearInput();
    await input.setValue(text);
  }

  // clearValue() alone doesn't fire Angular's (input) event in the WebView.
  // JS injection dispatches the event so Angular updates its model synchronously.
  async clearInput() {
    await driver.executeScript(
      `const el = document.querySelector('ion-textarea textarea');
       if (el) {
         el.value = '';
         el.dispatchEvent(new Event('input', { bubbles: true }));
         el.dispatchEvent(new Event('change', { bubbles: true }));
       }`,
      []
    );
  }

  async send() {
    const btn = await this.sendButton;
    await btn.waitForEnabled({ timeout: 5_000 });
    await btn.click();
  }

  async sendQuestion(text: string) {
    await this.typeQuestion(text);
    await this.send();
  }

  async selectUniverse(label: string) {
    await this.waitForToastsDismissed();
    const chip = await this.universeChip(label);
    await chip.waitForDisplayed({ timeout: 5_000 });
    await chip.click();
  }

  /** Wait until the count of completed assistant messages exceeds the given baseline. */
  async waitForResponse(timeoutMs = 120_000, baselineCount = 0) {
    await driver.waitUntil(async () => {
      const msgs = await $$('.assistant-message:not(.streaming) .message-text');
      return msgs.length > baselineCount;
    }, { timeout: timeoutMs, interval: 1_000, timeoutMsg: 'No assistant response received' });
  }

  /** Snapshot current completed assistant message count (call before sending). */
  async assistantMessageCount(): Promise<number> {
    const msgs = await $$('.assistant-message:not(.streaming) .message-text');
    return msgs.length;
  }

  // Wait for all Ionic toasts to dismiss before proceeding.
  // Toasts block clicks on elements underneath them.
  async waitForToastsDismissed(timeoutMs = 5_000) {
    await driver.waitUntil(async () => {
      const toasts = await $$('ion-toast');
      for (const t of toasts) {
        const visible = await t.isDisplayed().catch(() => false);
        if (visible) return false;
      }
      return true;
    }, { timeout: timeoutMs, interval: 200, timeoutMsg: 'Toast did not dismiss in time' });
  }

  async toggleAgentMode() {
    await this.waitForToastsDismissed();
    await (await this.agentToggle).click();
  }
}

export default new ChatPage();
