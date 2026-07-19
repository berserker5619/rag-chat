# Unified App — Architecture

Two personas (OtakuAI and Dark Archive) share a single codebase, single API server, and single ngrok tunnel. Persona is selected by URL path prefix and Angular build configuration.

---

## System Overview

```
  OtakuAI APK                          Dark Archive APK
  com.otakuai.app                       com.darkarchive.app
  Ionic + Capacitor                     Ionic + Capacitor
  Universe tabs (7 tabs)                Single chat mode
  apiUrl: .../otakuai                   apiUrl: .../darkarchive
  socketPath: /otakuai/socket.io        socketPath: /darkarchive/socket.io
       |                                      |
       +------------------+-------------------+
                          | HTTPS
                          v
             ngrok  precisely-nearby-foal.ngrok-free.app
                          |
                          | HTTP localhost:3001
                          v
                    unified-api  (Express :3001)
                    /:persona(otakuai|darkarchive)
                    - injects req.appId, req.appConfig
                    - injects req.User, req.ChatSession, req.rag
                    - REST: /auth/*, /chat, /health
                    - Socket.IO: /otakuai/socket.io
                                 /darkarchive/socket.io
                    - OtakuAI: LRU cache + request queue
                          |
          +---------------+---------------+
          |               |               |
          v               v               v
  onepiece-rag      foundation-rag      MongoDB
  FastAPI :8000      FastAPI :8001       - otakuai db
  6-universe anime   Dark Archive        - foundation db
  RAG + ReAct        RAG + ReAct         - unified_sessions db
  agent              agent
          |               |
          v               v
  Ollama :11434     Ollama :11434
  nomic-embed-text  nomic-embed-text
  (embeddings)      (embeddings)
          |               |
          v               v
  Groq API          Groq API
  llama-3.3-70b     llama-3.3-70b
  (LLM)             (LLM)
```

---

## Personas

| | OtakuAI | Dark Archive |
|---|---|---|
| Path prefix | `/otakuai` | `/darkarchive` |
| Socket.IO path | `/otakuai/socket.io` | `/darkarchive/socket.io` |
| MongoDB DB | `otakuai` | `foundation` |
| RAG service | `localhost:8000` | `localhost:8001` |
| Universe tabs | Yes (7 tabs) | No |
| Cache (LRU 300s) | Yes | No |
| Queue (max 2) | Yes | No |
| Android app ID | `com.otakuai.app` | `com.darkarchive.app` |
| Theme | Blue / cyan | Red / terminal |
| App name | OtakuAI | Dark Archive |

---

## unified-api

Single Express server on port 3001. Each request is routed through a persona middleware that injects per-persona dependencies into `req` so all downstream route handlers are persona-agnostic.

**Startup sequence (`server.js`):**
1. `connectAll(configs)` — opens two Mongoose connections in parallel (one per persona DB)
2. `http.createServer(app)` → `initSocket(server)` — creates two Socket.IO instances
3. `server.listen(3001)`

**Per-persona middleware chain (`app.js`):**
```
/:persona(otakuai|darkarchive)
  → personaMiddleware      injects req.appId, req.appConfig
  → dbMiddleware           injects req.User, req.ChatSession from correct Mongoose connection
  → ragMiddleware          injects req.rag (axios client bound to persona's RAG URL)
  → [cache]                only if appConfig.hasCache
  → [queue]                only if appConfig.hasQueue
  → authSession            shared session store (unified_sessions MongoDB collection)
  → routes (auth, chat, health)
```

**`src/config/db.js`:**
- Calls `mongoose.createConnection()` per persona at startup
- Registers User + ChatSession models on each connection: `conn.model('User', schema)`
- `getModel(appId, 'User')` returns the model bound to that persona's connection

**`src/middleware/cache.js` / `queue.js`:**
- Exported as factories: `createCache(cfg)`, `createQueue(cfg)`
- Each persona gets its own LRU/queue instance (no cross-contamination)

**`src/services/rag.js`:**
- Maintains a `clients` map keyed by RAG URL
- All exported functions take `ragUrl` as first arg: `health(ragUrl)`, `chatStream(ragUrl, q, hist, universe)`

**`src/socket/index.js`:**
- `initSocket(server, authSession, corsOptions)` creates one `new Server()` per persona
- Each instance gets `path: /${appId}/socket.io`
- Handlers use `socket.request.appId` to look up the correct RAG service and DB models

---

## unified-app (Ionic Angular)

Single Angular project with persona-specific build configurations in `angular.json`.

**Build configs:**
| Config | Environment file | Produces |
|---|---|---|
| `production` (default) | `environment.prod.ts` | Dark Archive prod APK |
| `development` | `environment.ts` | Dark Archive dev server |
| `otakuai` | `environment.otakuai.ts` | OtakuAI dev server |
| `production-otakuai` | `environment.otakuai.prod.ts` | OtakuAI prod APK |

**`environment.*.ts` shape:**
```ts
{
  production : boolean,
  apiUrl     : string,   // e.g. 'https://.../otakuai' or 'http://localhost:3001/darkarchive'
  appSecret  : string,
  socketPath : string,   // e.g. '/otakuai/socket.io'
  persona    : Persona,  // title, theme, hasUniverses, universes, chips, ...
}
```

**`ChatService` socket init:**
```ts
const origin = new URL(environment.apiUrl).origin;
this.socket = io(origin, { path: environment.socketPath, withCredentials: true });
```

**Home page conditional rendering:**
- Universe tab bar: `*ngIf="persona.hasUniverses"`
- Chat chips: loaded from `persona.sampleChips` / `persona.agentChips`
- Title: rendered from `persona.titleParts`

---

## Android Build — Dual APK

Both APKs are built from the same Android project. Before each build, a PowerShell script swaps:

