import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { of, EMPTY } from 'rxjs';
import { AppComponent } from './app.component';
import { AuthService } from './services/auth.service';

const mockAuthService = {
  checkSession: jest.fn().mockReturnValue(EMPTY),
  user$       : of(null),
  isLoggedIn  : false,
  currentUser : null,
};

describe('AppComponent', () => {
  it('should create the app', async () => {
    await TestBed.configureTestingModule({
      imports  : [AppComponent],
      providers: [
        provideRouter([]),
        { provide: AuthService, useValue: mockAuthService },
      ]
    }).compileComponents();

    const fixture = TestBed.createComponent(AppComponent);
    const app = fixture.componentInstance;
    expect(app).toBeTruthy();
  });
});
