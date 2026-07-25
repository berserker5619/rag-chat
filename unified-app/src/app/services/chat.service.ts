import { Injectable } from '@angular/core';
import { HttpClient, HttpHeaders } from '@angular/common/http';
import { Observable, BehaviorSubject } from 'rxjs';
import { distinctUntilChanged, map } from 'rxjs/operators';
import { io, Socket } from 'socket.io-client';
import { environment } from '../../environments/environment';
import { AuthService } from './auth.service';
import { WikiImageService, WikiImage } from './wiki-image.service';

// ── Interfaces ────────────────────────────────────────────────────────────────

export type Universe = string;

export interface AgentStep {
  type    : 'thought' | 'action' | 'observation' | 'final_answer' | 'error' | 'status';
  content ?: string;
  tool    ?: string;
  input   ?: string;
  sources ?: string[];
}

export interface Message {
  id         : string;
  role       : 'user' | 'assistant';
  content    : string;
  sources    : string[];
  images     ?: WikiImage[];   // lead images resolved from the source wiki pages
  timestamp  : Date;
  streaming  ?: boolean;
  cached     ?: boolean;
  agentMode  ?: boolean;
  agentSteps ?: AgentStep[];
  universe   ?: string | null;
}

export interface Bookmark {
  id       : string;
  content  : string;
  sources  : string[];
  universe : string | null;
  timestamp: string;
}

// ── Service ───────────────────────────────────────────────────────────────────

@Injectable({ providedIn: 'root' })
export class ChatService {
  private apiUrl   = environment.apiUrl;
  private deviceId = '';
  private socket!  : Socket;

  private readonly persona = environment.persona;
  // Universe key used when personas don't have universe tabs
  private readonly SINGLE_KEY = 'all';

  // Per-universe (or single) message storage
  private universeMessages        = new Map<string, Message[]>();
  private activeStreamingUniverse = this.persona.hasUniverses
    ? (this.persona.defaultUniverse || 'all')
    : this.SINGLE_KEY;

  private messagesSubject      = new BehaviorSubject<Message[]>([]);
  private loadingSubject       = new BehaviorSubject<boolean>(false);
  private errorSubject         = new BehaviorSubject<string>('');
  private agentModeSubject     = new BehaviorSubject<boolean>(false);
  private universeSubject      = new BehaviorSubject<string>(
    this.persona.hasUniverses ? (this.persona.defaultUniverse || 'all') : this.SINGLE_KEY
  );
  private historyLoadedSubject = new BehaviorSubject<boolean>(false);
  private bookmarksSubject     = new BehaviorSubject<Bookmark[]>([]);
  private recentSubject        = new BehaviorSubject<string[]>([]);

  messages$      = this.messagesSubject.asObservable();
  loading$       = this.loadingSubject.asObservable();
  error$         = this.errorSubject.asObservable();
  agentMode$     = this.agentModeSubject.asObservable();
  universe$      = this.universeSubject.asObservable();
  historyLoaded$ = this.historyLoadedSubject.asObservable();
  bookmarks$     = this.bookmarksSubject.asObservable();
  recent$        = this.recentSubject.asObservable();

  get bookmarks(): Bookmark[] { return this.bookmarksSubject.value; }
  get recentQuestions(): string[] { return this.recentSubject.value; }
  get isAgentMode(): boolean { return this.agentModeSubject.value; }
  get currentUniverse(): string { return this.universeSubject.value; }
  get historyLoaded(): boolean { return this.historyLoadedSubject.value; }

  constructor(
    private http: HttpClient,
    private authService: AuthService,
    private wikiImages: WikiImageService,
  ) {
    this.loadDeviceId();
    this.loadPersisted();
    this.initSocket();

    if (!this.authService.isLoggedIn) {
      this.restoreGuestHistory().finally(() => this.historyLoadedSubject.next(true));
    }

    this.authService.user$.pipe(
      map(u => u?.id ?? null),
      distinctUntilChanged()
    ).subscribe(userId => {
      if (userId) {
        this.reconnectSocket();
        this.linkThenRestore();
      } else if (this.historyLoadedSubject.value) {
        this.clearAllMessages();
        this.reconnectSocket();
        this.historyLoadedSubject.next(false);
        setTimeout(() => this.historyLoadedSubject.next(true), 50);
      }
    });
  }

  // ── Socket ────────────────────────────────────────────────────────────────

