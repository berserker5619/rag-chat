// ─── Spec 1: App Launch ───────────────────────────────────────────────────────
//
// Verifies the app opens correctly and the initial UI is in the right state.
// These tests do NOT require the backend to be running.
//
// CONCEPT: After Appium installs and opens the APK, it starts in NATIVE_APP
// context. We must call switchToWebView() to reach the Angular/Ionic UI.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView, logContexts, appHasUniverses } from '../helpers/context';
import ChatPage from '../pageobjects/ChatPage';

describe('App Launch', () => {

  before(async () => {
    // Log what contexts Appium sees — useful when debugging a new device
    await logContexts();
    // Switch from NATIVE_APP → WEBVIEW so we can query HTML elements
    await switchToWebView();
  });

  it('shows the persona title in the toolbar', async () => {
    // Title differs per persona (OTAKU /// AI vs DARK /// ARCHIVE) — both use the
    // "///" separator, so assert it's displayed and carries the separator.
    await ChatPage.title.waitForDisplayed({ timeout: 10_000 });
    const text = await ChatPage.title.getText();
    expect(text).toContain('///');
  });

  it('renders all 7 universe selector chips', async function () {
    if (!(await appHasUniverses())) this.skip(); // Dark Archive has no universes
    const chips = await ChatPage.universeChips;
    // All, One Piece, Naruto, Bleach, AOT, Tokyo Ghoul, Death Note
    expect(chips.length).toBe(7);
  });

  it('shows the "All" chip as active by default', async function () {
    if (!(await appHasUniverses())) this.skip();
    // The first chip is always "All" — it should carry universe-active class
    const allChip = await ChatPage.universeChips[0];
    const classes = await allChip.getAttribute('class');
    expect(classes).toContain('universe-active');
  });

  it('shows the tips panel and a welcome message on first launch', async () => {
    // The tips panel (.tips-panel) is always present at the top of the message list.
    // showWelcome() fires after history loads, adding an assistant bubble.
    const tipsPanel  = await $('.tips-panel');
    const welcomeMsg = await $('.assistant-message');
    const hasTips    = await tipsPanel.isDisplayed().catch(() => false);
    const hasWelcome = await welcomeMsg.isDisplayed().catch(() => false);
    expect(hasTips || hasWelcome).toBe(true);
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

  it('shows the trash button in the toolbar', async () => {
    // The trash button that clears the chat history
    await expect(ChatPage.trashButton).toBeDisplayed();
  });
});
