import { Component } from '@angular/core';
import { environment } from '../environments/environment';

@Component({
  selector   : 'app-root',
  template   : `<ion-app class="theme-{{ persona.appId }}"><ion-router-outlet></ion-router-outlet></ion-app>`,
  styleUrls  : ['app.component.scss'],
  standalone : false,
})
export class AppComponent {
  readonly persona = environment.persona;
}
