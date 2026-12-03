import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, forkJoin, of } from 'rxjs';
import { map, catchError, timeout } from 'rxjs/operators';
import { environment } from '../../environments/environment';

export interface WikiImage {
  title: string;   // source page title
  thumb: string;   // lead-image thumbnail URL
  page : string;   // canonical wiki page URL
}

// OtakuAI universe key → Fandom wiki host. `all`/unknown falls back to trying
// every host and taking the first hit (characters are distinct per franchise).
const FANDOM_DOMAINS: Record<string, string> = {
  onepiece  : 'onepiece.fandom.com',
  naruto    : 'naruto.fandom.com',
  bleach    : 'bleach.fandom.com',
  aot       : 'attackontitan.fandom.com',
  tokyoghoul: 'tokyoghoul.fandom.com',
  deathnote : 'deathnote.fandom.com',
  starwars  : 'starwars.fandom.com',
  marvel    : 'marvel.fandom.com',
  dc        : 'dc.fandom.com',
};

const LOOKUP_TIMEOUT = 6000;
const MAX_TITLES     = 3;   // server already caps sources at 3
const CACHE_KEY      = 'wikiImageCache';

@Injectable({ providedIn: 'root' })
export class WikiImageService {
  private persona = environment.persona;
  // key → resolved image (or null = looked up, no image). null is cached so we
  // don't re-hit the network for pages that have no lead image.
  private cache = new Map<string, WikiImage | null>();

  constructor(private http: HttpClient) {
    try {
      const saved = JSON.parse(localStorage.getItem(CACHE_KEY) || '{}');
      for (const k of Object.keys(saved)) this.cache.set(k, saved[k]);
    } catch { /* ignore corrupt cache */ }
  }

  private persist(): void {
    try {
      const obj: Record<string, WikiImage | null> = {};
      this.cache.forEach((v, k) => { obj[k] = v; });
      localStorage.setItem(CACHE_KEY, JSON.stringify(obj));
    } catch { /* quota / private mode — non-fatal */ }
  }

  /**
   * Resolve lead images for a set of source page titles. Best-effort: titles
   * with no image (or that error out) are simply dropped from the result.
   */
  resolve(titles: string[], universe: string | null): Observable<WikiImage[]> {
    const unique = Array.from(new Set((titles || []).filter(Boolean))).slice(0, MAX_TITLES);
    if (!unique.length) return of([]);
    return forkJoin(unique.map(t => this.lookupOne(t, universe))).pipe(
      map(res => res.filter((x): x is WikiImage => !!x)),
      catchError(() => of([])),
    );
  }

  private lookupOne(title: string, universe: string | null): Observable<WikiImage | null> {
    if (this.persona.appId === 'otakuai' || this.persona.appId === 'omniverse') {
      const personaKeys = this.persona.universes.map(u => u.key).filter(k => FANDOM_DOMAINS[k]);
      const domains = universe && FANDOM_DOMAINS[universe]
        ? [FANDOM_DOMAINS[universe]]
        : personaKeys.map(k => FANDOM_DOMAINS[k]);
      // Try candidate wikis in parallel; take the first that has an image.
      return forkJoin(domains.map(d => this.fromFandom(title, d))).pipe(
        map(res => res.find(x => !!x) || null),
      );
    }
    // Dark Archive → Wikipedia (SCP/wikidot titles have no image API and 404 → null).
    return this.fromWikipedia(title);
  }

  private fromFandom(title: string, domain: string): Observable<WikiImage | null> {
    const key = `${domain}|${title}`;
    if (this.cache.has(key)) return of(this.cache.get(key)!);

    const url = `https://${domain}/api.php?action=query&format=json&formatversion=2`
      + `&prop=pageimages&piprop=thumbnail&pithumbsize=480&redirects=1`
      + `&titles=${encodeURIComponent(title)}&origin=*`;

    return this.http.get<any>(url).pipe(
      timeout(LOOKUP_TIMEOUT),
      map(res => {
        const pages = res?.query?.pages;
        const page  = Array.isArray(pages) ? pages[0] : pages && Object.values(pages)[0] as any;
        const thumb = page?.thumbnail?.source;
        const result: WikiImage | null = thumb
          ? { title, thumb, page: `https://${domain}/wiki/${encodeURIComponent(title.replace(/ /g, '_'))}` }
          : null;
        this.cache.set(key, result); this.persist();
        return result;
      }),
      catchError(() => { this.cache.set(key, null); this.persist(); return of(null); }),
    );
  }

  private fromWikipedia(title: string): Observable<WikiImage | null> {
    const key = `wiki|${title}`;
    if (this.cache.has(key)) return of(this.cache.get(key)!);

    const url = `https://en.wikipedia.org/api/rest_v1/page/summary/${encodeURIComponent(title)}`;
    return this.http.get<any>(url).pipe(
      timeout(LOOKUP_TIMEOUT),
      map(res => {
        const thumb = res?.thumbnail?.source;
        const page  = res?.content_urls?.desktop?.page;
        const result: WikiImage | null = thumb ? { title, thumb, page: page || '' } : null;
        this.cache.set(key, result); this.persist();
        return result;
      }),
      catchError(() => { this.cache.set(key, null); this.persist(); return of(null); }),
    );
  }
}
