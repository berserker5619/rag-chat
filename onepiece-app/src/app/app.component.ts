import { Component, OnInit } from '@angular/core';
import { IonApp, IonRouterOutlet, Platform } from '@ionic/angular/standalone';
import { StatusBar, Style } from '@capacitor/status-bar';
import { App } from '@capacitor/app';
import { AuthService } from './services/auth.service';

@Component({
  selector  : 'app-root',
  template  : `
    <ion-app>
      <ion-router-outlet></ion-router-outlet>
    </ion-app>
  `,
  standalone: true,
  imports   : [IonApp, IonRouterOutlet]
})
export class AppComponent implements OnInit {
  constructor(private auth: AuthService, private platform: Platform) {
    StatusBar.setBackgroundColor({ color: '#12121e' }).catch(() => {});
    StatusBar.setStyle({ style: Style.Dark }).catch(() => {});
  }

  ngOnInit() {
    this.auth.checkSession().subscribe();

    // Priority -1: fires only when no other handler catches the back button
    // (i.e. root screen, no modals open) → exit the app.
    this.platform.backButton.subscribeWithPriority(-1, () => {
      App.exitApp();
    });
  }
}