import { bootstrapApplication }          from '@angular/platform-browser';
import { RouteReuseStrategy, provideRouter } from '@angular/router';
import { provideAnimations }             from '@angular/platform-browser/animations';
import {
  IonicRouteStrategy,
  provideIonicAngular
} from '@ionic/angular/standalone';
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { authInterceptor }               from './app/interceptors/auth.interceptor';
import { AppComponent }                  from './app/app.component';
import { routes }                        from './app/app.routes';

bootstrapApplication(AppComponent, {
  providers: [
    { provide: RouteReuseStrategy, useClass: IonicRouteStrategy },
    provideIonicAngular({
      animated    : true,
      mode        : 'md',
      rippleEffect: true
    }),
    provideAnimations(),
    provideHttpClient(withInterceptors([authInterceptor])),
    provideRouter(routes),
  ],
}).catch(err => {
  console.error('Bootstrap failed:', err);
  document.body.innerHTML = `
    <div style="color:red;padding:20px;font-family:monospace;
                font-size:12px;background:#000;">
      <h3>Bootstrap Error</h3>
      <pre>${err?.message || err}</pre>
      <pre>${err?.stack || ''}</pre>
    </div>
  `;
});