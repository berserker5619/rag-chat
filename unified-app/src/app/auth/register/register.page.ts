import { Component } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import {
  IonContent, IonHeader, IonToolbar, IonTitle, IonButton,
  IonInput, IonItem, IonLabel, IonSpinner, IonText, IonBackButton, IonButtons,
} from '@ionic/angular/standalone';
import { NavController } from '@ionic/angular';
import { AuthService } from '../../services/auth.service';
import { environment } from '../../../environments/environment';

@Component({
  selector  : 'app-register',
  standalone: true,
  imports   : [
    FormsModule, RouterLink,
    IonContent, IonHeader, IonToolbar, IonTitle, IonButton,
    IonInput, IonItem, IonLabel, IonSpinner, IonText, IonBackButton, IonButtons,
  ],
  template: `
<ion-header>
  <ion-toolbar>
    <ion-buttons slot="start"><ion-back-button defaultHref="/login"></ion-back-button></ion-buttons>
    <ion-title>Create Account</ion-title>
  </ion-toolbar>
</ion-header>

<ion-content class="ion-padding">
  <div class="auth-container">
    <h2>{{ appTitle }}</h2>
    <p class="subtitle">Create an account to sync your history across devices</p>

    <ion-item>
      <ion-label position="floating">Username</ion-label>
      <ion-input type="text" [(ngModel)]="username" autocomplete="username"></ion-input>
    </ion-item>

    <ion-item>
      <ion-label position="floating">Email</ion-label>
      <ion-input type="email" [(ngModel)]="email" autocomplete="email" inputmode="email"></ion-input>
    </ion-item>

    <ion-item>
      <ion-label position="floating">Password</ion-label>
      <ion-input type="password" [(ngModel)]="password" autocomplete="new-password"></ion-input>
    </ion-item>

    <ion-item>
      <ion-label position="floating">Confirm Password</ion-label>
      <ion-input type="password" [(ngModel)]="confirm" autocomplete="new-password"></ion-input>
    </ion-item>

    @if (error) {
      <ion-text color="danger"><p class="error-msg">{{ error }}</p></ion-text>
    }

    <ion-button expand="block" (click)="register()" [disabled]="loading" class="auth-btn">
      @if (loading) { <ion-spinner name="crescent"></ion-spinner> }
      @if (!loading) { <span>Create Account</span> }
    </ion-button>

    <p class="switch-link">
      Already have an account? <a routerLink="/login">Sign in</a>
    </p>
  </div>
</ion-content>
  `,
  styles: [`
    .auth-container { max-width: 400px; margin: 40px auto; }
    h2 { font-weight: 700; margin-bottom: 4px; color: var(--c-text); }
    .subtitle { color: var(--c-muted); margin-bottom: 24px; }
    ion-item {
      --background             : var(--c-surface-2);
      --border-radius          : 8px;
      --padding-start          : 12px;
      --inner-padding-end      : 12px;
      --highlight-color-focused: var(--accent);
      border-radius : 8px;
      margin-bottom : 10px;
      border        : 1px solid var(--c-border);
    }
    ion-label { --color: var(--c-muted) !important; }
    ion-input  { --color: var(--c-text); --placeholder-color: var(--c-muted); }
    .auth-btn {
      margin-top      : 24px;
      --background    : var(--accent-dim);
      --border-radius : 8px;
      --color         : #ffffff;
      font-weight     : 700;
      height          : 46px;
    }
    .error-msg  { font-size: 14px; padding: 4px 16px; }
    .switch-link { text-align: center; margin-top: 16px; font-size: 14px; color: var(--c-muted); }
    .switch-link a { color: var(--accent); font-weight: 600; }
  `],
})
export class RegisterPage {
  readonly appTitle = environment.persona.titleParts.pre + ' ' + environment.persona.titleParts.main;

  username = '';
  email    = '';
  password = '';
  confirm  = '';
  loading  = false;
  error    = '';

  constructor(private auth: AuthService, private navCtrl: NavController) {}

  register() {
    this.error = '';
    if (!this.username || !this.email || !this.password || !this.confirm) {
      this.error = 'Please fill in all fields'; return;
    }
    if (this.username.trim().length < 3) {
      this.error = 'Username must be at least 3 characters'; return;
    }
    if (this.password.length < 6) {
      this.error = 'Password must be at least 6 characters'; return;
    }
    if (this.password !== this.confirm) {
      this.error = 'Passwords do not match'; return;
    }
    this.loading = true;
    this.auth.register(this.username, this.email, this.password).subscribe({
      next : () => this.navCtrl.navigateRoot('/home', { replaceUrl: true }),
      error: err => { this.error = err.message || 'Registration failed'; this.loading = false; },
    });
  }
}
