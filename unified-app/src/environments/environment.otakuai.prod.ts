import type { AppId, Persona } from './types';

export const environment = {
  production: true,
  apiUrl    : 'https://precisely-nearby-foal.ngrok-free.app/otakuai',
  socketPath: '/otakuai/socket.io',
  persona   : {
    appId            : 'otakuai' as AppId,
    displayName      : 'OtakuAI',
    inputPlaceholder : 'Ask anything anime & manga...',
    allUniversesLabel: 'Ask anything anime & manga',
    titleParts       : { pre: 'OTAKU', sep: '///', main: 'AI', badge: '' },
    accentColor: '#00d4ff',
    accentDim  : '#0088aa',
    welcomeMessage:
`Welcome to OtakuAI!

I know One Piece, Naruto, Bleach, Attack on Titan, Tokyo Ghoul, and Death Note.

Pick a universe tab to focus, or keep All for cross-anime questions.

Tip: Tap Agent Mode for deep cross-universe comparisons.`,
    hasUniverses   : true,
    defaultUniverse: 'all',
    avatarFallback : 'assets/icon/otakuai-icon-192.png',
    universes: [
      {
        key: 'all', label: 'All', emoji: '🌐',
        chips     : ['Compare L, Urahara and Shikamaru vs Light Yagami', 'Which death changed the world most?', 'Most terrifying power: Rumbling, Kyoka Suigetsu, or Death Note?'],
        agentChips: ['Compare power systems across Naruto, Bleach and One Piece', 'Which death had the biggest ripple: Whitebeard, Jiraiya or Erwin?', 'Build a 5-member squad from different universes'],
      },
      {
        key: 'onepiece', label: 'One Piece', emoji: '🏴‍☠️',
        chips     : ['Who is Rocks D. Xebec?', 'What is the Will of D?', 'Compare Zoro and Sanji'],
        agentChips: ['Trace all evidence about Imu\'s identity', 'What really happened during the Void Century?', 'Who will be the final villain of One Piece?'],
      },
      {
        key: 'naruto', label: 'Naruto', emoji: '🍥',
        chips     : ['Who is Madara Uchiha?', 'Explain the Tailed Beasts', 'What is the Akatsuki?'],
        agentChips: ['Analyze Itachi\'s full plan step by step', 'How did Obito\'s survival change the ninja world?', 'Which hidden village has the strongest shinobi?'],
      },
      {
        key: 'bleach', label: 'Bleach', emoji: '⚔️',
        chips     : ['What is Bankai?', 'Who are the Espada?', 'Explain Hollowfication'],
        agentChips: ['How did Aizen\'s plan evolve across 1000 years?', 'Who is the strongest character in Bleach?', 'Explain the Soul King\'s role and death consequences'],
      },
      {
        key: 'aot', label: 'AOT', emoji: '👹',
        chips     : ['Who is the Attack Titan?', 'Explain the Rumbling', 'What are the Nine Titans?'],
        agentChips: ['Trace Titan history from Ymir Fritz to the Rumbling', 'Was Eren\'s plan the only way? Analyze alternatives', 'Explain the full time loop and Eren\'s free will'],
      },
      {
        key: 'tokyoghoul', label: 'Tokyo Ghoul', emoji: '👁️',
        chips     : ['What is a Kagune?', 'Who is Ken Kaneki?', 'Explain CCG vs Ghouls'],
        agentChips: ['Analyze Kaneki\'s transformation from human to One-Eyed King', 'How did the CCG-Ghoul conflict escalate to the Dragon arc?', 'Who is the strongest ghoul?'],
      },
      {
        key: 'deathnote', label: 'Death Note', emoji: '📓',
        chips     : ['How does the Death Note work?', 'Who is L?', 'Explain the Shinigami rules'],
        agentChips: ['Trace every mistake Light made leading to his downfall', 'Could L have won if he never revealed himself?', 'Compare the intelligence of Light, L and Near'],
      },
    ],
  } as Persona,
};
