import { Injectable } from '@angular/core';
import { HttpClient, HttpHeaders } from '@angular/common/http';
import { Observable, BehaviorSubject } from 'rxjs';
import { environment } from '../../environments/environment';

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

// ── Service ───────────────────────────────────────────────────────────────────

@Injectable({ providedIn: 'root' })
export class ChatService {
    private apiUrl    = environment.apiUrl;
    private sessionId = '';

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

    // ── Time-rotating API key (HMAC-SHA256 of secret + current hour) ──────────
    private currentApiKey = '';
    private keyTimer: any;

    constructor(private http: HttpClient) {
        this.refreshApiKey();
        this.loadSession();
        this.loadPersisted();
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

        // Schedule next refresh at the top of the next hour
        const msUntilNextHour = 3_600_000 - (Date.now() % 3_600_000);
        clearTimeout(this.keyTimer);
        this.keyTimer = setTimeout(() => this.refreshApiKey(), msUntilNextHour);
    }

    // ── Session management ────────────────────────────────────────────────────

    private async loadSession() {
        this.sessionId = localStorage.getItem('sessionId') || '';
        const saved = localStorage.getItem('selectedUniverse') as Universe;
        if (saved) this.universeSubject.next(saved);
        if (this.sessionId) {
            await this.restoreHistory();
        }
        this.historyLoadedSubject.next(true);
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
                this.messagesSubject.next(data.messages.map((m: any) => ({
                    ...m, timestamp: new Date(m.timestamp)
                })));
            } else {
                localStorage.removeItem('sessionId');
                this.sessionId = '';
            }
        } catch {
            // Server unreachable — fresh start
        }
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
    }

    toggleAgentMode() {
        this.agentModeSubject.next(!this.agentModeSubject.value);
    }

    // ── Message helpers ───────────────────────────────────────────────────────

    private generateId(): string {
        return Math.random().toString(36).substring(2, 9);
    }

    private readonly MAX_MESSAGES = 50;

    private addMessage(message: Message) {
        const current = this.messagesSubject.value;
        const next    = [...current, message];
        this.messagesSubject.next(next.length > this.MAX_MESSAGES ? next.slice(-this.MAX_MESSAGES) : next);
    }

    private updateLastMessage(update: Partial<Message>) {
        const current = this.messagesSubject.value;
        const updated = [...current];
        const lastIdx = updated.length - 1;
        if (lastIdx >= 0) updated[lastIdx] = { ...updated[lastIdx], ...update };
        this.messagesSubject.next(updated);
    }

    // ── Send message ──────────────────────────────────────────────────────────

    async sendMessage(question: string): Promise<void> {
        if (!question.trim()) return;
        this.addRecent(question.trim());

        this.errorSubject.next('');
        this.loadingSubject.next(true);

        this.addMessage({
            id: this.generateId(), role: 'user',
            content: question, sources: [], timestamp: new Date()
        });
        this.addMessage({
            id: this.generateId(), role: 'assistant',
            content: '', sources: [], timestamp: new Date(), streaming: true
        });

        try {
            await this.streamResponse(question);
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

        this.errorSubject.next('');
        this.loadingSubject.next(true);

        this.addMessage({
            id: this.generateId(), role: 'user',
            content: question, sources: [], timestamp: new Date()
        });
        this.addMessage({
            id: this.generateId(), role: 'assistant',
            content: '', sources: [], timestamp: new Date(),
            streaming: true, agentMode: true, agentSteps: []
        });

        try {
            await this.agentStreamResponse(question);
        } catch (err: any) {
            const msg = err.message || 'Agent request failed';
            this.updateLastMessage({ content: `Agent error: ${msg}`, streaming: false });
            this.errorSubject.next(msg);
        } finally {
            this.loadingSubject.next(false);
        }
    }

    // ── Stream chat response ──────────────────────────────────────────────────

    private streamResponse(question: string): Promise<void> {
        const universe = this.universeSubject.value;
        return new Promise((resolve, reject) => {
            fetch(`${this.apiUrl}/chat/stream`, {
                method : 'POST',
                headers: {
                    'Content-Type'              : 'application/json',
                    'ngrok-skip-browser-warning': 'true',
                    'x-api-key'                 : this.currentApiKey,
                    ...(this.sessionId ? { 'x-session-id': this.sessionId } : {})
                },
                body: JSON.stringify({ question, universe })
            })
            .then(response => {
                const sid = response.headers.get('x-session-id');
                if (sid) this.saveSession(sid);
                if (!response.ok) throw new Error(`HTTP ${response.status}`);

                const reader  = response.body!.getReader();
                const decoder = new TextDecoder();
                let buffer  = '';
                let sources : string[] = [];
                let content = '';

                const read = (): Promise<void> =>
                    reader.read().then(({ done, value }) => {
                        if (done) { resolve(); return; }

                        buffer += decoder.decode(value, { stream: true });
                        const lines = buffer.split('\n');
                        buffer = lines.pop() || '';

                        for (const line of lines) {
                            if (!line.startsWith('data: ')) continue;
                            try {
                                const data: StreamChunk = JSON.parse(line.slice(6));
                                if (data.type === 'sources' && data.sources) sources = data.sources;
                                if (data.type === 'token' && data.token) {
                                    content += data.token;
                                    this.updateLastMessage({ content, sources, streaming: true });
                                }
                                if (data.type === 'done') {
                                    this.updateLastMessage({ content, sources, streaming: false });
                                    resolve(); return;
                                }
                                if (data.type === 'error') {
                                    reject(new Error(data.message || 'Stream error')); return;
                                }
                            } catch { }
                        }
                        return read();
                    });

                return read();
            })
            .catch(reject);
        });
    }

    // ── Stream agent response ─────────────────────────────────────────────────

    private agentStreamResponse(question: string): Promise<void> {
        const universe = this.universeSubject.value;
        return new Promise((resolve, reject) => {
            fetch(`${this.apiUrl}/chat/agent/stream`, {
                method : 'POST',
                headers: {
                    'Content-Type'              : 'application/json',
                    'ngrok-skip-browser-warning': 'true',
                    'x-api-key'                 : this.currentApiKey,
                    ...(this.sessionId ? { 'x-session-id': this.sessionId } : {})
                },
                body: JSON.stringify({ question, universe })
            })
            .then(response => {
                if (!response.ok) throw new Error(`HTTP ${response.status}`);

                const reader  = response.body!.getReader();
                const decoder = new TextDecoder();
                let buffer = '';
                let steps: AgentStep[] = [];
                let answerContent = '';

                const read = (): Promise<void> =>
                    reader.read().then(({ done, value }) => {
                        if (done) { resolve(); return; }

                        buffer += decoder.decode(value, { stream: true });
                        const lines = buffer.split('\n');
                        buffer = lines.pop() || '';

                        for (const line of lines) {
                            if (!line.startsWith('data: ')) continue;
                            try {
                                const step: AgentStep = JSON.parse(line.slice(6));

                                if ((step as any).type === 'answer_token') {
                                    answerContent += (step as any).token || '';
                                    this.updateLastMessage({ content: answerContent, streaming: true });
                                    continue;
                                }

                                if (step.type === 'status') {
                                    steps.push(step);
                                    this.updateLastMessage({ agentSteps: [...steps], streaming: true });
                                    continue;
                                }

                                if (step.type === 'final_answer') {
                                    steps.push(step);
                                    this.updateLastMessage({
                                        content: answerContent || step.content || '',
                                        sources: step.sources || [],
                                        streaming: false,
                                        agentSteps: [...steps]
                                    });
                                    resolve(); return;
                                }

                                if (step.type === 'error') {
                                    this.updateLastMessage({
                                        content: step.content || 'Agent error',
                                        streaming: false,
                                        agentSteps: [...steps]
                                    });
                                    resolve(); return;
                                }

                                steps.push(step);
                                this.updateLastMessage({ agentSteps: [...steps], streaming: true });

                            } catch { }
                        }
                        return read();
                    });

                return read();
            })
            .catch(reject);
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

    clearMessages() {
        this.messagesSubject.next([]);
        this.errorSubject.next('');
    }

    getSessionId(): string { return this.sessionId; }
}
