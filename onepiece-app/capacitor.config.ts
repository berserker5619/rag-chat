import { CapacitorConfig } from '@capacitor/cli';

const config: CapacitorConfig = {
  appId  : 'io.ionic.starter',
  appName: 'One Piece AI',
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
  }
};

export default config;
