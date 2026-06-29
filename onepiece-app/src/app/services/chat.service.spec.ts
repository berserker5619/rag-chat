import { TestBed } from '@angular/core/testing';
import { HttpClientTestingModule } from '@angular/common/http/testing';
import { ChatService, Message, Universe, Bookmark } from './chat.service';

function makeMessage(overrides: Partial<Message> = {}): Message {
  return {
    id       : 'msg-1',
    role     : 'assistant',
    content  : 'Hello world',
    sources  : ['src1'],
    timestamp: new Date(),
    ...overrides,
  };
}

describe('ChatService', () => {
  let service: ChatService;
  let localStorageMock: Record<string, string>;

  beforeEach(() => {
    // Reset mock storage
    localStorageMock = {};

    jest.spyOn(Storage.prototype, 'getItem').mockImplementation((key: string) => localStorageMock[key] ?? null);
    jest.spyOn(Storage.prototype, 'setItem').mockImplementation((key: string, value: string) => {
      localStorageMock[key] = value;
    });
    jest.spyOn(Storage.prototype, 'removeItem').mockImplementation((key: string) => {
      delete localStorageMock[key];
    });

    // Prevent restoreHistory from making real fetch calls
    // jsdom may not have fetch; assign a mock directly
    (globalThis as any).fetch = jest.fn().mockResolvedValue({
      ok  : false,
      json: () => Promise.resolve({}),
    } as unknown as Response);

    TestBed.configureTestingModule({
      imports  : [HttpClientTestingModule],
      providers: [ChatService],
    });

    service = TestBed.inject(ChatService);

    // Clear any bookmarks/recents loaded from the mock localStorage during construction
    (service as any).bookmarksSubject.next([]);
    (service as any).recentSubject.next([]);
  });

  afterEach(() => {
    jest.restoreAllMocks();
    delete (globalThis as any).fetch;
  });

  // ── toggleBookmark ────────────────────────────────────────────────────────────

  describe('toggleBookmark', () => {
    it('adds a bookmark when the message is not yet bookmarked', () => {
      const msg = makeMessage({ id: 'abc' });
      service.toggleBookmark(msg);

      expect(service.bookmarks).toHaveLength(1);
      expect(service.bookmarks[0].id).toBe('abc');
      expect(service.bookmarks[0].content).toBe(msg.content);
    });

    it('removes a bookmark when it is already bookmarked', () => {
      const msg = makeMessage({ id: 'abc' });
      service.toggleBookmark(msg); // add
      service.toggleBookmark(msg); // remove

      expect(service.bookmarks).toHaveLength(0);
    });

    it('persists bookmark to localStorage', () => {
      const msg = makeMessage({ id: 'xyz' });
      service.toggleBookmark(msg);

      expect(localStorageMock['bookmarks']).toBeDefined();
      const stored: Bookmark[] = JSON.parse(localStorageMock['bookmarks']);
      expect(stored[0].id).toBe('xyz');
    });

    it('stores the current universe on the bookmark', () => {
      (service as any).universeSubject.next('naruto' as Universe);
      const msg = makeMessage({ id: 'u-test' });
      service.toggleBookmark(msg);

      expect(service.bookmarks[0].universe).toBe('naruto');
    });
  });

  // ── removeBookmark ────────────────────────────────────────────────────────────

  describe('removeBookmark', () => {
    it('removes the bookmark with the given id', () => {
      const msg1 = makeMessage({ id: 'keep' });
      const msg2 = makeMessage({ id: 'drop' });
      service.toggleBookmark(msg1);
      service.toggleBookmark(msg2);

      service.removeBookmark('drop');

      expect(service.bookmarks).toHaveLength(1);
      expect(service.bookmarks[0].id).toBe('keep');
    });

    it('leaves the list unchanged when the id does not exist', () => {
      const msg = makeMessage({ id: 'only' });
      service.toggleBookmark(msg);

      service.removeBookmark('nonexistent');

      expect(service.bookmarks).toHaveLength(1);
    });

    it('persists after removal', () => {
      const msg = makeMessage({ id: 'gone' });
      service.toggleBookmark(msg);
      service.removeBookmark('gone');

      const stored: Bookmark[] = JSON.parse(localStorageMock['bookmarks'] || '[]');
      expect(stored).toHaveLength(0);
    });
  });

  // ── addRecent ─────────────────────────────────────────────────────────────────

  describe('addRecent', () => {
    it('prepends the new question', () => {
      service.addRecent('first');
      service.addRecent('second');

      expect(service.recentQuestions[0]).toBe('second');
      expect(service.recentQuestions[1]).toBe('first');
    });

    it('deduplicates: moves an existing question to the front', () => {
      service.addRecent('alpha');
      service.addRecent('beta');
      service.addRecent('alpha');

      expect(service.recentQuestions[0]).toBe('alpha');
      expect(service.recentQuestions).toHaveLength(2);
    });

    it('caps the list at 10 items', () => {
      for (let i = 0; i < 12; i++) service.addRecent(`q${i}`);
      expect(service.recentQuestions).toHaveLength(10);
    });

    it('persists to localStorage', () => {
      service.addRecent('hello');
      const stored: string[] = JSON.parse(localStorageMock['recentQuestions'] || '[]');
      expect(stored[0]).toBe('hello');
    });
  });

  // ── setUniverse ───────────────────────────────────────────────────────────────

  describe('setUniverse', () => {
    it('updates currentUniverse', () => {
      service.setUniverse('bleach');
      expect(service.currentUniverse).toBe('bleach');
    });

    it('saves the universe to localStorage', () => {
      service.setUniverse('deathnote');
      expect(localStorageMock['selectedUniverse']).toBe('deathnote');
    });

    it('emits via universe$', (done) => {
      service.universe$.subscribe(u => {
        if (u === 'onepiece') { done(); }
      });
      service.setUniverse('onepiece');
    });
  });

  // ── isBookmarked ──────────────────────────────────────────────────────────────

  describe('isBookmarked', () => {
    it('returns false when not bookmarked', () => {
      expect(service.isBookmarked('nope')).toBe(false);
    });

    it('returns true when bookmarked', () => {
      const msg = makeMessage({ id: 'check' });
      service.toggleBookmark(msg);
      expect(service.isBookmarked('check')).toBe(true);
    });

    it('returns false after unbookmarking', () => {
      const msg = makeMessage({ id: 'check2' });
      service.toggleBookmark(msg);
      service.toggleBookmark(msg);
      expect(service.isBookmarked('check2')).toBe(false);
    });
  });

  // ── clearMessages() ───────────────────────────────────────────────────────────

  describe('clearMessages()', () => {
    it('empties the messages array', () => {
      (service as any).messagesSubject.next([makeMessage({ id: 'm1' }), makeMessage({ id: 'm2' })]);
      service.clearMessages();
      expect((service as any).messagesSubject.value).toHaveLength(0);
    });

    it('clears the error string', () => {
      (service as any).errorSubject.next('something went wrong');
      service.clearMessages();
      expect((service as any).errorSubject.value).toBe('');
    });

    it('emits an empty array via messages$', (done) => {
      (service as any).messagesSubject.next([makeMessage()]);
      service.messages$.subscribe(msgs => {
        if (msgs.length === 0) { done(); }
      });
      service.clearMessages();
    });

    it('is idempotent when called on an already-empty list', () => {
      expect(() => service.clearMessages()).not.toThrow();
      expect((service as any).messagesSubject.value).toHaveLength(0);
    });
  });

  // ── toggleAgentMode() ─────────────────────────────────────────────────────────

  describe('toggleAgentMode()', () => {
    it('flips isAgentMode from false to true', () => {
      expect(service.isAgentMode).toBe(false);
      service.toggleAgentMode();
      expect(service.isAgentMode).toBe(true);
    });

    it('flips isAgentMode back to false on a second call', () => {
      service.toggleAgentMode();
      service.toggleAgentMode();
      expect(service.isAgentMode).toBe(false);
    });

    it('emits true via agentMode$ after first toggle', (done) => {
      service.agentMode$.subscribe(v => {
        if (v === true) { done(); }
      });
      service.toggleAgentMode();
    });

    it('emits false via agentMode$ after two toggles', (done) => {
      let count = 0;
      service.agentMode$.subscribe(v => {
        count++;
        if (count === 3 && v === false) { done(); }
      });
      service.toggleAgentMode(); // false → true  (count=2)
      service.toggleAgentMode(); // true  → false (count=3)
    });
  });

  // ── getSessionId() ────────────────────────────────────────────────────────────

  describe('getSessionId()', () => {
    it('returns empty string when no session has been saved', () => {
      expect(service.getSessionId()).toBe('');
    });

    it('returns the session id after it has been saved internally', () => {
      (service as any).saveSession('sess-xyz-999');
      expect(service.getSessionId()).toBe('sess-xyz-999');
    });

    it('reflects the most recently saved session id', () => {
      (service as any).saveSession('first');
      (service as any).saveSession('second');
      expect(service.getSessionId()).toBe('second');
    });
  });
});
