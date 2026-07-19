import { Injectable } from '@angular/core';

@Injectable({ providedIn: 'root' })
export class ThemeService {
  private readonly KEY = 'otakuai-theme';

  isDark = false;

  init() {
    const saved = localStorage.getItem(this.KEY);
    this.isDark = saved !== null ? saved === 'dark' : false;
    this.apply();
  }

  toggle() {
    this.isDark = !this.isDark;
    localStorage.setItem(this.KEY, this.isDark ? 'dark' : 'light');
    this.apply();
  }

  private apply() {
    document.documentElement.classList.toggle('ion-palette-dark', this.isDark);
  }
}
