# Unified App — Dev Log

---

## 2026-06-13

### Added ReAct Agent (Phases 1–5)

**New files:**
- `onepiece-rag/tools.py` — 4 tools wrapping `_retrieve()`: search_wiki, get_character, get_arc, get_devil_fruit
- `onepiece-rag/agent_prompt.py` — ReAct system prompt, build_agent_prompt(), build_synthesis_prompt()
- `onepiece-rag/agent.py` — ReAct core loop (generator), MAX_STEPS=8

**server.py changes:**
- `init_tools(_retrieve)` called at end of lifespan
- `AGENT_TIMEOUT = 600` added (separate from REQUEST_TIMEOUT = 120)
- `POST /agent` endpoint — full agent run
- `POST /agent/stream` endpoint — SSE streaming

**Bugs fixed during testing:**
1. LLM skipped tools → code guard rejecting FINAL_ANSWER before first tool call
2. LLM faked OBSERVATION content → stop sequence `["OBSERVATION:"]` in Ollama options
3. LLM repeated same tool call forever → repetition detector + redirect injection
4. THOUGHT-only loops after ≥2 searches → early break, jump to synthesis
5. Forced final answer output garbage → `build_synthesis_prompt()` (plain prompt, no ReAct format)
6. Agent timeout on multi-tool questions → AGENT_TIMEOUT = 600s

**Status:** Agent working. Simple questions (1 tool call) work perfectly. Medium questions (2-3 tools) work via synthesis fallback. Complex 4+ tool questions hit MAX_STEPS but still produce reasonable answers.

---

## 2026-06-13 (continued)

### Phase 6 — Ionic UI (Agent Reasoning Steps)

**Express BFF changes:**
- `rag.js` — added `agentStream()` with 600s timeout
- `chat.js` — added `POST /chat/agent/stream` route, pipes FastAPI SSE through

**Angular changes:**
- `chat.service.ts` — added `AgentStep` interface, `agentMode$` observable, `toggleAgentMode()`, `sendAgentMessage()` with SSE streaming
- `home.page.ts` — agent mode toggle, `expandedSteps` set, `countSearches()`, routes `send()` to agent or chat based on mode
- `home.page.html` — ⚡ toolbar button, orange agent mode bar, live step display (thought/action/observation), collapsed "N wiki searches" summary with expand/collapse
- `home.page.scss` — agent bar, step colors (purple thoughts, yellow actions, green observations), spinner, analyzing dots, collapsed summary styles
- `angular.json` — raised `anyComponentStyle` budget from 4kb to 10kb

### Agent Bug Fixes (found during live testing)

1. **LLM skipped tools** → code guard rejecting FINAL_ANSWER if tool_calls_made == 0
2. **LLM faked OBSERVATIONs** → stop sequence `["OBSERVATION:"]` in Ollama options
3. **LLM repeated same tool call** → repetition detector injects redirect
4. **THOUGHT-only loops** → early break after ≥2 real searches + synthesis
5. **Off-topic searches** (searched Luffy when asked about Shanks) → `_max_searches()`: 1 search for simple questions, 2 for comparison questions (detected via keywords). Hard cap breaks to synthesis immediately after limit hit.
6. **Cluttered reasoning view** → filtered thoughts from expanded step list, only action + observation shown
7. **"Searched N sources" misleading** → renamed to "N wiki searches"
8. **Agent timeout** → `AGENT_TIMEOUT = 600s` separate from `REQUEST_TIMEOUT = 120s`

### APK Build

- Production build → `npx cap sync android` → `gradlew assembleRelease`
- Old keystore password lost — generated new keystore (`onepiece.jks`, alias: onepiece, password: onepiece123)
- Signed APK: `L:\LLM\onepiece-app\android\app\release\app-release.apk` (3.46 MB)
- Requires uninstall of old APK before installing (signature changed)

**Status:** All 6 phases complete. APK ready for S20+.

---

## 2026-06-14

### Switched LLM from llama3.2:3b to mistral:latest

**Why:** llama3.2:3b struggled with 3+ tool planning — entered THOUGHT loops after 2 searches. Mistral (4.4GB, already downloaded) has significantly better ReAct compliance.

**Change:** `config.py` — `CHAT_MODEL = "mistral:latest"`

**Improvement observed:** Multi-character ranking questions (3 subjects) now correctly execute 3 searches instead of falling back after 2. Answer quality noticeably better — direct rankings with evidence rather than hedging.

**APK:** No rebuild needed — model runs server-side. Existing APK (3.46 MB, signed 2026-06-13) unchanged.

---

## 2026-06-14 (continued)

### Refactored agent tools + added conversation memory

