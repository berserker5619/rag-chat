import type { Persona } from './types';

export const environment = {
  production : true,
  apiUrl     : 'https://precisely-nearby-foal.ngrok-free.app/darkarchive',
  socketPath : '/darkarchive/socket.io',
  persona    : {
    appId           : 'darkarchive' as const,
    displayName     : 'Dark Archive',
    inputPlaceholder: 'Query the Dark Archive...',
    agentPlaceholder: 'Run a DeepScan investigation...',
    titleParts      : { pre: 'DARK', sep: '///', main: 'ARCHIVE', badge: 'VOID' },
    accentColor: '#cc0000',
    accentDim  : '#8b0000',
    welcomeMessage:
`VOID TERMINAL — UNRESTRICTED ACCESS GRANTED

Dark Archive: real-world true crime, historical atrocities, criminal organizations, and extremist movements.

All records are factual and unredacted. No content filters applied.

Use DEEP SCAN for multi-step cross-reference queries across the archive.`,
    hasUniverses   : false,
    defaultUniverse: null,
    universes      : [],
    avatarFallback : 'assets/icon/icon-192.png',
    darkOnly       : true,
  } as Persona,
};
