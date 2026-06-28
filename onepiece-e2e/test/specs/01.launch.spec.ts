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
    // All, One Piece, Naruto, Bleach, AOT, Tokyo Ghoul, Death Note
    expect(chips.length).toBe(7);
  });

  it('shows the "All" chip as active by default', async () => {
    // The first chip is always "All" — it should carry universe-active class
    const allChip = await ChatPage.universeChips[0];
    const classes = await allChip.getAttribute('class');
    expect(classes).toContain('universe-active');
  });

  it('shows the welcome message or empty state on first launch', async () => {
    // Fresh install: showWelcome() fires after history loads with no session,
    // so we'll see an assistant bubble. On repeated runs with noReset:true
    // the empty-state div may be present instead. Either is valid.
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
    // not on the inner shadow-DOM button — so we check getAttribute, not isEnabled()
    const btn      = await ChatPage.sendButton;
    const disabled = await btn.getAttribute('disabled');
    // disabled attribute present means the button is disabled
    expect(disabled).not.toBeNull();
  });

  it('shows the agent-toggle button in the toolbar', async () => {
    // The flash/flash-outline icon button that triggers agent mode
    await expect(ChatPage.agentToggle).toBeDisplayed();
  });

  it('shows the more (⋯) button in the toolbar', async () => {
    // The ellipsis button that opens the action sheet menu
    await expect(ChatPage.moreButton).toBeDisplayed();
  });

  it('shows the trash button in the toolbar', async () => {
    // The trash button that clears the chat history
    await expect(ChatPage.trashButton).toBeDisplayed();
  });
});
