"""
Real-time terminal + browser (SSE) progress view for Omniverse scraping & indexing.

Zero external dependencies — uses Python stdlib (`http.server`, `threading`, `json`).
Supports:
  - Live single-line ANSI progress bar in the terminal (rate, ETA, continuity breakdown)
  - Live browser dashboard at http://localhost:8090 fed via Server-Sent Events (/events)
"""

import sys
import json
import time
import threading
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


_DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Omniverse — Live Pipeline Progress</title>
<style>
  :root { --bg:#0b0714; --card:#140e24; --border:#2a1f47; --accent:#a855f7; --cyan:#22d3ee; --text:#f3f0ff; --muted:#9489b5; --err:#f43f5e; }
  * { box-sizing:border-box; margin:0; padding:0; }
  body { font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif; background:var(--bg); color:var(--text); padding:24px; max-width:920px; margin:0 auto; }
  h1 { font-size:20px; letter-spacing:.04em; display:flex; align-items:center; gap:10px; margin-bottom:18px; }
  .badge { font-size:11px; padding:3px 9px; border-radius:99px; background:rgba(168,85,247,.18); color:var(--accent); border:1px solid rgba(168,85,247,.4); text-transform:uppercase; }
  .badge.done { background:rgba(34,197,94,.18); color:#4ade80; border-color:rgba(34,197,94,.4); }
  .card { background:var(--card); border:1px solid var(--border); border-radius:12px; padding:18px; margin-bottom:16px; }
  .bar-wrap { height:14px; background:#1f1736; border-radius:99px; overflow:hidden; margin:10px 0 6px; }
  .bar { height:100%; width:0%; background:linear-gradient(90deg,var(--accent),var(--cyan)); transition:width .25s ease; }
  .row { display:flex; justify-content:space-between; font-size:13px; color:var(--muted); }
  .grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:12px; margin-top:14px; }
  .stat { background:#100b1d; border:1px solid var(--border); border-radius:10px; padding:12px; }
  .stat .label { font-size:11px; color:var(--muted); text-transform:uppercase; letter-spacing:.05em; }
  .stat .val { font-size:22px; font-weight:700; margin-top:4px; }
  .cont-list { display:flex; flex-wrap:wrap; gap:8px; margin-top:10px; }
  .pill { font-size:12px; padding:4px 10px; border-radius:8px; background:#1d1433; border:1px solid var(--border); }
  .pill b { color:var(--cyan); margin-left:6px; }
  .feed { max-height:280px; overflow-y:auto; font-family:ui-monospace,Consolas,monospace; font-size:12px; line-height:1.6; }
  .feed-item { padding:3px 0; border-bottom:1px solid rgba(255,255,255,.04); display:flex; gap:10px; }
  .feed-item .tag { color:var(--accent); min-width:95px; }
  .feed-item.err .msg { color:var(--err); }
</style>
</head>
<body>
  <h1>OMNIVERSE <span class="badge" id="status">running</span></h1>
  <div class="card">
    <div class="row"><strong id="taskTitle">Connecting...</strong><span id="pct">0%</span></div>
    <div class="bar-wrap"><div class="bar" id="bar"></div></div>
    <div class="row"><span id="current">Waiting for events...</span><span id="eta">ETA --</span></div>
    <div class="grid">
      <div class="stat"><div class="label">Processed</div><div class="val" id="done">0 / 0</div></div>
      <div class="stat"><div class="label">Chunks</div><div class="val" id="chunks">0</div></div>
      <div class="stat"><div class="label">Speed</div><div class="val" id="rate">0/s</div></div>
      <div class="stat"><div class="label">Errors</div><div class="val" id="errors">0</div></div>
    </div>
    <div class="cont-list" id="continuities"></div>
  </div>
  <div class="card">
    <div class="row" style="margin-bottom:8px;"><strong>Live Activity Feed</strong><span id="elapsed">0s</span></div>
    <div class="feed" id="feed"></div>
  </div>
<script>
const es = new EventSource('/events');
const fmt = s => s < 60 ? `${Math.round(s)}s` : `${Math.floor(s/60)}m ${Math.round(s%60)}s`;
es.onmessage = e => {
  const d = JSON.parse(e.data);
  document.getElementById('taskTitle').textContent = `${d.stage.toUpperCase()} — ${d.universe}`;
  const st = document.getElementById('status');
  st.textContent = d.status;
  st.className = 'badge' + (d.status === 'done' ? ' done' : '');
  const pct = d.total > 0 ? Math.min(100, (d.completed / d.total) * 100) : 0;
  document.getElementById('pct').textContent = pct.toFixed(1) + '%';
  document.getElementById('bar').style.width = pct + '%';
  document.getElementById('current').textContent = d.current || '';
  document.getElementById('done').textContent = `${d.completed} / ${d.total}`;
  document.getElementById('chunks').textContent = d.chunks;
  document.getElementById('rate').textContent = `${d.rate.toFixed(1)}/s`;
  document.getElementById('errors').textContent = d.errors;
  document.getElementById('elapsed').textContent = 'Elapsed ' + fmt(d.elapsed);
  document.getElementById('eta').textContent = d.eta != null ? 'ETA ' + fmt(d.eta) : 'ETA --';
  const cl = document.getElementById('continuities');
  cl.innerHTML = Object.entries(d.continuities || {}).map(([k,v]) => `<span class="pill">${k}<b>${v}</b></span>`).join('');
  const feed = document.getElementById('feed');
  feed.innerHTML = (d.recent || []).slice().reverse().map(r =>
    `<div class="feed-item ${r.error ? 'err' : ''}"><span class="tag">[${r.tag}]</span><span class="msg">${r.message}</span></div>`
  ).join('');
};
</script>
</body>
</html>
"""


class ProgressTracker:
    """Thread-safe progress tracker with live ANSI terminal output + optional SSE web UI."""

    def __init__(self, stage: str, universe: str, total: int = 0,
                 web: bool = False, port: int = 8090) -> None:
        self.stage     = stage
        self.universe  = universe
        self.total     = total
        self.completed = 0
        self.chunks    = 0
        self.errors    = 0
        self.status    = "running"
        self.current   = "Initializing..."
        self.started   = time.time()
        self.continuities: dict[str, int] = {}
        self.recent: deque[dict] = deque(maxlen=40)

        self._lock   = threading.Lock()
        self._cond   = threading.Condition(self._lock)
        self._seq    = 0
        self._server: ThreadingHTTPServer | None = None
        self.url: str | None = None

        if web:
            self._start_web(port)

    def set_total(self, total: int, current: str = "") -> None:
        with self._cond:
            self.total = total
            if current:
                self.current = current
            self._seq += 1
            self._cond.notify_all()
        self._render_terminal()

    def update(self, *, completed_delta: int = 0, chunks_delta: int = 0,
               continuity: str | None = None, current: str | None = None,
               log_tag: str | None = None, log_msg: str | None = None,
               error: bool = False) -> None:
        with self._cond:
            self.completed += completed_delta
            self.chunks    += chunks_delta
            if error:
                self.errors += 1
            if continuity:
                self.continuities[continuity] = self.continuities.get(continuity, 0) + max(chunks_delta, 1)
            if current is not None:
                self.current = current
            if log_msg:
                self.recent.append({
                    "tag"    : log_tag or continuity or self.stage,
                    "message": log_msg,
                    "error"  : error,
                })
            self._seq += 1
            self._cond.notify_all()
        self._render_terminal()

    def finish(self, message: str = "Complete") -> None:
        with self._cond:
            self.status  = "done"
            self.current = message
            self._seq += 1
            self._cond.notify_all()
        self._render_terminal(final=True)

    def snapshot(self) -> dict:
        with self._lock:
            elapsed = max(0.001, time.time() - self.started)
            rate = self.completed / elapsed
            remaining = max(0, self.total - self.completed)
            eta = (remaining / rate) if (rate > 0 and self.total > 0 and self.status != "done") else 0.0
            return {
                "stage"       : self.stage,
                "universe"    : self.universe,
                "status"      : self.status,
                "total"       : self.total,
                "completed"   : self.completed,
                "chunks"      : self.chunks,
                "errors"      : self.errors,
                "current"     : self.current,
                "elapsed"     : round(elapsed, 2),
                "rate"        : round(rate, 2),
                "eta"         : round(eta, 1) if self.total > 0 else None,
                "continuities": dict(self.continuities),
                "recent"      : list(self.recent),
            }

    def _render_terminal(self, final: bool = False) -> None:
        snap = self.snapshot()
        total = snap["total"]
        done  = snap["completed"]
        pct   = (done / total * 100.0) if total > 0 else 0.0
        width = 24
        filled = int(width * min(1.0, done / total)) if total > 0 else 0
        bar = "#" * filled + "-" * (width - filled)
        cont_str = " ".join(f"{k}:{v}" for k, v in snap["continuities"].items())
        eta_str = f"ETA {snap['eta']:.0f}s" if snap["eta"] is not None else "ETA --"
        cur = (snap["current"] or "")[:32]
        line = (
            f"\r[{self.universe}:{self.stage}] [{bar}] {pct:5.1f}% "
            f"{done}/{total} | chunks:{snap['chunks']} | {snap['rate']:.1f}/s | {eta_str}"
        )
        if cont_str:
            line += f" | {cont_str}"
        if cur:
            line += f" | {cur}"
        sys.stdout.write(line.ljust(115))
        if final:
            sys.stdout.write("\n")
        sys.stdout.flush()

    def _start_web(self, port: int) -> None:
        tracker = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return  # silence HTTP access logs so terminal bar stays clean

            def do_GET(self):
                if self.path == "/" or self.path.startswith("/?"):
                    body = _DASHBOARD_HTML.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif self.path == "/status":
                    body = json.dumps(tracker.snapshot()).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif self.path == "/events":
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Connection", "keep-alive")
                    self.end_headers()
                    last_seq = -1
                    try:
                        while True:
                            with tracker._cond:
                                if tracker._seq == last_seq:
                                    tracker._cond.wait(timeout=1.0)
                                last_seq = tracker._seq
                            payload = f"data: {json.dumps(tracker.snapshot())}\n\n".encode("utf-8")
                            self.wfile.write(payload)
                            self.wfile.flush()
                            if tracker.status == "done":
                                break
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        pass
                else:
                    self.send_response(404)
                    self.end_headers()

        try:
            self._server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
            self._server.daemon_threads = True
            t = threading.Thread(target=self._server.serve_forever, daemon=True)
            t.start()
            actual_port = self._server.server_address[1]
            self.url = f"http://127.0.0.1:{actual_port}"
            print(f"Live progress UI -> {self.url}")
        except OSError as e:
            print(f"Could not start web UI on port {port}: {e}")

    def close(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
