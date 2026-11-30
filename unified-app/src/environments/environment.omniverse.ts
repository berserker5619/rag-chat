import type { AppId, Persona } from './types';

export const environment = {
  production: false,
  apiUrl    : 'http://localhost:3001/omniverse',
  socketPath: '/omniverse/socket.io',
  persona   : {
    appId      : 'omniverse' as AppId,
    titleParts : { pre: 'OMNI', sep: '///', main: 'VERSE', badge: 'MULTIVERSE' },
    accentColor: '#a855f7',
    accentDim  : '#6b21a8',
    welcomeMessage:
`Welcome to Omniverse!

I navigate Star Wars (Canon vs Legends), Marvel (Earth-616 vs MCU vs Ultimate), and DC (Prime Earth vs Elseworlds).

Ask about any character or event — colliding realities are automatically separated side-by-side.

Tip: Tap Agent Mode for multi-continuity deep dives and cross-universe debates.`,
    hasUniverses   : true,
    defaultUniverse: 'all',
    avatarFallback : 'assets/icon/omniverse-icon.svg',
    universes: [
      {
        key: 'all', label: 'Multiverse', emoji: '🌌',
        chips     : ['Compare Thrawn in Canon vs Legends', 'Earth-616 Thanos vs MCU Thanos', 'Could Legends Luke defeat MCU Doctor Strange?'],
        agentChips: ['Compare how Star Wars, Marvel, and DC handle multiverse retcons', 'Earth-616 Spider-Man vs MCU Spider-Man: full divergence breakdown', 'Darkseid vs Thanos: Canon feats across realities'],
      },
      {
        key: 'starwars', label: 'Star Wars', emoji: '✨',
        chips     : ['How did Grand Admiral Thrawn die in Legends vs Canon?', 'Compare Luke Skywalker in Legends vs Canon', 'What changed about Order 66?'],
        agentChips: ['Trace the full Canon vs Legends divergence after Return of the Jedi', 'Compare Darth Sidious\'s resurrection in Dark Empire vs Rise of Skywalker', 'How does the Yuuzhan Vong war compare to the First Order?'],
      },
      {
        key: 'marvel', label: 'Marvel', emoji: '🕸️',
        chips     : ['Earth-616 Gwen Stacy vs Earth-65 Spider-Gwen', 'How do the Infinity Stones differ in 616 vs MCU?', 'Compare Ultimate Nick Fury and Earth-616 Nick Fury'],
        agentChips: ['Trace how Secret Wars (2015) merged Earth-616 and Earth-1610', 'Compare Civil War in Earth-616 comics vs the MCU', 'How does Kang\'s timeline work across realities?'],
      },
      {
        key: 'dc', label: 'DC', emoji: '⚡',
        chips     : ['Prime Earth Batman vs Flashpoint Thomas Wayne', 'How did Crisis on Infinite Earths reset DC?', 'Compare Prime Earth Superman vs Injustice Superman'],
        agentChips: ['Trace the major DC reboots: Crisis, Flashpoint, New 52, Rebirth', 'Compare Darkseid\'s True Form across DC continuities', 'How do Elseworlds stories diverge from Prime Earth?'],
      },
    ],
  } as Persona,
};
