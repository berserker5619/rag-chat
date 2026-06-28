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

const WEBVIEW_READY_TIMEOUT = 20_000; // ms to wait for WebView to initialize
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
    const webview  = contexts.find(c => c.startsWith('WEBVIEW'));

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
