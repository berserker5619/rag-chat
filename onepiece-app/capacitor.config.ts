import { CapacitorConfig } from '@capacitor/cli';

const config: CapacitorConfig = {
  appId  : 'com.otakuai.app',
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
    CapacitorCookies: {
      enabled: true
    },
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
