import { Component, OnInit, OnDestroy, ViewChild, ElementRef, AfterViewInit } from '@angular/core';
import { Router } from '@angular/router';
import { Subscription } from 'rxjs';
import { ToastController, AlertController, IonTextarea } from '@ionic/angular';
import { Clipboard } from '@capacitor/clipboard';
import { Haptics, ImpactStyle } from '@capacitor/haptics';
import { ChatService, Message } from '../services/chat.service';
import { AuthService } from '../services/auth.service';
import { HttpClient } from '@angular/common/http';
import { environment } from '../../environments/environment';

@Component({
  selector   : 'app-home',
  templateUrl: 'home.page.html',
  styleUrls  : ['home.page.scss'],
  standalone : false,
})
export class HomePage implements OnInit, OnDestroy, AfterViewInit {
  @ViewChild('messageList') messageList!: ElementRef<HTMLDivElement>;
  @ViewChild('inputField')  inputField!: IonTextarea;

  readonly persona = environment.persona;

  messages      : Message[] = [];
  query          = '';
  loading        = false;
  agentMode      = false;
  serverOffline  = false;
  showScrollFab  = false;
  showRecent     = false;
  chipsOpen      = true;
  chunkCount     = 0;
  expandedSteps  = new Set<string>();
  selectedUniverse = this.persona.defaultUniverse || 'all';

  private subs: Subscription[] = [];

  constructor(
    public  chatService: ChatService,
    public  authService: AuthService,
    private toast      : ToastController,
    private alertCtrl  : AlertController,
    private router     : Router,
    private http       : HttpClient,
  ) {}

  ngOnInit() {
    this.subs.push(
      this.chatService.messages$.subscribe(msgs => {
        this.messages = msgs;
        if (!msgs.length && this.chatService['historyLoadedSubject']?.value) {
          this.chatService.addWelcomeMessage();
        }
        setTimeout(() => this.scrollToBottom(), 50);
      }),
      this.chatService.loading$.subscribe(l => this.loading = l),
      this.chatService.agentMode$.subscribe(a => this.agentMode = a),
      this.chatService.universe$.subscribe(u => this.selectedUniverse = u),
      this.chatService.historyLoaded$.subscribe(loaded => {
        if (loaded && !this.messages.length) this.chatService.addWelcomeMessage();
      }),
      this.chatService.error$.subscribe(e => {
        if (e) this.serverOffline = e.includes('Failed to fetch') || e.includes('NetworkError');
        else   this.serverOffline = false;
      }),
    );
    this.fetchStats();
  }

  ngAfterViewInit() { this.scrollToBottom(); }
  ngOnDestroy()     { this.subs.forEach(s => s.unsubscribe()); }

  // ── Stats ──────────────────────────────────────────────────────────────────

  private fetchStats() {
    this.http.get<any>(`${environment.apiUrl}/health/stats`, { withCredentials: true })
      .subscribe({
        next : d => { this.chunkCount = d.chunks || d.rag?.total_chunks || 0; this.serverOffline = false; },
        error: () => { this.serverOffline = true; },
      });
  }

  // ── Universe (OtakuAI only) ────────────────────────────────────────────────

  setUniverse(key: string) {
    this.chatService.setUniverse(key);
    this.chipsOpen = true;
  }

  get activeUniverse() {
    return this.persona.universes.find(u => u.key === this.selectedUniverse) || this.persona.universes[0];
  }

  // ── Chips ──────────────────────────────────────────────────────────────────

  get activeChips(): string[] {
    if (this.persona.hasUniverses && this.activeUniverse) {
      return this.agentMode ? this.activeUniverse.agentChips : this.activeUniverse.chips;
    }
    // darkarchive static chips
    return this.agentMode ? AGENT_CHIPS : CHIPS;
  }

  get recentQueries(): string[] { return this.chatService.recentQuestions; }

  // ── Input ──────────────────────────────────────────────────────────────────

