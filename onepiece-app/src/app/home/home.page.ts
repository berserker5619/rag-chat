import { Component, OnInit, OnDestroy,
         ViewChild, ElementRef, AfterViewChecked } from '@angular/core';
import { CommonModule }  from '@angular/common';
import { FormsModule }   from '@angular/forms';
import { Router }        from '@angular/router';
import { Subscription }  from 'rxjs';
import {
  IonHeader, IonToolbar, IonTitle, IonButtons, IonButton, IonIcon,
  IonContent, IonFooter, IonTextarea,
  ToastController, AlertController, ActionSheetController, ModalController
} from '@ionic/angular/standalone';
import { addIcons }      from 'ionicons';
import {
  trashOutline, libraryOutline, copyOutline,
  send, hourglassOutline,
  flash, flashOutline,
  chevronDownOutline, chevronUpOutline,
  searchOutline, bulbOutline, checkmarkCircleOutline,
  arrowDownCircleOutline,
  starOutline, star,
  shareOutline, timeOutline,
  eyeOutline, eyeOffOutline,
  ellipsisHorizontalOutline,
  cloudOfflineOutline,
  personCircleOutline,
  chatbubbleEllipsesOutline,
} from 'ionicons/icons';
import { Haptics, ImpactStyle } from '@capacitor/haptics';
import { Share } from '@capacitor/share';
import { ChatService, Message, Universe, Bookmark } from '../services/chat.service';
import { AuthService } from '../services/auth.service';
import { MarkdownPipe } from './markdown.pipe';
import { BookmarksPage } from '../bookmarks/bookmarks.page';

interface UniverseOption {
  key        : Universe;
  label      : string;
  emoji      : string;
  chips      : string[];
  agentChips : string[];
}

@Component({
  selector   : 'app-home',
  templateUrl: 'home.page.html',
  styleUrls  : ['home.page.scss'],
  standalone : true,
  imports    : [
    CommonModule, FormsModule,
    IonHeader, IonToolbar, IonTitle, IonButtons, IonButton, IonIcon,
    IonContent, IonFooter, IonTextarea,
    MarkdownPipe,
  ]
})
export class HomePage implements OnInit, OnDestroy, AfterViewChecked {

  @ViewChild('messageList') messageList!: ElementRef;
  @ViewChild('inputField')  inputField!: ElementRef;

  messages         : Message[]  = [];
  loading          : boolean    = false;
  question         : string     = '';
  showSources      : boolean    = true;
  agentMode        : boolean    = false;
  selectedUniverse : Universe   = 'all';
  showScrollFab    : boolean    = false;
  bookmarkedIds    : Set<string> = new Set();
  serverOffline    : boolean    = false;
  tipsExpanded     : boolean    = true;

  readonly maxLength = 500;
  get charCount(): number { return this.question.length; }
  get showCounter(): boolean { return this.charCount > 400; }
  get charsLeft(): number { return this.maxLength - this.charCount; }

