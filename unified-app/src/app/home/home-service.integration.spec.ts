import { TestBed } from '@angular/core/testing';
import { HttpClientTestingModule } from '@angular/common/http/testing';
import { HomePage } from './home.page';
import { ChatService, Message } from '../services/chat.service';

function msg(id: string, role: 'user' | 'assistant' = 'assistant'): Message {
  return { id, role, content: `Content ${id}`, sources: [], timestamp: new Date() };
}

describe('HomePage + ChatService integration', () => {
  let component: HomePage;
  let chatService: ChatService;

  beforeEach(async () => {
    // Never resolves — prevents restoreGuestHistory().finally() from firing
    // historyLoadedSubject.next(true) between beforeEach resets and test runs
    (globalThis as any).fetch = jest.fn().mockReturnValue(new Promise(() => {}));

    jest.spyOn(Storage.prototype, 'getItem').mockReturnValue(null);
    jest.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {});
    jest.spyOn(Storage.prototype, 'removeItem').mockImplementation(() => {});

    const { ToastController, AlertController } = await import('@ionic/angular/standalone');
    // ModalController + ActionSheetController are injected from @ionic/angular in the components.
    const { ActionSheetController, ModalController } = await import('@ionic/angular');
    const mockCtrl = () => ({ create: jest.fn().mockResolvedValue({ present: jest.fn() }) });

    await TestBed.configureTestingModule({
      imports  : [HomePage, HttpClientTestingModule],
      providers: [
        ChatService,
        { provide: ToastController,       useValue: mockCtrl() },
        { provide: AlertController,       useValue: mockCtrl() },
        { provide: ActionSheetController, useValue: mockCtrl() },
        { provide: ModalController,       useValue: mockCtrl() },
      ],
    })
    .overrideComponent(HomePage, { set: { template: '<div></div>', imports: [] } })
    .compileComponents();

    const fixture = TestBed.createComponent(HomePage);
    component   = fixture.componentInstance;
    chatService = TestBed.inject(ChatService);

    (chatService as any).bookmarksSubject.next([]);
    (chatService as any).messagesSubject.next([]);
    // historyLoadedSubject fires synchronously in the constructor (no sessionId →
    // no await). Reset it so ngOnInit subscriptions don't see 'true' immediately
    // and fire showWelcome() before each test sets up its own expectations.
    (chatService as any).historyLoadedSubject.next(false);
  });

  afterEach(() => {
    jest.restoreAllMocks();
    delete (globalThis as any).fetch;
  });

  // ── Universe ──────────────────────────────────────────────────────────────────

  it('selectedUniverse starts as "all"', () => {
    component.ngOnInit();
    expect(component.selectedUniverse).toBe('all');
  });

  it('selectedUniverse updates when the service emits', () => {
    component.ngOnInit();
    chatService.setUniverse('naruto');
    expect(component.selectedUniverse).toBe('naruto');
  });

  it('setUniverse() propagates through the service', async () => {
    component.ngOnInit();
    await component.setUniverse('bleach');
    expect(chatService.currentUniverse).toBe('bleach');
    expect(component.selectedUniverse).toBe('bleach');
  });

  // ── Agent mode ────────────────────────────────────────────────────────────────

  it('agentMode starts as false', () => {
    component.ngOnInit();
    expect(component.agentMode).toBe(false);
  });

  it('agentMode flips when toggleAgentMode() is called on the service', () => {
    component.ngOnInit();
    chatService.toggleAgentMode();
    expect(component.agentMode).toBe(true);
    chatService.toggleAgentMode();
    expect(component.agentMode).toBe(false);
  });

  // ── Messages ──────────────────────────────────────────────────────────────────

  it('messages starts empty', () => {
    component.ngOnInit();
    expect(component.messages).toHaveLength(0);
  });

  it('messages updates reactively when service emits', () => {
    component.ngOnInit();
    (chatService as any).messagesSubject.next([msg('m1'), msg('m2')]);
    expect(component.messages).toHaveLength(2);
  });

  it('clearMessages() empties the message list', () => {
    component.ngOnInit();
    (chatService as any).messagesSubject.next([msg('m1')]);
    chatService.clearMessages();
    expect(component.messages).toHaveLength(0);
  });

  // ── Loading ───────────────────────────────────────────────────────────────────

  it('loading flag reflects service loading state', () => {
    component.ngOnInit();
    (chatService as any).loadingSubject.next(true);
    expect(component.loading).toBe(true);
    (chatService as any).loadingSubject.next(false);
    expect(component.loading).toBe(false);
  });

  // ── Bookmarks ─────────────────────────────────────────────────────────────────

  it('bookmarkedIds is empty initially', () => {
    component.ngOnInit();
    expect(component.bookmarkedIds.size).toBe(0);
  });

  it('bookmarkedIds syncs when a bookmark is added via service', () => {
    component.ngOnInit();
    chatService.toggleBookmark(msg('bm1'));
    expect(component.bookmarkedIds.has('bm1')).toBe(true);
  });

  it('bookmarkedIds syncs when a bookmark is removed via service', () => {
    component.ngOnInit();
    chatService.toggleBookmark(msg('bm2'));
    chatService.toggleBookmark(msg('bm2')); // remove
    expect(component.bookmarkedIds.has('bm2')).toBe(false);
  });

  it('toggleBookmark() in the component updates bookmarkedIds', () => {
    component.ngOnInit();
    const m = msg('bm3');
    component.toggleBookmark(m);
    expect(component.bookmarkedIds.has('bm3')).toBe(true);
  });

  it('multiple bookmarks are all tracked in bookmarkedIds', () => {
    component.ngOnInit();
    chatService.toggleBookmark(msg('x1'));
    chatService.toggleBookmark(msg('x2'));
    chatService.toggleBookmark(msg('x3'));
    expect(component.bookmarkedIds.size).toBe(3);
  });

  // ── Subscriptions cleanup ─────────────────────────────────────────────────────

  it('ngOnDestroy unsubscribes without errors', () => {
    component.ngOnInit();
    expect(() => component.ngOnDestroy()).not.toThrow();
  });

  // ── tipsExpanded auto-collapse ────────────────────────────────────────────────

  it('tipsExpanded is true initially', () => {
    component.ngOnInit();
    expect(component.tipsExpanded).toBe(true);
  });

  it('tipsExpanded collapses when a non-welcome message arrives', () => {
    component.ngOnInit();
    expect(component.tipsExpanded).toBe(true);
    (chatService as any).messagesSubject.next([msg('real-msg')]);
    expect(component.tipsExpanded).toBe(false);
  });

  it('tipsExpanded stays true when only welcome message is in the list', () => {
    component.ngOnInit();
    (chatService as any).messagesSubject.next([msg('welcome')]);
    expect(component.tipsExpanded).toBe(true);
  });

  it('tipsExpanded stays collapsed after more messages arrive', () => {
    component.ngOnInit();
    (chatService as any).messagesSubject.next([msg('real-msg')]);
    expect(component.tipsExpanded).toBe(false);
    (chatService as any).messagesSubject.next([msg('real-msg'), msg('m2')]);
    expect(component.tipsExpanded).toBe(false);
  });
});
