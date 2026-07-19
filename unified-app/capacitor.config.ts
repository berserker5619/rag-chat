import type { CapacitorConfig } from '@capacitor/cli';

const config: CapacitorConfig = {
  appId  : 'com.otakuai.app',
  appName: 'OtakuAI',
  webDir : 'www',
  server : {
    androidScheme: 'https',
  },
};

export default config;
