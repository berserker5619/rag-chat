import { TestBed } from '@angular/core/testing';
import { HttpClientTestingModule, HttpTestingController } from '@angular/common/http/testing';
import { ChatService } from './chat.service';
import { environment } from '../../environments/environment';

describe('ChatService — HTTP integration', () => {
  let service: ChatService;
  let httpMock: HttpTestingController;

  beforeEach(() => {
    (globalThis as any).fetch = jest.fn().mockResolvedValue({
      ok  : false,
      json: () => Promise.resolve({}),
    } as unknown as Response);

    jest.spyOn(Storage.prototype, 'getItem').mockReturnValue(null);
    jest.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {});
    jest.spyOn(Storage.prototype, 'removeItem').mockImplementation(() => {});

    TestBed.configureTestingModule({
      imports  : [HttpClientTestingModule],
      providers: [ChatService],
    });

    service  = TestBed.inject(ChatService);
    httpMock = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    httpMock.verify();
    jest.restoreAllMocks();
    delete (globalThis as any).fetch;
  });

  // ── health() ──────────────────────────────────────────────────────────────────

  describe('health()', () => {
    it('sends GET to /health', () => {
      service.health().subscribe();
      const req = httpMock.expectOne(`${environment.apiUrl}/health`);
      expect(req.request.method).toBe('GET');
      req.flush({ status: 'ok' });
    });

    it('includes the ngrok-skip-browser-warning header', () => {
      service.health().subscribe();
      const req = httpMock.expectOne(`${environment.apiUrl}/health`);
      expect(req.request.headers.get('ngrok-skip-browser-warning')).toBe('true');
      req.flush({});
    });
  });

  // ── stats() ───────────────────────────────────────────────────────────────────

  describe('stats()', () => {
    it('sends GET to /health/stats', () => {
      service.stats().subscribe();
      const req = httpMock.expectOne(`${environment.apiUrl}/health/stats`);
      expect(req.request.method).toBe('GET');
      req.flush({ rag: {}, cache: {}, session: {}, timestamp: '' });
    });

    it('emits the response body to the subscriber', () => {
      const payload = { rag: { total_chunks: 1000 }, cache: {}, session: {}, timestamp: 't' };
      let result: any;
      service.stats().subscribe(r => (result = r));
      httpMock.expectOne(`${environment.apiUrl}/health/stats`).flush(payload);
      expect(result.rag.total_chunks).toBe(1000);
    });
  });

  // ── clearSession() ────────────────────────────────────────────────────────────

  describe('clearSession()', () => {
    it('sends DELETE to /chat/session', () => {
      service.clearSession().subscribe();
      const req = httpMock.expectOne(`${environment.apiUrl}/chat/session`);
      expect(req.request.method).toBe('DELETE');
      req.flush({});
    });
  });

  // ── device-id header ─────────────────────────────────────────────────────────

  describe('x-device-id header', () => {
    it('is always sent with the device UUID', () => {
      service.health().subscribe();
      const req = httpMock.expectOne(`${environment.apiUrl}/health`);
      expect(req.request.headers.has('x-device-id')).toBe(true);
      expect(req.request.headers.get('x-device-id')!.length).toBeGreaterThan(0);
      req.flush({});
    });

    it('reflects a directly set deviceId', () => {
      (service as any).deviceId = 'device-abc-123';
      service.health().subscribe();
      const req = httpMock.expectOne(`${environment.apiUrl}/health`);
      expect(req.request.headers.get('x-device-id')).toBe('device-abc-123');
      req.flush({});
    });
  });
});
