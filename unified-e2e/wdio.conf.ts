import { Options } from '@wdio/types';
import fs from 'fs';
import path from 'path';
import { PERSONA } from './test/helpers/persona';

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
// Driven by APP_TARGET env var ('otakuai' | 'darkarchive' | 'omniverse') via
// test/helpers/persona.ts. Personas without universes or a theme toggle skip
// those respective specs automatically.
const APK_PATH = path.resolve(__dirname, PERSONA.apk);
const USE_LOCAL_APK = process.env.SKIP_INSTALL !== '1' && fs.existsSync(APK_PATH);

const UNIVERSE_SPECS = [
  './test/specs/04.universe.spec.ts',          // universe selector
  './test/specs/17.universe-isolation.spec.ts', // per-universe message isolation
  './test/specs/20.universe-chips.spec.ts',     // universe-aware suggestion chips
];

const THEME_SPECS = [
  './test/specs/12.theme-toggle.spec.ts',       // theme toggle
];

const EXCLUDE_SPECS = [
  ...(!PERSONA.hasUniverses ? UNIVERSE_SPECS : []),
  ...(!PERSONA.hasThemeToggle ? THEME_SPECS : []),
];

export const config: Options.Testrunner = {

  // ── Runner ────────────────────────────────────────────────────────────────
  runner: 'local',

  // ── Appium server port ────────────────────────────────────────────────────
  port: 4723,

  // ── Test files ────────────────────────────────────────────────────────────
  specs: ['./test/specs/**/*.spec.ts'],
  exclude: EXCLUDE_SPECS,

  // ── Only 1 device at a time ───────────────────────────────────────────────
  maxInstances: 1,

  // ── Device capabilities ───────────────────────────────────────────────────
  capabilities: [{
    platformName: 'Android',

    // UiAutomator2 is the standard Android automation driver for Appium 2
    'appium:automationName': 'UiAutomator2',

    // Path to the debug APK (omitted when SKIP_INSTALL=1 or already installed)
    ...(USE_LOCAL_APK ? { 'appium:app': APK_PATH } : {}),

    // appPackage is the applicationId (differs per target). appActivity is the
    // launch activity's CLASS — all APKs are built from one Capacitor project
    // (namespace com.otakuai.app), so the class is com.otakuai.app.MainActivity
    // for all targets; only the applicationId is patched at build time.
    'appium:appPackage' : PERSONA.pkg,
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
    console.log(`\n🤖 Starting ${PERSONA.displayName} E2E tests...`);
    console.log('📱 Make sure your Android device is connected and adb recognized.\n');
  },
};
