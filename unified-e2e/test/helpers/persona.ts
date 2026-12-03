/**
 * Central persona configuration for Appium E2E tests.
 * Driven by APP_TARGET env var: 'otakuai' | 'darkarchive' | 'omniverse'.
 */

export type PersonaId = 'otakuai' | 'darkarchive' | 'omniverse';

export interface E2EPersonaConfig {
  id: PersonaId;
  displayName: string;
  pkg: string;
  apk: string;
  hasUniverses: boolean;
  hasThemeToggle: boolean;
  universes: string[];
  /** Primary universe tab used for switching / isolation tests (index 1). */
  secondaryUniverse: string;
  /** Tertiary universe tab used for chip-switching tests (index 2). */
  tertiaryUniverse: string;
  /** Short question used for input / clear-chat / isolation tests. */
  sampleQuestion: string;
  /** Keyword expected in the user message for sampleQuestion. */
  sampleKeyword: string;
  /** Live RAG question used for chat / bookmark tests. */
  chatQuestion: string;
  /** Live multi-step question used for agent-mode tests. */
  agentQuestion: string;
  /** Sample bookmark fixture seeded in localStorage for bookmarks spec. */
  bookmarkFixture: {
    question: string;
    content: string;
    sources: string[];
    universe: string;
  };
  /** Email domain for synthetic auth-flow test users. */
  testEmailDomain: string;
}

export const PERSONAS: Record<PersonaId, E2EPersonaConfig> = {
  otakuai: {
    id: 'otakuai',
    displayName: 'OtakuAI',
    pkg: 'com.otakuai.app',
    apk: '../otakuai-debug.apk',
    hasUniverses: true,
    hasThemeToggle: true,
    universes: ['All', 'One Piece', 'Naruto', 'Bleach', 'AOT', 'Tokyo Ghoul', 'Death Note'],
    secondaryUniverse: 'Naruto',
    tertiaryUniverse: 'One Piece',
    sampleQuestion: 'Who is Luffy?',
    sampleKeyword: 'Luffy',
    chatQuestion: 'What is the One Piece treasure?',
    agentQuestion: 'Who is the strongest One Piece character and why?',
    bookmarkFixture: {
      question: 'Who is Naruto Uzumaki?',
      content: 'Naruto Uzumaki is the seventh Hokage of the Hidden Leaf Village.',
      sources: ['naruto.fandom.com/wiki/Naruto_Uzumaki'],
      universe: 'naruto',
    },
    testEmailDomain: 'otakuai.test',
  },
  omniverse: {
    id: 'omniverse',
    displayName: 'Omniverse',
    pkg: 'com.omniverse.app',
    apk: '../omniverse-debug.apk',
    hasUniverses: true,
    hasThemeToggle: true,
    universes: ['All', 'Star Wars', 'Marvel', 'DC'],
    secondaryUniverse: 'Star Wars',
    tertiaryUniverse: 'Marvel',
    sampleQuestion: 'Who is Darth Vader?',
    sampleKeyword: 'Vader',
    chatQuestion: 'How do lightsabers and kyber crystals work?',
    agentQuestion: 'Compare Darth Vader and Luke Skywalker',
    bookmarkFixture: {
      question: 'Who is Darth Vader?',
      content: 'Darth Vader, formerly Anakin Skywalker, is a Sith Lord of the Galactic Empire.',
      sources: ['starwars.fandom.com/wiki/Anakin_Skywalker'],
      universe: 'starwars',
    },
    testEmailDomain: 'omniverse.test',
  },
  darkarchive: {
    id: 'darkarchive',
    displayName: 'Dark Archive',
    pkg: 'com.darkarchive.app',
    apk: '../darkarchive-debug.apk',
    hasUniverses: false,
    hasThemeToggle: false,
    universes: [],
    secondaryUniverse: '',
    tertiaryUniverse: '',
    sampleQuestion: 'What is Heaven Gate?',
    sampleKeyword: 'Heaven',
    chatQuestion: 'What happened with the Heaven Gate cult?',
    agentQuestion: 'Compare Charles Manson and Jim Jones',
    bookmarkFixture: {
      question: 'What was Heaven Gate?',
      content: 'Heaven Gate was an American new religious movement founded in 1974.',
      sources: ['en.wikipedia.org/wiki/Heaven%27s_Gate_(religious_group)'],
      universe: 'darkarchive',
    },
    testEmailDomain: 'darkarchive.test',
  },
};

export function getPersonaConfig(target = process.env.APP_TARGET): E2EPersonaConfig {
  const key = (target || 'otakuai').toLowerCase() as PersonaId;
  return PERSONAS[key] || PERSONAS.otakuai;
}

export const PERSONA: E2EPersonaConfig = getPersonaConfig();
