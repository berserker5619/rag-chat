/**
 * home.page.spec.ts
 *
 * Tests are focused on pure-logic methods so we avoid rendering Ionic
 * components (which require a browser custom-element registry) and
 * avoid resolving the deep Ionic/ionicons ESM module graph.
 */
import { TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { HomePage } from './home.page';
import { ChatService, Message, Universe, Bookmark } from '../services/chat.service';

// ── Helpers ───────────────────────────────────────────────────────────────────

function makeMsg(overrides: Partial<Message> = {}): Message {
  return {
    id        : 'test-id',
    role      : 'assistant',
    content   : 'Test content',
    sources   : [],
    timestamp : new Date(),
    agentSteps: [],
    ...overrides,
  };
}

// ── ChatService mock ──────────────────────────────────────────────────────────

function makeMockChatService(): Partial<ChatService> {
  return {
    messages$      : of<Message[]>([]),
    loading$       : of(false),
    error$         : of(''),
    agentMode$     : of(false),
    universe$      : of<Universe>('all'),
    historyLoaded$ : of(true),
    bookmarks$     : of<Bookmark[]>([]),
    recent$        : of<string[]>([]),
    bookmarks      : [],
    recentQuestions: [],
    isAgentMode    : false,
    currentUniverse: 'all' as Universe,
    setUniverse    : jest.fn(),
    toggleBookmark : jest.fn(),
    toggleAgentMode: jest.fn(),
    clearMessages  : jest.fn(),
    clearSession   : jest.fn().mockReturnValue(of({})),
    sendMessage    : jest.fn().mockResolvedValue(undefined),
    sendAgentMessage: jest.fn().mockResolvedValue(undefined),
    stats          : jest.fn().mockReturnValue(of({})),
    addRecent      : jest.fn(),
    isBookmarked   : jest.fn().mockReturnValue(false),
  };
}

// Simple mock factory for Ionic overlay controllers
const mockCtrl = () => ({
  create: jest.fn().mockResolvedValue({ present: jest.fn() }),
});

// ── Suite ─────────────────────────────────────────────────────────────────────

describe('HomePage', () => {
  let component: HomePage;
  let chatService: Partial<ChatService>;

  beforeEach(async () => {
    chatService = makeMockChatService();

    await TestBed.configureTestingModule({
      imports  : [HomePage],
      providers: [
        { provide: ChatService, useValue: chatService },
        // Provide Ionic controllers using their class tokens but with mock values.
        // We import the class tokens lazily to avoid triggering the ionicons ESM
        // resolution at module-load time.
        {
          provide : (await import('@ionic/angular/standalone')).ToastController,
          useValue: mockCtrl(),
        },
        {
          provide : (await import('@ionic/angular/standalone')).AlertController,
          useValue: mockCtrl(),
        },
        {
          provide : (await import('@ionic/angular/standalone')).ActionSheetController,
          useValue: mockCtrl(),
        },
        {
          provide : (await import('@ionic/angular/standalone')).ModalController,
          useValue: mockCtrl(),
        },
      ],
    })
    .overrideComponent(HomePage, {
      // Replace the entire component definition to avoid rendering Ionic HTML
      // components that require the custom-element registry in jsdom.
      set: { template: '<div></div>', imports: [] },
    })
    .compileComponents();

    const fixture = TestBed.createComponent(HomePage);
    component = fixture.componentInstance;
  });

  // ── formatTime ────────────────────────────────────────────────────────────────

  describe('formatTime', () => {
    it('returns a non-empty string for a valid Date', () => {
      const result = component.formatTime(new Date('2024-01-15T14:30:00'));
      expect(typeof result).toBe('string');
      expect(result.length).toBeGreaterThan(0);
    });

    it('contains colon-separated time parts (HH:MM format)', () => {
      const result = component.formatTime(new Date('2024-01-15T09:05:00'));
      expect(result).toMatch(/\d{1,2}:\d{2}/);
    });
  });

  // ── trackByMessage ────────────────────────────────────────────────────────────

  describe('trackByMessage', () => {
    it('returns the message id', () => {
      const msg = makeMsg({ id: 'unique-123' });
      expect(component.trackByMessage(0, msg)).toBe('unique-123');
    });

    it('uses the index parameter but still returns the id', () => {
      const msg = makeMsg({ id: 'idx-test' });
      expect(component.trackByMessage(5, msg)).toBe('idx-test');
    });
  });

  // ── countSearches ─────────────────────────────────────────────────────────────

  describe('countSearches', () => {
    it('returns 0 when there are no agent steps', () => {
      const msg = makeMsg({ agentSteps: [] });
      expect(component.countSearches(msg)).toBe(0);
    });

    it('returns 0 when agentSteps is undefined', () => {
      const msg = makeMsg({ agentSteps: undefined });
      expect(component.countSearches(msg)).toBe(0);
    });

    it('counts only steps with type === action', () => {
      const msg = makeMsg({
        agentSteps: [
          { type: 'thought'     , content: 'thinking' },
          { type: 'action'      , tool: 'search', input: 'luffy' },
          { type: 'observation' , content: 'result' },
          { type: 'action'      , tool: 'search', input: 'zoro' },
          { type: 'final_answer', content: 'done' },
        ],
      });
      expect(component.countSearches(msg)).toBe(2);
    });

    it('returns 0 when there are no action steps', () => {
      const msg = makeMsg({
        agentSteps: [
          { type: 'thought'     , content: 'just thinking' },
          { type: 'final_answer', content: 'answer' },
        ],
      });
      expect(component.countSearches(msg)).toBe(0);
    });
  });

  // ── toggleSteps / isStepsExpanded ─────────────────────────────────────────────

  describe('isStepsExpanded / toggleSteps', () => {
    it('returns false initially for any id', () => {
      expect(component.isStepsExpanded('msg-1')).toBe(false);
    });

    it('returns true after toggleSteps is called once', () => {
      component.toggleSteps('msg-1');
      expect(component.isStepsExpanded('msg-1')).toBe(true);
    });

    it('returns false after toggleSteps is called twice (toggle off)', () => {
      component.toggleSteps('msg-1');
      component.toggleSteps('msg-1');
      expect(component.isStepsExpanded('msg-1')).toBe(false);
    });

    it('tracks expansion state independently per message id', () => {
      component.toggleSteps('a');
      component.toggleSteps('b');
      component.toggleSteps('b'); // collapse b

      expect(component.isStepsExpanded('a')).toBe(true);
      expect(component.isStepsExpanded('b')).toBe(false);
    });
  });
});