  readonly universeOptions: UniverseOption[] = [
    {
      key: 'all', label: 'All', emoji: '🌐',
      chips: [
        'If L, Urahara, and Shikamaru teamed up, could they outsmart Light Yagami?',
        'Which is more terrifying: the Rumbling, Kyoka Suigetsu, or the Death Note?',
        'Whitebeard, the Soul King, the One-Eyed Owl — whose death changed the world most?',
      ],
      agentChips: [
        'Compare power systems across Naruto, Bleach, and One Piece — which is most versatile?',
        'Which anime death had the biggest ripple effect: Whitebeard, Jiraiya, or Erwin Smith?',
        'Build a 5-member squad from different universes that could defeat any threat — justify each pick',
      ],
    },
    {
      key: 'onepiece', label: 'One Piece', emoji: '🏴‍☠️',
      chips: ['Who is Rocks D. Xebec?', 'What is the Will of D?', 'Compare Zoro and Sanji'],
      agentChips: [
        'Trace all evidence about Imu\'s identity and true power',
        'What really happened during the Void Century — piece together all clues',
        'Who will be the final villain of One Piece and why?',
      ],
    },
    {
      key: 'naruto', label: 'Naruto', emoji: '🍥',
      chips: ['Who is Madara Uchiha?', 'Explain the Tailed Beasts', 'What is the Akatsuki?'],
      agentChips: [
        'Analyze Itachi\'s full plan — from the massacre to his death — step by step',
        'How did Obito\'s survival change the entire trajectory of the ninja world?',
        'Which hidden village has the strongest shinobi overall — back it up with evidence',
      ],
    },
    {
      key: 'bleach', label: 'Bleach', emoji: '⚔️',
      chips: ['What is Bankai?', 'Who are the Espada?', 'Explain Hollowfication'],
      agentChips: [
        'How did Aizen\'s plan evolve across 1000 years of preparation?',
        'Who is the strongest character in Bleach — support with evidence from the manga',
        'Explain the Soul King\'s role and why the consequences of his death are so severe',
      ],
    },
    {
      key: 'aot', label: 'AOT', emoji: '👹',
      chips: ['Who is the Attack Titan?', 'Explain the Rumbling', 'What are the Nine Titans?'],
      agentChips: [
        'Trace the full history of the Titans from Ymir Fritz to the Rumbling',
        'Was Eren\'s Rumbling plan the only way? Analyze every alternative',
        'Explain the full time loop and its implications on Eren\'s free will',
      ],
    },
    {
      key: 'tokyoghoul', label: 'Tokyo Ghoul', emoji: '👁️',
      chips: ['What is a Kagune?', 'Who is Ken Kaneki?', 'Explain the CCG vs Ghouls'],
      agentChips: [
        'Analyze Kaneki\'s transformation from human to One-Eyed King across all arcs',
        'How did the CCG-Ghoul conflict escalate from :re to the Dragon arc?',
        'Who is the strongest ghoul — compare their kagune types and feats',
      ],
    },
    {
      key: 'deathnote', label: 'Death Note', emoji: '📓',
      chips: ['How does the Death Note work?', 'Who is L?', 'Explain the Shinigami rules'],
      agentChips: [
        'Trace every mistake Light Yagami made that ultimately led to his downfall',
        'Could L have won if he never revealed himself? Analyze the strategic options',
        'Compare the raw intelligence of Light, L, and Near — who truly was the best?',
      ],
    },
  ];

  get activeUniverse(): UniverseOption {
    return this.universeOptions.find(u => u.key === this.selectedUniverse)!;
  }

  get activeChips(): string[] {
    const u = this.activeUniverse;
    return this.agentMode ? u.agentChips : u.chips;
  }

  get isWelcomeOnly(): boolean {
    return this.messages.length === 1 && this.messages[0].id === 'welcome';
  }

  get hasRealMessages(): boolean {
    return this.messages.some(m => m.id !== 'welcome');
  }

  toggleTips() {
    this.tipsExpanded = !this.tipsExpanded;
    Haptics.impact({ style: ImpactStyle.Light }).catch(() => {});
  }

  private subs         : Subscription[] = [];
  private shouldScroll : boolean        = false;
  private expandedSteps: Set<string>    = new Set();
  private historyLoaded: boolean        = false;

  constructor(
    public  chatService      : ChatService,
    private authService      : AuthService,
    private router           : Router,
    private toastCtrl        : ToastController,
    private alertCtrl        : AlertController,
    private actionSheetCtrl  : ActionSheetController,
    private modalCtrl        : ModalController,
  ) {
    addIcons({
      trashOutline, libraryOutline, copyOutline,
      send, hourglassOutline,
      flash, flashOutline,
      chevronDownOutline, chevronUpOutline,
      searchOutline, bulbOutline, checkmarkCircleOutline,
      arrowDownCircleOutline,
      starOutline, star,
      shareOutline, timeOutline,
      eyeOutline, eyeOffOutline,
      ellipsisHorizontalOutline,
      cloudOfflineOutline,
      personCircleOutline,
      chatbubbleEllipsesOutline,
    });
  }

