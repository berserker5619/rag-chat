// ─── Spec 12: Theme Toggle ────────────────────────────────────────────────────
//
// Tests the sun/moon theme toggle button in the OtakuAI toolbar.
// No backend required — theme state is managed entirely client-side via
// ThemeService, which writes the 'ion-palette-dark' class to <html> and
// persists the preference in localStorage under 'otakuai-theme'.
//
// The icon carries CSS class "icon-moon" (light mode) or "icon-sun" (dark mode).
// ChatPage.themeToggle uses this class to find the button via XPath.
// ─────────────────────────────────────────────────────────────────────────────

import { switchToWebView, navigateToHome } from '../helpers/context';
import ChatPage from '../pageobjects/ChatPage';

async function isDarkMode(): Promise<boolean> {
  return driver.executeScript(
    `return document.documentElement.classList.contains('ion-palette-dark');`,
    []
  ) as Promise<boolean>;
}

describe('Theme Toggle', () => {

  before(async () => {
    await switchToWebView();
    await navigateToHome();
    // Ensure we start in light mode for a deterministic baseline
    if (await isDarkMode()) {
      await (await ChatPage.themeToggle).click();
      await driver.pause(300);
    }
  });

  it('theme toggle button is visible in the toolbar', async () => {
    const btn = await ChatPage.themeToggle;
    await btn.waitForDisplayed({ timeout: 10_000 });
    await expect(btn).toBeDisplayed();
  });

  it('moon icon is visible in light mode (default)', async () => {
    const moonIcon = await $('ion-icon[name="moon-outline"]');
    await expect(moonIcon).toBeDisplayed();
  });

  it('html does not have ion-palette-dark class in light mode', async () => {
    expect(await isDarkMode()).toBe(false);
  });

  it('clicking theme toggle switches to dark mode', async () => {
    await (await ChatPage.themeToggle).click();
    await driver.pause(300);
    expect(await isDarkMode()).toBe(true);
  });

  it('sunny icon is visible after switching to dark mode', async () => {
    const sunIcon = await $('ion-icon[name="sunny-outline"]');
    await expect(sunIcon).toBeDisplayed();
  });

  it('clicking theme toggle again reverts to light mode', async () => {
    await (await ChatPage.themeToggle).click();
    await driver.pause(300);
    expect(await isDarkMode()).toBe(false);
  });

  after(async () => {
    // Leave in light mode so later specs have a consistent visual baseline
    if (await isDarkMode()) {
      await (await ChatPage.themeToggle).click();
      await driver.pause(300);
    }
  });
});
