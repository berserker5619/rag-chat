// ─── Spec 9: Auth Navigation ───────────────────────────────────────────────────
//
// Verifies that the profile icon is visible and routes correctly:
//   * Guest → profile icon → Login page
//   * Login page → register link → Register page
//   * Back buttons restore the previous page
//
// No backend required — all assertions are against navigation and UI structure.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView, navigateToHome } from '../helpers/context';
import ChatPage   from '../pageobjects/ChatPage';
import LoginPage  from '../pageobjects/LoginPage';
import RegisterPage from '../pageobjects/RegisterPage';

describe('Auth Navigation (guest)', () => {

  before(async () => {
    await switchToWebView();
    await driver.deleteAllCookies();
    await driver.executeScript(`localStorage.removeItem('authUser');`, []);
    await navigateToHome();
  });

  after(async () => {
    // Return to home page so subsequent specs start from a clean state.
    // If we are on a sub-page, pressing back twice is enough to reach home.
    try {
      await driver.back();
      await driver.pause(500);
      await driver.back();
      await driver.pause(500);
    } catch { /* already on home */ }
  });

  // ── Profile icon ───────────────────────────────────────────────────────────

  it('renders the profile icon button in the toolbar', async () => {
    await (await ChatPage.profileButton).waitForDisplayed({ timeout: 10_000 });
    await expect(ChatPage.profileButton).toBeDisplayed();
  });

  it('tapping the profile icon navigates to the Login page', async () => {
    const btn = await ChatPage.profileButton;
    await btn.waitForDisplayed({ timeout: 5_000 });
    await btn.click();

    // Wait for the login page's submit button to appear
    await LoginPage.waitForPage(10_000);
  });

  // ── Login page structure ───────────────────────────────────────────────────

  it('login page displays an email input', async () => {
    await expect(LoginPage.emailInputHost).toBeDisplayed();
  });

  it('login page displays a password input', async () => {
    await expect(LoginPage.passwordInputHost).toBeDisplayed();
  });

  it('login page displays a submit button', async () => {
    await expect(LoginPage.submitButton).toBeDisplayed();
  });

  it('login page has a link to the register page', async () => {
    await expect(LoginPage.registerLink).toBeDisplayed();
  });

  it('login page has a back button', async () => {
    await expect(LoginPage.backButton).toBeDisplayed();
  });

  // ── Register navigation ────────────────────────────────────────────────────

  it('tapping the register link opens the Register page', async () => {
    await LoginPage.goToRegister();
    await RegisterPage.waitForPage(10_000);
  });

  // ── Register page structure ────────────────────────────────────────────────

  it('register page displays a username input', async () => {
    await expect(RegisterPage.usernameInputHost).toBeDisplayed();
  });

  it('register page displays an email input', async () => {
    await expect(RegisterPage.emailInputHost).toBeDisplayed();
  });

  it('register page displays two password inputs (password + confirm)', async () => {
    const inputs = await RegisterPage.passwordInputHosts;
    expect(inputs.length).toBe(2);
  });

  it('register page displays a submit button', async () => {
    await expect(RegisterPage.submitButton).toBeDisplayed();
  });

  it('register page has a back button', async () => {
    // Login now navigates to /register via NavController.navigateForward, which
    // pushes it onto Ionic's nav stack so the ion-back-button renders.
    await expect(RegisterPage.backButton).toBeDisplayed();
  });

  // ── Back navigation ────────────────────────────────────────────────────────

  it('back from Register returns to the Login page', async () => {
    await RegisterPage.goBack();
    await LoginPage.waitForPage(10_000);
    await expect(LoginPage.submitButton).toBeDisplayed();
  });

  it('back from Login returns to the Home page', async () => {
    await LoginPage.goBack();
    // The chat input is the home page landmark
    await (await ChatPage.chatInput).waitForDisplayed({ timeout: 10_000 });
    await expect(ChatPage.chatInput).toBeDisplayed();
  });
});
