// ─── Spec 16: Agent Steps Expansion ───────────────────────────────────────────
//
// Tests the collapsible agent-steps summary on a completed agent-mode response.
//
// REQUIRES: backend running (BFF + FastAPI + ngrok) with agent mode.
// Agent responses can take up to 120 s — the waitForResponse timeout is set
// accordingly.
//
// CONCEPT: After an agent-mode response completes, the template renders:
//   <div class="steps-summary">  ← click to toggle
//   <div class="steps-expanded"> ← conditionally shown via expandedSteps Set
// Clicking .steps-summary calls toggleSteps(msg.id), which adds/removes the
// message id from expandedSteps. The .steps-expanded div appears only when the
// id is in the set.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView, navigateToHome, appHasUniverses } from '../helpers/context';
import { PERSONA } from '../helpers/persona';
import ChatPage from '../pageobjects/ChatPage';

describe('Agent Steps Expansion', () => {

  let baselineCount = 0;
  // Set true only when an agent response actually completes, so the tests can
  // skip cleanly rather than hard-fail if the backend is slow/unavailable.
  let responded = false;

  before(async function () {
    // Agent multi-step reasoning can take a couple of minutes — the default
    // 2-min Mocha hook timeout kills the whole block. Give the hook room.
    this.timeout(300_000);

    await switchToWebView();
    await navigateToHome();

    // Enable agent mode if it isn't already on
    const agentBar = await ChatPage.agentBar;
    const isOff    = !(await agentBar.isDisplayed().catch(() => false));
    if (isOff) {
      await ChatPage.toggleAgentMode();
      await agentBar.waitForDisplayed({ timeout: 5_000 });
    }
    await ChatPage.waitForToastsDismissed();

    // Send a question that triggers multi-step reasoning
    baselineCount = await ChatPage.assistantMessageCount();
    await ChatPage.sendQuestion(PERSONA.agentQuestion);

    // Wait for the agent message to finish streaming (up to 4 min).
    const t0 = Date.now();
    const completed = await ChatPage.waitForResponse(240_000, baselineCount)
      .then(() => true)
      .catch(() => false);

    // A real agent response renders a .steps-summary (agentSteps populated). If
    // Groq rate-limits the agent's LLM call it backs off ~70s then returns a
    // single error event — the message still "completes" (streaming clears) but
    // carries an "Agent error…" body with NO steps. Distinguish the two by the
    // presence of .steps-summary, and skip cleanly when steps aren't available.
    responded = completed &&
      await $('.steps-summary').waitForDisplayed({ timeout: 5_000 }).then(() => true).catch(() => false);

    if (responded) console.log(`  Agent response with steps in ${((Date.now() - t0) / 1000).toFixed(1)}s`);
    else           console.log(`  Agent steps unavailable (rate-limited or errored) after ${((Date.now() - t0) / 1000).toFixed(1)}s — skipping`);
  });

  // Backend-dependent tests — skipped as a block if the agent response didn't arrive
  describe('agent step detail', function () {

    before(async function () {
      if (!responded) this.skip();
    });

    it('steps-summary is visible on the completed agent response', async () => {
      const summary = await $('.steps-summary');
      await summary.waitForDisplayed({ timeout: 10_000 });
      await expect(summary).toBeDisplayed();
    });

    it('steps-summary contains a search-count label', async () => {
      const summary = await $('.steps-summary');
      const text    = await summary.getText();
      // Matches "2 searches", "1 search", "3 queries", etc.
      expect(text).toMatch(/\d+\s+(search|searches|quer)/i);
    });

    it('steps-expanded is hidden before the user expands it', async () => {
      const expanded = await $('.steps-expanded');
      const visible  = await expanded.isDisplayed().catch(() => false);
      expect(visible).toBe(false);
    });

    it('clicking steps-summary expands the agent step detail', async () => {
      const summary = await $('.steps-summary');
      await summary.click();
      await driver.pause(300);

      const expanded = await $('.steps-expanded');
      await expanded.waitForDisplayed({ timeout: 5_000 });
      await expect(expanded).toBeDisplayed();
    });

    it('steps-expanded contains at least one step item', async () => {
      const items = await $$('.step-item');
      expect(items.length).toBeGreaterThan(0);
    });

    it('clicking steps-summary again collapses the detail back', async () => {
      const summary = await $('.steps-summary');
      await summary.click();
      await driver.pause(300);

      const expanded = await $('.steps-expanded');
      const visible  = await expanded.isDisplayed().catch(() => false);
      expect(visible).toBe(false);
    });

  });

  after(async () => {
    // Turn agent mode off and restore universe for subsequent specs
    const agentBar = await ChatPage.agentBar;
    const isOn     = await agentBar.isDisplayed().catch(() => false);
    if (isOn) {
      await ChatPage.toggleAgentMode();
      await driver.pause(300);
    }
    await ChatPage.waitForToastsDismissed();
    if (await appHasUniverses()) await ChatPage.selectUniverse('All');
  });
});
