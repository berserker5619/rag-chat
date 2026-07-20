import { Injectable } from '@angular/core';
import { HttpRequest, HttpHandler, HttpEvent, HttpInterceptor, HttpErrorResponse } from '@angular/common/http';
import { Observable, throwError } from 'rxjs';
import { catchError } from 'rxjs/operators';

@Injectable()
export class AuthInterceptor implements HttpInterceptor {
  intercept(req: HttpRequest<any>, next: HttpHandler): Observable<HttpEvent<any>> {
    const modified = req.clone({
      withCredentials: true,
      setHeaders: { 'ngrok-skip-browser-warning': 'true' },
    });
    return next.handle(modified).pipe(
      catchError((err: HttpErrorResponse) => {
        const message = this.extractMessage(err);
        return throwError(() => new Error(message));
      })
    );
  }

  private extractMessage(err: HttpErrorResponse): string {
    if (err.status === 0) return 'Cannot reach server — check your connection';
    if (err.status === 503 || err.status === 504)
      return err.error?.message || err.error?.error || 'Service temporarily unavailable — try again shortly';
    if (err.status === 429) return 'Too many requests — please wait a moment';
    return err.error?.error || err.error?.message || err.message || 'Something went wrong';
  }
}
