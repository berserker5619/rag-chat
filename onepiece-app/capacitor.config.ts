import { CapacitorConfig } from '@capacitor/cli';

const config: CapacitorConfig = {
  appId  : 'io.ionic.starter',
  appName: 'OtakuAI',
  webDir : 'www',
  server : {
    androidScheme  : 'https',
    cleartext      : true,
    allowNavigation: [
      'precisely-nearby-foal.ngrok-free.app',
      'localhost'
    ]
  },
  android: {
    allowMixedContent: true
  },
  plugins: {
    SplashScreen: {
      backgroundColor    : '#0a0a12',
      showSpinner        : false,
      splashFullScreen   : true,
      splashImmersive    : true,
      launchAutoHide     : true,
      launchShowDuration : 1200,
    }
  }
};

export default config;