  ngOnInit() {
    this.subs.push(
      this.chatService.messages$.subscribe(msgs => {
        this.messages     = msgs;
        this.shouldScroll = true;
        if (msgs.length === 0 && this.historyLoaded) this.showWelcome();
        // Auto-collapse tips once a real conversation starts
        if (msgs.some(m => m.id !== 'welcome')) this.tipsExpanded = false;
      }),
      this.chatService.loading$.subscribe(l => this.loading = l),
      this.chatService.agentMode$.subscribe(a => this.agentMode = a),
      this.chatService.universe$.subscribe(u => this.selectedUniverse = u),
      this.chatService.error$.subscribe(e => {
        if (e) {
          this.serverOffline = e.includes('Failed to fetch') || e.includes('NetworkError') || e.includes('ERR_');
          this.showToast(e, 'danger');
        } else {
          this.serverOffline = false;
        }
      }),
      this.chatService.historyLoaded$.subscribe(loaded => {
        this.historyLoaded = loaded;
        if (loaded && this.messages.length === 0) this.showWelcome();
      }),
      this.chatService.bookmarks$.subscribe(bs => {
        this.bookmarkedIds = new Set(bs.map(b => b.id));
      }),
      this.authService.user$.subscribe(user => {
        if (user?.favoriteUniverse) {
          this.chatService.setUniverse(user.favoriteUniverse as Universe);
        }
      })
    );
  }

  goToProfile() {
    if (this.authService.isLoggedIn) {
      this.router.navigate(['/profile']);
    } else {
      this.router.navigate(['/login']);
    }
  }

  ngAfterViewChecked() {
    if (this.shouldScroll) {
      this.scrollToBottom();
      this.shouldScroll = false;
    }
  }

  ngOnDestroy() {
    this.subs.forEach(s => s.unsubscribe());
  }

  showWelcome() {
    if (this.messages.length === 0) {
      this.chatService.addWelcomeMessage();
    }
  }

  async setUniverse(universe: Universe) {
    this.chatService.setUniverse(universe);
    Haptics.impact({ style: ImpactStyle.Light }).catch(() => {});
    const opt = this.universeOptions.find(u => u.key === universe);
    this.showToast(`Searching: ${opt?.label || universe}`, 'medium');
  }

  askChip(chip: string) {
    this.question = chip;
    this.send();
  }

  async send() {
    const q = this.question.trim();
    if (!q || this.loading) return;
    this.question = '';
    Haptics.impact({ style: ImpactStyle.Medium }).catch(() => {});

    if (this.agentMode) {
      await this.chatService.sendAgentMessage(q);
    } else {
      await this.chatService.sendMessage(q);
    }

    setTimeout(() => this.inputField?.nativeElement?.focus(), 100);
  }

