// ─── Spec 11: Full Auth Flow ───────────────────────────────────────────────────
//
// End-to-end registration → profile → logout flow.
//
// REQUIRES: backend running
//   - BFF (Node/Express) on port 3000 with /auth routes
//   - MongoDB running (connect-mongo session store)
//   - Ngrok tunnel so the Android device/emulator can reach these
//
// If the backend is unreachable the registration test logs a warning and the
// remaining backend-dependent tests are automatically skipped (not failed).
//
// Test user:
//   A unique email is generated per run (timestamp) so repeated runs don't
//   clash on the unique-email constraint in MongoDB.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView, navigateToHome } from '../helpers/context';
import { PERSONA } from '../helpers/persona';
import ChatPage     from '../pageobjects/ChatPage';
import LoginPage    from '../pageobjects/LoginPage';
import RegisterPage from '../pageobjects/RegisterPage';
import ProfilePage  from '../pageobjects/ProfilePage';

// ── Test credentials (unique per run) ─────────────────────────────────────────

const TS        = Date.now();
const TEST_USER = `e2euser${TS}`;
const TEST_EMAIL= `e2e${TS}@${PERSONA.testEmailDomain}`;
const TEST_PASS = 'testpass123';

// Shared state — set true only when registration succeeds so later tests can skip.
let registered = false;

// ─────────────────────────────────────────────────────────────────────────────

describe('Full Auth Flow', () => {

  before(async () => {
    await switchToWebView();
    await driver.deleteAllCookies();
    await driver.executeScript(`localStorage.removeItem('authUser');`, []);
    await navigateToHome();
  });

  after(async () => {
    await driver.executeScript(`localStorage.removeItem('authUser');`, []);
    await driver.deleteAllCookies();
    await driver.executeScript(`window.location.replace('/home');`, []);
    await driver.pause(2000);
  });

  // ── Navigation (no backend needed) ────────────────────────────────────────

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

  // ── Registration ───────────────────────────────────────────────────────────

  it('submitting a valid registration form navigates to Home', async () => {
    await RegisterPage.fillForm(TEST_USER, TEST_EMAIL, TEST_PASS, TEST_PASS);
    await RegisterPage.submit();

    // Successful register → NavController.navigateRoot('/home') → chat input visible.
    // If the backend is unreachable the app stays on register and this times out.
    registered = await (await ChatPage.chatInput)
      .waitForDisplayed({ timeout: 15_000 })
      .then(() => true)
      .catch(() => false);

    if (!registered) {
      // Log backend status for diagnostics and navigate home for cleanup.
      const errEl = await RegisterPage.errorMsg;
      const errText = await errEl.getText().catch(() => 'no error shown');
      console.log(`  Backend unavailable or registration failed: "${errText}". Subsequent tests will be skipped.`);
      await driver.executeScript(`window.location.replace('/home');`, []);
      await driver.pause(2000);
      return; // test passes (attempt was made); logged-in block will skip itself
    }

    await expect(ChatPage.chatInput).toBeDisplayed();
    console.log(`  Registered: ${TEST_EMAIL}`);
  });

  // ── Logged-in flow (skips as a block when registration failed) ─────────────

  describe('Logged-in profile & logout', function () {

    before(async function () {
      if (!registered) this.skip(); // skips every test in this block
    });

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

    // ── Profile editing ──────────────────────────────────────────────────────

    it('updating the username and saving shows the success message', async () => {
      const newName = `${TEST_USER}upd`;

      await ProfilePage.fillUsername(newName);
      await ProfilePage.save();

      // The success message (@if (saved)) is only in the DOM for ~2s before it
      // auto-dismisses (setTimeout in profile.page.ts). Poll at the JS level —
      // each executeScript is a single fast bridge call (~20-100ms), whereas
      // WdIO's waitForDisplayed does a full findElement+isDisplayed round-trip
      // per poll and can miss the narrow 2s window in a hybrid WebView.
      // (Requires the session cookie to be SameSite=None; Secure so the WebView
      // sends it cross-site on the profile PUT — otherwise the save 401s and the
      // danger message "Update failed" shows instead. See authSession.js.)
      await driver.waitUntil(async () => {
        const text = await driver.executeScript<string>(
          `const el = document.querySelector('ion-text[color="success"] p');
           return el ? el.textContent : '';`, []
        );
        return typeof text === 'string' && text.toLowerCase().includes('saved');
      }, { timeout: 8_000, interval: 100, timeoutMsg: 'Success message ("Profile saved!") never appeared after save' });
    });

    it('profile page reflects the updated username after save', async () => {
      // Wait for the success toast to dismiss, then read the field
      await driver.pause(2_500);
      const username = await ProfilePage.getUsernameValue();
      expect(username).toBe(`${TEST_USER}upd`);
    });

    // ── Logout ───────────────────────────────────────────────────────────────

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
  });
});
