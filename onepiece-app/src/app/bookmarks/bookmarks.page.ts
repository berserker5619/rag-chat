import { Component, OnInit }  from '@angular/core';
import { CommonModule }        from '@angular/common';
import {
  IonHeader, IonToolbar, IonTitle, IonButtons, IonButton, IonIcon,
  IonContent, ModalController, ToastController
} from '@ionic/angular/standalone';
import { addIcons }  from 'ionicons';
import { closeOutline, trashOutline, copyOutline, shareOutline, bookmarkOutline } from 'ionicons/icons';
import { Share }     from '@capacitor/share';
import { ChatService, Bookmark } from '../services/chat.service';
import { MarkdownPipe }          from '../home/markdown.pipe';

@Component({
  selector   : 'app-bookmarks',
  templateUrl: 'bookmarks.page.html',
  styleUrls  : ['bookmarks.page.scss'],
  standalone : true,
  imports    : [
    CommonModule,
    IonHeader, IonToolbar, IonTitle, IonButtons, IonButton, IonIcon,
    IonContent, MarkdownPipe
  ]
})
export class BookmarksPage implements OnInit {
  bookmarks: Bookmark[] = [];

  constructor(
    private chatService: ChatService,
    private modalCtrl  : ModalController,
    private toastCtrl  : ToastController,
  ) {
    addIcons({ closeOutline, trashOutline, copyOutline, shareOutline, bookmarkOutline });
  }

  ngOnInit() {
    this.chatService.bookmarks$.subscribe(bs => {
      this.bookmarks = [...bs].reverse();
    });
  }

  dismiss() { this.modalCtrl.dismiss(); }

  remove(b: Bookmark) {
    this.chatService.removeBookmark(b.id);
  }

  async copy(content: string) {
    try {
      await navigator.clipboard.writeText(content);
      await this.toast('Copied!');
    } catch {
      await this.toast('Could not copy');
    }
  }

  async share(content: string) {
    try {
      await Share.share({ text: content });
    } catch {
      await this.copy(content);
    }
  }

  universeLabel(u: string): string {
    const map: Record<string, string> = {
      all       : '🌐 All',
      onepiece  : '🏴‍☠️ One Piece',
      naruto    : '🍥 Naruto',
      bleach    : '⚔️ Bleach',
      aot       : '👹 AOT',
      tokyoghoul: '👁️ Tokyo Ghoul',
      deathnote : '📓 Death Note',
    };
    return map[u] || u;
  }

  formatDate(ts: string): string {
    return new Date(ts).toLocaleDateString([], {
      month: 'short', day: 'numeric',
      hour: '2-digit', minute: '2-digit'
    });
  }

  private async toast(msg: string) {
    const t = await this.toastCtrl.create({ message: msg, duration: 1500, position: 'top' });
    await t.present();
  }
}
