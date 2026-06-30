import { HttpInterceptorFn } from '@angular/common/http';
import { inject           } from '@angular/core';
import { catchError, throwError } from 'rxjs';
import { environment      } from '../../environments/environment';
import { AuthService      } from '../services/auth.service';

export const authInterceptor: HttpInterceptorFn = (req, next) => {
    const authService = inject(AuthService);

    // Only add withCredentials for requests to our API
    if (!req.url.startsWith(environment.apiUrl)) return next(req);

    const authReq = req.clone({
        withCredentials: true,
        setHeaders: { 'ngrok-skip-browser-warning': 'true' },
    });

    return next(authReq).pipe(
        catchError(err => {
            if (err.status === 401 && authService.isLoggedIn) {
                // Session expired — clear local user silently, stay as guest
                authService.logout().subscribe({ error: () => {} });
            }
            return throwError(() => err);
        })
    );
};
