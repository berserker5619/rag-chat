import { TestBed } from '@angular/core/testing';
import { HttpClientTestingModule, HttpTestingController } from '@angular/common/http/testing';
import { AuthService, AuthUser, AuthResponse } from './auth.service';
import { environment } from '../../environments/environment';

const MOCK_USER: AuthUser = {
  id             : 'user-1',
  username       : 'testuser',
  email          : 'test@example.com',
  avatarUrl      : '',
  favoriteUniverse: 'all',
};

describe('AuthService', () => {
  let service : AuthService;
  let httpMock: HttpTestingController;
  let localStorageMock: Record<string, string>;

  beforeEach(() => {
    localStorageMock = {};
    jest.spyOn(Storage.prototype, 'getItem').mockImplementation(
      (key: string) => localStorageMock[key] ?? null
    );
    jest.spyOn(Storage.prototype, 'setItem').mockImplementation(
      (key: string, value: string) => { localStorageMock[key] = value; }
    );
    jest.spyOn(Storage.prototype, 'removeItem').mockImplementation(
      (key: string) => { delete localStorageMock[key]; }
    );

    TestBed.configureTestingModule({
      imports  : [HttpClientTestingModule],
      providers: [AuthService],
    });

    service  = TestBed.inject(AuthService);
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    httpMock.verify();
    jest.restoreAllMocks();
  });

  // ── Initial state ─────────────────────────────────────────────────────────────

  describe('initial state', () => {
    it('isLoggedIn is false when no stored user', () => {
      expect(service.isLoggedIn).toBe(false);
    });

    it('currentUser is null when no stored user', () => {
      expect(service.currentUser).toBeNull();
    });

    it('loads a stored user from localStorage on construction', () => {
      localStorageMock['authUser'] = JSON.stringify(MOCK_USER);
      TestBed.resetTestingModule();
      TestBed.configureTestingModule({
        imports  : [HttpClientTestingModule],
        providers: [AuthService],
      });
      const svc = TestBed.inject(AuthService);
      expect(svc.isLoggedIn).toBe(true);
      expect(svc.currentUser?.username).toBe('testuser');
      TestBed.inject(HttpTestingController).verify();
    });

    it('isLoggedIn is false when localStorage contains invalid JSON', () => {
      localStorageMock['authUser'] = '{broken';
      TestBed.resetTestingModule();
      TestBed.configureTestingModule({
        imports  : [HttpClientTestingModule],
        providers: [AuthService],
      });
      const svc = TestBed.inject(AuthService);
      expect(svc.isLoggedIn).toBe(false);
      TestBed.inject(HttpTestingController).verify();
    });
  });

  // ── login() ───────────────────────────────────────────────────────────────────

  describe('login()', () => {
    it('POST to /auth/login with email and password', () => {
      service.login('a@b.com', 'pass').subscribe();
      const req = httpMock.expectOne(`${environment.apiUrl}/auth/login`);
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual({ email: 'a@b.com', password: 'pass' });
      req.flush({ user: MOCK_USER });
    });

    it('sends withCredentials: true', () => {
      service.login('a@b.com', 'pass').subscribe();
      const req = httpMock.expectOne(`${environment.apiUrl}/auth/login`);
      expect(req.request.withCredentials).toBe(true);
      req.flush({ user: MOCK_USER });
    });

    it('sets isLoggedIn to true on success', () => {
      service.login('a@b.com', 'pass').subscribe();
      httpMock.expectOne(`${environment.apiUrl}/auth/login`).flush({ user: MOCK_USER });
      expect(service.isLoggedIn).toBe(true);
    });

    it('sets currentUser with all fields on success', () => {
      service.login('a@b.com', 'pass').subscribe();
      httpMock.expectOne(`${environment.apiUrl}/auth/login`).flush({ user: MOCK_USER });
      expect(service.currentUser?.email).toBe('test@example.com');
      expect(service.currentUser?.username).toBe('testuser');
      expect(service.currentUser?.id).toBe('user-1');
    });

    it('persists user to localStorage on success', () => {
      service.login('a@b.com', 'pass').subscribe();
      httpMock.expectOne(`${environment.apiUrl}/auth/login`).flush({ user: MOCK_USER });
      expect(localStorageMock['authUser']).toBeDefined();
      const stored = JSON.parse(localStorageMock['authUser']);
      expect(stored.id).toBe('user-1');
    });

    it('emits the full response body to the subscriber', () => {
      const history = [{ role: 'user', content: 'Q', timestamp: '2024-01-01T00:00:00Z' }];
      let emitted: AuthResponse | undefined;
      service.login('a@b.com', 'pass').subscribe(r => (emitted = r));
      httpMock.expectOne(`${environment.apiUrl}/auth/login`).flush({ user: MOCK_USER, history });
      expect(emitted?.user.username).toBe('testuser');
      expect(emitted?.history).toHaveLength(1);
    });
  });

  // ── register() ────────────────────────────────────────────────────────────────

  describe('register()', () => {
    it('POST to /auth/register with username, email, and password', () => {
      service.register('alice', 'alice@example.com', 'secret').subscribe();
      const req = httpMock.expectOne(`${environment.apiUrl}/auth/register`);
      expect(req.request.method).toBe('POST');
      expect(req.request.body).toEqual({ username: 'alice', email: 'alice@example.com', password: 'secret' });
      req.flush({ user: MOCK_USER });
    });

    it('sends withCredentials: true', () => {
      service.register('alice', 'alice@example.com', 'secret').subscribe();
      const req = httpMock.expectOne(`${environment.apiUrl}/auth/register`);
      expect(req.request.withCredentials).toBe(true);
      req.flush({ user: MOCK_USER });
    });

    it('sets isLoggedIn to true on success', () => {
      service.register('alice', 'alice@example.com', 'secret').subscribe();
      httpMock.expectOne(`${environment.apiUrl}/auth/register`).flush({ user: MOCK_USER });
      expect(service.isLoggedIn).toBe(true);
    });

    it('emits the response to the subscriber', () => {
      let emitted: AuthResponse | undefined;
      service.register('alice', 'alice@example.com', 'secret').subscribe(r => (emitted = r));
      httpMock.expectOne(`${environment.apiUrl}/auth/register`).flush({ user: MOCK_USER });
      expect(emitted?.user.username).toBe('testuser');
    });
  });

  // ── logout() ──────────────────────────────────────────────────────────────────

  describe('logout()', () => {
    beforeEach(() => {
      service.login('a@b.com', 'p').subscribe();
      httpMock.expectOne(`${environment.apiUrl}/auth/login`).flush({ user: MOCK_USER });
    });

    it('POST to /auth/logout', () => {
      service.logout().subscribe();
      const req = httpMock.expectOne(`${environment.apiUrl}/auth/logout`);
      expect(req.request.method).toBe('POST');
      req.flush({});
    });

    it('sends withCredentials: true', () => {
      service.logout().subscribe();
      const req = httpMock.expectOne(`${environment.apiUrl}/auth/logout`);
      expect(req.request.withCredentials).toBe(true);
      req.flush({});
    });

    it('clears isLoggedIn on success', () => {
      service.logout().subscribe();
      httpMock.expectOne(`${environment.apiUrl}/auth/logout`).flush({});
      expect(service.isLoggedIn).toBe(false);
    });

    it('clears currentUser on success', () => {
      service.logout().subscribe();
      httpMock.expectOne(`${environment.apiUrl}/auth/logout`).flush({});
      expect(service.currentUser).toBeNull();
    });

    it('removes user from localStorage on success', () => {
      service.logout().subscribe();
      httpMock.expectOne(`${environment.apiUrl}/auth/logout`).flush({});
      expect(localStorageMock['authUser']).toBeUndefined();
    });
  });

  // ── checkSession() ────────────────────────────────────────────────────────────

  describe('checkSession()', () => {
    it('GET to /auth/me', () => {
      service.checkSession().subscribe();
      const req = httpMock.expectOne(`${environment.apiUrl}/auth/me`);
      expect(req.request.method).toBe('GET');
      req.flush({ user: MOCK_USER });
    });

    it('sends withCredentials: true', () => {
      service.checkSession().subscribe();
      const req = httpMock.expectOne(`${environment.apiUrl}/auth/me`);
      expect(req.request.withCredentials).toBe(true);
      req.flush({ user: MOCK_USER });
    });

    it('sets user when session is active', () => {
      service.checkSession().subscribe();
      httpMock.expectOne(`${environment.apiUrl}/auth/me`).flush({ user: MOCK_USER });
      expect(service.isLoggedIn).toBe(true);
      expect(service.currentUser?.id).toBe('user-1');
    });

    it('stays as guest on 401 without propagating an error', () => {
      let errored = false;
      service.checkSession().subscribe({ error: () => { errored = true; } });
      httpMock.expectOne(`${environment.apiUrl}/auth/me`).flush(
        { error: 'Unauthorized' }, { status: 401, statusText: 'Unauthorized' }
      );
      expect(service.isLoggedIn).toBe(false);
      expect(errored).toBe(false);
    });

    it('completes without emitting when 401', (done) => {
      let emitted = false;
      service.checkSession().subscribe({
        next    : () => { emitted = true; },
        complete: () => {
          expect(emitted).toBe(false);
          done();
        },
        error   : () => done.fail('should not error'),
      });
      httpMock.expectOne(`${environment.apiUrl}/auth/me`).flush(
        { error: 'Unauthorized' }, { status: 401, statusText: 'Unauthorized' }
      );
    });
  });

  // ── updateProfile() ───────────────────────────────────────────────────────────

  describe('updateProfile()', () => {
    it('PUT to /auth/profile', () => {
      service.updateProfile({ username: 'newname' }).subscribe();
      const req = httpMock.expectOne(`${environment.apiUrl}/auth/profile`);
      expect(req.request.method).toBe('PUT');
      expect(req.request.body).toEqual({ username: 'newname' });
      req.flush({ user: { ...MOCK_USER, username: 'newname' } });
    });

    it('sends withCredentials: true', () => {
      service.updateProfile({ avatarUrl: 'https://example.com/img.png' }).subscribe();
      const req = httpMock.expectOne(`${environment.apiUrl}/auth/profile`);
      expect(req.request.withCredentials).toBe(true);
      req.flush({ user: MOCK_USER });
    });

    it('updates currentUser on success', () => {
      service.updateProfile({ username: 'updated', favoriteUniverse: 'naruto' }).subscribe();
      httpMock.expectOne(`${environment.apiUrl}/auth/profile`).flush({
        user: { ...MOCK_USER, username: 'updated', favoriteUniverse: 'naruto' },
      });
      expect(service.currentUser?.username).toBe('updated');
      expect(service.currentUser?.favoriteUniverse).toBe('naruto');
    });

    it('persists updated user to localStorage', () => {
      service.updateProfile({ username: 'saved' }).subscribe();
      httpMock.expectOne(`${environment.apiUrl}/auth/profile`).flush({
        user: { ...MOCK_USER, username: 'saved' },
      });
      const stored = JSON.parse(localStorageMock['authUser'] || '{}');
      expect(stored.username).toBe('saved');
    });

    it('can update multiple fields at once', () => {
      service.updateProfile({ username: 'multi', avatarUrl: 'https://img.com/a.png', favoriteUniverse: 'bleach' }).subscribe();
      const req = httpMock.expectOne(`${environment.apiUrl}/auth/profile`);
      expect(req.request.body).toEqual({
        username: 'multi', avatarUrl: 'https://img.com/a.png', favoriteUniverse: 'bleach',
      });
      req.flush({ user: { ...MOCK_USER, username: 'multi', favoriteUniverse: 'bleach' } });
    });
  });

  // ── loadHistory() ─────────────────────────────────────────────────────────────

  describe('loadHistory()', () => {
    it('GET to /auth/history', () => {
      service.loadHistory().subscribe();
      const req = httpMock.expectOne(`${environment.apiUrl}/auth/history`);
      expect(req.request.method).toBe('GET');
      req.flush({ history: [] });
    });

    it('sends withCredentials: true', () => {
      service.loadHistory().subscribe();
      const req = httpMock.expectOne(`${environment.apiUrl}/auth/history`);
      expect(req.request.withCredentials).toBe(true);
      req.flush({ history: [] });
    });

    it('emits an empty history array', () => {
      let result: any;
      service.loadHistory().subscribe(r => (result = r));
      httpMock.expectOne(`${environment.apiUrl}/auth/history`).flush({ history: [] });
      expect(result.history).toHaveLength(0);
    });

    it('emits history entries to the subscriber', () => {
      const history = [
        { role: 'user',      content: 'Hello',  timestamp: '2024-01-01T00:00:00Z' },
        { role: 'assistant', content: 'Hi!',    timestamp: '2024-01-01T00:00:01Z' },
        { role: 'user',      content: 'Bye',    timestamp: '2024-01-01T00:00:02Z' },
      ];
      let result: any;
      service.loadHistory().subscribe(r => (result = r));
      httpMock.expectOne(`${environment.apiUrl}/auth/history`).flush({ history });
      expect(result.history).toHaveLength(3);
      expect(result.history[0].content).toBe('Hello');
      expect(result.history[1].role).toBe('assistant');
    });
  });

  // ── user$ observable ──────────────────────────────────────────────────────────

  describe('user$ observable', () => {
    it('emits null initially', (done) => {
      service.user$.subscribe(u => {
        expect(u).toBeNull();
        done();
      });
    });

    it('emits the user after login', (done) => {
      let count = 0;
      service.user$.subscribe(u => {
        count++;
        if (count === 2) {
          expect(u?.username).toBe('testuser');
          done();
        }
      });
      service.login('a@b.com', 'p').subscribe();
      httpMock.expectOne(`${environment.apiUrl}/auth/login`).flush({ user: MOCK_USER });
    });

    it('emits null after logout', (done) => {
      service.login('a@b.com', 'p').subscribe();
      httpMock.expectOne(`${environment.apiUrl}/auth/login`).flush({ user: MOCK_USER });

      let count = 0;
      service.user$.subscribe(u => {
        count++;
        if (count === 2) {
          expect(u).toBeNull();
          done();
        }
      });
      service.logout().subscribe();
      httpMock.expectOne(`${environment.apiUrl}/auth/logout`).flush({});
    });

    it('emits the user after checkSession with an active session', (done) => {
      let count = 0;
      service.user$.subscribe(u => {
        count++;
        if (count === 2) {
          expect(u?.email).toBe('test@example.com');
          done();
        }
      });
      service.checkSession().subscribe();
      httpMock.expectOne(`${environment.apiUrl}/auth/me`).flush({ user: MOCK_USER });
    });
  });
});
