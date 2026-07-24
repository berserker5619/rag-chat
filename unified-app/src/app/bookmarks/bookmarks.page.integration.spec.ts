import { TestBed } from '@angular/core/testing';
import { HttpClientTestingModule } from '@angular/common/http/testing';
import { BookmarksPage } from './bookmarks.page';
import { ChatService, Message } from '../services/chat.service';

function msg(id: string): Message {
  return { id, role: 'assistant', content: `Content for ${id}`, sources: ['wiki'], timestamp: new Date() };
}

describe('BookmarksPage + ChatService integration', () => {
  let page: ChatService;   // ChatService reference
  let bPage: BookmarksPage;
  let chatService: ChatService;

  beforeEach(async () => {
    (globalThis as any).fetch = jest.fn().mockResolvedValue({
      ok: false, json: () => Promise.resolve({}),
    } as unknown as Response);

    jest.spyOn(Storage.prototype, 'getItem').mockReturnValue(null);
    jest.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {});
    jest.spyOn(Storage.prototype, 'removeItem').mockImplementation(() => {});

    const { ToastController } = await import('@ionic/angular/standalone');
    // BookmarksPage injects ModalController from @ionic/angular (classic).
    const { ModalController } = await import('@ionic/angular');
    const mockCtrl = () => ({ create: jest.fn().mockResolvedValue({ present: jest.fn() }) });

    await TestBed.configureTestingModule({
      imports  : [BookmarksPage, HttpClientTestingModule],
      providers: [
        ChatService,
        { provide: ModalController, useValue: mockCtrl() },
        { provide: ToastController, useValue: mockCtrl() },
      ],
    })
    .overrideComponent(BookmarksPage, { set: { template: '<div></div>', imports: [] } })
    .compileComponents();

    const fixture = TestBed.createComponent(BookmarksPage);
    bPage       = fixture.componentInstance;
    chatService = TestBed.inject(ChatService);
    (chatService as any).bookmarksSubject.next([]);
  });

  afterEach(() => {
    jest.restoreAllMocks();
    delete (globalThis as any).fetch;
  });

  // ── Reactive subscription ─────────────────────────────────────────────────────

  it('starts with an empty bookmark list', () => {
    bPage.ngOnInit();
    expect(bPage.bookmarks).toHaveLength(0);
  });

  it('shows bookmarks added via the service after ngOnInit', () => {
    chatService.toggleBookmark(msg('b1'));
    bPage.ngOnInit();
    expect(bPage.bookmarks).toHaveLength(1);
    expect(bPage.bookmarks[0].id).toBe('b1');
  });

  it('updates reactively when service adds a bookmark after ngOnInit', () => {
    bPage.ngOnInit();
    chatService.toggleBookmark(msg('live'));
    expect(bPage.bookmarks).toHaveLength(1);
    expect(bPage.bookmarks[0].id).toBe('live');
  });

  it('shows bookmarks in reverse order (newest first)', () => {
    chatService.toggleBookmark(msg('first'));
    chatService.toggleBookmark(msg('second'));
    bPage.ngOnInit();
    expect(bPage.bookmarks[0].id).toBe('second');
    expect(bPage.bookmarks[1].id).toBe('first');
  });

  // ── remove() ─────────────────────────────────────────────────────────────────

  it('remove() deletes the bookmark from the service', () => {
    chatService.toggleBookmark(msg('del-me'));
    bPage.ngOnInit();
    bPage.remove(bPage.bookmarks[0]);
    expect(chatService.isBookmarked('del-me')).toBe(false);
  });

  it('remove() only removes the targeted bookmark, leaving others intact', () => {
    chatService.toggleBookmark(msg('keep'));
    chatService.toggleBookmark(msg('drop'));
    bPage.ngOnInit();
    const target = bPage.bookmarks.find(b => b.id === 'drop')!;
    bPage.remove(target);
    expect(chatService.isBookmarked('keep')).toBe(true);
    expect(chatService.isBookmarked('drop')).toBe(false);
  });

  it('page list shrinks reactively after remove()', () => {
    chatService.toggleBookmark(msg('a'));
    chatService.toggleBookmark(msg('b'));
    bPage.ngOnInit();
    bPage.remove(bPage.bookmarks[0]);
    expect(bPage.bookmarks).toHaveLength(1);
  });

  // ── universeLabel() ───────────────────────────────────────────────────────────

  it('returns the raw key when persona has no universe config (darkarchive)', () => {
    // darkarchive has hasUniverses: false and universes: [] — all keys fall through
    expect(bPage.universeLabel('onepiece')).toBe('onepiece');
    expect(bPage.universeLabel('naruto')).toBe('naruto');
    expect(bPage.universeLabel('bleach')).toBe('bleach');
    expect(bPage.universeLabel('aot')).toBe('aot');
  });

  it('returns the raw key for unknown universes', () => {
    expect(bPage.universeLabel('unknown-series')).toBe('unknown-series');
  });

  it('returns empty string for null universe', () => {
    expect(bPage.universeLabel(null)).toBe('');
  });

  // ── formatDate() ─────────────────────────────────────────────────────────────

  it('returns a non-empty string for a valid ISO timestamp', () => {
    const result = bPage.formatDate(new Date().toISOString());
    expect(typeof result).toBe('string');
    expect(result.length).toBeGreaterThan(0);
  });
});
