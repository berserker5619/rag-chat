// ─── RegisterPage page object ─────────────────────────────────────────────────

export class RegisterPage {

  // ── Selectors ────────────────────────────────────────────────────────────────

  get usernameInputHost() { return $('ion-input[type="text"]'); }
  get emailInputHost()    { return $('ion-input[type="email"]'); }
  // Two password inputs: index 0 = password, index 1 = confirm password
  get passwordInputHosts(){ return $$('ion-input[type="password"]'); }

  get submitButton()  { return $('ion-button.auth-btn'); }
  get errorMsg()      { return $('p.error-msg'); }

  // Link back to login
  get loginLink()     { return $('//p[contains(@class,"switch-link")]//a'); }
  get backButton()    { return $('ion-back-button'); }
  get title()         { return $('ion-title'); }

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

  async fillIonInputByIndex(cssSelector: string, index: number, value: string): Promise<void> {
    await driver.executeScript(
      `const hosts = document.querySelectorAll(arguments[0]);
       const host  = hosts[arguments[1]];
       if (!host) return;
       const input = (host.shadowRoot || host).querySelector('input');
       if (!input) return;
       const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
       if (setter) setter.call(input, arguments[2]);
       input.dispatchEvent(new Event('input',  { bubbles: true }));
       input.dispatchEvent(new Event('change', { bubbles: true }));`,
      [cssSelector, index, value]
    );
  }

  async fillUsername(value: string)      { await this.fillIonInput('ion-input[type="text"]',  value); }
  async fillEmail(value: string)         { await this.fillIonInput('ion-input[type="email"]', value); }
  async fillPassword(value: string)      { await this.fillIonInputByIndex('ion-input[type="password"]', 0, value); }
  async fillConfirmPassword(value: string){ await this.fillIonInputByIndex('ion-input[type="password"]', 1, value); }

  async fillForm(username: string, email: string, password: string, confirm: string) {
    await this.fillUsername(username);
    await this.fillEmail(email);
    await this.fillPassword(password);
    await this.fillConfirmPassword(confirm);
  }

  async submit() {
    const btn = await this.submitButton;
    await btn.waitForDisplayed({ timeout: 5_000 });
    await btn.click();
  }

  async goBack() {
    const btn = await this.backButton;
    await btn.waitForDisplayed({ timeout: 5_000 });
    await btn.click();
  }

  async waitForPage(timeoutMs = 10_000) {
    await (await this.submitButton).waitForDisplayed({ timeout: timeoutMs });
  }
}

export default new RegisterPage();
