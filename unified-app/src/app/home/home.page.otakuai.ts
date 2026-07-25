import { Component, OnInit, OnDestroy, ViewChild, ElementRef, AfterViewInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { Subscription } from 'rxjs';
import {
  ToastController, AlertController,
  IonHeader, IonToolbar, IonTitle, IonButtons, IonButton, IonIcon,
  IonContent, IonFooter, IonTextarea,
} from '@ionic/angular/standalone';
// The app bootstraps via AppModule with classic IonicModule.forRoot(), so these
// controllers must come from @ionic/angular (the standalone tokens are not
// provided in this NgModule injector — importing them there throws NG0201).
import { ModalController, ActionSheetController } from '@ionic/angular';
import { addIcons } from 'ionicons';
import {
  personCircleOutline, flash, flashOutline, trashOutline, gridOutline,
  chevronUpOutline, chevronDownOutline, bulbOutline, searchOutline,
  checkmarkCircleOutline, hourglassOutline, documentTextOutline,
  star, starOutline, copyOutline, arrowDownCircleOutline, timeOutline,
  send, alertCircleOutline, bookmark, bookmarkOutline, ellipsisHorizontalOutline,
} from 'ionicons/icons';
import { Clipboard } from '@capacitor/clipboard';
import { Haptics, ImpactStyle } from '@capacitor/haptics';
import { ChatService, Message } from '../services/chat.service';
import { AuthService } from '../services/auth.service';
import { ThemeService } from '../services/theme.service';
import { BookmarksPage } from '../bookmarks/bookmarks.page';
import { MarkdownPipe } from '../pipes/markdown.pipe';
import { environment } from '../../environments/environment';

@Component({
  selector   : 'app-home',
  templateUrl: 'home.page.otakuai.html',
  styleUrls  : ['home.page.otakuai.scss'],
  standalone : true,
  imports    : [
    CommonModule, FormsModule,
    IonHeader, IonToolbar, IonTitle, IonButtons, IonButton, IonIcon,
    IonContent, IonFooter, IonTextarea,
    MarkdownPipe,
  ],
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
  sourcesHidden  = false;
  expandedSteps  = new Set<string>();
  selectedUniverse = this.persona.defaultUniverse || 'all';

  private subs: Subscription[] = [];

  constructor(
    public  chatService : ChatService,
    public  authService : AuthService,
    public  themeService: ThemeService,
    private toast       : ToastController,
    private alertCtrl   : AlertController,
    private modalCtrl   : ModalController,
    private actionSheet : ActionSheetController,
    private router      : Router,
  ) {
    addIcons({
      personCircleOutline, flash, flashOutline, trashOutline, gridOutline,
      chevronUpOutline, chevronDownOutline, bulbOutline, searchOutline,
      checkmarkCircleOutline, hourglassOutline, documentTextOutline,
      star, starOutline, copyOutline, arrowDownCircleOutline, timeOutline,
      send, alertCircleOutline, bookmark, bookmarkOutline, ellipsisHorizontalOutline,
    });
  }

  ngOnInit() {
    this.themeService.init();
    this.subs.push(
      this.chatService.messages$.subscribe(msgs => {
        this.messages = msgs;
        if (!msgs.length && this.chatService.historyLoaded) {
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
    this.chatService.stats().subscribe({
      next : d  => { this.chunkCount = d.chunks || d.rag?.total_chunks || 0; this.serverOffline = false; },
      error: err => { this.serverOffline = err.status === 0 || err.status >= 500; },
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
    this.showToast(this.agentMode ? 'AGENT MODE — multi-step reasoning' : 'AGENT MODE OFF');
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

  async openBookmarks() {
    const modal = await this.modalCtrl.create({ component: BookmarksPage });
    await modal.present();
  }

  // ── Sources visibility ─────────────────────────────────────────────────────

  async presentSourcesMenu() {
    const sheet = await this.actionSheet.create({
      buttons: [
        {
          text   : this.sourcesHidden ? 'Show Sources' : 'Hide Sources',
          handler: () => { this.sourcesHidden = !this.sourcesHidden; },
        },
        { text: 'Cancel', role: 'cancel' },
      ],
    });
    await sheet.present();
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

  openLink(url: string) {
    if (url) window.open(url, '_blank');
  }

  onImageError(e: Event) {
    // Hide the card (not remove) — Angular owns the node and would re-render it.
    const card = (e.target as HTMLImageElement)?.closest('.character-card') as HTMLElement | null;
    if (card) card.style.display = 'none';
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

// ── Static chips (unused in OtakuAI since universes have their own chips) ──

const CHIPS: string[] = [];
const AGENT_CHIPS: string[] = [];
