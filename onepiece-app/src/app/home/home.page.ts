import { Component, OnInit, OnDestroy,
         ViewChild, ElementRef, AfterViewChecked } from '@angular/core';
import { CommonModule }  from '@angular/common';
import { FormsModule }   from '@angular/forms';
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
} from 'ionicons/icons';
import { Haptics, ImpactStyle } from '@capacitor/haptics';
import { Share } from '@capacitor/share';
import { ChatService, Message, Universe, Bookmark } from '../services/chat.service';
import { MarkdownPipe } from './markdown.pipe';
import { BookmarksPage } from '../bookmarks/bookmarks.page';

interface UniverseOption {
  key    : Universe;
  label  : string;
  emoji  : string;
  chips  : string[];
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

  readonly maxLength = 500;
  get charCount(): number { return this.question.length; }
  get showCounter(): boolean { return this.charCount > 400; }
  get charsLeft(): number { return this.maxLength - this.charCount; }

  readonly universeOptions: UniverseOption[] = [
    {
      key: 'all', label: 'All', emoji: '🌐',
      chips: [
        'If L, Kisuke Urahara, and Shikamaru teamed up, could they outsmart Light Yagami?',
        'Which is more terrifying: the Rumbling, Aizen\'s Kyoka Suigetsu, or the Death Note?',
        'Whitebeard, the Soul King, and the One-Eyed Owl — whose death changed the world most?',
      ]
    },
    {
      key: 'onepiece', label: 'One Piece', emoji: '🏴‍☠️',
      chips: ['Who is Rocks D. Xebec?', 'What is the Will of D?', 'Compare Zoro and Sanji']
    },
    {
      key: 'naruto', label: 'Naruto', emoji: '🍥',
      chips: ['Who is Madara Uchiha?', 'Explain the Tailed Beasts', 'What is the Akatsuki?']
    },
    {
      key: 'bleach', label: 'Bleach', emoji: '⚔️',
      chips: ['What is Bankai?', 'Who are the Espada?', 'Explain Hollowfication']
    },
    {
      key: 'aot', label: 'AOT', emoji: '👹',
      chips: ['Who is the Attack Titan?', 'Explain the Rumbling', 'What are the Nine Titans?']
    },
    {
      key: 'tokyoghoul', label: 'Tokyo Ghoul', emoji: '👁️',
      chips: ['What is a Kagune?', 'Who is Ken Kaneki?', 'Explain the CCG vs Ghouls']
    },
    {
      key: 'deathnote', label: 'Death Note', emoji: '📓',
      chips: ['How does the Death Note work?', 'Who is L?', 'Explain the Shinigami rules']
    },
  ];

  get activeUniverse(): UniverseOption {
    return this.universeOptions.find(u => u.key === this.selectedUniverse)!;
  }

  private subs         : Subscription[] = [];
  private shouldScroll : boolean        = false;
  private expandedSteps: Set<string>    = new Set();

  constructor(
    public  chatService      : ChatService,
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
    });
  }

  ngOnInit() {
    this.subs.push(
      this.chatService.messages$.subscribe(msgs => {
        this.messages     = msgs;
        this.shouldScroll = true;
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
        if (loaded && this.messages.length === 0) this.showWelcome();
      }),
      this.chatService.bookmarks$.subscribe(bs => {
        this.bookmarkedIds = new Set(bs.map(b => b.id));
      })
    );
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
      const welcome: Message = {
        id       : 'welcome',
        role     : 'assistant',
        content  : '👋 Welcome to OtakuAI!\n\nI know One Piece, Naruto, Bleach, Attack on Titan, Tokyo Ghoul, and Death Note.\n\nPick a universe tab to focus, or keep All for cross-anime questions.\n\nTip: Tap ⚡ Agent Mode for deep cross-universe comparisons — the AI reasons step by step across all wikis.',
        sources  : [],
        timestamp: new Date()
      };
      (this.chatService as any)['messagesSubject'].next([welcome]);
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
            setTimeout(() => this.showWelcome(), 100);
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
