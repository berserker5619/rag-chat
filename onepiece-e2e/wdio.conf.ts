import { Options } from '@wdio/types';
import path from 'path';

// ─── How Appium works ─────────────────────────────────────────────────────────
//
// Appium is a client-server automation framework:
//
//   Test (this file) → Appium Server (port 4723) → UiAutomator2 → Android Device
//
// WebdriverIO acts as the client. @wdio/appium-service starts/stops the server
// automatically before/after your test run.
//
// Ionic apps are HYBRID: the UI is HTML running inside an Android WebView.
// Appium sees two contexts:
//   • NATIVE_APP  — the Android shell (keyboard, system alerts)
//   • WEBVIEW_*   — your actual app HTML
//
// You must switch to the WEBVIEW context to interact with your app's UI.
// See test/helpers/context.ts for the helper that does this.
// ─────────────────────────────────────────────────────────────────────────────

export const config: Options.Testrunner = {

  // ── Runner ────────────────────────────────────────────────────────────────
  runner: 'local',

  // ── Appium server port ────────────────────────────────────────────────────
  port: 4723,

  // ── Test files ────────────────────────────────────────────────────────────
  specs: ['./test/specs/**/*.spec.ts'],
  exclude: [],

  // ── Only 1 device at a time ───────────────────────────────────────────────
  maxInstances: 1,

  // ── Device capabilities ───────────────────────────────────────────────────
  capabilities: [{
    platformName: 'Android',

    // UiAutomator2 is the standard Android automation driver for Appium 2
    'appium:automationName': 'UiAutomator2',

    // Path to your debug APK — relative to this config file
    'appium:app': path.resolve(__dirname, '../otakuai-debug.apk'),

    // Must match capacitor.config.ts → appId
    'appium:appPackage' : 'com.otakuai.app',
    'appium:appActivity': 'io.ionic.starter.MainActivity',

    // false = reinstall app fresh on each run (clean state)
    // true  = keep existing app data (faster but state bleeds between runs)
    // TIP: Set to true during active test development for faster reruns —
    // the app will not be reinstalled and localStorage persists between runs.
    // Reset to false for CI or when you want a guaranteed clean slate.
    'appium:noReset': false,

    // Auto-grant camera/storage/etc permissions — no popup interruptions
    'appium:autoGrantPermissions': true,

    // Auto-download the ChromeDriver version that matches the WebView on device.
    // Without this, WebView automation fails if ChromeDriver version mismatches.
    'appium:chromedriverAutodownload': true,

    // How long to wait for the app to launch (ms)
    'appium:newCommandTimeout': 120000,

    // ── Emulator config ─────────────────────────────────────────────────────
    // Comment these out when running on a real physical device.
    'appium:avd'            : 'Pixel_9_Pro', // name from: emulator -list-avds
    'appium:avdLaunchTimeout': 120000,        // emulators are slower to boot
  }],

  // ── Logging ───────────────────────────────────────────────────────────────
  logLevel: 'warn', // change to 'debug' if you need to see raw Appium traffic

  // ── Timeouts ─────────────────────────────────────────────────────────────
  waitforTimeout        : 15000,  // default wait for elements (ms)
  connectionRetryTimeout: 120000, // how long to retry connecting to Appium
  connectionRetryCount  : 3,

  // ── Appium service — starts the Appium server automatically ───────────────
  services: [['appium', {
    // Uses the locally installed appium from node_modules
    command: 'appium',
    args: {
      relaxedSecurity: true, // needed for some WebView automation features
    },
    logPath: './logs',
  }]],

  // ── Test framework ────────────────────────────────────────────────────────
  framework: 'mocha',
  mochaOpts: {
    ui     : 'bdd',
    timeout: 120000, // 2 min per test — AI responses can be slow
  },

  // ── Reporters ─────────────────────────────────────────────────────────────
  reporters: [['spec', {
    showPreface: false,
  }]],

  // ── TypeScript support ────────────────────────────────────────────────────
  autoCompileOpts: {
    autoCompile: true,
    tsNodeOpts: {
      transpileOnly: true,
      project: './tsconfig.json',
    },
  },

  // ── Hooks ─────────────────────────────────────────────────────────────────
  onPrepare() {
    console.log('\n🤖 Starting OtakuAI E2E tests...');
    console.log('📱 Make sure your Android device is connected and adb recognized.\n');
  },
};
