import { Component, OnInit, OnDestroy,
         ViewChild, ElementRef, AfterViewChecked } from '@angular/core';
import { CommonModule }  from '@angular/common';
import { FormsModule }   from '@angular/forms';
import { Subscription }  from 'rxjs';
import {
  IonHeader, IonToolbar, IonTitle, IonButtons, IonButton, IonIcon,
  IonContent, IonFooter, IonTextarea,
  ToastController, AlertController
} from '@ionic/angular/standalone';
import { addIcons }      from 'ionicons';
import {
  statsChartOutline, bookmarkOutline, bookmark,
  trashOutline, libraryOutline, copyOutline,
  send, hourglassOutline,
  flash, flashOutline,
  chevronDownOutline, chevronUpOutline,
  searchOutline, bulbOutline, checkmarkCircleOutline
} from 'ionicons/icons';
import { ChatService, Message } from '../services/chat.service';

@Component({
  selector   : 'app-home',
  templateUrl: 'home.page.html',
  styleUrls  : ['home.page.scss'],
  standalone : true,
  imports    : [
    CommonModule,
    FormsModule,
    IonHeader, IonToolbar, IonTitle, IonButtons, IonButton, IonIcon,
    IonContent, IonFooter, IonTextarea,
  ]
})
export class HomePage implements OnInit, OnDestroy, AfterViewChecked {

  @ViewChild('messageList') messageList!: ElementRef;
  @ViewChild('inputField')  inputField!: ElementRef;

  messages    : Message[] = [];
  loading     : boolean   = false;
  question    : string    = '';
  showSources : boolean   = true;
  agentMode   : boolean   = false;

  private subs         : Subscription[] = [];
  private shouldScroll : boolean        = false;
  private expandedSteps: Set<string>    = new Set();

  constructor(
    public  chatService: ChatService,
    private toastCtrl  : ToastController,
    private alertCtrl  : AlertController,
  ) {
    addIcons({
      statsChartOutline, bookmarkOutline, bookmark,
      trashOutline, libraryOutline, copyOutline,
      send, hourglassOutline,
      flash, flashOutline,
      chevronDownOutline, chevronUpOutline,
      searchOutline, bulbOutline, checkmarkCircleOutline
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
      this.chatService.error$.subscribe(e => {
        if (e) this.showToast(e, 'danger');
      })
    );
    setTimeout(() => this.showWelcome(), 300);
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
        content  : '🏴‍☠️ Welcome to the One Piece Expert AI!\n\nI have knowledge from 7,955 wiki pages. Ask me anything about the One Piece universe!\n\nTip: Tap ⚡ to enable Agent Mode — the AI will search multiple sources and show its reasoning.\n\nTry asking:\n• Who is Rocks D. Xebec?\n• What is the Will of D?\n• Compare Zoro and Sanji fighting styles',
        sources  : [],
        timestamp: new Date()
      };
      (this.chatService as any)['messagesSubject'].next([welcome]);
    }
  }

  async send() {
    const q = this.question.trim();
    if (!q || this.loading) return;
    this.question = '';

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
      this.agentMode ? 'Chat mode' : 'Agent mode — AI will reason step by step',
      'medium'
    );
  }

  // ── Agent step expand/collapse ──────────────────────────────────────────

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
        const alert = await this.alertCtrl.create({
          header : '📊 Stats',
          message: `
            Chunks: ${stats.rag?.total_chunks?.toLocaleString()}<br>
            Model: ${stats.rag?.chat_model}<br>
            Cache hit rate: ${stats.cache?.hitRate}<br>
            Active sessions: ${stats.session?.activeSessions}
          `,
          buttons: ['Close']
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
      message, duration, position: 'bottom', color,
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