  private initSocket(): void {
    const origin = new URL(this.apiUrl).origin;
    this.socket = io(origin, {
      path               : environment.socketPath || '/socket.io',
      auth               : { deviceId: this.deviceId },
      extraHeaders       : { 'ngrok-skip-browser-warning': 'true' },
      transports         : ['websocket'],
      withCredentials    : true,
      reconnection       : true,
      reconnectionDelay  : 1000,
      reconnectionAttempts: Infinity,
    });
    this.socket.on('connect',       () => console.log('[Socket] Connected'));
    this.socket.on('connect_error', (e: Error) => console.error('[Socket] Error:', e.message));
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden && !this.socket.connected) this.socket.connect();
    });
  }

  private reconnectSocket(): void {
    if (!this.socket) return;
    this.socket.disconnect();
    this.socket.connect();
  }

  // ── Device ID ─────────────────────────────────────────────────────────────

  private loadDeviceId(): void {
    let id = localStorage.getItem('deviceId');
    if (!id) { id = crypto.randomUUID(); localStorage.setItem('deviceId', id); }
    this.deviceId = id;

    if (this.persona.hasUniverses) {
      const saved = localStorage.getItem('selectedUniverse');
      if (saved) this.universeSubject.next(saved);
    }
  }

  private loadPersisted(): void {
    try { this.bookmarksSubject.next(JSON.parse(localStorage.getItem('bookmarks') || '[]')); } catch { }
    try { this.recentSubject.next(JSON.parse(localStorage.getItem('recentQuestions') || '[]')); } catch { }
  }

  // ── History restore ───────────────────────────────────────────────────────

  private async restoreGuestHistory(): Promise<void> {
    try {
      const res = await fetch(`${this.apiUrl}/chat/session`, {
        credentials: 'include',
        headers    : { 'ngrok-skip-browser-warning': 'true', 'x-device-id': this.deviceId },
      });
      if (!res.ok) return;
      const data = await res.json();
      if (data.history?.length) this.groupAndRestoreHistory(data.history);
    } catch (err) {
      console.warn('[ChatService] restoreGuestHistory failed:', err);
    }
  }

  private linkThenRestore(): void {
    this.http.post(
      `${this.apiUrl}/auth/link-session`,
      { deviceId: this.deviceId },
      { withCredentials: true }
    ).subscribe({
      next : () => this.restoreMongoHistory(),
      error: () => this.restoreMongoHistory(),
    });
  }

  private restoreMongoHistory(): void {
    this.authService.loadHistory().subscribe({
      next : res => {
        if (res.history?.length) this.groupAndRestoreHistory(res.history);
        this.historyLoadedSubject.next(true);
      },
      error: () => { this.historyLoadedSubject.next(true); }
    });
  }

  private groupAndRestoreHistory(history: any[]): void {
    const grouped = new Map<string, Message[]>();
    for (const m of history) {
      const key = this.persona.hasUniverses ? (m.universe || 'all') : this.SINGLE_KEY;
      if (!grouped.has(key)) grouped.set(key, []);
      grouped.get(key)!.push({
        id: this.genId(), role: m.role, content: m.content,
        sources: [], timestamp: new Date(m.timestamp), universe: key,
      });
    }
    this.universeMessages = grouped;
    this.messagesSubject.next(this.universeMessages.get(this.universeSubject.value) || []);
  }

  private getHeaders(): HttpHeaders {
    return new HttpHeaders({
      'Content-Type'              : 'application/json',
      'ngrok-skip-browser-warning': 'true',
      'x-device-id'              : this.deviceId,
    });
  }

  // ── Universe ──────────────────────────────────────────────────────────────

  setUniverse(key: string): void {
    this.universeSubject.next(key);
    localStorage.setItem('selectedUniverse', key);
    this.messagesSubject.next(this.universeMessages.get(key) || []);
  }

  toggleAgentMode(): void {
    this.agentModeSubject.next(!this.agentModeSubject.value);
  }

  // ── Welcome message ───────────────────────────────────────────────────────

  addWelcomeMessage(): void {
    const key = this.universeSubject.value;
    if (!this.universeMessages.get(key)?.length) {
      this.addMessage({
        id: 'welcome', role: 'assistant',
        content: this.persona.welcomeMessage,
        sources: [], timestamp: new Date(),
      });
    }
  }

  // ── Message helpers ───────────────────────────────────────────────────────

  private genId(): string { return Math.random().toString(36).substring(2, 9); }

  private getKey(): string { return this.universeSubject.value; }

  private addMessage(msg: Message): void {
    const key     = this.getKey();
    const current = this.universeMessages.get(key) || [];
    const updated = [...current, msg].slice(-50);
    this.universeMessages.set(key, updated);
    this.messagesSubject.next(updated);
  }

  private updateLastMessage(update: Partial<Message>): void {
    const key     = this.activeStreamingUniverse;
    const current = [...(this.universeMessages.get(key) || [])];
    const lastIdx = current.length - 1;
    if (lastIdx < 0) return;
    current[lastIdx] = { ...current[lastIdx], ...update };
    const trimmed = current.slice(-50);
    this.universeMessages.set(key, trimmed);
    if (key === this.universeSubject.value) this.messagesSubject.next(trimmed);
  }

  /**
   * Resolve lead images for the answer that just received its sources, then
   * patch them onto that specific message (by id — the "last" message may have
   * moved by the time the async lookup returns). Best-effort; failures are
   * silently ignored so the answer is never blocked on image fetching.
   */
  private resolveImages(sources: string[], universe: string | null): void {
    const key    = this.activeStreamingUniverse;
    const target = (this.universeMessages.get(key) || []).slice(-1)[0];
    if (!target) return;
    const id = target.id;
    this.wikiImages.resolve(sources, universe).subscribe(images => {
      if (images.length) this.updateMessageById(key, id, { images });
    });
  }

  private updateMessageById(key: string, id: string, update: Partial<Message>): void {
    const current = [...(this.universeMessages.get(key) || [])];
    const idx     = current.findIndex(m => m.id === id);
    if (idx < 0) return;
    current[idx] = { ...current[idx], ...update };
    this.universeMessages.set(key, current);
    if (key === this.universeSubject.value) this.messagesSubject.next(current);
  }

  clearMessages(): void {
    const key = this.getKey();
    this.universeMessages.delete(key);
    this.messagesSubject.next([]);
    this.errorSubject.next('');
  }

  clearAllMessages(): void {
    this.universeMessages.clear();
    this.messagesSubject.next([]);
    this.errorSubject.next('');
  }

  // ── Send message ──────────────────────────────────────────────────────────

  async sendMessage(question: string): Promise<void> {
    if (!question.trim()) return;
    this.addRecent(question.trim());
    this.activeStreamingUniverse = this.getKey();
    this.errorSubject.next('');
    this.loadingSubject.next(true);

    const universe = this.persona.hasUniverses ? this.universeSubject.value : null;

    this.addMessage({ id: this.genId(), role: 'user',      content: question, sources: [], timestamp: new Date(), universe });
    this.addMessage({ id: this.genId(), role: 'assistant', content: '',        sources: [], timestamp: new Date(), streaming: true, universe });

    try {
      await this._chatRequest(question, universe);
    } catch (err: any) {
      const msg = err?.message || 'Something went wrong';
      this.updateLastMessage({ content: `Error: ${msg}`, streaming: false });
      this.errorSubject.next(msg);
    } finally {
      this.loadingSubject.next(false);
    }
  }

  async sendAgentMessage(question: string): Promise<void> {
    if (!question.trim()) return;
    this.addRecent(question.trim());
    this.activeStreamingUniverse = this.getKey();
    this.errorSubject.next('');
    this.loadingSubject.next(true);

    const universe = this.persona.hasUniverses ? this.universeSubject.value : null;

    this.addMessage({ id: this.genId(), role: 'user',      content: question, sources: [], timestamp: new Date(), universe });
    this.addMessage({ id: this.genId(), role: 'assistant', content: '',        sources: [], timestamp: new Date(), streaming: true, agentMode: true, agentSteps: [], universe });

    try {
      await this._agentRequest(question, universe);
    } catch (err: any) {
      const msg = err?.message || 'Something went wrong';
      this.updateLastMessage({ content: `Agent error: ${msg}`, streaming: false });
      this.errorSubject.next(msg);
    } finally {
      this.loadingSubject.next(false);
    }
  }

  // ── Socket requests ───────────────────────────────────────────────────────

  private _chatRequest(question: string, universe: string | null): Promise<void> {
    return new Promise((resolve, reject) => {
      if (!this.socket.connected) { reject(new Error('Not connected — tap to retry')); return; }
      const timeout = setTimeout(() => { cleanup(); reject(new Error('Request timeout')); }, 120_000);
      const onToken   = ({ token }: any) => {
        const msgs = this.universeMessages.get(this.activeStreamingUniverse) || [];
        this.updateLastMessage({ content: (msgs[msgs.length - 1]?.content || '') + token });
      };
      const onSources = ({ sources }: any) => { this.updateLastMessage({ sources }); this.resolveImages(sources, universe); };
      const onDone    = () => { clearTimeout(timeout); cleanup(); this.updateLastMessage({ streaming: false }); resolve(); };
      const onError   = ({ message }: any) => { clearTimeout(timeout); cleanup(); reject(new Error(message)); };
      const cleanup   = () => {
        this.socket.off('token', onToken); this.socket.off('sources', onSources);
        this.socket.off('done',  onDone);  this.socket.off('stream_error', onError);
      };
      this.socket.on('token', onToken); this.socket.on('sources', onSources);
      this.socket.on('done',  onDone);  this.socket.on('stream_error', onError);
      this.socket.emit('chat', universe ? { question, universe } : { question });
    });
  }

  private _agentRequest(question: string, universe: string | null): Promise<void> {
    return new Promise((resolve, reject) => {
      if (!this.socket.connected) { reject(new Error('Not connected — tap to retry')); return; }
      const timeout = setTimeout(() => { cleanup(); reject(new Error('Request timeout')); }, 600_000);
      const onStep = (step: AgentStep) => {
        const msgs = this.universeMessages.get(this.activeStreamingUniverse) || [];
        const last = msgs[msgs.length - 1];
        if (!last) return;
        this.updateLastMessage({
          agentSteps: [...(last.agentSteps || []), step],
          content   : step.type === 'final_answer' ? (step.content || '') : last.content,
        });
      };
      const onSources = ({ sources }: any) => { this.updateLastMessage({ sources }); this.resolveImages(sources, universe); };
      const onDone    = () => { clearTimeout(timeout); cleanup(); this.updateLastMessage({ streaming: false }); resolve(); };
      const onError   = ({ message }: any) => { clearTimeout(timeout); cleanup(); reject(new Error(message)); };
      const cleanup   = () => {
        this.socket.off('step', onStep);  this.socket.off('sources', onSources);
        this.socket.off('done', onDone);  this.socket.off('stream_error', onError);
      };
      this.socket.on('step', onStep);  this.socket.on('sources', onSources);
      this.socket.on('done', onDone);  this.socket.on('stream_error', onError);
      this.socket.emit('agent', universe ? { question, universe } : { question });
    });
  }

  // ── Bookmarks / Recent ────────────────────────────────────────────────────

  toggleBookmark(msg: Message): void {
    const current = this.bookmarksSubject.value;
    const idx     = current.findIndex(b => b.id === msg.id);
    const updated = idx >= 0
      ? current.filter((_, i) => i !== idx)
      : [...current, { id: msg.id, content: msg.content, sources: msg.sources, universe: this.universeSubject.value, timestamp: new Date().toISOString() }];
    this.bookmarksSubject.next(updated);
    localStorage.setItem('bookmarks', JSON.stringify(updated));
  }

  isBookmarked(id: string): boolean { return this.bookmarksSubject.value.some(b => b.id === id); }

  removeBookmark(id: string): void {
    const updated = this.bookmarksSubject.value.filter(b => b.id !== id);
    this.bookmarksSubject.next(updated);
    localStorage.setItem('bookmarks', JSON.stringify(updated));
  }

  addRecent(q: string): void {
    const updated = [q, ...this.recentSubject.value.filter(r => r !== q)].slice(0, 10);
    this.recentSubject.next(updated);
    localStorage.setItem('recentQuestions', JSON.stringify(updated));
  }

  // ── HTTP endpoints ────────────────────────────────────────────────────────

  health(): Observable<any> {
    return this.http.get<any>(`${this.apiUrl}/health`, { headers: this.getHeaders() });
  }

  stats(): Observable<any> {
    return this.http.get<any>(`${this.apiUrl}/health/stats`, { headers: this.getHeaders() });
  }

  clearSession(): Observable<any> {
    const universe = this.persona.hasUniverses ? this.universeSubject.value : null;
    const params   = universe ? `?universe=${encodeURIComponent(universe)}` : '';
    return this.http.delete(`${this.apiUrl}/chat/session${params}`, { headers: this.getHeaders() });
  }

  getDeviceId(): string { return this.deviceId; }
}
