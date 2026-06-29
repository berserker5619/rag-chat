import { Injectable } from '@angular/core';
import { HttpClient, HttpHeaders } from '@angular/common/http';
import { Observable, BehaviorSubject } from 'rxjs';
import { distinctUntilChanged, map } from 'rxjs/operators';
import { io, Socket } from 'socket.io-client';
import { environment } from '../../environments/environment';
import { AuthService } from './auth.service';

// ── Interfaces ────────────────────────────────────────────────────────────────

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
    timestamp  : Date;
    streaming  ?: boolean;
    cached     ?: boolean;
    agentMode  ?: boolean;
    agentSteps ?: AgentStep[];
    universe   ?: Universe;
}

export interface ChatResponse {
    requestId: string;
    answer   : string;
    sources  : string[];
    cached   : boolean;
    timestamp: string;
}

export interface StreamChunk {
    type    : 'sources' | 'token' | 'done' | 'error';
    token   ?: string;
    sources ?: string[];
    message ?: string;
}

export interface StatsResponse {
    rag      : any;
    cache    : any;
    session  : any;
    timestamp: string;
}

export type Universe = 'all' | 'onepiece' | 'naruto' | 'bleach' | 'aot' | 'tokyoghoul' | 'deathnote';

export interface Bookmark {
    id       : string;
    content  : string;
    sources  : string[];
    universe : Universe;
    timestamp: string;
}

const WELCOME_CONTENT = '👋 Welcome to OtakuAI!\n\nI know One Piece, Naruto, Bleach, Attack on Titan, Tokyo Ghoul, and Death Note.\n\nPick a universe tab to focus, or keep All for cross-anime questions.\n\nTip: Tap ⚡ Agent Mode for deep cross-universe comparisons — the AI reasons step by step across all wikis.';

// ── Service ───────────────────────────────────────────────────────────────────

@Injectable({ providedIn: 'root' })
export class ChatService {
    private apiUrl    = environment.apiUrl;
    private sessionId = '';

    // ── Per-universe message storage ───────────────────────────────────────────
    private universeMessages = new Map<Universe, Message[]>();
    private activeStreamingUniverse: Universe = 'all';

    // ── State ─────────────────────────────────────────────────────────────────
    private messagesSubject      = new BehaviorSubject<Message[]>([]);
    private loadingSubject       = new BehaviorSubject<boolean>(false);
    private errorSubject         = new BehaviorSubject<string>('');
    private agentModeSubject     = new BehaviorSubject<boolean>(false);
    private universeSubject      = new BehaviorSubject<Universe>('all');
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
    get currentUniverse(): Universe { return this.universeSubject.value; }

    // ── Time-rotating API key ──────────────────────────────────────────────────
    private currentApiKey = '';
    private keyTimer: any;

    // ── Socket ────────────────────────────────────────────────────────────────
    private socket!: Socket;

    constructor(private http: HttpClient, private authService: AuthService) {
        this.refreshApiKey().then(() => this.initSocket());
        this.loadSession();
        this.loadPersisted();

        // React to auth state changes (login, logout, or app start with existing session)
        this.authService.user$.pipe(
            map(u => u?.id ?? null),
            distinctUntilChanged()
        ).subscribe(userId => {
            if (userId) {
                // Logged in (or app started with saved session):
                // Link the SQLite chat session to the MongoDB user via HTTP (reliable on Android),
                // then pull down the full history.
                this.linkSession();
                this.restoreMongoHistory();
            } else if (this.historyLoadedSubject.value) {
                // Transitioned from logged-in to logged-out — clear chat and start fresh
                this.clearAllMessages();
                this.sessionId = '';
                localStorage.removeItem('sessionId');
                this.reconnectSocket();
                this.historyLoadedSubject.next(false);
                setTimeout(() => this.historyLoadedSubject.next(true), 50);
            }
        });
    }

    private initSocket(): void {
        this.socket = io(this.apiUrl, {
            auth: (cb: Function) => cb({
                apiKey   : this.currentApiKey,
                sessionId: this.sessionId,
            }),
            extraHeaders        : { 'ngrok-skip-browser-warning': 'true' },
            transports          : ['websocket'],
            withCredentials     : true,
            reconnection        : true,
            reconnectionDelay   : 1000,
            reconnectionAttempts: Infinity,
        });

        this.socket.on('connect', () => {
            console.log('[Socket] Connected:', this.socket.id);
        });

        this.socket.on('session', ({ sessionId }: { sessionId: string }) => {
            if (sessionId && sessionId !== this.sessionId) this.saveSession(sessionId);
        });

        this.socket.on('connect_error', (err: Error) => {
            console.error('[Socket] Connection error:', err.message);
        });

        document.addEventListener('visibilitychange', () => {
            if (!document.hidden && !this.socket.connected) this.socket.connect();
        });
        document.addEventListener('resume', () => {
            if (!this.socket.connected) this.socket.connect();
        });
    }

