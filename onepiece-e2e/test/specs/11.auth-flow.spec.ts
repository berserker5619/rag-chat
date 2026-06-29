// ─── Spec 11: Full Auth Flow ───────────────────────────────────────────────────
//
// End-to-end registration → profile → logout flow.
//
// REQUIRES: backend running
//   - BFF (Node/Express) on port 3000 with /auth routes
//   - MongoDB running (connect-mongo session store)
//   - Ngrok tunnel so the Android device/emulator can reach these
//
// Test user:
//   A unique email is generated per run (timestamp) so repeated runs don't
//   clash on the unique-email constraint in MongoDB.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView } from '../helpers/context';
import ChatPage     from '../pageobjects/ChatPage';
import LoginPage    from '../pageobjects/LoginPage';
import RegisterPage from '../pageobjects/RegisterPage';
import ProfilePage  from '../pageobjects/ProfilePage';

// ── Test credentials (unique per run) ─────────────────────────────────────────

const TS        = Date.now();
const TEST_USER = `e2euser${TS}`;
const TEST_EMAIL= `e2e${TS}@otakuai.test`;
const TEST_PASS = 'testpass123';

// ─────────────────────────────────────────────────────────────────────────────

describe('Full Auth Flow', () => {

  before(async () => {
    await switchToWebView();
  });

  // ── Registration ───────────────────────────────────────────────────────────

  it('profile icon (guest) navigates to Login page', async () => {
    const btn = await ChatPage.profileButton;
    await btn.waitForDisplayed({ timeout: 10_000 });
    await btn.click();
    await LoginPage.waitForPage(10_000);
    await expect(LoginPage.submitButton).toBeDisplayed();
  });

  it('register link navigates to Register page', async () => {
    await LoginPage.goToRegister();
    await RegisterPage.waitForPage(10_000);
    await expect(RegisterPage.submitButton).toBeDisplayed();
  });

  it('submitting a valid registration form navigates to Home', async () => {
    await RegisterPage.fillForm(TEST_USER, TEST_EMAIL, TEST_PASS, TEST_PASS);
    await RegisterPage.submit();

    // Successful register → back to /home; wait for chat input as the landmark
    await (await ChatPage.chatInput).waitForDisplayed({ timeout: 15_000 });
    await expect(ChatPage.chatInput).toBeDisplayed();
    console.log(`  Registered: ${TEST_EMAIL}`);
  });

  // ── Logged-in profile navigation ───────────────────────────────────────────

  it('profile icon (logged in) navigates to Profile page', async () => {
    const btn = await ChatPage.profileButton;
    await btn.waitForDisplayed({ timeout: 5_000 });
    await btn.click();

    await ProfilePage.waitForPage(10_000);
  });

  it('profile page shows the correct username', async () => {
    // Give Angular a moment to populate the form from the user$ observable
    await driver.pause(1_000);
    const username = await ProfilePage.getUsernameValue();
    expect(username).toBe(TEST_USER);
  });

  it('profile page shows the correct email (read-only)', async () => {
    const email = await ProfilePage.getEmailValue();
    expect(email).toBe(TEST_EMAIL);
  });

  it('profile page shows the avatar image element', async () => {
    await expect(ProfilePage.avatar).toBeDisplayed();
  });

  it('profile page shows the logout button', async () => {
    await expect(ProfilePage.logoutButton).toBeDisplayed();
  });

  // ── Profile editing ────────────────────────────────────────────────────────

  it('updating the username and saving shows the success message', async () => {
    const newName = `${TEST_USER}upd`;

    await ProfilePage.fillUsername(newName);
    await ProfilePage.save();

    const msg = await ProfilePage.successMsg;
    await msg.waitForDisplayed({ timeout: 10_000 });
    const text = await msg.getText();
    expect(text).toContain('saved');
  });

  it('profile page reflects the updated username after save', async () => {
    // Wait for the success toast to dismiss, then read the field
    await driver.pause(2_500);
    const username = await ProfilePage.getUsernameValue();
    expect(username).toBe(`${TEST_USER}upd`);
  });

  // ── Logout ─────────────────────────────────────────────────────────────────

  it('tapping Logout navigates back to Home', async () => {
    await ProfilePage.logout();

    // After logout → /home with replaceUrl:true → chat input visible
    await (await ChatPage.chatInput).waitForDisplayed({ timeout: 10_000 });
    await expect(ChatPage.chatInput).toBeDisplayed();
    console.log('  Logged out successfully');
  });

  it('profile icon (after logout) routes back to Login page', async () => {
    const btn = await ChatPage.profileButton;
    await btn.waitForDisplayed({ timeout: 5_000 });
    await btn.click();

    await LoginPage.waitForPage(10_000);
    await expect(LoginPage.submitButton).toBeDisplayed();
    console.log('  Profile icon correctly routes to /login after logout');
  });

  after(async () => {
    // Return to home for any specs that run after this suite
    try {
      await driver.back();
      await driver.pause(500);
    } catch { /* already on home */ }
  });
});
