import type { AppId, Persona } from './types';

export const environment = {
  production: false,
  apiUrl    : 'http://localhost:3001/omniverse',
  socketPath: '/omniverse/socket.io',
  persona   : {
    appId            : 'omniverse' as AppId,
    displayName      : 'Omniverse',
    inputPlaceholder : 'Ask anything across Star Wars, Marvel & DC...',
    allUniversesLabel: 'Ask anything across Star Wars, Marvel & DC',
    titleParts       : { pre: 'OMNI', sep: '///', main: 'VERSE', badge: 'MULTIVERSE' },
    accentColor: '#f59e0b',
    accentDim  : '#b45309',
    welcomeMessage:
`Welcome to Omniverse!

Ask anything about Star Wars, Marvel, and DC — characters, comics, movies, planets, ships, teams, powers, and full lore.

Pick a universe tab to focus, or stay on All for cross-universe questions. When a topic spans multiple continuities (like Canon vs Legends or Earth-616 vs MCU), I keep them clearly separated.`,
    hasUniverses   : true,
    defaultUniverse: 'all',
    avatarFallback : 'assets/icon/omniverse-icon.svg',
    universes: [
      {
        key: 'all', label: 'All', emoji: '🌌',
        chips     : ['Who is Darth Vader?', 'Explain Spider-Man\'s origin and powers', 'Who is Batman and how does he fight Superman?'],
        agentChips: ['Compare Darth Vader, Doctor Doom, and Darkseid', 'Trace the history of the Infinity Stones vs Kyber Crystals', 'Who is the greatest strategist: Thrawn, Batman, or Iron Man?'],
      },
      {
        key: 'starwars', label: 'Star Wars', emoji: '✨',
        chips     : ['Explain the Clone Wars', 'How do lightsabers and kyber crystals work?', 'Who is Grand Admiral Thrawn?'],
        agentChips: ['Trace Anakin Skywalker\'s fall to Darth Vader step by step', 'Explain the history of the Sith Rule of Two', 'Compare Luke Skywalker in Canon vs Legends'],
      },
      {
        key: 'marvel', label: 'Marvel', emoji: '🕸️',
        chips     : ['Who is Doctor Doom?', 'Explain how the X-Gene and mutants work', 'What happened during the Snap / Blip?'],
        agentChips: ['Trace Thanos\'s full quest for the Infinity Gauntlet', 'Explain the history of the Avengers from founding to Secret Wars', 'Compare Earth-616 Spider-Man and MCU Spider-Man'],
      },
      {
        key: 'dc', label: 'DC', emoji: '⚡',
        chips     : ['Who is Darkseid and what is the Anti-Life Equation?', 'Explain the Speed Force', 'Who are the founding members of the Justice League?'],
        agentChips: ['Trace Batman\'s rogues gallery and Gotham\'s history', 'Explain the Green Lantern Corps and the Emotional Spectrum', 'Trace DC\'s major cosmic events from Crisis to Rebirth'],
      },
    ],
  } as Persona,
};