**Tools (tools.py):**
- Replaced 7 specialized tools (get_character, get_arc, get_devil_fruit, get_ship, get_location, get_organization, search_wiki) with 2 generic tools
- `lookup(name)` — works for ANY named entity. Runs two searches (bare name + enriched query), merges all candidates via RRF, reranks once. ~380ms extra latency vs single search, negligible vs LLM inference time
- `search_wiki(query)` — for general concepts, rankings, events without a specific named subject
- Reasoning: specialized tools don't scale (One Piece has hundreds of entity types). Two tools cover everything

**Conversation memory (server.py, agent.py, agent_prompt.py, chat.js, rag.js):**
- AgentRequest now accepts history: List[Message]
- History passed through: Express session → FastAPI → run_agent() → build_agent_prompt()
- Last 3 conversation turns prepended to agent prompt (compact format, answers truncated to 200 chars)
- chat.js agent route now parses SSE stream to capture final_answer and saves to session
- Enables follow-up questions like "what about its awakening?" without re-stating context

**Switched LLM from mistral:latest to qwen2.5:14b (9GB):**
- Why: Mistral hedged on comparisons ("ranking cannot be established") despite synthesis prompt saying "make a call"
- qwen2.5:14b is explicitly trained for instruction following and tool use
- Result: direct answers ("Kaido is stronger") vs Mistral's hedging
- Hardware: AMD Ryzen 7 8845HS, 32GB RAM — model runs comfortably on CPU
- Inference speed: ~3-5 tokens/sec (slower than Mistral 7B but quality trade-off is worth it)

---

## 2026-06-14 (continued)

### Switched LLM from local qwen2.5:14b to Groq API

**Why:** qwen2.5:14b runs at 3-5 tokens/sec on CPU. Groq API (free tier) runs llama-3.3-70b-versatile at 300-500 tokens/sec — 100x faster, much higher quality, no local GPU needed.

**Changes:**
- `config.py` — `CHAT_MODEL = "llama-3.3-70b-versatile"`, `GROQ_API_KEY` added
- `agent.py` — switched from `ollama.chat()` to Groq SDK client (`groq.Groq`)
- `server.py` — `_generate()` and `_generate_stream()` use Groq SDK, updated SSE streaming loop (`chunk.choices[0].delta.content` vs `chunk.get('response')`)

**Groq free tier limits:** 14,400 requests/day, 500,000 tokens/day — more than sufficient for a side project.

**Embedding stays local:** nomic-embed-text via Ollama (no network call for retrieval).

---

### Replaced Ngrok with Cloudflare Tunnel

**Why:** Ngrok free tier has browser warning popup and changes URL on restart. Cloudflare Tunnel is free, no popup, HTTPS by default.

**Setup:**
- Installed cloudflared via winget (`C:\Program Files (x86)\cloudflared\cloudflared.exe`)
- Quick tunnel: `cloudflared tunnel --url http://localhost:3000 --no-autoupdate`
- Current tunnel URL: `https://nylon-caps-network-ericsson.trycloudflare.com`
- APK rebuilt and signed with new URL

**Scripts added:**
- `L:\LLM\start-all.ps1` — starts FastAPI + Express + Cloudflare tunnel, prints tunnel URL, warns if URL changed since APK was built
- `L:\LLM\build-apk.ps1` — full APK rebuild pipeline (Angular build → cap sync → Gradle → sign)

**Keystore:** regenerated (old one lost). `android/app/onepiece.jks`, alias: onepiece, password: onepiece123.
Note: new signature required uninstall of old APK before installing new one.

**Tunnel URL stability:** URL changes on cloudflared restart. Rebuild APK with `build-apk.ps1` when URL changes.

---

## 2026-06-14 (continued)

### Pushed to GitHub

**Repo:** https://github.com/nizamudeen5619/onepiece-ai (private)

**What's committed (118 files):**
- `onepiece-rag/` — FastAPI server, agent, tools, prompts, build scripts
- `onepiece-api/` — Express BFF (session, routing, SSE)
- `onepiece-app/` — Ionic Angular source + Android project
- `start-all.ps1`, `build-apk.ps1`, `devlog.md`, `architecture.md`

**What's gitignored (sensitive / large / generated):**
- `.env` — Groq API key (stays on machine)
- `onepiece.jks` — keystore
- `ngrok.yml` — ngrok auth token
- `onepiece_data.json` — 57MB raw wiki data
- `onepiece_chroma_db/` — vector DB (regenerate with build_index.py)
- `node_modules/`, Android build artifacts, Angular www/

**Config change:** `config.py` now reads `GROQ_API_KEY` from `.env` via python-dotenv instead of hardcoding it. Both `server.py` and `agent.py` call `load_dotenv()` on startup.

**To clone and run on a new machine:**
1. `git clone https://github.com/nizamudeen5619/onepiece-ai`
2. Create `onepiece-rag/.env` with `GROQ_API_KEY=your_key`
3. Run `pip install -r requirements.txt` + `npm install` in each dir
4. Rebuild the ChromaDB index with `python build_index.py`

---

### Switched back from Cloudflare Tunnel to ngrok