  onKeyDown(e: KeyboardEvent) {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); this.send(); }
  }

  onBlur() { setTimeout(() => { this.showRecent = false; }, 200); }

  send() {
    const q = this.query.trim();
    if (!q || this.loading) return;
    try { Haptics.impact({ style: ImpactStyle.Light }); } catch { }
    if (this.agentMode) {
      this.chatService.sendAgentMessage(q);
    } else {
      this.chatService.sendMessage(q);
    }
    this.query     = '';
    this.showRecent = false;
    this.chipsOpen  = false;
    setTimeout(() => this.scrollToBottom(), 100);
  }

  askChip(chip: string) { this.query = chip; this.send(); }

  useRecent(r: string) { this.query = r; this.showRecent = false; this.inputField.setFocus(); }

  // ── Agent mode ─────────────────────────────────────────────────────────────

  toggleAgentMode() {
    this.chatService.toggleAgentMode();
    this.showToast(this.agentMode ? 'AGENT MODE OFF' : 'AGENT MODE — multi-step reasoning');
  }

  // ── Steps ──────────────────────────────────────────────────────────────────

  toggleSteps(id: string) {
    if (this.expandedSteps.has(id)) this.expandedSteps.delete(id);
    else this.expandedSteps.add(id);
  }

  countQueries(msg: Message): number {
    return (msg.agentSteps || []).filter(s => s.type === 'action').length;
  }

  // ── Bookmarks ──────────────────────────────────────────────────────────────

  toggleBookmark(msg: Message) {
    this.chatService.toggleBookmark(msg);
    this.showToast(this.chatService.isBookmarked(msg.id) ? 'BOOKMARKED' : 'REMOVED');
  }

  // ── Auth ───────────────────────────────────────────────────────────────────

  goToProfile() {
    if (this.authService.isLoggedIn) this.router.navigate(['/profile']);
    else                             this.router.navigate(['/login']);
  }

  // ── Utils ──────────────────────────────────────────────────────────────────

  async clearChat() {
    const alert = await this.alertCtrl.create({
      header : 'Clear Chat',
      message: 'Clear all messages?',
      buttons: [
        { text: 'Cancel', role: 'cancel' },
        { text: 'Clear', role: 'destructive', handler: () => {
          this.chatService.clearMessages();
          this.chatService.clearSession().subscribe();
          this.expandedSteps.clear();
          this.chipsOpen = true;
        }},
      ],
    });
    await alert.present();
  }

  async copy(text: string) {
    try { await Clipboard.write({ string: text }); this.showToast('COPIED'); } catch { }
  }

  trackById(_: number, m: Message) { return m.id; }

  formatTime(d: Date): string {
    return new Date(d).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  }

  onScroll(e: Event) {
    const el = this.messageList?.nativeElement;
    if (!el) return;
    this.showScrollFab = (el.scrollHeight - el.scrollTop - el.clientHeight) > 200;
  }

  scrollToBottom() {
    const el = this.messageList?.nativeElement;
    if (el) el.scrollTop = el.scrollHeight;
  }

  private async showToast(msg: string) {
    const t = await this.toast.create({ message: msg, duration: 1500, position: 'top', cssClass: 'app-toast' });
    await t.present();
  }
}

// ── Dark Archive static chips (used when persona.hasUniverses=false) ─────────

const CHIPS = [
  'Who was Ted Bundy and how did he evade capture for so long?',
  'What was the Rwandan genocide and how many people were killed?',
  'How does the Sinaloa Cartel operate and who founded it?',
  'What happened at Jonestown and why did 900 people die?',
  'Who was Josef Mengele and what experiments did he conduct?',
];

const AGENT_CHIPS = [
  'Compare Ted Bundy and Jeffrey Dahmer — who was more prolific and why?',
  'What are the most deadly terrorist organizations and their attack methodologies?',
  'Trace the rise and fall of Pablo Escobar and the Medellín Cartel',
  'Which genocides of the 20th century had the highest death tolls and what caused them?',
];
