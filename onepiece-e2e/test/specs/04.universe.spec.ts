// ─── Spec 4: Universe Selection ───────────────────────────────────────────────
//
// Tests the universe selector bar across all 7 universes.
// No backend required — universe state is managed entirely client-side.
//
// CONCEPT: Each universe chip has [class.universe-active]="selectedUniverse === opt.key".
// Tapping a chip calls setUniverse(key) → ChatService.setUniverse() → updates
// the universe$ BehaviorSubject. The empty-state sub-text and suggestion chips
// update reactively through the activeUniverse getter.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView } from '../helpers/context';
import ChatPage from '../pageobjects/ChatPage';

// All 7 universes in the order they appear in the selector bar
const UNIVERSES = [
  { label: 'All',          key: 'all',          chipsCount: 3 },
  { label: 'One Piece',    key: 'onepiece',      chipsCount: 3 },
  { label: 'Naruto',       key: 'naruto',        chipsCount: 3 },
  { label: 'Bleach',       key: 'bleach',        chipsCount: 3 },
  { label: 'AOT',          key: 'aot',           chipsCount: 3 },
  { label: 'Tokyo Ghoul',  key: 'tokyoghoul',    chipsCount: 3 },
  { label: 'Death Note',   key: 'deathnote',     chipsCount: 3 },
];

describe('Universe Selection', () => {

  before(async () => {
    await switchToWebView();
  });

  // ── Active class moves correctly ─────────────────────────────────────────────

  for (const { label } of UNIVERSES.slice(1)) {
    // Skip 'All' here — it's tested as the return-to-all case below
    it(`activates "${label}" chip when tapped`, async () => {
      await ChatPage.selectUniverse(label);

      // Allow Angular change detection to run
      await driver.pause(300);

      const chip    = await ChatPage.universeChip(label);
      const classes = await chip.getAttribute('class');
      expect(classes).toContain('universe-active');
    });

    it(`suggestion chips update when "${label}" is selected`, async () => {
      // Chips were already set in previous test — just verify count
      const chips = await ChatPage.suggestionChips;
      expect(chips.length).toBeGreaterThan(0);
    });
  }

  // ── Empty state text updates ──────────────────────────────────────────────────

  it('empty-state sub-text mentions the selected universe name', async () => {
    // Select Naruto and verify the empty state text updates
    await ChatPage.selectUniverse('Naruto');
    await driver.pause(300);

    const sub  = await ChatPage.emptySub;
    await sub.waitForDisplayed({ timeout: 5_000 });
    const text = await sub.getText();
    expect(text).toContain('Naruto');
  });

  it('empty-state sub-text says "anime & manga" for All universe', async () => {
    await ChatPage.selectUniverse('All');
    await driver.pause(300);

    const sub  = await ChatPage.emptySub;
    await sub.waitForDisplayed({ timeout: 5_000 });
    const text = await sub.getText();
    expect(text).toContain('anime & manga');
  });

  // ── Suggestion chips ──────────────────────────────────────────────────────────

  it('One Piece chips reference One Piece content', async () => {
    await ChatPage.selectUniverse('One Piece');
    await driver.pause(300);

    const chips = await ChatPage.suggestionChips;
    expect(chips.length).toBeGreaterThan(0);

    const texts = await Promise.all(chips.map(c => c.getText()));
    // One Piece chips mention Rocks D. Xebec, Will of D, Zoro/Sanji
    const hasOnePieceContent = texts.some(t =>
      t.includes('Rocks') || t.includes('Will of D') || t.includes('Zoro') ||
      t.includes('Sanji') || t.includes('One Piece')
    );
    expect(hasOnePieceContent).toBe(true);
  });

  it('Death Note chips reference Death Note content', async () => {
    await ChatPage.selectUniverse('Death Note');
    await driver.pause(300);

    const chips = await ChatPage.suggestionChips;
    expect(chips.length).toBeGreaterThan(0);

    const texts = await Promise.all(chips.map(c => c.getText()));
    const hasDeathNoteContent = texts.some(t =>
      t.includes('Death Note') || t.includes('Shinigami') || t.includes('Light') || t.includes('L?')
    );
    expect(hasDeathNoteContent).toBe(true);
  });

  // ── Idempotent selection ──────────────────────────────────────────────────────

  it('selecting the same universe again keeps it active', async () => {
    // Already on Death Note — tap it again
    await ChatPage.selectUniverse('Death Note');
    await driver.pause(300);

    const chip    = await ChatPage.universeChip('Death Note');
    const classes = await chip.getAttribute('class');
    expect(classes).toContain('universe-active');
  });

  // ── Return to All ────────────────────────────────────────────────────────────

  it('returns to "All" universe and shows it as active', async () => {
    await ChatPage.selectUniverse('All');
    await driver.pause(300);

    // The first chip (index 0) is "All" — it should now be active
    const allChip = await ChatPage.universeChips[0];
    const classes = await allChip.getAttribute('class');
    expect(classes).toContain('universe-active');
  });
});