    private reconnectSocket(): void {
        if (!this.socket) return;
        this.socket.disconnect();
        this.socket.connect();
    }

    private linkSession(): void {
        if (!this.sessionId) return;
        // HTTP is reliable on Capacitor Android (CapacitorCookies patches it).
        // This links the SQLite chat session to the logged-in MongoDB user so
        // every subsequent message is persisted to MongoDB.
        this.http.post(
            `${this.apiUrl}/auth/link-session`,
            {},
            { headers: this.getHeaders(), withCredentials: true }
        ).subscribe({ error: () => {} });
    }

    private async refreshApiKey(): Promise<void> {
        const secret  = environment.apiSecret;
        const hour    = Math.floor(Date.now() / 3_600_000);
        const encoder = new TextEncoder();
        const key     = await crypto.subtle.importKey(
            'raw', encoder.encode(secret),
            { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']
        );
        const sig = await crypto.subtle.sign('HMAC', key, encoder.encode(String(hour)));
        this.currentApiKey = Array.from(new Uint8Array(sig))
            .map(b => b.toString(16).padStart(2, '0'))
            .join('')
            .slice(0, 32);

        const msUntilNextHour = 3_600_000 - (Date.now() % 3_600_000);
        clearTimeout(this.keyTimer);
        this.keyTimer = setTimeout(() => this.refreshApiKey(), msUntilNextHour);
    }

    // ── Session management ────────────────────────────────────────────────────

    private async loadSession() {
        this.sessionId = localStorage.getItem('sessionId') || '';
        const saved = localStorage.getItem('selectedUniverse') as Universe;
        if (saved) this.universeSubject.next(saved);
        // For logged-in users MongoDB is the source of truth — skip SQLite restore
        if (this.sessionId && !this.authService.isLoggedIn) {
            await this.restoreHistory();
        }
        if (!this.authService.isLoggedIn) {
            this.historyLoadedSubject.next(true);
        }
    }

    private loadPersisted() {
        try {
            const b = JSON.parse(localStorage.getItem('bookmarks') || '[]');
            this.bookmarksSubject.next(b);
        } catch { }
        try {
            const r = JSON.parse(localStorage.getItem('recentQuestions') || '[]');
            this.recentSubject.next(r);
        } catch { }
    }

    toggleBookmark(msg: Message) {
        const current = this.bookmarksSubject.value;
        const idx     = current.findIndex(b => b.id === msg.id);
        const updated = idx >= 0
            ? current.filter((_, i) => i !== idx)
            : [...current, {
                id       : msg.id,
                content  : msg.content,
                sources  : msg.sources,
                universe : this.universeSubject.value,
                timestamp: new Date().toISOString(),
              }];
        this.bookmarksSubject.next(updated);
        localStorage.setItem('bookmarks', JSON.stringify(updated));
    }

    removeBookmark(id: string) {
        const updated = this.bookmarksSubject.value.filter(b => b.id !== id);
        this.bookmarksSubject.next(updated);
        localStorage.setItem('bookmarks', JSON.stringify(updated));
    }

    isBookmarked(id: string): boolean {
        return this.bookmarksSubject.value.some(b => b.id === id);
    }

    addRecent(question: string) {
        const updated = [question, ...this.recentSubject.value.filter(q => q !== question)].slice(0, 10);
        this.recentSubject.next(updated);
        localStorage.setItem('recentQuestions', JSON.stringify(updated));
    }

    private async restoreHistory(): Promise<void> {
        try {
            const res = await fetch(`${this.apiUrl}/chat/session`, {
                headers: {
                    'ngrok-skip-browser-warning': 'true',
                    'x-api-key'                 : this.currentApiKey,
                    'x-session-id'              : this.sessionId,
                }
            });
            if (!res.ok) return;
            const data = await res.json();
            if (data.messages?.length > 0) {
                // SQLite messages have no universe — put them all in 'all'
                const msgs: Message[] = data.messages.map((m: any) => ({
                    ...m, timestamp: new Date(m.timestamp), universe: 'all' as Universe
                }));
                this.universeMessages.set('all', msgs);
                if (this.universeSubject.value === 'all') {
                    this.messagesSubject.next(msgs);
                }
            } else {
                localStorage.removeItem('sessionId');
                this.sessionId = '';
            }
        } catch {
            // Server unreachable — fresh start
        }
    }

    private restoreMongoHistory(): void {
        this.authService.loadHistory().subscribe({
            next: res => {
                if (res.history?.length) {
                    // Group messages by universe
                    const grouped = new Map<Universe, Message[]>();
                    for (const m of res.history) {
                        const universe = (m.universe || 'all') as Universe;
                        if (!grouped.has(universe)) grouped.set(universe, []);
                        grouped.get(universe)!.push({
                            id       : this.generateId(),
                            role     : m.role as 'user' | 'assistant',
                            content  : m.content,
                            sources  : [],
                            timestamp: new Date(m.timestamp),
                            universe,
                        });
                    }
                    this.universeMessages = grouped;
                    // Emit current universe's messages
                    const current = this.universeMessages.get(this.universeSubject.value) || [];
                    this.messagesSubject.next(current);
                }
                this.historyLoadedSubject.next(true);
            },
            error: () => { this.historyLoadedSubject.next(true); }
        });
    }

    private saveSession(sessionId: string) {
        this.sessionId = sessionId;
        localStorage.setItem('sessionId', sessionId);
    }

    private getHeaders(): HttpHeaders {
        const headers: any = {
            'Content-Type'               : 'application/json',
            'ngrok-skip-browser-warning' : 'true',
            'Access-Control-Allow-Origin': '*',
            'x-api-key'                  : this.currentApiKey,
        };
        if (this.sessionId) headers['x-session-id'] = this.sessionId;
        return new HttpHeaders(headers);
    }

    // ── Universe ──────────────────────────────────────────────────────────────

    setUniverse(universe: Universe) {
        this.universeSubject.next(universe);
        localStorage.setItem('selectedUniverse', universe);
        const msgs = this.universeMessages.get(universe) || [];
        this.messagesSubject.next(msgs);
    }

    toggleAgentMode() {
        this.agentModeSubject.next(!this.agentModeSubject.value);
    }

    // ── Message helpers ───────────────────────────────────────────────────────

    private generateId(): string {
        return Math.random().toString(36).substring(2, 9);
    }

    private readonly MAX_MESSAGES = 50;

    private getCurrentUniverseMessages(): Message[] {
        return this.universeMessages.get(this.universeSubject.value) || [];
    }

    private setCurrentUniverseMessages(msgs: Message[]) {
        const universe = this.universeSubject.value;
        const trimmed  = msgs.length > this.MAX_MESSAGES ? msgs.slice(-this.MAX_MESSAGES) : msgs;
        this.universeMessages.set(universe, trimmed);
        this.messagesSubject.next(trimmed);
    }

    private addMessage(message: Message) {
        const current = this.getCurrentUniverseMessages();
        this.setCurrentUniverseMessages([...current, message]);
    }

    private updateLastMessage(update: Partial<Message>) {
        // Always update in the universe that was active when streaming started
        const universe = this.activeStreamingUniverse;
        const current  = this.universeMessages.get(universe) || [];
        const updated  = [...current];
        const lastIdx  = updated.length - 1;
        if (lastIdx >= 0) updated[lastIdx] = { ...updated[lastIdx], ...update };
        const trimmed = updated.length > this.MAX_MESSAGES ? updated.slice(-this.MAX_MESSAGES) : updated;
        this.universeMessages.set(universe, trimmed);
        // Only emit if this is still the active universe
        if (universe === this.universeSubject.value) {
            this.messagesSubject.next(trimmed);
        }
    }

    addWelcomeMessage() {
        if (this.getCurrentUniverseMessages().length === 0) {
            this.addMessage({
                id       : 'welcome',
                role     : 'assistant',
                content  : WELCOME_CONTENT,
                sources  : [],
                timestamp: new Date(),
            });
        }
    }

    // ── Clear messages ────────────────────────────────────────────────────────

    clearMessages() {
        // Clear only current universe
        this.universeMessages.delete(this.universeSubject.value);
        this.messagesSubject.next([]);
        this.errorSubject.next('');
    }

    clearAllMessages() {
        this.universeMessages.clear();
        this.messagesSubject.next([]);
        this.errorSubject.next('');
    }

    // ── Send message ──────────────────────────────────────────────────────────

    async sendMessage(question: string): Promise<void> {
        if (!question.trim()) return;
        this.addRecent(question.trim());
        this.activeStreamingUniverse = this.universeSubject.value;

        this.errorSubject.next('');
        this.loadingSubject.next(true);

        this.addMessage({
            id: this.generateId(), role: 'user',
            content: question, sources: [], timestamp: new Date(),
            universe: this.activeStreamingUniverse,
        });
        this.addMessage({
            id: this.generateId(), role: 'assistant',
            content: '', sources: [], timestamp: new Date(), streaming: true,
            universe: this.activeStreamingUniverse,
        });

        try {
            await this.chatRequest(question);
        } catch (err: any) {
            const msg = err.message || 'Request failed';
            this.updateLastMessage({ content: `Error: ${msg}`, streaming: false });
            this.errorSubject.next(msg);
        } finally {
            this.loadingSubject.next(false);
        }
    }

    // ── Send agent message ────────────────────────────────────────────────────

    async sendAgentMessage(question: string): Promise<void> {
        if (!question.trim()) return;
        this.addRecent(question.trim());
        this.activeStreamingUniverse = this.universeSubject.value;

        this.errorSubject.next('');
        this.loadingSubject.next(true);

        this.addMessage({
            id: this.generateId(), role: 'user',
            content: question, sources: [], timestamp: new Date(),
            universe: this.activeStreamingUniverse,
        });
        this.addMessage({
            id: this.generateId(), role: 'assistant',
            content: '', sources: [], timestamp: new Date(),
            streaming: true, agentMode: true, agentSteps: [],
            universe: this.activeStreamingUniverse,
        });

        try {
            await this.agentRequest(question);
        } catch (err: any) {
            const msg = err.message || 'Agent request failed';
            this.updateLastMessage({ content: `Agent error: ${msg}`, streaming: false });
            this.errorSubject.next(msg);
        } finally {
            this.loadingSubject.next(false);
        }
    }

    // ── Socket chat request ────────────────────────────────────────────────────

    private chatRequest(question: string): Promise<void> {
        const universe = this.universeSubject.value;
        return new Promise((resolve, reject) => {
            const timeoutId = setTimeout(() => { cleanup(); reject(new Error('Request timeout')); }, 120_000);

            const onToken = ({ token }: { token: string }) => {
                const last = this.universeMessages.get(this.activeStreamingUniverse);
                if (last) this.updateLastMessage({ content: ((last[last.length - 1]?.content) || '') + token });
            };
            const onSources = ({ sources }: { sources: string[] }) => {
                this.updateLastMessage({ sources });
            };
            const onDone = () => {
                clearTimeout(timeoutId); cleanup();
                this.updateLastMessage({ streaming: false });
                resolve();
            };
            const onError = ({ message }: { message: string }) => {
                clearTimeout(timeoutId); cleanup();
                reject(new Error(message));
            };
            const cleanup = () => {
                this.socket.off('token', onToken);
                this.socket.off('sources', onSources);
                this.socket.off('done', onDone);
                this.socket.off('stream_error', onError);
            };

            this.socket.on('token', onToken);
            this.socket.on('sources', onSources);
            this.socket.on('done', onDone);
            this.socket.on('stream_error', onError);
            this.socket.emit('chat', { question, universe });
        });
    }

    // ── Socket agent request ──────────────────────────────────────────────────

    private agentRequest(question: string): Promise<void> {
        const universe = this.universeSubject.value;
        return new Promise((resolve, reject) => {
            const timeoutId = setTimeout(() => { cleanup(); reject(new Error('Request timeout')); }, 600_000);

            const onStep = (step: AgentStep) => {
                const msgs = this.universeMessages.get(this.activeStreamingUniverse) || [];
                const last = msgs[msgs.length - 1];
                if (!last) return;
                const steps   = [...(last.agentSteps || []), step];
                const content = step.type === 'final_answer' ? (step.content || '') : last.content;
                this.updateLastMessage({ agentSteps: steps, content });
            };
            const onSources = ({ sources }: { sources: string[] }) => {
                this.updateLastMessage({ sources });
            };
            const onDone = () => {
                clearTimeout(timeoutId); cleanup();
                this.updateLastMessage({ streaming: false });
                resolve();
            };
            const onError = ({ message }: { message: string }) => {
                clearTimeout(timeoutId); cleanup();
                reject(new Error(message));
            };
            const cleanup = () => {
                this.socket.off('step', onStep);
                this.socket.off('sources', onSources);
                this.socket.off('done', onDone);
                this.socket.off('stream_error', onError);
            };

            this.socket.on('step', onStep);
            this.socket.on('sources', onSources);
            this.socket.on('done', onDone);
            this.socket.on('stream_error', onError);
            this.socket.emit('agent', { question, universe });
        });
    }

    // ── Health / Stats / Session ──────────────────────────────────────────────

    health(): Observable<any> {
        return this.http.get<any>(`${this.apiUrl}/health`, { headers: this.getHeaders() });
    }

    stats(): Observable<StatsResponse> {
        return this.http.get<StatsResponse>(`${this.apiUrl}/health/stats`, { headers: this.getHeaders() });
    }

    clearSession(): Observable<any> {
        return this.http.delete(`${this.apiUrl}/chat/session`, { headers: this.getHeaders() });
    }

    getSessionId(): string { return this.sessionId; }
}
