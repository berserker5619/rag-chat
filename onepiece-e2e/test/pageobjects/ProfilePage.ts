// ─── ProfilePage page object ──────────────────────────────────────────────────

export class ProfilePage {

  // ── Selectors ────────────────────────────────────────────────────────────────

  // Username: only non-readonly, non-url ion-input (has maxlength="30")
  get usernameInputHost()  { return $('ion-input[maxlength="30"]'); }
  // Email: readonly ion-input
  get emailInputHost()     { return $('ion-input[readonly]'); }
  // Avatar URL: type="url" ion-input
  get avatarUrlInputHost() { return $('ion-input[type="url"]'); }

  // Favourite universe select
  get universeSelect()     { return $('ion-select'); }

  // Save button — in toolbar end slot, shows "Save" text when not saving
  get saveButton()  { return $('//ion-buttons[@slot="end"]//ion-button'); }

  // Logout button — danger/outline in the content area
  get logoutButton(){ return $('ion-button.logout-btn'); }

  // Status messages
  get successMsg()  { return $('ion-text[color="success"] p'); }
  get errorMsg()    { return $('ion-text[color="danger"] p'); }

  // Avatar image
  get avatar()      { return $('ion-avatar img'); }

  get title()       { return $('ion-title'); }
  get backButton()  { return $('ion-back-button'); }

  // ── Actions ──────────────────────────────────────────────────────────────────

  async fillIonInput(cssSelector: string, value: string): Promise<void> {
    await driver.executeScript(
      `const host = document.querySelector(arguments[0]);
       if (!host) return;
       const input = (host.shadowRoot || host).querySelector('input');
       if (!input) return;
       const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
       if (setter) setter.call(input, arguments[1]);
       input.dispatchEvent(new Event('input',  { bubbles: true }));
       input.dispatchEvent(new Event('change', { bubbles: true }));`,
      [cssSelector, value]
    );
  }

  async fillUsername(value: string) { await this.fillIonInput('ion-input[maxlength="30"]', value); }

  async readIonInputValue(cssSelector: string): Promise<string> {
    return (await driver.executeScript(
      `const host = document.querySelector(arguments[0]);
       if (!host) return '';
       const input = (host.shadowRoot || host).querySelector('input');
       return input ? input.value : '';`,
      [cssSelector]
    )) as string;
  }

  async getUsernameValue(): Promise<string> {
    return this.readIonInputValue('ion-input[maxlength="30"]');
  }

  async getEmailValue(): Promise<string> {
    return this.readIonInputValue('ion-input[readonly]');
  }

  async save() {
    const btn = await this.saveButton;
    await btn.waitForDisplayed({ timeout: 5_000 });
    await btn.click();
  }

  async logout() {
    const btn = await this.logoutButton;
    await btn.waitForDisplayed({ timeout: 5_000 });
    await btn.click();
  }

  async waitForPage(timeoutMs = 10_000) {
    await (await this.logoutButton).waitForDisplayed({ timeout: timeoutMs });
  }
}

export default new ProfilePage();