**Why:** Ngrok free tier browser warning was already fixed via `ngrok-skip-browser-warning` header in ngrok.yml. Cloudflare quick tunnel changes URL on every restart requiring an APK rebuild each time. Ngrok fixed domain (`precisely-nearby-foal.ngrok-free.app`) never changes — no rebuilds needed.

**Changes:**
- `environment.prod.ts` — reverted to `https://precisely-nearby-foal.ngrok-free.app`
- `start-all.ps1` — updated to start ngrok instead of cloudflared
- APK rebuilt and signed with ngrok URL

**Status:** App working end-to-end. Agent mode confirmed working on device (2 wiki searches, sources shown).

---

## 2026-06-21

### Expanded to 6 anime universes (Naruto, Bleach, AOT, Tokyo Ghoul, Death Note)

**New universes added:**
- Naruto: 26,477 chunks (naruto.fandom.com)
- Bleach: 23,119 chunks (bleach.fandom.com)
- Attack on Titan: 12,134 chunks (attackontitan.fandom.com)
- Tokyo Ghoul: 6,537 chunks (tokyoghoul.fandom.com)
- Death Note: 4,455 chunks (deathnote.fandom.com, 200-word chunks for finer retrieval)

**Total knowledge base: 140,050 chunks across 6 universes**

**New files:**
- `onepiece-rag/scrape_wiki.py` — MediaWiki scraper for any fandom wiki; `--chunk-size` flag added for per-anime tuning
- `onepiece-rag/build_index_anime.py` — indexes any anime's chunk JSON into its own ChromaDB collection
- `onepiece-rag/fix_failed.py` — re-embeds failed chunks (rechunks oversized ones to 200 words + recursive halving)
- `onepiece-app/generate_icon.py` — generates neon torii gate app icon at 1024×1024 master + all Android mipmap sizes

**config.py changes:**
- `SUPPORTED_UNIVERSES` dict maps each anime key to chroma_dir, collection name, data file, display name
- All six universes registered: onepiece, naruto, bleach, aot, tokyoghoul, deathnote

**server.py changes:**
- Loads all 6 ChromaDB collections + BM25 indexes at startup
- `VALID_UNIVERSE` literal type updated to include tokyoghoul and deathnote
- `_universe_display()` updated for all 6 universes
- Per-universe hybrid retrieval (vector + BM25 + RRF + reranking), cross-universe RRF merge for universe=all

**App (Angular) changes:**
- `chat.service.ts` — Universe type extended; universe BehaviorSubject drives all requests
- `home.page.ts` — 7 universe tabs (All + 6 anime), each with emoji and 3 chip questions; harder cross-universe agent mode chips for All tab
- App icon: neon torii gate — vivid purple→pink gradient, white gate with cyan/pink glow, gold sparkle, manga speed lines

**Bug fixes:**
- **Universe filter silently dropped** — `universe` field was never forwarded from Express BFF → FastAPI on any route (`/chat`, `/chat/stream`, `/chat/agent/stream`). Every query defaulted to `all` regardless of selected tab. Fixed in `rag.js` and `chat.js`.
- **Agent 404** — app called `/agent/stream` but Express mounted it at `/chat/agent/stream`. Fixed in `chat.service.ts`.
- **Agent mode toast inverted** — toast fired before state updated. Fixed condition in `home.page.ts`.
- **Stats endpoint 404** — app called `/stats` but correct path is `/health/stats`. Fixed.
- **Death Note retrieval weak** — original scrape at 400-word chunks gave 3,640 chunks. Re-scraped with 200-word chunks → 4,455 chunks, finer retrieval. Previously failing questions (L's deduction, Near's plan) now answer correctly.

**API test results (post-fix): 20/20 questions passed**
- Easy: 6/6 | Medium: 6/6 | Hard: 6/6 | Cross-universe: 2/2

**Status:** All 6 universes live. Universe tab selection correctly scopes retrieval. Agent mode works across all universes.

---

## 2026-06-27

### UX polish + new features

**Session persistence + markdown rendering (a9432a3):**
- `chat.service.ts` — session ID persisted to `localStorage`; restored on app relaunch (no history loss on reopen)
- Agent streaming via Socket.IO added (replaced HTTP non-streaming agent endpoint)
- Markdown rendered in chat bubbles (marked.js): headers, bold, bullets, code blocks
- Retrieval fixes in `server.py`: better chunk deduplication, improved cross-universe merge

**Bookmarks + search history + share (8ed3b5d, 1700c80):**
- Bookmark any AI response — saved to `localStorage`, accessible via Bookmarks page (full-screen modal)
- Search history: last 20 queries stored, shown as chips when input is focused
- Share button on long-press (Capacitor Share API) — copies message or opens native share sheet
- Dark status bar on Android (matches app theme)
- Offline banner when network is lost (Network Information API + Angular async pipe)
- Toast notifications moved to top of screen (less intrusive)

