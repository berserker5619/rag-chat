import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import {
  IonHeader, IonToolbar, IonTitle, IonButtons, IonButton, IonIcon,
  IonContent, ToastController,
} from '@ionic/angular/standalone';
// App uses classic IonicModule.forRoot() — ModalController must come from
// @ionic/angular (the standalone token is not provided here → NG0201).
import { ModalController } from '@ionic/angular';
import { addIcons } from 'ionicons';
import { closeOutline, trashOutline, copyOutline, bookmarkOutline } from 'ionicons/icons';
import { Clipboard } from '@capacitor/clipboard';
import { ChatService, Bookmark } from '../services/chat.service';
import { MarkdownPipe } from '../pipes/markdown.pipe';
import { environment } from '../../environments/environment';

@Component({
  selector  : 'app-bookmarks',
  standalone: true,
  imports   : [
    CommonModule,
    IonHeader, IonToolbar, IonTitle, IonButtons, IonButton, IonIcon,
    IonContent, MarkdownPipe,
  ],
  template: `
<ion-header class="ion-no-border">
  <ion-toolbar class="bm-toolbar">
    <ion-title>
      <div class="title-wrap">
        <ion-icon name="bookmark-outline"></ion-icon>
        <span>BOOKMARKS</span>
        <span class="bm-count" *ngIf="bookmarks.length">{{ bookmarks.length }}</span>
      </div>
    </ion-title>
    <ion-buttons slot="end">
      <ion-button (click)="dismiss()" fill="clear">
        <ion-icon name="close-outline"></ion-icon>
      </ion-button>
    </ion-buttons>
  </ion-toolbar>
</ion-header>

<ion-content class="bm-content">

  <div class="bm-empty" *ngIf="!bookmarks.length">
    <ion-icon name="bookmark-outline" class="bm-empty-icon"></ion-icon>
    <p>No bookmarks yet</p>
    <span>Tap ★ on any answer to save it here</span>
  </div>

  <div class="bm-list" *ngIf="bookmarks.length">
    <div class="bm-card" *ngFor="let b of bookmarks">

      <div class="bm-card-header">
        <span class="bm-universe" *ngIf="persona.hasUniverses">{{ universeLabel(b.universe) }}</span>
        <span class="bm-date">{{ formatDate(b.timestamp) }}</span>
      </div>

      <div class="bm-body" [innerHTML]="b.content | markdown"></div>

      <div class="bm-sources" *ngIf="b.sources?.length">
        <ion-icon name="document-text-outline"></ion-icon>
        <span *ngFor="let s of b.sources" class="bm-source-chip">{{ s }}</span>
      </div>

      <div class="bm-actions">
        <ion-button fill="clear" size="small" (click)="copy(b.content)">
          <ion-icon name="copy-outline" slot="icon-only"></ion-icon>
        </ion-button>
        <ion-button fill="clear" size="small" color="danger" (click)="remove(b)">
          <ion-icon name="trash-outline" slot="icon-only"></ion-icon>
        </ion-button>
      </div>

    </div>
  </div>

</ion-content>
  `,
  styles: [`
    /* Theme-driven: uses the app's CSS variables so the modal matches whichever
       persona/theme is active (OtakuAI light/dark toggle, Dark Archive dark)
       instead of hardcoded near-black colors. */
    .bm-toolbar { --background: var(--c-surface, var(--ion-item-background, #12121e)); --border-color: var(--c-border, var(--ion-border-color, #2a2a3a)); border-bottom: 1px solid var(--c-border, var(--ion-border-color, #2a2a3a)); }
    .title-wrap { display: flex; align-items: center; gap: 8px; font-family: 'Courier New', monospace; font-size: 13px; color: var(--c-text, var(--ion-text-color, #e8e8e8)); }
    .bm-count {
      background: var(--accent); color: #000; font-size: 10px;
      font-weight: 700; padding: 1px 7px; border-radius: 2px;
    }
    .bm-content { --background: var(--c-bg, var(--ion-background-color, #0a0a12)); }
    .bm-empty {
      display: flex; flex-direction: column; align-items: center;
      justify-content: center; height: 60vh; gap: 12px;
      text-align: center; color: var(--c-muted, #8a8a9a);
    }
    .bm-empty-icon { font-size: 48px; color: var(--accent); opacity: 0.3; }
    .bm-empty p { font-size: 16px; color: var(--c-muted, #8a8a9a); margin: 0; }
    .bm-list { padding: 12px 14px 32px; display: flex; flex-direction: column; gap: 12px; }
    .bm-card {
      background: var(--c-surface, var(--ion-item-background, #12121e)); border: 1px solid var(--c-border, var(--ion-border-color, #2a2a3a)); border-radius: 3px;
      padding: 12px 14px 8px; border-left: 2px solid var(--accent-dim);
    }
    .bm-card-header { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
    .bm-universe {
      font-size: 11px; font-weight: 600; color: var(--accent);
      border: 1px solid var(--accent-dim); padding: 1px 8px; border-radius: 2px;
      font-family: 'Courier New', monospace;
    }
    .bm-date { font-size: 10px; color: var(--c-muted, #8a8a9a); font-family: 'Courier New', monospace; }
    .bm-body { font-size: 13px; line-height: 1.55; color: var(--c-text, var(--ion-text-color, #e8e8e8)); word-break: break-word;
      ::ng-deep {
        p { margin: 0 0 6px; }
        p:last-child { margin-bottom: 0; }
        strong { color: var(--c-text, var(--ion-text-color, #e8e8e8)); }
        code { background: var(--c-surface-2, var(--ion-item-background, #1a1a24)); border-radius: 2px; padding: 1px 4px; font-size: 12px; color: var(--accent); }
        ul, ol { padding-left: 16px; margin: 4px 0; }
      }
    }
    .bm-sources { display: flex; align-items: center; flex-wrap: wrap; gap: 5px; margin-top: 8px;
      ion-icon { font-size: 11px; color: var(--c-muted, #8a8a9a); }
    }
    .bm-source-chip {
      font-size: 10px; color: var(--c-muted, #8a8a9a); background: var(--c-surface-2, var(--ion-item-background, #1a1a24));
      padding: 1px 6px; border-radius: 2px; border: 1px solid var(--c-border, var(--ion-border-color, #2a2a3a));
      font-family: 'Courier New', monospace;
    }
    .bm-actions { display: flex; justify-content: flex-end; margin-top: 4px;
      ion-button { --color: var(--c-muted, #8a8a9a); --padding-start: 6px; --padding-end: 6px; }
    }
  `],
})
export class BookmarksPage implements OnInit {
  readonly persona = environment.persona;
  bookmarks: Bookmark[] = [];

  constructor(
    private chatService: ChatService,
    private modalCtrl  : ModalController,
    private toastCtrl  : ToastController,
  ) {
    addIcons({ closeOutline, trashOutline, copyOutline, bookmarkOutline });
  }

  ngOnInit() {
    this.chatService.bookmarks$.subscribe(bs => { this.bookmarks = [...bs].reverse(); });
  }

  dismiss() { this.modalCtrl.dismiss(); }

  remove(b: Bookmark) { this.chatService.removeBookmark(b.id); }

  async copy(content: string) {
    try {
      await Clipboard.write({ string: content });
      await this.toast('COPIED');
    } catch {
      await this.toast('Copy failed');
    }
  }

  universeLabel(u: string | null): string {
    if (!u) return '';
    const found = this.persona.universes.find(x => x.key === u);
    return found ? `${found.emoji} ${found.label}` : u;
  }

  formatDate(ts: string): string {
    return new Date(ts).toLocaleDateString([], {
      month: 'short', day: 'numeric',
      hour: '2-digit', minute: '2-digit',
    });
  }

  private async toast(msg: string) {
    const t = await this.toastCtrl.create({ message: msg, duration: 1500, position: 'top', cssClass: 'app-toast' });
    await t.present();
  }
}
