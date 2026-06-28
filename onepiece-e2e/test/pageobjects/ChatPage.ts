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
  get messageList()     { return $('.message-list'); }
  get chatInput()       { return $('ion-textarea textarea'); }
  get sendButton()      { return $('.send-button'); }
  get agentToggle()     { return $('.agent-toggle'); }
  get agentBar()        { return $('.agent-bar'); }
  get moreButton()      { return $('ion-button[fill="clear"]:nth-child(2)'); }
  get scrollFab()       { return $('.scroll-fab'); }

  // Returns all universe chips
  get universeChips()   { return $$('.universe-chip'); }

  // Returns the chip matching a label (e.g. 'Naruto')
  universeChip(label: string) {
    return $(`//span[@class="universe-chip" or contains(@class,"universe-chip")][.//span[contains(text(),"${label}")]]`);
  }

  // Returns all assistant messages
  get assistantMessages() { return $$('.assistant-message .message-text'); }

  // Returns all user messages
  get userMessages() { return $$('.user-message .message-text'); }

  // Star/bookmark button on a specific message (by index, 0 = first)
  bookmarkButton(index = 0) {
    return $$('.message-actions ion-button[size="small"]')[index * 3 + 1];
  }

  // Empty state suggestion chips
  get suggestionChips() { return $$('.chip'); }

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
