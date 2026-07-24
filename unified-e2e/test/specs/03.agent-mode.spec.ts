// ─── Spec 3: Agent Mode ───────────────────────────────────────────────────────
//
// Tests the agent-mode toggle and its visible effects on the UI:
//   - Agent bar appears/disappears when toggling
//   - Input placeholder text changes between modes
//   - State persists across universe switches
//
// No backend required — all state is managed client-side.
//
// CONCEPT: agentMode is stored in ChatService.agentMode$ (BehaviorSubject).
// Tapping .agent-toggle calls toggleAgentMode() which flips the subject.
// The *ngIf on .agent-bar and placeholder binding react immediately.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView, appHasUniverses } from '../helpers/context';
import ChatPage from '../pageobjects/ChatPage';

describe('Agent Mode', () => {

  before(async () => {
    await switchToWebView();
  });

  it('agent bar is hidden on load (agent mode is off by default)', async () => {
    // agentMode starts as false → *ngIf="agentMode" removes the bar from the DOM
    const agentBar = await ChatPage.agentBar;
    const visible  = await agentBar.isDisplayed().catch(() => false);
    expect(visible).toBe(false);
  });

  it('tapping agent toggle shows the agent bar', async () => {
    const toggle = await ChatPage.agentToggle;
    await toggle.waitForDisplayed({ timeout: 10_000 });
    await toggle.click();

    // Bar should now appear with the "Agent Mode" label
    const agentBar = await ChatPage.agentBar;
    await agentBar.waitForDisplayed({ timeout: 5_000 });
    await expect(agentBar).toBeDisplayed();
  });

  it('agent bar contains "Agent Mode" text', async () => {
    const agentBar = await ChatPage.agentBar;
    const text     = await agentBar.getText();
    expect(text).toContain('Agent Mode');
  });

  it('input placeholder changes to agent-mode text', async () => {
    // When agentMode is true: placeholder = 'Ask a complex question...'
    // When agentMode is false: placeholder = 'Ask anything anime & manga...'
    const input       = await ChatPage.chatInput;
    const placeholder = await input.getAttribute('placeholder');
    expect(placeholder).toContain('complex question');
  });

  it('tapping agent toggle again hides the agent bar', async () => {
    const toggle = await ChatPage.agentToggle;
    await toggle.click();

    // Give Angular change detection a moment
    await driver.pause(300);

    const agentBar = await ChatPage.agentBar;
    const visible  = await agentBar.isDisplayed().catch(() => false);
    expect(visible).toBe(false);
  });

  it('placeholder reverts to default when agent mode is off', async () => {
    // Persona-neutral: after leaving agent mode the placeholder no longer shows
    // the agent-mode copy ("complex question"). (Default text differs per persona.)
    const input       = await ChatPage.chatInput;
    const placeholder = await input.getAttribute('placeholder');
    expect(placeholder).not.toContain('complex');
  });

  it('agent mode state persists after switching universe', async function () {
    if (!(await appHasUniverses())) this.skip(); // Dark Archive has no universes
    // Turn agent mode on
    const toggle = await ChatPage.agentToggle;
    await toggle.click();

    const agentBar = await ChatPage.agentBar;
    await agentBar.waitForDisplayed({ timeout: 5_000 });

    // Now switch universe — the BehaviorSubject for agentMode is independent
    // of universe state, so toggling should not reset it
    await ChatPage.selectUniverse('Naruto');
    await driver.pause(300);

    const stillVisible = await agentBar.isDisplayed().catch(() => false);
    expect(stillVisible).toBe(true);
  });

  after(async () => {
    // Restore agent mode to off and universe to All so later specs start clean
    const agentBar = await ChatPage.agentBar;
    const isOn     = await agentBar.isDisplayed().catch(() => false);
    if (isOn) {
      const toggle = await ChatPage.agentToggle;
      await toggle.click();
      await driver.pause(300);
    }
    if (await appHasUniverses()) await ChatPage.selectUniverse('All');
  });
});
