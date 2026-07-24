/**
 * home.page.spec.ts
 *
 * Tests are focused on pure-logic methods so we avoid rendering Ionic
 * components (which require a browser custom-element registry) and
 * avoid resolving the deep Ionic/ionicons ESM module graph.
 */
import { TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { provideRouter, Router } from '@angular/router';
import { HomePage } from './home.page';
import { ChatService, Message, Universe, Bookmark } from '../services/chat.service';
import { AuthService } from '../services/auth.service';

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

const mockAuthService = {
  user$      : of(null),
  isLoggedIn : false,
  currentUser: null,
};

// ── Suite ─────────────────────────────────────────────────────────────────────

describe('HomePage', () => {
  let component: HomePage;
  let chatService: Partial<ChatService>;

  beforeEach(async () => {
    chatService = makeMockChatService();

    await TestBed.configureTestingModule({
      imports  : [HomePage],
      providers: [
        provideRouter([]),
        { provide: ChatService,  useValue: chatService    },
        { provide: AuthService,  useValue: mockAuthService },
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
          // ModalController + ActionSheetController are injected from @ionic/angular
          // (classic, IonicModule.forRoot()) in the components, so provide THOSE tokens.
          provide : (await import('@ionic/angular')).ActionSheetController,
          useValue: mockCtrl(),
        },
        {
          provide : (await import('@ionic/angular')).ModalController,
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

  // ── Computed properties ───────────────────────────────────────────────────────

  describe('computed properties', () => {
    it('charCount returns the length of the question', () => {
      component.question = 'hello';
      expect(component.charCount).toBe(5);
    });

    it('charCount is 0 for an empty question', () => {
      component.question = '';
      expect(component.charCount).toBe(0);
    });

    it('showCounter is false when charCount is exactly 400', () => {
      component.question = 'a'.repeat(400);
      expect(component.showCounter).toBe(false);
    });

    it('showCounter is true when charCount exceeds 400', () => {
      component.question = 'a'.repeat(401);
      expect(component.showCounter).toBe(true);
    });

    it('charsLeft is 500 when question is empty', () => {
      component.question = '';
      expect(component.charsLeft).toBe(500);
    });

    it('charsLeft decreases as question grows', () => {
      component.question = 'a'.repeat(100);
      expect(component.charsLeft).toBe(400);
    });

    it('charsLeft is 0 at maxLength', () => {
      component.question = 'a'.repeat(500);
      expect(component.charsLeft).toBe(0);
    });
  });

  // ── isLastStreaming ───────────────────────────────────────────────────────────

  describe('isLastStreaming', () => {
    it('is false when messages is empty', () => {
      component.messages = [];
      expect(component.isLastStreaming).toBe(false);
    });

    it('is false when the last message has no streaming flag', () => {
      component.messages = [makeMsg({ streaming: undefined })];
      expect(component.isLastStreaming).toBe(false);
    });

    it('is false when the last message has streaming=false', () => {
      component.messages = [makeMsg({ streaming: false })];
      expect(component.isLastStreaming).toBe(false);
    });

    it('is true when the last message has streaming=true', () => {
      component.messages = [makeMsg({ streaming: true })];
      expect(component.isLastStreaming).toBe(true);
    });

    it('only checks the last message, not earlier ones', () => {
      component.messages = [
        makeMsg({ id: 'a', streaming: true  }),
        makeMsg({ id: 'b', streaming: false }),
      ];
      expect(component.isLastStreaming).toBe(false);
    });

    it('is true even with multiple messages when the last is streaming', () => {
      component.messages = [
        makeMsg({ id: 'a', streaming: false }),
        makeMsg({ id: 'b', streaming: true  }),
      ];
      expect(component.isLastStreaming).toBe(true);
    });
  });

  // ── goToProfile() ─────────────────────────────────────────────────────────────

  describe('goToProfile()', () => {
    let navigate: jest.SpyInstance;

    beforeEach(() => {
      const router = TestBed.inject(Router);
      navigate = jest.spyOn(router, 'navigate').mockResolvedValue(true);
    });

    it('navigates to /login when not logged in', () => {
      component.goToProfile();
      expect(navigate).toHaveBeenCalledWith(['/login']);
    });

    it('navigates to /profile when logged in', () => {
      (component as any).authService = { ...mockAuthService, isLoggedIn: true };
      component.goToProfile();
      expect(navigate).toHaveBeenCalledWith(['/profile']);
    });

    it('never navigates to both /login and /profile in the same call', () => {
      component.goToProfile();
      expect(navigate).toHaveBeenCalledTimes(1);
    });
  });

  // ── tipsExpanded / toggleTips ─────────────────────────────────────────────────

  describe('tipsExpanded / toggleTips', () => {
    it('tipsExpanded is true by default', () => {
      expect(component.tipsExpanded).toBe(true);
    });

    it('toggleTips() flips tipsExpanded to false', () => {
      component.toggleTips();
      expect(component.tipsExpanded).toBe(false);
    });

    it('toggleTips() flips back to true on a second call', () => {
      component.toggleTips();
      component.toggleTips();
      expect(component.tipsExpanded).toBe(true);
    });

    it('multiple alternating calls keep alternating state', () => {
      expect(component.tipsExpanded).toBe(true);
      component.toggleTips();
      expect(component.tipsExpanded).toBe(false);
      component.toggleTips();
      expect(component.tipsExpanded).toBe(true);
    });
  });

  // ── hasRealMessages ───────────────────────────────────────────────────────────

  describe('hasRealMessages', () => {
    it('is false when messages array is empty', () => {
      component.messages = [];
      expect(component.hasRealMessages).toBe(false);
    });

    it('is false when the only message is the welcome message', () => {
      component.messages = [makeMsg({ id: 'welcome' })];
      expect(component.hasRealMessages).toBe(false);
    });

    it('is true when a non-welcome message exists alongside the welcome', () => {
      component.messages = [makeMsg({ id: 'welcome' }), makeMsg({ id: 'msg-1' })];
      expect(component.hasRealMessages).toBe(true);
    });

    it('is true when only a real message exists (no welcome)', () => {
      component.messages = [makeMsg({ id: 'msg-1' })];
      expect(component.hasRealMessages).toBe(true);
    });

    it('is true with multiple real messages', () => {
      component.messages = [makeMsg({ id: 'a' }), makeMsg({ id: 'b' })];
      expect(component.hasRealMessages).toBe(true);
    });
  });
});
