import { Injectable } from '@angular/core';
import { HttpClient  } from '@angular/common/http';
import { BehaviorSubject, Observable, tap, catchError, EMPTY } from 'rxjs';
import { environment } from '../../environments/environment';

export interface AuthUser {
    id              : string;
    username        : string;
    email           : string;
    avatarUrl       : string;
    favoriteUniverse: string;
}

export interface AuthResponse {
    user   : AuthUser;
    history?: { role: string; content: string; timestamp: string }[];
}

const USER_KEY = 'authUser';

@Injectable({ providedIn: 'root' })
export class AuthService {
    private userSubject = new BehaviorSubject<AuthUser | null>(null);
    user$ = this.userSubject.asObservable();

    get isLoggedIn(): boolean  { return !!this.userSubject.value; }
    get currentUser(): AuthUser | null { return this.userSubject.value; }

    constructor(private http: HttpClient) {
        this.loadStoredUser();
    }

    private loadStoredUser() {
        try {
            const stored = localStorage.getItem(USER_KEY);
            if (stored) this.userSubject.next(JSON.parse(stored));
        } catch {
            localStorage.removeItem(USER_KEY);
        }
    }

    private setUser(user: AuthUser | null) {
        this.userSubject.next(user);
        if (user) localStorage.setItem(USER_KEY, JSON.stringify(user));
        else      localStorage.removeItem(USER_KEY);
    }

    checkSession(): Observable<AuthResponse> {
        return this.http.get<AuthResponse>(`${environment.apiUrl}/auth/me`, { withCredentials: true }).pipe(
            tap(res => this.setUser(res.user)),
            catchError(() => { this.setUser(null); return EMPTY; })
        );
    }

    register(username: string, email: string, password: string): Observable<AuthResponse> {
        return this.http.post<AuthResponse>(
            `${environment.apiUrl}/auth/register`,
            { username, email, password },
            { withCredentials: true }
        ).pipe(tap(res => this.setUser(res.user)));
    }

    login(email: string, password: string): Observable<AuthResponse> {
        return this.http.post<AuthResponse>(
            `${environment.apiUrl}/auth/login`,
            { email, password },
            { withCredentials: true }
        ).pipe(tap(res => this.setUser(res.user)));
    }

    logout(): Observable<any> {
        return this.http.post(`${environment.apiUrl}/auth/logout`, {}, { withCredentials: true }).pipe(
            tap(() => this.setUser(null))
        );
    }

    updateProfile(data: Partial<Pick<AuthUser, 'username' | 'avatarUrl' | 'favoriteUniverse'>>): Observable<AuthResponse> {
        return this.http.put<AuthResponse>(
            `${environment.apiUrl}/auth/profile`,
            data,
            { withCredentials: true }
        ).pipe(tap(res => this.setUser(res.user)));
    }

    loadHistory(): Observable<{ history: { role: string; content: string; timestamp: string; universe?: string }[] }> {
        return this.http.get<any>(`${environment.apiUrl}/auth/history`, { withCredentials: true });
    }
}
