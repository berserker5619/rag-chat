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

  it('shows the empty state with suggestion chips', async () => {
    await expect(ChatPage.emptyState).toBeDisplayed();
    const chips = await ChatPage.suggestionChips;
    expect(chips.length).toBeGreaterThan(0);
  });

  it('renders the message input and send button', async () => {
    await expect(ChatPage.chatInput).toBeDisplayed();
    await expect(ChatPage.sendButton).toBeDisplayed();
  });

  it('send button is disabled when input is empty', async () => {
    const btn = await ChatPage.sendButton;
    await expect(btn).toBeDisabled();
  });
});
