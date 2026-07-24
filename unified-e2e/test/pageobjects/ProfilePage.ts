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

  // Save button — scoped to app-profile to avoid matching home-page toolbar buttons
  get saveButton()  { return $('app-profile ion-buttons[slot="end"] ion-button'); }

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
       input.dispatchEvent(new Event('input',  { bubbles: true, composed: true }));
       input.dispatchEvent(new Event('change', { bubbles: true, composed: true }));
       host.dispatchEvent(new CustomEvent('ionInput',  { bubbles: true, detail: { value: arguments[1] } }));
       host.dispatchEvent(new CustomEvent('ionChange', { bubbles: true, detail: { value: arguments[1] } }));`,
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
    await btn.scrollIntoView();
    await driver.pause(300);
    await btn.click();
  }

  async waitForPage(timeoutMs = 10_000) {
    await (await this.usernameInputHost).waitForDisplayed({ timeout: timeoutMs });
  }
}

export default new ProfilePage();
