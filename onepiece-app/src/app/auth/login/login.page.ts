import { Component         } from '@angular/core';
import { FormsModule        } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import {
    IonContent, IonHeader, IonToolbar, IonTitle, IonButton,
    IonInput, IonItem, IonLabel, IonSpinner, IonText, IonBackButton, IonButtons,
} from '@ionic/angular/standalone';
import { AuthService } from '../../services/auth.service';

@Component({
    selector   : 'app-login',
    standalone : true,
    imports    : [
        FormsModule, RouterLink,
        IonContent, IonHeader, IonToolbar, IonTitle, IonButton,
        IonInput, IonItem, IonLabel, IonSpinner, IonText, IonBackButton, IonButtons
    ],
    template: `
<ion-header>
  <ion-toolbar>
    <ion-buttons slot="start"><ion-back-button defaultHref="/home"></ion-back-button></ion-buttons>
    <ion-title>Sign In</ion-title>
  </ion-toolbar>
</ion-header>

<ion-content class="ion-padding">
  <div class="auth-container">
    <h2>Welcome back</h2>
    <p class="subtitle">Sign in to sync your chat history</p>

    <ion-item>
      <ion-label position="floating">Email</ion-label>
      <ion-input type="email" [(ngModel)]="email" autocomplete="email" inputmode="email"></ion-input>
    </ion-item>

    <ion-item>
      <ion-label position="floating">Password</ion-label>
      <ion-input type="password" [(ngModel)]="password" autocomplete="current-password"></ion-input>
    </ion-item>

    @if (error) {
      <ion-text color="danger"><p class="error-msg">{{ error }}</p></ion-text>
    }

    <ion-button expand="block" (click)="login()" [disabled]="loading" class="auth-btn">
      @if (loading) { <ion-spinner name="crescent"></ion-spinner> }
      @if (!loading) { <span>Sign In</span> }
    </ion-button>

    <p class="switch-link">
      Don't have an account? <a routerLink="/register">Register</a>
    </p>
  </div>
</ion-content>
    `,
    styles: [`
      .auth-container { max-width: 400px; margin: 40px auto; }
      h2 { font-weight: 700; margin-bottom: 4px; color: var(--c-text); }
      .subtitle { color: var(--c-muted); margin-bottom: 24px; }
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
      .auth-btn {
        margin-top      : 24px;
        --background    : linear-gradient(135deg, var(--c-purple), var(--c-pink));
        --border-radius : 12px;
        --color         : #ffffff;
        font-weight     : 700;
        letter-spacing  : 0.5px;
        text-transform  : none;
        height          : 48px;
        box-shadow      : 0 4px 20px rgba(var(--c-pink-rgb), 0.35);
      }
      .error-msg { font-size: 14px; padding: 4px 16px; }
      .switch-link { text-align: center; margin-top: 16px; font-size: 14px; color: var(--c-muted); }
      .switch-link a { color: var(--c-blue); }
    `]
})
export class LoginPage {
    email    = '';
    password = '';
    loading  = false;
    error    = '';

    constructor(private auth: AuthService, private router: Router) {}

    login() {
        this.error = '';
        if (!this.email || !this.password) { this.error = 'Please fill in all fields'; return; }
        this.loading = true;
        this.auth.login(this.email, this.password).subscribe({
            next : () => this.router.navigate(['/home'], { replaceUrl: true }),
            error: err => { this.error = err.error?.error || 'Login failed'; this.loading = false; }
        });
    }
}
