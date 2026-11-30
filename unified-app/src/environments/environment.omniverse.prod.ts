import type { AppId, Persona } from './types';
import { environment as devEnv } from './environment.omniverse';

export const environment = {
  ...devEnv,
  production: true,
  apiUrl    : 'https://precisely-nearby-foal.ngrok-free.app/omniverse',
  socketPath: '/omniverse/socket.io',
  persona   : devEnv.persona as Persona & { appId: AppId },
};
