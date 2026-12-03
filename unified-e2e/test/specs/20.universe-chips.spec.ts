// ─── Spec 20: Universe-Aware Suggestion Chips ─────────────────────────────────
//
// Verifies that the suggestion chips inside the tips panel change content when
// the universe selector is switched.  No backend required.
//
// CONCEPT: activeChips is a getter on HomePage:
//   get activeChips() {
//     return this.agentMode ? this.activeUniverse.agentChips : this.activeUniverse.chips;
//   }
// Each universe object (from persona.universes) carries its own chip strings.
// Switching universe calls setUniverse(key) → chatService.setUniverse() →
// universe$ BehaviorSubject emits → selectedUniverse updates → activeChips
// recomputes → *ngFor re-renders the .chip spans.
//
// We snapshot the first chip text per universe and assert that switching
// universes changes it, and that returning to "All" restores the original.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView, navigateToHome } from '../helpers/context';
import { PERSONA } from '../helpers/persona';
import ChatPage from '../pageobjects/ChatPage';

async function getFirstChipText(): Promise<string> {
  const chips = await ChatPage.suggestionChips;
  if (!chips.length) return '';
  return chips[0].getText();
}

async function ensureTipsOpen() {
  const body    = await $('.tips-body');
  const classes = await body.getAttribute('class').catch(() => '');
  if (!(classes || '').includes('tips-body-visible')) {
    await (await ChatPage.tipsHeader).click();
    await driver.pause(300);
  }
}

const UNI_A = PERSONA.secondaryUniverse;
const UNI_B = PERSONA.tertiaryUniverse;

describe('Universe-Aware Suggestion Chips', () => {

  let allFirstChip = '';

  before(async () => {
    await switchToWebView();
    await navigateToHome();
    await ChatPage.selectUniverse('All');
    await ensureTipsOpen();
  });

  it('renders suggestion chips in the "All" universe', async () => {
    const chips = await ChatPage.suggestionChips;
    expect(chips.length).toBeGreaterThan(0);
    allFirstChip = await getFirstChipText();
    expect(allFirstChip.length).toBeGreaterThan(0);
  });

  it(`switching to "${UNI_A}" replaces the chips with ${UNI_A}-specific content`, async () => {
    await ChatPage.selectUniverse(UNI_A);
    await driver.pause(300);

    await ensureTipsOpen();
    const uniAFirst = await getFirstChipText();

    // "All" and UNI_A must not share the same leading chip
    expect(uniAFirst).not.toBe(allFirstChip);
    expect(uniAFirst.length).toBeGreaterThan(0);
  });

  it(`switching to "${UNI_B}" shows ${UNI_B}-specific chips`, async () => {
    await ChatPage.selectUniverse(UNI_B);
    await driver.pause(300);

    await ensureTipsOpen();
    const uniBFirst = await getFirstChipText();

    expect(uniBFirst).not.toBe(allFirstChip);
    expect(uniBFirst.length).toBeGreaterThan(0);
  });

  it('returning to "All" restores the original chip set', async () => {
    await ChatPage.selectUniverse('All');
    await driver.pause(300);

    await ensureTipsOpen();
    const restoredFirst = await getFirstChipText();
    expect(restoredFirst).toBe(allFirstChip);
  });

  after(async () => {
    await ChatPage.selectUniverse('All');
  });
});
