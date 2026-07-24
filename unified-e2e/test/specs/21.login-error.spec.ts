// ─── Spec 21: Login Failure Error ─────────────────────────────────────────────
//
// Tests server-side login failure: submitting wrong credentials shows an error
// message, and typing in the form clears it.
//
// REQUIRES: backend running (BFF with /auth/login route + MongoDB)
//
// CONCEPT: On a 401 response the Angular LoginPage component sets this.error
// to the server message and renders it in <p class="error-msg">.  This is a
// different code path from the client-side validation in spec 10, which fires
// before the HTTP call.  The error is cleared when the user edits either
// input field, signalling that they are trying again.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView, navigateToHome } from '../helpers/context';
import ChatPage  from '../pageobjects/ChatPage';
import LoginPage from '../pageobjects/LoginPage';

describe('Login Failure Error', () => {

  before(async () => {
    await switchToWebView();
    await navigateToHome();

    // Navigate to the login page via the profile button (guest → /login)
    const profileBtn = await ChatPage.profileButton;
    await profileBtn.waitForDisplayed({ timeout: 10_000 });
    await profileBtn.click();
    await LoginPage.waitForPage(10_000);
  });

  it('login page is displayed with a submit button', async () => {
    await expect(LoginPage.submitButton).toBeDisplayed();
  });

  it('submitting wrong credentials shows an error message', async () => {
    await LoginPage.fillEmail('nobody@example.invalid');
    await LoginPage.fillPassword('wrongpassword99');
    await LoginPage.submit();

    // Wait for the server to respond with a 401 and the component to render the error
    const errorMsg = await LoginPage.errorMsg;
    await errorMsg.waitForDisplayed({ timeout: 15_000 });
    await expect(errorMsg).toBeDisplayed();
  });

  it('error message text describes the failure', async () => {
    const text = await (await LoginPage.errorMsg).getText();
    expect(text.trim().length).toBeGreaterThan(0);
    // BFF returns messages like "Invalid credentials" or "User not found"
    expect(text.toLowerCase()).toMatch(/invalid|incorrect|not found|wrong|fail|error/i);
  });

  it('editing the email input clears the error message', async () => {
    // Typing signals the user is starting over — component resets this.error = ''
    await LoginPage.fillEmail('retry@example.invalid');
    await driver.pause(400);

    const errorMsg = await LoginPage.errorMsg;
    const visible  = await errorMsg.isDisplayed().catch(() => false);
    expect(visible).toBe(false);
  });

  after(async () => {
    // Return to home
    try {
      await LoginPage.goBack();
      await driver.pause(500);
    } catch { /* already on home */ }
  });
});
