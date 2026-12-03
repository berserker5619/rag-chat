// ─── Spec 17: Universe Message Isolation ──────────────────────────────────────
//
// Verifies that messages are stored per-universe and do not bleed across when
// the user switches universe tabs.
// No backend required — user message bubbles appear immediately on send
// (even if the backend is offline, the user bubble is rendered right away).
//
// CONCEPT: ChatService holds a Map<string, Message[]> keyed by universe.
// setUniverse(key) swaps the active message list so each universe has its own
// independent thread. This spec exploits that: type a message in "All", switch
// to a secondary universe, verify it's empty, switch back, verify it's restored.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView, navigateToHome } from '../helpers/context';
import { PERSONA } from '../helpers/persona';
import ChatPage from '../pageobjects/ChatPage';

/** JS helper shared in clear-chat spec — click the alert button by text. */
async function clickAlertClear() {
  await driver.waitUntil(async () => {
    const clicked = await driver.executeScript(
      `const a = document.querySelector('ion-alert');
       if (!a) return false;
       const sr = a.shadowRoot;
       const btns = sr
         ? Array.from(sr.querySelectorAll('button'))
         : Array.from(document.querySelectorAll('ion-alert button'));
       const btn = btns.find(b => b.textContent.includes('Clear'));
       if (btn) { btn.click(); return true; }
       return false;`,
      []
    );
    return clicked === true;
  }, { timeout: 5_000, interval: 300, timeoutMsg: 'Clear button not found in alert' });
}

const SECOND_UNIVERSE = PERSONA.secondaryUniverse;

describe('Universe Message Isolation', () => {

  before(async () => {
    await switchToWebView();
    await navigateToHome();

    // Start from a known-clean state: "All" universe, no messages
    await ChatPage.selectUniverse('All');
    await ChatPage.waitForToastsDismissed();

    await (await ChatPage.trashButton).click();
    const alert = await $('ion-alert');
    await alert.waitForDisplayed({ timeout: 5_000 });
    await clickAlertClear();
    await driver.pause(800);
  });

  it('typing and sending a question in "All" creates a user message', async () => {
    await ChatPage.typeQuestion(PERSONA.sampleQuestion);
    await (await ChatPage.sendButton).click();

    await driver.waitUntil(async () => {
      return (await ChatPage.userMessages).length > 0;
    }, { timeout: 5_000, timeoutMsg: 'User message did not appear in "All" universe' });

    const text = await (await ChatPage.userMessages)[0].getText();
    expect(text).toContain(PERSONA.sampleKeyword);
  });

  it(`switching to "${SECOND_UNIVERSE}" shows no user messages`, async () => {
    await ChatPage.selectUniverse(SECOND_UNIVERSE);
    await driver.pause(500);

    const msgs = await ChatPage.userMessages;
    expect(msgs.length).toBe(0);
  });

  it(`"${SECOND_UNIVERSE}" universe shows only the welcome state (no carried-over messages)`, async () => {
    const tipsPanel = await ChatPage.tipsPanel;
    const hasTips   = await tipsPanel.isDisplayed().catch(() => false);
    const userMsgs  = await ChatPage.userMessages;

    // Either the tips panel is visible OR the universe is genuinely empty
    expect(hasTips || userMsgs.length === 0).toBe(true);
  });

  it('switching back to "All" restores the original message', async () => {
    await ChatPage.selectUniverse('All');
    await driver.pause(500);

    await driver.waitUntil(async () => {
      return (await ChatPage.userMessages).length > 0;
    }, { timeout: 5_000, timeoutMsg: '"All" messages did not restore after switching back' });

    const text = await (await ChatPage.userMessages)[0].getText();
    expect(text).toContain(PERSONA.sampleKeyword);
  });

  it(`"${SECOND_UNIVERSE}" universe is still empty when revisited`, async () => {
    await ChatPage.selectUniverse(SECOND_UNIVERSE);
    await driver.pause(500);

    const msgs = await ChatPage.userMessages;
    expect(msgs.length).toBe(0);
  });

  after(async () => {
    // Return to "All" and clear chat to leave a clean state for any future specs
    await ChatPage.selectUniverse('All');
    await driver.pause(300);
    await ChatPage.waitForToastsDismissed();

    await (await ChatPage.trashButton).click();
    const alert = await $('ion-alert');
    await alert.waitForDisplayed({ timeout: 5_000 });
    await clickAlertClear();
    await driver.pause(800);
  });
});
