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

// ── Target app selection ──────────────────────────────────────────────────
// The same suite runs against either persona. Select with APP_TARGET=darkarchive
// (default otakuai). Both apps share functionality; OtakuAI additionally has the
// universe selector, so the universe-only specs are excluded for Dark Archive.
const APP_TARGET = (process.env.APP_TARGET || 'otakuai').toLowerCase();

const TARGETS: Record<string, { pkg: string; apk: string }> = {
  otakuai:     { pkg: 'com.otakuai.app',     apk: '../otakuai-debug.apk' },
  darkarchive: { pkg: 'com.darkarchive.app', apk: '../darkarchive-debug.apk' },
};
const TARGET = TARGETS[APP_TARGET] || TARGETS.otakuai;

// Specs that test features OtakuAI has but Dark Archive does not.
const OTAKUAI_ONLY_SPECS = [
  './test/specs/04.universe.spec.ts',          // universe selector
  './test/specs/17.universe-isolation.spec.ts', // per-universe message isolation
  './test/specs/20.universe-chips.spec.ts',     // universe-aware suggestion chips
  './test/specs/12.theme-toggle.spec.ts',       // theme toggle (OtakuAI only)
];

export const config: Options.Testrunner = {

  // ── Runner ────────────────────────────────────────────────────────────────
  runner: 'local',

  // ── Appium server port ────────────────────────────────────────────────────
  port: 4723,

  // ── Test files ────────────────────────────────────────────────────────────
  specs: ['./test/specs/**/*.spec.ts'],
  // Dark Archive lacks the universe selector + theme toggle — skip those specs.
  exclude: APP_TARGET === 'darkarchive' ? OTAKUAI_ONLY_SPECS : [],

  // ── Only 1 device at a time ───────────────────────────────────────────────
  maxInstances: 1,

  // ── Device capabilities ───────────────────────────────────────────────────
  capabilities: [{
    platformName: 'Android',

    // UiAutomator2 is the standard Android automation driver for Appium 2
    'appium:automationName': 'UiAutomator2',

    // Path to the debug APK for the selected target — relative to this config file
    'appium:app': path.resolve(__dirname, TARGET.apk),

    // appPackage is the applicationId (differs per target). appActivity is the
    // launch activity's CLASS — both APKs are built from one Capacitor project
    // (namespace com.otakuai.app), so the class is com.otakuai.app.MainActivity
    // for both; only the applicationId is patched at build time.
    'appium:appPackage' : TARGET.pkg,
    'appium:appActivity': 'com.otakuai.app.MainActivity',

    // false = reinstall app fresh on each run (clean state)
    // true  = keep existing app data (faster but state bleeds between runs)
    // TIP: Set to true during active test development for faster reruns —
    // the app will not be reinstalled and localStorage persists between runs.
    // Reset to false for CI or when you want a guaranteed clean slate.
    'appium:noReset': true,

    // Auto-grant camera/storage/etc permissions — no popup interruptions
    'appium:autoGrantPermissions': true,

    // Auto-download the ChromeDriver version that matches the WebView on device.
    // Without this, WebView automation fails if ChromeDriver version mismatches.
    'appium:chromedriverAutodownload': true,

    // How long to wait for the app to launch (ms)
    'appium:newCommandTimeout': 120000,

    // How long to wait for adb shell commands (ms) — emulator can be slow
    'appium:adbExecTimeout': 60000,

    // ── Emulator ──────────────────────────────────────────────────────────────
    'appium:avd'            : 'Pixel_9_Pro',
    'appium:avdLaunchTimeout': 120000,
  }],

  // ── Logging ───────────────────────────────────────────────────────────────
  logLevel: 'warn', // change to 'debug' if you need to see raw Appium traffic

  // ── Timeouts ─────────────────────────────────────────────────────────────
  waitforTimeout        : 15000,  // default wait for elements (ms)
  connectionRetryTimeout: 300000, // how long to retry connecting to Appium (emulator is slow)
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
    timeout: 300000, // 5 min per test/hook — agent-mode multi-step responses can
                     // take a couple of minutes; this is a ceiling, not a delay.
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
