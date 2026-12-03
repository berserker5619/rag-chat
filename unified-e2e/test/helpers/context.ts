// ─── Context switching ────────────────────────────────────────────────────────
//
// Appium represents a hybrid app as multiple "contexts":
//
//   NATIVE_APP            → the Android OS layer
//   WEBVIEW_io.ionic.starter → your app's HTML (what you actually want to test)
//
// After app launch, Appium starts in NATIVE_APP.
// Call switchToWebView() before interacting with any UI element.
// Call switchToNative() when you need to dismiss Android system dialogs.
// ─────────────────────────────────────────────────────────────────────────────

import { PERSONA } from './persona';

const WEBVIEW_READY_TIMEOUT = 40_000; // ms to wait for WebView to initialize
const WEBVIEW_POLL_INTERVAL = 1_000;

/**
 * Switch to the Capacitor WebView context.
 * Retries until the WebView appears (app may still be loading on first call).
 */
export async function switchToWebView(): Promise<void> {
  const deadline = Date.now() + WEBVIEW_READY_TIMEOUT;

  while (Date.now() < deadline) {
    // getContexts() returns something like:
    //   ['NATIVE_APP', 'WEBVIEW_io.ionic.starter']
    const contexts = await driver.getContexts() as string[];
    const expected = `WEBVIEW_${PERSONA.pkg}`;
    const webview  = contexts.find(c => c === expected) ?? contexts.find(c => c.startsWith('WEBVIEW'));

    if (webview) {
      await driver.switchContext(webview);
      // Give the Angular app a moment to finish bootstrapping
      await driver.pause(1000);
      return;
    }

    await driver.pause(WEBVIEW_POLL_INTERVAL);
  }

  throw new Error('WebView context never appeared — is the app running?');
}

/** Switch back to the native Android layer (for system dialogs, back button etc.) */
export async function switchToNative(): Promise<void> {
  await driver.switchContext('NATIVE_APP');
}

/** Log all available contexts — useful for debugging. */
export async function logContexts(): Promise<void> {
  const contexts = await driver.getContexts();
  console.log('[Appium] Available contexts:', contexts);
}

/**
 * Navigate to the home page via window.location so each spec starts clean.
 * Must be called after switchToWebView().
 */
export async function navigateToHome(): Promise<void> {
  await driver.executeScript(`window.location.replace('/home');`, []);
  await driver.pause(2000);
}

/**
 * Whether the running persona has the universe selector (OtakuAI yes, Dark
 * Archive no). Detected from the DOM so the same spec works against either app.
 * Universe-specific assertions/tests should skip when this is false.
 */
export async function appHasUniverses(): Promise<boolean> {
  const count = await driver.executeScript(
    `return document.querySelectorAll('.universe-chip').length;`, []
  );
  return Number(count) > 0;
}
