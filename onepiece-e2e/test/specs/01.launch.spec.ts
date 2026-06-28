// ─── Spec 1: App Launch ───────────────────────────────────────────────────────
//
// Verifies the app opens correctly and the initial UI is in the right state.
// These tests do NOT require the backend to be running.
//
// CONCEPT: After Appium installs and opens the APK, it starts in NATIVE_APP
// context. We must call switchToWebView() to reach the Angular/Ionic UI.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView, logContexts } from '../helpers/context';
import ChatPage from '../pageobjects/ChatPage';

describe('App Launch', () => {

  before(async () => {
    // Log what contexts Appium sees — useful when debugging a new device
    await logContexts();
    // Switch from NATIVE_APP → WEBVIEW so we can query HTML elements
    await switchToWebView();
  });

  it('shows the OtakuAI title in the toolbar', async () => {
    await ChatPage.title.waitForDisplayed({ timeout: 10_000 });
    await expect(ChatPage.title).toHaveText('OtakuAI');
  });

  it('renders all 7 universe selector chips', async () => {
    const chips = await ChatPage.universeChips;
    // All universe, One Piece, Naruto, Bleach, AOT, Tokyo Ghoul, Death Note
    expect(chips.length).toBe(7);
  });

  it('shows the "All" chip as active by default', async () => {
    const allChip = await ChatPage.universeChips[0];
    const classes  = await allChip.getAttribute('class');
    expect(classes).toContain('universe-active');
  });

  it('shows the welcome message or empty state on first launch', async () => {
    // Fresh install: app shows a welcome assistant message (not the empty-state div)
    // because showWelcome() fires after history loads with no session.
    // Either the welcome message OR the empty-state chips must be present.
    const welcomeMsg = await $('.assistant-message');
    const emptyState = await $('.empty-state');
    const hasWelcome = await welcomeMsg.isDisplayed().catch(() => false);
    const hasEmpty   = await emptyState.isDisplayed().catch(() => false);
    expect(hasWelcome || hasEmpty).toBe(true);
  });

  it('renders the message input and send button', async () => {
    await expect(ChatPage.chatInput).toBeDisplayed();
    await expect(ChatPage.sendButton).toBeDisplayed();
  });

  it('send button is disabled when input is empty', async () => {
    // Ionic web components set the 'disabled' attribute on the custom element,
    // not on the inner shadow-DOM button — so check getAttribute instead of isEnabled()
    const btn      = await ChatPage.sendButton;
    const disabled = await btn.getAttribute('disabled');
    expect(disabled).not.toBeNull(); // null means attribute absent = enabled
  });
});
