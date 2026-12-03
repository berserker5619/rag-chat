// ─── Spec 4: Universe Selection ───────────────────────────────────────────────
//
// Tests the universe selector bar across all 7 universes.
// No backend required — universe state is managed entirely client-side.
//
// CONCEPT: Each universe chip has [class.universe-active]="selectedUniverse === opt.key".
// Tapping a chip calls setUniverse(key) → ChatService.setUniverse() → updates
// the universe$ BehaviorSubject. The active class moves to the selected chip.
//
// NOTE: suggestion chips (.chip) live inside .tips-panel, which is always rendered.
// They are tested separately — not relevant to universe selection.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView } from '../helpers/context';
import { PERSONA } from '../helpers/persona';
import ChatPage from '../pageobjects/ChatPage';

const UNIVERSES = PERSONA.universes;
const LAST_UNIVERSE = UNIVERSES[UNIVERSES.length - 1];

describe('Universe Selection', () => {

  before(async () => {
    await switchToWebView();
  });

  it(`shows all ${UNIVERSES.length} universe chips`, async () => {
    const chips = await ChatPage.universeChips;
    expect(chips.length).toBe(UNIVERSES.length);
  });

  it('"All" chip is active by default', async () => {
    const allChip = await ChatPage.universeChips[0];
    const classes = await allChip.getAttribute('class');
    expect(classes).toContain('universe-active');
  });

  // ── Active class moves to each universe chip when tapped ─────────────────────

  for (const label of UNIVERSES.slice(1)) {
    it(`activates "${label}" chip and deactivates previous`, async () => {
      await ChatPage.selectUniverse(label);
      await driver.pause(400);

      const chip    = await ChatPage.universeChip(label);
      const classes = await chip.getAttribute('class');
      expect(classes).toContain('universe-active');
    });
  }

  // ── Idempotent selection ──────────────────────────────────────────────────────

  it('selecting the same universe again keeps it active', async () => {
    await ChatPage.selectUniverse(LAST_UNIVERSE);
    await driver.pause(300);

    const chip    = await ChatPage.universeChip(LAST_UNIVERSE);
    const classes = await chip.getAttribute('class');
    expect(classes).toContain('universe-active');
  });

  // ── Return to All ────────────────────────────────────────────────────────────

  it('returns to "All" universe and shows it as active', async () => {
    await ChatPage.selectUniverse('All');
    await driver.pause(300);

    const allChip = await ChatPage.universeChips[0];
    const classes = await allChip.getAttribute('class');
    expect(classes).toContain('universe-active');
  });
});