| File | OtakuAI | Dark Archive |
|---|---|---|
| `build.gradle` → `applicationId` | `com.otakuai.app` | `com.darkarchive.app` |
| `values/strings.xml` → `app_name` | `OtakuAI` | `Dark Archive` |
| `mipmap-*/ic_launcher_foreground.png` | `*_otakuai.png` | `*_dark.png` |
| `values/ic_launcher_background.xml` | `#0A0A14` | `#140000` |

**`namespace` in `build.gradle` stays `com.otakuai.app` always** — it determines the Java source package (`MainActivity` is in `com.otakuai.app`). Changing `namespace` causes `ClassNotFoundException` at launch because Android resolves `.MainActivity` against the namespace.

**Adaptive icons (API 26+):**
- `mipmap-anydpi-v26/ic_launcher.xml` references `ic_launcher_foreground` + `ic_launcher_background`
- Foreground canvas: 108dp; icon drawn at 75% (safe zone, per Material guidelines)
- Generated at mdpi=108px, hdpi=162px, xhdpi=216px, xxhdpi=324px, xxxhdpi=432px
- Stored variants committed alongside: `ic_launcher_foreground_otakuai.png` and `ic_launcher_foreground_dark.png`

**Build sequence (via `start-unified.ps1` helpers):**
```
ng build --configuration=production[-otakuai]
npx cap sync android
# swap persona files (strings.xml, applicationId, foreground PNGs, bg color)
cd android && .\gradlew assembleDebug
adb uninstall <old-package>   # required — debug key differs from release
adb install app-debug.apk
# restore Android project to OtakuAI defaults
```

---

## RAG Services

### onepiece-rag (OtakuAI) — FastAPI :8000

6 anime universes; hybrid retrieval per universe; cross-universe merge for `universe=all`.

| Universe | Chunks | Chunk size |
|---|---|---|
| One Piece | 67,328 | 400 words |
| Naruto | 26,477 | 400 words |
| Bleach | 23,119 | 400 words |
| Attack on Titan | 12,134 | 400 words |
| Tokyo Ghoul | 6,537 | 400 words |
| Death Note | 4,455 | 200 words |
| **Total** | **140,050** | |

**Retrieval:** BM25 + ChromaDB vector (nomic-embed-text via Ollama) → RRF merge → CrossEncoder reranker

**LLM:** Groq API, `llama-3.3-70b-versatile` (~300–500 tok/s)

**Agent:** ReAct loop, tools: `lookup(name)`, `search_wiki(query)`, max 8 steps

### foundation-rag (Dark Archive) — FastAPI :8001

Foundation-specific knowledge base (manga/comics). Same retrieval architecture, single collection.

---

## Data Flow — Chat Message

```
User types message in app
  → ChatService.sendMessage()
  → socket.emit('chat', { question, history, universe? })

unified-api socket handler (path /:appId/socket.io):
  → reads req.ChatSession, req.rag from socket.request
  → loads history from ChatSession.findOne({ userId, universe })
  → req.rag.chatStream(question, history, universe)
    → POST /:persona-rag-url/chat/stream
    → FastAPI: retrieve → LLM → SSE token stream
  → socket.emit('token', chunk) for each token
  → socket.emit('sources', sources) on completion
  → socket.emit('done')
  → ChatSession.append(userId, question, answer, universe)
```

---

## Auth Flow

Same across both personas (routes under `/:persona/auth/*`):

```
Register/Login:
  POST /:persona/auth/register|login
    → BFF creates session (unified_sessions MongoDB)
    → Set-Cookie: unified.sid (HttpOnly, Secure, SameSite=None, 7d)
    → returns user profile

Session check (app start):
  GET /:persona/auth/me → 200 (cookie) or 401 (guest)

Guest history:
  x-device-id header (UUID from localStorage)
  ChatSession keyed by deviceId

Login → merge guest history:
  POST /:persona/auth/link-session { deviceId }
    → ChatSession.transferGuest(deviceId, userId)
    → returns merged history
```

---

## Local Services

| Service | Port | Required for |
|---|---|---|
| unified-api | 3001 | Everything |
| onepiece-rag | 8000 | OtakuAI chat/agent |
| foundation-rag | 8001 | Dark Archive chat/agent |
| MongoDB | 27017 | Auth, chat history |
| Ollama | 11434 | Embeddings (nomic-embed-text) |
| ngrok | — | Mobile APK (fixed domain) |

**Start everything:**
```powershell
.\start-unified.ps1 -App otakuai      # OtakuAI only
.\start-unified.ps1 -App darkarchive  # Dark Archive only
.\start-unified.ps1 -App both         # Both personas
```

---

## Key Design Decisions

| Decision | Why |
|---|---|
| Single server, path-prefix routing | One ngrok URL serves both personas; no proxy needed; simpler ops |
| Two Mongoose connections (not two servers) | Each persona needs its own DB; one process is easier to manage |
| `namespace` stays `com.otakuai.app` always | Java source files are in that package; changing namespace breaks `MainActivity` resolution |
| Separate Socket.IO paths per persona | Clients connect to the right handler based on socketPath in environment |
| `apiUrl` includes persona prefix | `new URL(apiUrl).origin` extracts socket host; the path suffix is only used for HTTP |
| Adaptive icon foregrounds stored as `_otakuai` / `_dark` variants | Swap without re-generating; Gradle build restores to OtakuAI defaults after each dark build |
| `assembleDebug` not `assembleRelease` | Debug APK is auto-signed; release requires keystore setup |
| Groq for LLM, Ollama for embeddings | Groq has no embedding models; nomic-embed-text is fast and local |
| Socket.IO for streaming (not SSE) | `EventSource` / `ReadableStream` silently fails on Capacitor Android WebView |