**Rate-limit UI feedback + haptics + UX polish (8444bf5):**
- Rate limit errors shown as inline bubble (not just toast)
- Haptic feedback on send (Capacitor Haptics)
- Smarter agent: improved synthesis prompt forces direct answers, reduced hedging
- Session restore: messages loaded from SQLite on app start (no blank slate on reopen)
- Toolbar cleaned up (8ed3b5d): reduced font size, welcome actions hidden after first message

**Universe-aware cache + persist universe (7198196):**
- Universe selection persisted to `localStorage` — app reopens on the same tab
- Error bubbles instead of toasts for failed requests
- Character counter in input (shows X/500)
- Scroll-to-bottom FAB (appears when user has scrolled up)

---

## 2026-06-28

### Testing suite

**Unit tests — Karma → Jest (3ad0d2c):**
- Migrated Angular test runner from Karma to Jest
- 39 unit tests covering `ChatService`, `AuthService`, pipes, and components

**Integration tests (9e82330):**
- 32 integration tests across 3 suites: RAG API, Express BFF, and Angular service layer

**Time-rotating API key guard (8043fc6):**
- Express BFF: Groq API key rotated hourly using a deterministic hash of the current hour + shared secret
- Message history cap: last 50 messages per session (prevents unbounded growth)

**Appium E2E suite (8a28f65, a22403c, 88d2ed0, 51d4962, 16d49b4):**
- WebdriverIO + Appium E2E test suite in `onepiece-e2e/`
- 8 specs covering: app launch, universe switching, chat send/receive, agent mode, offline banner, auth flow
- 60/60 tests passing on Pixel_9_Pro emulator
- Fixed package ID mismatch and emulator config issues during setup

---

## 2026-06-29

### Socket.IO streaming + agent cross-universe search (2c038c7)

**Why:** Angular's `HttpClient` doesn't support SSE on Capacitor Android WebView (ReadableStream silently fails). Socket.IO uses WebSocket which works reliably.

**Changes:**
- `onepiece-api/src/socket/index.js` — `chat` and `agent` events replace all SSE endpoints; streams tokens as `token` events, sends sources as `sources` event, ends with `done`
- `onepiece-app/src/app/services/chat.service.ts` — Socket.IO client replaces `HttpClient` streaming calls; `sendMessage()` and `sendAgentMessage()` emit socket events and accumulate token stream
- Agent cross-universe search improved: when `universe=all`, agent now merges results from all 6 collections and annotates each chunk with its source universe

**Prior fix (1e029f2):** Temporary non-streaming HttpClient path that was added as a workaround. Removed once Socket.IO was confirmed stable.

---

### User auth, per-universe chat history, MongoDB persistence (59bca63)

**New backend packages:** express-session, connect-mongo, mongoose, bcrypt

**MongoDB User model (`src/models/user.js`):**
- Fields: username, email, passwordHash, profile (avatarUrl, favoriteUniverse), chatHistory[], createdAt, lastLoginAt
- `chatHistory` entries include `universe` field — each message tagged with its universe
- `appendHistory(question, answer, universe)` method — capped at 100 entries

