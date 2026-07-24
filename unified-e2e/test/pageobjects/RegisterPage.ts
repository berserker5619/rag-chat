// ─── RegisterPage page object ──────────────────────────────────────────────────

export class RegisterPage {

  // ── Selectors ────────────────────────────────────────────────────────────────
  // All selectors are scoped to <app-register> (the component host), which is
  // unique in the DOM and avoids false matches with the login page's elements.

  get usernameInputHost() { return $('app-register ion-input[type="text"]'); }
  get emailInputHost()    { return $('app-register ion-input[type="email"]'); }
  get passwordInputHosts(){ return $$('app-register ion-input[type="password"]'); }

  get submitButton()  { return $('app-register ion-button.auth-btn'); }
  get errorMsg()      { return $('app-register p.error-msg'); }

  // Link back to login
  get loginLink()     { return $('app-register .switch-link a'); }
  // Scope to app-register: Ionic keeps the login page in the DOM too, so an
  // unscoped ion-back-button would match login's (hidden) button first.
  get backButton()    { return $('app-register ion-back-button'); }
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
       input.dispatchEvent(new Event('input',  { bubbles: true, composed: true }));
       input.dispatchEvent(new Event('change', { bubbles: true, composed: true }));
       host.dispatchEvent(new CustomEvent('ionInput',  { bubbles: true, detail: { value: arguments[1] } }));
       host.dispatchEvent(new CustomEvent('ionChange', { bubbles: true, detail: { value: arguments[1] } }));`,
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
       input.dispatchEvent(new Event('input',  { bubbles: true, composed: true }));
       input.dispatchEvent(new Event('change', { bubbles: true, composed: true }));
       host.dispatchEvent(new CustomEvent('ionInput',  { bubbles: true, detail: { value: arguments[2] } }));
       host.dispatchEvent(new CustomEvent('ionChange', { bubbles: true, detail: { value: arguments[2] } }));`,
      [cssSelector, index, value]
    );
  }

  async fillUsername(value: string)      { await this.fillIonInput('app-register ion-input[type="text"]',  value); }
  async fillEmail(value: string)         { await this.fillIonInput('app-register ion-input[type="email"]', value); }
  async fillPassword(value: string)      { await this.fillIonInputByIndex('app-register ion-input[type="password"]', 0, value); }
  async fillConfirmPassword(value: string){ await this.fillIonInputByIndex('app-register ion-input[type="password"]', 1, value); }

  async fillForm(username: string, email: string, password: string, confirm: string) {
    await this.fillUsername(username);
    await this.fillEmail(email);
    await this.fillPassword(password);
    await this.fillConfirmPassword(confirm);
  }

  async submit() {
    const btn = await this.submitButton;
    await btn.waitForDisplayed({ timeout: 5_000 });
    // Register form has 4 inputs; button may be below the fold on a phone-sized screen.
    // scrollIntoView ensures CDP coordinates land on the visible button.
    await btn.scrollIntoView();
    await driver.pause(400);
    await btn.click();
  }

  async goBack() {
    await driver.executeScript(`window.history.back();`, []);
    await driver.pause(800);
  }

  async waitForPage(timeoutMs = 10_000) {
    // ion-input[type="text"] (username) is unique to the register page — login has none
    await (await this.usernameInputHost).waitForDisplayed({ timeout: timeoutMs });
  }
}

export default new RegisterPage();
