import { Component, OnInit, ViewChild, ElementRef } from '@angular/core';
import { FormsModule         } from '@angular/forms';
import { Router              } from '@angular/router';
import {
    IonContent, IonHeader, IonToolbar, IonTitle, IonButton, IonBackButton, IonButtons,
    IonItem, IonLabel, IonInput, IonSelect, IonSelectOption, IonAvatar, IonSpinner, IonText, IonIcon
} from '@ionic/angular/standalone';
import { addIcons } from 'ionicons';
import { cameraOutline } from 'ionicons/icons';
import { AuthService, AuthUser } from '../services/auth.service';
import { ChatService, Universe } from '../services/chat.service';

@Component({
    selector  : 'app-profile',
    standalone: true,
    imports   : [
        FormsModule,
        IonContent, IonHeader, IonToolbar, IonTitle, IonButton, IonBackButton, IonButtons,
        IonItem, IonLabel, IonInput, IonSelect, IonSelectOption, IonAvatar, IonSpinner, IonText, IonIcon
    ],
    template: `
<ion-header>
  <ion-toolbar>
    <ion-buttons slot="start"><ion-back-button defaultHref="/home"></ion-back-button></ion-buttons>
    <ion-title>Profile</ion-title>
    <ion-buttons slot="end">
      <ion-button (click)="save()" [disabled]="saving">
        @if (saving) { <ion-spinner name="crescent" style="width:18px;height:18px"></ion-spinner> }
        @if (!saving) { <span>Save</span> }
      </ion-button>
    </ion-buttons>
  </ion-toolbar>
</ion-header>

<ion-content class="ion-padding">
  <div class="profile-container">

    <div class="avatar-section" (click)="pickAvatar()">
      <div class="avatar-wrap">
        <ion-avatar class="big-avatar">
          <img [src]="avatarUrl || 'assets/icon/favicon.png'" alt="Avatar" />
        </ion-avatar>
        <div class="camera-badge">
          <ion-icon name="camera-outline"></ion-icon>
        </div>
      </div>
      <input #fileInput type="file" accept="image/*"
             style="display:none" (change)="onFileSelected($event)">
    </div>

    <ion-item>
      <ion-label position="floating">Username</ion-label>
      <ion-input [(ngModel)]="username" maxlength="30"></ion-input>
    </ion-item>

    <ion-item>
      <ion-label position="floating">Email</ion-label>
      <ion-input [value]="user?.email" readonly></ion-input>
    </ion-item>

    <ion-item>
      <ion-label>Favourite Universe</ion-label>
      <ion-select [(ngModel)]="favoriteUniverse" interface="action-sheet">
        <ion-select-option value="all">All Universes</ion-select-option>
        <ion-select-option value="onepiece">One Piece</ion-select-option>
        <ion-select-option value="naruto">Naruto</ion-select-option>
        <ion-select-option value="bleach">Bleach</ion-select-option>
        <ion-select-option value="aot">Attack on Titan</ion-select-option>
        <ion-select-option value="tokyoghoul">Tokyo Ghoul</ion-select-option>
        <ion-select-option value="deathnote">Death Note</ion-select-option>
      </ion-select>
    </ion-item>

    @if (error) { <ion-text color="danger"><p class="msg">{{ error }}</p></ion-text> }
    @if (saved)  { <ion-text color="success"><p class="msg">Profile saved!</p></ion-text> }

    <ion-button expand="block" color="danger" fill="outline" (click)="logout()" class="logout-btn">
      Log Out
    </ion-button>
  </div>
</ion-content>
    `,
    styles: [`
      .profile-container { max-width: 480px; margin: 0 auto; }
      .avatar-section { display: flex; justify-content: center; padding: 24px 0 16px; cursor: pointer; }
      .avatar-wrap { position: relative; display: inline-block; }
      .big-avatar { width: 90px; height: 90px; }
      .camera-badge {
        position: absolute; bottom: 0; right: 0;
        background: var(--c-blue);
        border-radius: 50%; width: 28px; height: 28px;
        display: flex; align-items: center; justify-content: center;
        box-shadow: 0 2px 6px rgba(0,0,0,0.4);
      }
      .camera-badge ion-icon { color: #fff; font-size: 15px; }
      ion-item {
        --background             : rgba(var(--c-blue-rgb), 0.05);
        --border-radius          : 8px;
        --padding-start          : 12px;
        --inner-padding-end      : 12px;
        --color                  : var(--c-text);
        --highlight-color-focused: var(--c-blue);
        border-radius: 8px;
        margin-bottom: 10px;
        border: 1px solid var(--c-border);
      }
      ion-label { --color: var(--c-muted) !important; }
      ion-input { --color: var(--c-text); --placeholder-color: var(--c-muted); }
      .msg { font-size: 14px; padding: 4px 16px; color: var(--c-text); }
      .logout-btn {
        margin-top    : 40px;
        --border-radius: 12px;
        font-weight   : 700;
        text-transform: none;
        height        : 48px;
      }
    `]
})
export class ProfilePage implements OnInit {
    @ViewChild('fileInput') private fileInput!: ElementRef<HTMLInputElement>;

