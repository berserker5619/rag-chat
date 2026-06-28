// ─── Spec 3: Universe Switching ───────────────────────────────────────────────
//
// Tests the universe selector bar. No backend required — this is pure UI state.
//
// CONCEPT: Tapping a universe chip updates the Angular component state.
// We verify the active class moves to the selected chip and the empty state
// updates to reflect the new universe. This tests reactive state without HTTP.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView } from '../helpers/context';
import ChatPage from '../pageobjects/ChatPage';

describe('Universe Switching', () => {

  before(async () => {
    await switchToWebView();
  });

  const universes = [
    { label: 'One Piece', emoji: '🏴‍☠️' },
    { label: 'Naruto',    emoji: '🍥' },
    { label: 'Bleach',    emoji: '⚔️' },
    { label: 'AOT',       emoji: '👹' },
  ];

  for (const { label } of universes) {
    it(`activates the ${label} chip when tapped`, async () => {
      await ChatPage.selectUniverse(label);

      // The tapped chip should now have the active class
      const chip    = await ChatPage.universeChip(label);
      const classes = await chip.getAttribute('class');
      expect(classes).toContain('universe-active');
    });
  }

  it('updates the empty state title when universe changes', async () => {
    await ChatPage.selectUniverse('Naruto');

    // Empty state sub-text should mention Naruto
    const sub = await $('.empty-sub');
    await sub.waitForDisplayed({ timeout: 3_000 });
    const text = await sub.getText();
    expect(text).toContain('Naruto');
  });

  it('shows universe-specific suggestion chips', async () => {
    await ChatPage.selectUniverse('One Piece');

    const chips = await ChatPage.suggestionChips;
    expect(chips.length).toBeGreaterThan(0);

    // At least one chip should mention One Piece content
    const texts = await Promise.all(chips.map(c => c.getText()));
    const hasOnePieceChip = texts.some(t =>
      t.includes('Luffy') || t.includes('Zoro') || t.includes('One Piece') || t.includes('D?')
    );
    expect(hasOnePieceChip).toBe(true);
  });

  it('resets back to All universe', async () => {
    await ChatPage.selectUniverse('All');

    const allChip = await ChatPage.universeChips[0];
    const classes = await allChip.getAttribute('class');
    expect(classes).toContain('universe-active');
  });
});
