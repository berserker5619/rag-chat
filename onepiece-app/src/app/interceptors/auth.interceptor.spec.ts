import { TestBed } from '@angular/core/testing';
import {
  HttpClient,
  provideHttpClient,
  withInterceptors,
} from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { authInterceptor } from './auth.interceptor';
import { AuthService    } from '../services/auth.service';
import { environment    } from '../../environments/environment';

const mockAuthService = {
  user$      : { subscribe: jest.fn() },
  isLoggedIn : false,
  logout     : jest.fn(),
};

describe('authInterceptor', () => {
  let http   : HttpClient;
  let httpMock: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([authInterceptor])),
        provideHttpClientTesting(),
        { provide: AuthService, useValue: mockAuthService },
      ],
    });

    http     = TestBed.inject(HttpClient);
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    httpMock.verify();
  });

  it('adds ngrok-skip-browser-warning header to API requests', () => {
    http.get(`${environment.apiUrl}/auth/me`).subscribe();

    const req = httpMock.expectOne(`${environment.apiUrl}/auth/me`);
    expect(req.request.headers.get('ngrok-skip-browser-warning')).toBe('true');
    req.flush({});
  });

  it('adds withCredentials to API requests', () => {
    http.get(`${environment.apiUrl}/auth/me`).subscribe();

    const req = httpMock.expectOne(`${environment.apiUrl}/auth/me`);
    expect(req.request.withCredentials).toBe(true);
    req.flush({});
  });

  it('does NOT add ngrok header to non-API requests', () => {
    http.get('https://other-domain.com/data').subscribe();

    const req = httpMock.expectOne('https://other-domain.com/data');
    expect(req.request.headers.get('ngrok-skip-browser-warning')).toBeNull();
    req.flush({});
  });

  it('does NOT set withCredentials on non-API requests', () => {
    http.get('https://other-domain.com/data').subscribe();

    const req = httpMock.expectOne('https://other-domain.com/data');
    expect(req.request.withCredentials).toBe(false);
    req.flush({});
  });

  it('applies headers to POST requests to the API as well', () => {
    http.post(`${environment.apiUrl}/auth/login`, {}).subscribe();

    const req = httpMock.expectOne(`${environment.apiUrl}/auth/login`);
    expect(req.request.headers.get('ngrok-skip-browser-warning')).toBe('true');
    expect(req.request.withCredentials).toBe(true);
    req.flush({});
  });
});
