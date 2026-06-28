// ─── Page Object Model ────────────────────────────────────────────────────────
//
// A Page Object centralises all CSS selectors in one place.
// Tests call page methods instead of hardcoding selectors.
// If the HTML changes, you update the selector here — not in every test.
// ─────────────────────────────────────────────────────────────────────────────

export class ChatPage {

  // ── Selectors ───────────────────────────────────────────────────────────────
  // CSS selectors work in the WebView context, just like in a browser.

  get title()           { return $('span.title-text'); }
  get emptyState()      { return $('.empty-state'); }
  get emptyIcon()       { return $('.empty-icon'); }
  get emptySub()        { return $('.empty-sub'); }
  get messageList()     { return $('.message-list'); }
  get chatInput()       { return $('ion-textarea textarea'); }
  get sendButton()      { return $('.send-button'); }

  // Agent mode controls
  get agentToggle()     { return $('.agent-toggle'); }
  get agentBar()        { return $('.agent-bar'); }

  // Character counter — shown when input > 400 chars
  get charCounter()     { return $('.char-counter'); }

  // Toolbar action buttons
  // The ⋯ (ellipsis) button — matched by its icon name attribute
  get moreButton()      { return $('ion-button ion-icon[name="ellipsis-horizontal-outline"]'); }
  // The trash button — matched by its icon name attribute
  get trashButton()     { return $('ion-button ion-icon[name="trash-outline"]'); }

  // Message UI
  get messageActions()  { return $('.message-actions'); }
  get sources()         { return $('.sources'); }
  get sourceChips()     { return $$('.source-chip'); }

  // Network/state banners
  get offlineBanner()   { return $('.offline-banner'); }

  // Scroll-to-bottom FAB
  get scrollFab()       { return $('.scroll-fab'); }

  // Bookmarks modal elements
  get bookmarkCard()    { return $('.bm-card'); }
  get bookmarkCards()   { return $$('.bm-card'); }
  // Close button inside the bookmarks modal
  get bookmarkClose()   { return $('ion-button ion-icon[name="close-outline"]'); }

  // Returns all universe chips
  get universeChips()   { return $$('.universe-chip'); }

  // Returns the chip matching a label (e.g. 'Naruto')
  universeChip(label: string) {
    return $(`//span[@class="universe-chip" or contains(@class,"universe-chip")][.//span[contains(text(),"${label}")]]`);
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
    await input.clearValue();
    await input.setValue(text);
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
    const chip = await this.universeChip(label);
    await chip.waitForDisplayed({ timeout: 5_000 });
    await chip.click();
  }

  /** Wait until at least one assistant message is visible (non-streaming). */
  async waitForResponse(timeoutMs = 60_000) {
    // Wait for streaming to finish — streaming messages have class 'streaming'
    await driver.waitUntil(async () => {
      const msgs = await $$('.assistant-message:not(.streaming) .message-text');
      return msgs.length > 0;
    }, { timeout: timeoutMs, interval: 1_000, timeoutMsg: 'No assistant response received' });
  }

  async toggleAgentMode() {
    await (await this.agentToggle).click();
  }
}

export default new ChatPage();
