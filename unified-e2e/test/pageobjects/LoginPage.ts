// ─── LoginPage page object ────────────────────────────────────────────────────

export class LoginPage {

  // ── Selectors ────────────────────────────────────────────────────────────────

  // Ion-input components with shadow DOM — wait for the host element before filling.
  get emailInputHost()    { return $('ion-input[type="email"]'); }
  get passwordInputHost() { return $('ion-input[type="password"]'); }

  // Submit button has class .auth-btn (defined in the component styles)
  get submitButton()  { return $('ion-button.auth-btn'); }

  // Error paragraph shown when validation or login fails
  get errorMsg()      { return $('p.error-msg'); }

  // Link that navigates to the register page
  get registerLink()  { return $('//p[contains(@class,"switch-link")]//a'); }

  // Back button in the toolbar header
  get backButton()    { return $('ion-back-button'); }

  // ion-title text is in the slot (light DOM accessible via getText in WebView)
  get title()         { return $('ion-title'); }

  // ── Actions ──────────────────────────────────────────────────────────────────

  /** Fill an ion-input's inner <input> via JS (handles shadow DOM + fires Angular events). */
  async fillIonInput(cssSelector: string, value: string): Promise<void> {
    await driver.executeScript(
      `const host = document.querySelector(arguments[0]);
       if (!host) return;
       const input = (host.shadowRoot || host).querySelector('input');
       if (!input) return;
       const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
       if (setter) setter.call(input, arguments[1]);
       // composed: true lets the event cross shadow DOM so Angular's (input) handler fires
       input.dispatchEvent(new Event('input',  { bubbles: true, composed: true }));
       input.dispatchEvent(new Event('change', { bubbles: true, composed: true }));
       // Also dispatch Ionic's custom ionInput event on the host for (ionInput) bindings
       host.dispatchEvent(new CustomEvent('ionInput', { bubbles: true, detail: { value: arguments[1] } }));`,
      [cssSelector, value]
    );
  }

  async fillEmail(value: string)    { await this.fillIonInput('ion-input[type="email"]', value); }
  async fillPassword(value: string) { await this.fillIonInput('ion-input[type="password"]', value); }

  async submit() {
    const btn = await this.submitButton;
    await btn.waitForDisplayed({ timeout: 5_000 });
    await btn.click();
  }

  async goToRegister() {
    const link = await this.registerLink;
    await link.waitForDisplayed({ timeout: 5_000 });
    await link.click();
  }

  async goBack() {
    await driver.executeScript(`window.history.back();`, []);
    await driver.pause(800);
  }

  /** Wait until the login page is visible. */
  async waitForPage(timeoutMs = 10_000) {
    await (await this.submitButton).waitForDisplayed({ timeout: timeoutMs });
  }
}

export default new LoginPage();
