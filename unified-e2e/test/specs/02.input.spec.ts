// ─── Spec 2: Input Behaviour ──────────────────────────────────────────────────
//
// Tests the chat input field's interactive behaviour:
//   - Send button enable/disable based on input content
//   - Character counter visibility and colour thresholds
//   - Maximum 500 character enforcement
//
// No backend required — all assertions are against local UI state.
//
// CONCEPT: The send button uses [disabled]="!question.trim() || loading" in
// Angular. Ionic wraps this in a web component whose shadow DOM manages the
// inner <button>. We use getAttribute('disabled') to read the disabled state
// because isEnabled() cannot pierce the shadow DOM boundary.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView } from '../helpers/context';
import { PERSONA } from '../helpers/persona';
import ChatPage from '../pageobjects/ChatPage';

describe('Input Behaviour', () => {

  before(async () => {
    await switchToWebView();
  });

  // ── Send button state ────────────────────────────────────────────────────────

  it('send button is disabled when input is empty', async () => {
    // Make sure the field is truly empty before checking
    const input = await ChatPage.chatInput;
    await input.waitForDisplayed({ timeout: 10_000 });
    await input.clearValue();

    const btn      = await ChatPage.sendButton;
    const disabled = await btn.getAttribute('disabled');
    // Attribute present = disabled; null = enabled
    expect(disabled).not.toBeNull();
  });

  it('send button is enabled after typing text', async () => {
    await ChatPage.typeQuestion(PERSONA.sampleQuestion);

    // Ionic sets/removes the disabled attribute reactively after Angular change detection
    await driver.waitUntil(async () => {
      const btn      = await ChatPage.sendButton;
      const disabled = await btn.getAttribute('disabled');
      return disabled === null;
    }, { timeout: 5_000, timeoutMsg: 'Send button did not enable after typing' });
  });

  it('send button is disabled again after clearing input', async () => {
    // clearValue() doesn't fire Angular's (input) event — use JS helper instead
    await ChatPage.clearInput();

    await driver.waitUntil(async () => {
      const btn      = await ChatPage.sendButton;
      const disabled = await btn.getAttribute('disabled');
      return disabled !== null;
    }, { timeout: 5_000, timeoutMsg: 'Send button did not disable after clearing input' });
  });

  // ── Character counter ────────────────────────────────────────────────────────

  it('character counter is hidden when input is below 401 chars', async () => {
    // showCounter = charCount > 400, so 400 chars = counter hidden
    await ChatPage.typeQuestion('a'.repeat(400));

    // Give Angular a moment to update the DOM
    await driver.pause(500);

    const counter  = await ChatPage.charCounter;
    // The *ngIf hides the element — isDisplayed() returns false or element not present
    const visible  = await counter.isDisplayed().catch(() => false);
    expect(visible).toBe(false);
  });

  it('character counter appears when typing 401+ characters', async () => {
    // 401 chars triggers showCounter = true
    await ChatPage.typeQuestion('a'.repeat(401));

    const counter = await ChatPage.charCounter;
    await counter.waitForDisplayed({ timeout: 5_000 });
    await expect(counter).toBeDisplayed();

    // Counter should show charsLeft = 500 - 401 = 99
    const text = await counter.getText();
    expect(parseInt(text, 10)).toBe(99);
  });

  it('counter turns warning colour at 19 or fewer chars remaining', async () => {
    // Template: [class.char-warn]="query.length > 480" → triggers at 481+ chars (≤19 remaining)
    await ChatPage.typeQuestion('a'.repeat(481));

    const counter = await ChatPage.charCounter;
    await counter.waitForDisplayed({ timeout: 5_000 });

    const classes = await counter.getAttribute('class');
    expect(classes).toContain('char-warn');

    // Counter value should reflect charsLeft = 500 - 481 = 19
    const text = await counter.getText();
    expect(parseInt(text, 10)).toBe(19);
  });

  it('input is capped at 500 characters (maxlength enforcement)', async () => {
    // Attempt to put 550 characters into the field — maxlength="500" on ion-textarea
    // should silently truncate to 500.
    const longText = 'x'.repeat(550);
    const input    = await ChatPage.chatInput;
    await input.clearValue();
    await input.setValue(longText);

    const value = await input.getValue();
    expect(value.length).toBeLessThanOrEqual(500);
  });

  after(async () => {
    await ChatPage.clearInput();
  });
});