  onKeyDown(event: KeyboardEvent) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      this.send();
    }
  }

  toggleAgentMode() {
    this.chatService.toggleAgentMode();
    this.showToast(
      this.agentMode ? 'Agent mode — AI will reason step by step' : 'Chat mode',
      'medium'
    );
  }

  // ── Agent step expand/collapse ─────────────────────────────────────────────

  toggleSteps(msgId: string) {
    if (this.expandedSteps.has(msgId)) {
      this.expandedSteps.delete(msgId);
    } else {
      this.expandedSteps.add(msgId);
    }
  }

  isStepsExpanded(msgId: string): boolean {
    return this.expandedSteps.has(msgId);
  }

  countSearches(msg: Message): number {
    return (msg.agentSteps || []).filter(s => s.type === 'action').length;
  }

  toggleBookmark(msg: Message) {
    const wasBookmarked = this.bookmarkedIds.has(msg.id);
    this.chatService.toggleBookmark(msg);
    this.showToast(wasBookmarked ? 'Removed from bookmarks' : 'Bookmarked!', 'medium', 1500);
  }

  async showMore() {
    const sheet = await this.actionSheetCtrl.create({
      buttons: [
        {
          text   : 'Recent Questions',
          icon   : 'time-outline',
          handler: () => this.showHistory()
        },
        {
          text   : `Bookmarks${this.chatService.bookmarks.length ? ' (' + this.chatService.bookmarks.length + ')' : ''}`,
          icon   : 'star-outline',
          handler: () => this.openBookmarks()
        },
        {
          text   : this.showSources ? 'Hide Sources' : 'Show Sources',
          icon   : this.showSources ? 'eye-off-outline' : 'eye-outline',
          handler: () => this.toggleSources()
        },
        { text: 'Cancel', role: 'cancel' }
      ]
    });
    await sheet.present();
  }

  async openBookmarks() {
    const modal = await this.modalCtrl.create({
      component         : BookmarksPage,
      breakpoints       : [0, 1],
      initialBreakpoint : 1,
      cssClass          : 'bookmarks-modal',
    });
    await modal.present();
  }

  async showHistory() {
    const recent = this.chatService.recentQuestions;
    if (!recent.length) {
      this.showToast('No recent questions yet', 'medium');
      return;
    }
    const sheet = await this.actionSheetCtrl.create({
      header : 'Recent Questions',
      buttons: [
        ...recent.map(q => ({
          text   : q.length > 58 ? q.substring(0, 58) + '…' : q,
          handler: () => { this.question = q; }
        })),
        { text: 'Cancel', role: 'cancel' }
      ]
    });
    await sheet.present();
  }

  async shareMessage(content: string) {
    try {
      await Share.share({ text: content });
    } catch {
      await this.copyMessage(content);
    }
  }

  onMessageListScroll(event: Event) {
    const el = event.target as HTMLElement;
    const distFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    this.showScrollFab = distFromBottom > 200;
  }

  scrollToBottom() {
    try {
      const el = this.messageList?.nativeElement;
      if (el) el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' });
    } catch (e) {}
  }

  async clearChat() {
    const alert = await this.alertCtrl.create({
      header : 'Clear Chat',
      message: 'Clear all messages?',
      buttons: [
        { text: 'Cancel', role: 'cancel' },
        {
          text   : 'Clear',
          role   : 'destructive',
          handler: () => {
            this.chatService.clearMessages();
            this.chatService.clearSession().subscribe();
            this.expandedSteps.clear();
          }
        }
      ]
    });
    await alert.present();
  }

  async showStats() {
    this.chatService.stats().subscribe({
      next: async (stats) => {
        const perUniverse = stats.rag?.per_universe || {};
        const breakdown = Object.entries(perUniverse)
          .map(([k, v]: any) => `${v.name}: ${v.chunks?.toLocaleString()}`)
          .join('\n');
        const alert = await this.alertCtrl.create({
          header  : '📊 Stats',
          message : `Total chunks: ${stats.rag?.total_chunks?.toLocaleString()}\nModel: ${stats.rag?.chat_model}\n\n${breakdown}`,
          cssClass: 'stats-alert',
          buttons : ['Close']
        });
        await alert.present();
      },
      error: () => this.showToast('Could not fetch stats', 'warning')
    });
  }

  toggleSources() {
    this.showSources = !this.showSources;
    this.showToast(this.showSources ? 'Sources visible' : 'Sources hidden', 'medium');
  }

  async copyMessage(content: string) {
    try {
      await navigator.clipboard.writeText(content);
      await this.showToast('Copied!', 'success');
    } catch (e) {
      await this.showToast('Could not copy', 'warning');
    }
  }

  async showToast(message: string, color: string = 'primary', duration: number = 2000) {
    const toast = await this.toastCtrl.create({
      message, duration, position: 'top', color,
      buttons: [{ icon: 'close', role: 'cancel' }]
    });
    await toast.present();
  }

  trackByMessage(index: number, msg: Message): string { return msg.id; }

  formatTime(date: Date): string {
    return new Date(date).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  }

  get isLastStreaming(): boolean {
    const last = this.messages[this.messages.length - 1];
    return last?.streaming === true;
  }
}