**Auth routes (`src/routes/auth.js`):**
- `POST /auth/register` — creates user, sets HttpOnly session cookie
- `POST /auth/login` — verifies password, sets cookie, returns profile + last 20 history entries
- `GET /auth/me` — session cache (no DB roundtrip for status checks)
- `PUT /auth/profile` — update username / avatar / favorite universe
- `GET /auth/history` — last 50 entries from MongoDB
- `POST /auth/link-session` — associates anonymous SQLite session with MongoDB user (HTTP call because Android WebView WebSocket handshakes don't reliably forward cookies)
- `POST /auth/logout` — destroys session, clears cookie

**Session middleware (`src/middleware/session.js`):**
- `addMessage()` updated to accept `universe` parameter
- For logged-in sessions: fires `user.appendHistory()` in the background after each Q&A pair
- `linkUser(sessionId, userId)` — stores userId on SQLite session row

**Angular (onepiece-app):**
- `AuthService` — BehaviorSubject for current user; `checkSession()` on app start; `login/register/logout/updateProfile/loadHistory()`
- Auth interceptor — adds `withCredentials: true` to all API requests
- Auth guard — protects `/profile` route
- Login / Register / Profile pages (Ionic UI)
- `ChatService` — per-universe `Map<Universe, Message[]>` storage; `setUniverse()` switches the emitted message list; `restoreMongoHistory()` loads and groups MongoDB history by universe on login; `clearAllMessages()` on logout; `linkSession()` HTTP call on login/app-start
- `distinctUntilChanged(map(u => u?.id))` replaces `pairwise()` — correctly fires for app-start-with-session, explicit login, and logout
- Sample question chips: per universe AND per mode (chat vs agent); tappable to send
- `CapacitorCookies.enabled: true` in `capacitor.config.ts` — patches Android WebView HTTP cookie jar

**Bugs fixed:**
- Empty state flash for logged-in users: `historyLoadedSubject.next(true)` now always called (even when history is empty)
- Chips hidden behind welcome message: moved to separate `*ngIf="isWelcomeOnly"` block
- 422 errors on non-All universe tabs: raised Pydantic `max_length` from 2000 → 10000; added `.slice(0, 9000)` truncation in `rag.js`
- SQLite restore racing with MongoDB restore: `restoreHistory()` skipped when `authService.isLoggedIn` is true

---

## 2026-06-30

### SQLite removed — MongoDB ChatSession + deviceId guest system

#### 1. SQLite removed, replaced with MongoDB ChatSession

`better-sqlite3` removed from `onepiece-api/package.json`. The old `src/middleware/session.js` (~200 lines of SQLite SessionStore logic — schema creation, `addMessage()`, `getMessages()`, `linkUser()`, session TTL cleanup) is replaced with a 5-line middleware that reads `req.deviceId` from the `x-device-id` request header.

New model: `onepiece-api/src/models/chatSession.js` — one MongoDB document per `(userId, universe)` pair. The `append()` static method uses `$push: { $each: [...], $slice: -100 }` to atomically append and cap at 100 messages with no extra reads. `transferGuest(guestId, userId)` runs a single `updateMany` to reassign all a guest's history documents to the real user on login.

`src/models/user.js` — removed the `chatHistory[]` embedded array and the `appendHistory()` method. User documents now only store account fields; all chat history lives in `chatsessions`.

#### 2. Guest deviceId system

Guests receive a client-generated UUID via `crypto.randomUUID()` stored in `localStorage('deviceId')`. The UUID is sent on every HTTP request as the `x-device-id` header and passed to Socket.IO via `socket.handshake.auth.deviceId`. Server-side user identity is resolved as `req.session?.userId || req.deviceId` (HTTP) and `socket.request.session?.userId || socket.handshake.auth.deviceId` (WebSocket).

On login, the app calls `POST /auth/link-session { deviceId }`, which calls `ChatSession.transferGuest(deviceId, userId)` then fetches history. The deviceId persists through logout — it is a device fingerprint, not a credential, so guests retain their local identity across sessions without needing an account.

#### 3. Bug fix — cross-device history not loading on login (ngrok GET interception)

Root cause: `GET /auth/history` is a simple GET request with no custom headers, so browsers do not send a CORS preflight OPTIONS request first. ngrok intercepts these browser-originated GET requests and returns its HTML browser warning page instead of forwarding to Express. The response has no CORS headers, so the browser blocks it with `status 0 Unknown Error`.

By contrast, `POST /auth/login` and `POST /auth/link-session` send `Content-Type: application/json`, which triggers a CORS preflight OPTIONS request that ngrok passes through cleanly — which is why login itself worked while history loading did not.

Fix: `authInterceptor` (`onepiece-app/src/app/interceptors/auth.interceptor.ts`) now adds `'ngrok-skip-browser-warning': 'true'` to every outgoing API request globally. One line change. This header tells ngrok to skip the interception page for all requests, regardless of method or User-Agent.

#### 4. UI — persistent collapsible intro/chips panel

Replaced the old `empty-state` div (only shown when no messages) and `welcome-chips` block (only shown after the welcome message) with a single `tips-panel` component that is always visible at the top of the message list. The panel has a header row (universe emoji + label + chevron icon) and a collapsible body containing the sample question chips. The panel auto-expands on fresh start and auto-collapses when the first real user message appears. Users can tap the header at any time to toggle it. Open/close is animated with a `max-height` CSS transition for a smooth feel.

---

## 2026-07-01

### CI/CD — GitHub Actions APK build pipeline

**New file:** `.github/workflows/build-apk.yml`

Automated the full APK build on every push to `main` via GitHub Actions (ubuntu-latest). Pipeline mirrors `build-apk.ps1`:

1. Angular production build (`npm ci --legacy-peer-deps`)
2. Capacitor sync (`npx cap sync android`)
3. Gradle assembleRelease
4. Fresh signing key generated per build via `keytool` (RSA 2048, validity 1 day)
5. APK signed with `apksigner`
6. Signed APK uploaded as artifact `otakuai-debug-<run_number>` (retained 30 days)

**Issues fixed during rollout:**
- `npm ci` failed — lockfile generated with Node 20, `@capacitor` requires Node ≥ 22. Bumped to Node 22, temporarily switched to `npm install`, then regenerated `package-lock.json` locally with Node 24 and restored `npm ci --legacy-peer-deps` (Angular peer dep conflict between minor versions requires `--legacy-peer-deps`)
- `invalid source release: 21` — Capacitor Android source target is Java 21, workflow was installing JDK 17. Bumped to JDK 21.
- `FileNotFoundException: app-release.apk` — `apksigner --out` dir doesn't exist on CI runner. Added `mkdir -p` before signing step.
- APK renamed from default `app-release.apk` to `otakuai-debug.apk`

**Key design decision — new key per build:** No keystore stored as a GitHub Secret. A fresh keypair is generated on each run, so no secrets are needed. Tradeoff: APK signature changes every build — requires `adb uninstall` before `adb install` (can't use `adb install -r`).

**Gradle caching:** `~/.gradle/caches` and `~/.gradle/wrapper` cached by Gradle file hash — speeds up subsequent builds.

**Status:** Pipeline green. Build time ~4 minutes. Artifact available under Actions → run → Artifacts.

---

## 2026-07-19

### Merged OtakuAI + Dark Archive into unified config-driven codebase

**Motivation:** Two parallel codebases (onepiece-api + foundation-api, onepiece-app + foundation-app) meant every bug fix and feature had to be applied twice. Both apps share identical architecture — only persona, data, and minor feature flags differ.

**New structure:**
```
unified-api/   ← replaces onepiece-api + foundation-api
unified-app/   ← replaces onepiece-app + foundation-app
onepiece-rag/  ← unchanged (OtakuAI, port 8000)
foundation-rag/ ← unchanged (Dark Archive, port 8001)
start-unified.ps1 ← replaces start-all.ps1
```

---

### unified-api — single server, dual persona routing

**Key architectural change:** Instead of two Express servers (ports 3000 + 3001) behind a proxy, one server on port 3001 routes both personas via `/:persona(otakuai|darkarchive)` path prefix.

**`src/config/index.js`:**
- Exports `configs` map with both persona configs (dbName, ragUrl, hasUniverses, hasCache, hasQueue)
- No `APP_ID` env var needed — server always serves both

**`src/config/db.js` (new):**
- Opens two Mongoose connections at startup via `connectAll(configs)`
- Registers User + ChatSession models on each connection
- `getModel(appId, 'User')` returns model bound to correct connection

**`src/app.js`:**
- Per-persona router injects `req.appId`, `req.appConfig`, `req.User`, `req.ChatSession`, `req.rag`
- Cache and queue created as factories (`createCache(cfg)`, `createQueue(cfg)`) — each persona gets its own instance
- OtakuAI gets cache + queue; Dark Archive gets neither

**`src/socket/index.js`:**
- Two Socket.IO instances, one per persona, with separate `path` options: `/${appId}/socket.io`

**`src/services/rag.js`:**
- Cached axios clients by URL; all functions take `ragUrl` as first param

**Auth session:**
- `authSession.js` now uses `unified_sessions` MongoDB DB (persona-agnostic)
- Sessions work across both personas (shared cookie)

---

### unified-app — Angular build configurations

**`angular.json` configurations:**
- `production` (default) → Dark Archive prod → `environment.prod.ts`
- `otakuai` → OtakuAI dev → `environment.otakuai.ts`
- `production-otakuai` → OtakuAI prod → `environment.otakuai.prod.ts`

**Environment files updated:**
- All four environments include `socketPath` field: `/otakuai/socket.io` or `/darkarchive/socket.io`
- Production environments point to ngrok: `https://precisely-nearby-foal.ngrok-free.app/{persona}`

**`chat.service.ts`:**
- Socket init extracts origin from `apiUrl` via `new URL(apiUrl).origin`
- Passes `environment.socketPath` explicitly to `io()` — required because both personas share the same domain

**`angular.json` bug fix:**
- `anyComponentStyle` budget raised from 4kb to 16kb in both `production` and `production-otakuai` configs
- `index` for `otakuai` and `production-otakuai` changed from string to `{input, output}` object — Angular was preserving the source filename (`index.otakuai.html`) instead of outputting `index.html`, breaking `cap sync android`

---

### Android — dual APK from single project

**Problem:** Two apps on one device need different package IDs and names, but share the same Java source.

**Solution:** Per-build PowerShell swaps 4 files before Gradle, restores after:
1. `build.gradle` → `applicationId` only (`com.otakuai.app` / `com.darkarchive.app`)
2. `values/strings.xml` → `app_name`
3. `mipmap-*/ic_launcher_foreground.png` → copy from `_otakuai` or `_dark` stored variant
4. `values/ic_launcher_background.xml` → `#0A0A14` or `#140000`

**Critical lesson — `namespace` vs `applicationId`:**
First build changed both `namespace` and `applicationId` to `com.darkarchive.app`. Result: `ClassNotFoundException: com.darkarchive.app.MainActivity` — Android resolves `.MainActivity` against `namespace`, so it looked for a class in the wrong package. Fix: `namespace` stays `com.otakuai.app` always (matches Java source), only `applicationId` changes.

**Custom adaptive icons:**
- Generated 108dp-canvas foreground PNGs using .NET `System.Drawing` in PowerShell
- Icon drawn at 75% of canvas (Material adaptive icon safe zone)
- Sizes: mdpi=108, hdpi=162, xhdpi=216, xxhdpi=324, xxxhdpi=432
- OtakuAI: dark blue background (`#0A0A14`), cyan torii gate icon
- Dark Archive: dark red background (`#140000`), dark variant icon
- Both `_otakuai` and `_dark` PNG variants committed alongside active `ic_launcher_foreground.png`

**BOM issue:** PowerShell 5.1 `Set-Content -Encoding UTF8` adds a UTF-8 BOM. Gradle rejects BOM in `build.gradle`. Fix: use `[System.IO.File]::WriteAllText(path, content, New-Object System.Text.UTF8Encoding $false)` for all Android file writes.

**Install notes:**
- Use `assembleDebug` (auto-signed with debug key) — no keystore needed
- `adb uninstall <package>` required before reinstall when signature changes (`INSTALL_FAILED_UPDATE_INCOMPATIBLE`)

**Status:** Both APKs installed on physical device. OtakuAI (`com.otakuai.app`) and Dark Archive (`com.darkarchive.app`) coexist with correct names and custom icons.


---

## 2026-12-03

### Omniverse Persona, Shared `pgvector` Context Memory & Editorial UI (PR #1)

**Omniverse & `rag-core`:**
- Added third persona **Omniverse** (Star Wars Canon/Legends, Marvel Earth-616/MCU/Ultimate, DC Prime Earth/Elseworlds) with `ContinuityGraph` cross-timeline collision detection, dialectic comparison mode, and cosmic-violet Angular theme (`variables.omniverse.scss`).
- Migrated Omniverse vector + full-text storage to **PostgreSQL 16 + `pgvector`** (468,895 embedded chunks, HNSW + GIN `tsvector` hybrid RRF search).
- Built shared **3-tier Context Memory Engine** in `rag-core/rag_core/memory.py` + `memory_store.py`: bi-temporal `user_memories` table scoped by `persona`, contextual query rewriting, composite similarity + recency + importance recall, Mem0-style `ADD/UPDATE/DELETE/NOOP` reconciler, atomic `supersede_memory()`, and `/memories` CRUD API.
- Switched default Groq model from retired `llama-3.3-70b-versatile` to `openai/gpt-oss-120b` with `groq.APIError` fallback.
- Upgraded assistant answer UI to full-width editorial cards matching `.welcome-card`, fixed Angular ViewEncapsulation markdown styling via `::ng-deep`, and added `SecurityContext.HTML` XSS sanitization in `MarkdownPipe`.

---

### Unified Architecture Refactor & Full Docker Stack (PR #2)

**1. Single Multi-Persona Backend (`rag-service/` on `:8000`):**
- Collapsed `onepiece-rag`, `foundation-rag`, and `omniverse-rag` into **one FastAPI process** (`rag-service/server.py`) serving `/{persona}/*` (`omniverse`, `otakuai`, `darkarchive`) with one shared CrossEncoder reranker, one `PGVectorStore` connection pool, split `db_executor`/`stream_executor` pools, dedicated `memory_executor`, `X-Internal-Token` auth, IP + user rate limiting, and SSE keepalive pings.
- Extracted thin persona specs into `rag-service/personas/{base,continuity,omniverse,otakuai,darkarchive}.py` and one generic ReAct loop in `rag-service/agent.py` (with premature `FINAL_ANSWER` nudges, parenthesized title parsing, and OtakuAI 6-search budget).
- Added `USE_GROQ` env flag (`true` → Groq API with local fallback; `false` → 100% local model) and automatic `MEMORY_MODEL` resolution.

**2. Lossless ChromaDB → PostgreSQL Migration (zero re-embedding):**
- Added `persona` column + composite indexes to `chunks` and `entities` (`rag-service/schema.sql`) while preserving all 468,895 Omniverse chunks untouched.
- Copied all 607,920 existing ChromaDB vectors directly into Postgres (`otakuai` 140,050 across 6 anime universes + `darkarchive` 467,870) → **1,076,815 / 1,076,815 embedded chunks** in one PostgreSQL database.

**3. Single Canonical Frontend (`unified-app/`):**
- Promoted the full-width editorial `HomePage` into canonical `home.page.{ts,html,scss}` for all 3 personas, removed `home.page.otakuai.*` and `angular.json` page `fileReplacements`, and moved Dark Archive's obsidian/crimson palette into `variables.scss` (with WCAG AA contrast `#ef4444` / `#f87171` and `darkOnly: true`).
- Fixed `environment.otakuai.ts` to target `http://localhost:3001/otakuai`.

**4. Full 5-Container Docker Compose + Docker Model Runner:**
- Containerized the entire stack in root `docker-compose.yml` (`omniverse-postgres`, `rag-mongo`, `rag-service`, `unified-api`, `unified-web` serving `:8100`/`:8101`/`:8102` via non-root `nginxinc/nginx-unprivileged:alpine` with gzip, security headers, and immutable asset caching).
- Wired `rag-service` to **Docker Model Runner** (`http://model-runner.docker.internal/engines/llama.cpp/v1`) using OpenAI-compatible `/v1/chat/completions` (`ai/llama3.2`) and `/v1/embeddings` (`hf.co/nomic-ai/nomic-embed-text-v1.5-GGUF:Q8_0`, 768-dim).
- **AMD 780M Vulkan workaround:** `docker model configure <model> -- --device none` (and `--mode embedding` on `nomic-embed-text-v1.5`) avoids `vk::PhysicalDevice::createDevice: ErrorExtensionNotPresent` and delivers ~26 tok/s on CPU.
- Managed `omniverse_pgdata` volume in `docker-compose.yml` for fresh clones; gitignored local `docker-compose.override.yml` mounts the existing external `omniverse-rag_omniverse_pgdata` volume.

**5. Cleanup & Verification:**
- Removed legacy `onepiece-rag/`, `foundation-rag/`, `omniverse-rag/` folders (~8.1 GB), old local Ollama models (~17 GB), and unused Docker images/cache (~10+ GB) → **~35+ GB reclaimed**.
- Updated `hooks/pre-push` to gate all 4 active suites (**309/309 passing**: `unified-app` 161, `unified-api` 82, `rag-service` 50, `rag-core` 16).
- Live end-to-end RAG chats verified `200 OK` with grounded Postgres sources across all 3 personas via Docker Model Runner.

---

### Omniverse Theme Redesign, Nexus Logo & Android Launcher Icons (PR #3)

- **Celestial Gold & Deep Nebula Theme** (`unified-app/src/theme/variables.omniverse.scss`, `environment.omniverse.ts`, `index.omniverse.html`):
  - Dark mode: midnight indigo (`#070b18` / `#0e1428`), solar gold (`#f59e0b`), starlight cyan (`#38bdf8`), nebula indigo (`#818cf8`), WCAG AA user bubble gradient (`#b45309` → `#0369a1`).
  - Light mode: starlight ivory (`#f8f7f2`), deep midnight ink (`#0f172a`), WCAG AA gold (`#b45309`) & cyan (`#0369a1`) accents.
- **Armillary Rings + 3-Star Nexus Logo** (`unified-app/src/assets/icon/omniverse-icon.svg`): custom 256×256 vector crest representing Star Wars, Marvel, and DC.
- **Android Adaptive & Legacy Icons:** Generated all 10 antialiased PNGs (`ic_launcher_foreground_omniverse.png` 108dp + `ic_launcher_omniverse.png` 48dp across `mdpi`–`xxxhdpi`) + `ic_launcher_otakuai.png` restore backups across all 5 densities for `build-apk.ps1`, with `launcherBg: "#070B18"` in `personas.json`.
- **Mobile CI:** All 3 signed APKs (`darkarchive`, `otakuai`, `omniverse`) verified building green on GitHub Actions (`Build & Sign APK`).

---

### Persona-Driven Appium E2E Suite & 3-App Verification (`bf923a5`, `b9db350`)

- **Persona Config Layer (`unified-e2e/test/helpers/persona.ts`):** Replaced hardcoded OtakuAI/anime strings (`Naruto`, `Luffy`, `One Piece`, `Zoro`) across `wdio.conf.ts` and 14 specs with a central `PERSONAS` map (`omniverse`, `otakuai`, `darkarchive`) driven by `APP_TARGET` (package ID, APK path, sample questions/keywords, universe filter support, theme toggle support).
- **WebView Targeting (`unified-e2e/test/helpers/context.ts`):** Scoped `switchToWebView()` to `WEBVIEW_${PERSONA.pkg}` instead of picking the first available WebView, preventing cross-app session collisions when all 3 apps are installed on the same device.
- **Selector & Local LLM Timeout Fixes:**
  - Updated `03.agent-mode.spec.ts` placeholder assertion to `/complex|deepscan|investigation/i` and `05.chat.spec.ts` timestamp selector to `.assistant-message .time`.
  - Raised `waitForResponse` timeouts from `60_000`ms to `120_000`ms in `ChatPage.ts` and chat specs (`05`, `07`, `08`, `14`, `15`) to accommodate local CPU `ai/llama3.2` inference (~50–80s).
  - Note: Android WebView remote debugging requires `assembleDebug` APKs (CI `assembleRelease` APKs only expose `NATIVE_APP`).
- **Pre-push Hook (`hooks/pre-push`):** Added `--maxWorkers=2` to `unified-app` Jest run to prevent worker OOM crashes when Docker + Android emulator are active simultaneously.
- **Full 3-App Emulator Verification (`Pixel_9_Pro` / `emulator-5554`):** **59 / 59 spec files passing (100%)** — Omniverse `21/21`, OtakuAI `21/21`, Dark Archive `17/17`.
