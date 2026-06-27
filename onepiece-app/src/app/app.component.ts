import { Component } from '@angular/core';
import { IonApp, IonRouterOutlet } from '@ionic/angular/standalone';
import { StatusBar, Style } from '@capacitor/status-bar';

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
export class AppComponent {
  constructor() {
    StatusBar.setBackgroundColor({ color: '#0a0a12' }).catch(() => {});
    StatusBar.setStyle({ style: Style.Dark }).catch(() => {});
  }
}