    user            : AuthUser | null = null;
    username        = '';
    avatarUrl       = '';
    favoriteUniverse = 'all';
    saving  = false;
    saved   = false;
    error   = '';

    constructor(
        private auth   : AuthService,
        private chat   : ChatService,
        private router : Router,
    ) {
        addIcons({ cameraOutline });
    }

    ngOnInit() {
        this.user             = this.auth.currentUser;
        this.username         = this.user?.username        || '';
        this.avatarUrl        = this.user?.avatarUrl       || '';
        this.favoriteUniverse = this.user?.favoriteUniverse || 'all';
    }

    pickAvatar() {
        this.fileInput.nativeElement.click();
    }

    async onFileSelected(event: Event) {
        const file = (event.target as HTMLInputElement).files?.[0];
        if (!file) return;
        try {
            this.avatarUrl = await this.resizeToBase64(file);
        } catch {
            this.error = 'Could not read image';
        }
        // Reset so the same file can be picked again
        this.fileInput.nativeElement.value = '';
    }

    /** Resize image to at most 256×256 px and encode as JPEG base64. */
    private resizeToBase64(file: File, maxPx = 256, quality = 0.82): Promise<string> {
        return new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onload = (e) => {
                const img = new Image();
                img.onload = () => {
                    const scale   = Math.min(maxPx / img.width, maxPx / img.height, 1);
                    const canvas  = document.createElement('canvas');
                    canvas.width  = Math.round(img.width  * scale);
                    canvas.height = Math.round(img.height * scale);
                    canvas.getContext('2d')!.drawImage(img, 0, 0, canvas.width, canvas.height);
                    resolve(canvas.toDataURL('image/jpeg', quality));
                };
                img.onerror = reject;
                img.src = e.target!.result as string;
            };
            reader.onerror = reject;
            reader.readAsDataURL(file);
        });
    }

    save() {
        this.error = ''; this.saved = false;
        if (this.username.trim().length < 3) { this.error = 'Username must be at least 3 characters'; return; }
        this.saving = true;
        this.auth.updateProfile({
            username        : this.username.trim(),
            avatarUrl       : this.avatarUrl,
            favoriteUniverse: this.favoriteUniverse,
        }).subscribe({
            next: () => {
                this.saved = true;
                this.saving = false;
                this.chat.setUniverse(this.favoriteUniverse as Universe);
                setTimeout(() => this.saved = false, 2000);
            },
            error: err => {
                this.error  = err.error?.error || 'Update failed';
                this.saving = false;
            }
        });
    }

    logout() {
        this.auth.logout().subscribe({
            next : () => this.router.navigate(['/home'], { replaceUrl: true }),
            error: ()  => this.router.navigate(['/home'], { replaceUrl: true }),
        });
    }
}
