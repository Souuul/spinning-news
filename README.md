# 🌐 SPINNING NEWS — Open-Source 3D Geopolitical Intelligence & Newsfeed Radar

<div align="center">

![Spinning News Banner](https://img.shields.io/badge/SPINNING-NEWS%20v3.0-00f0ff?style=for-the-badge)
![Three.js](https://img.shields.io/badge/Three.js-WebGL-black?style=for-the-badge&logo=three.js)
![Globe.gl](https://img.shields.io/badge/Globe.gl-2.32-blue?style=for-the-badge)
![Zero Dependencies](https://img.shields.io/badge/Backend-Zero%20Dependencies%20(Python%203)-success?style=for-the-badge&logo=python)
![SSE Stream](https://img.shields.io/badge/RealTime-SSE%20Stream%20&%20Webhook-purple?style=for-the-badge)
![License](https://img.shields.io/badge/License-MIT-emerald?style=for-the-badge)

<p align="center">
  <b>"The Grafana & FlightRadar for Global News, Geopolitical Conflicts, and Macro Threat Intelligence."</b><br/>
  <i>Plug your custom newsfeeds, RSS, GDELT, or AI scrapers straight into a high-performance, real-time 3D Globe with razor-thin glowing filament arcs.</i>
</p>

[🌍 Live Demo](https://souuul.github.io/spinning-news/) • [🚀 Quick Start](#-quick-start-under-60-seconds) • [⚡ Ingestion Pipeline](#-pluggable-data-pipeline-architecture) • [📡 REST API](#-rest-api--webhook-reference) • [🤖 AI Extractor](#-ai-news-to-3d-pipeline) • [🔄 Auto Update](#-automatic-updates-wikipedia--ai) • [🔒 Security](#-security) • [💰 Monetization](#-commercial-monetization-roadmap)

</div>

<p align="center">
  <a href="https://souuul.github.io/spinning-news/"><img src="docs/screenshot-desktop.png" alt="Spinning News: a 3D globe with short news labels and glowing arcs between countries, a briefing panel on the left and a news feed on the right" width="100%"></a>
</p>

<p align="center"><b><a href="https://souuul.github.io/spinning-news/">🌍 Open the live demo</a></b> — runs right in your browser with the bundled demo stories (live ingestion needs <code>python server.py</code>).</p>

<table>
  <tr>
    <td width="70%"><img src="docs/screenshot-story.png" alt="A story opened: its arcs, parties and relation are highlighted on the globe and the story panel shows the details"></td>
    <td><img src="docs/screenshot-mobile.png" alt="Phone layout: the globe on top and the news feed as a bottom sheet"></td>
  </tr>
  <tr>
    <td align="center"><sub>Open a story: its arcs, parties and relation light up</sub></td>
    <td align="center"><sub>Phone layout</sub></td>
  </tr>
</table>

---

## 🛰️ Why Spinning News?

Modern news aggregation is broken: flat lists of headlines, endless twitter doom-scrolling, and no spatial context.

**SPINNING NEWS** transforms global news wires into a live, cybernetic 3D situational awareness console. Whether you are tracking **military conflicts, bilateral treaties, macro economic shifts, or disaster zones**, Spinning News connects events across continents using delicate, luminous fiber-optic filament curves inspired by aerospace mission control rooms.

> [!NOTE]
> **Where the stories come from** — the live demo shows world events from Wikipedia's [Current events](https://en.wikipedia.org/wiki/Portal:Current_events) portal, the last 7 days, with Korean headlines, summaries and full translations. An hourly GitHub Actions job lets the Gemini API (free tier) write the Korean text of new stories; stories an editor wrote and checked against the English original (`pipeline/editorial.json`, the first week by Claude) keep that text. The pipeline can also use a local model or another LLM API (see [Automatic Updates](#-automatic-updates-wikipedia--ai)). The app marks them with a **위키** badge and a source note (CC BY-SA 4.0). The demo uses Wikipedia, not news articles, for copyright reasons; the code can still bring news articles into your own server (RSS feeds or `POST /api/events`), with a local model or an LLM API writing the Korean text. The stories bundled in `news-data.js` are **fictional scenarios made for the demo, not real news**: they appear with a **데모** badge when no generated file is present, or with `?data=demo` in the address.

---

## ⚡ Pluggable Data Pipeline Architecture

Spinning News is not a static demo—it is a **fully pluggable real-time intelligence engine**. You can pipe any data stream directly to the globe with a single HTTP POST request.

```mermaid
flowchart LR
    subgraph Sources ["1. Ingestion Sources (Adapters)"]
        RSS["📰 RSS Feeds (Reuters, BBC, Google News)"]
        GDELT["🌍 GDELT Open Conflict Database"]
        AI["🤖 LLM Extractor (Gemini / GPT / Ollama)"]
        Custom["⚡ Custom Microservice / Scraper / Webhook"]
    end

    subgraph Core ["2. Spinning News Core Engine (server.py)"]
        IngestAPI["POST /api/events (country code → coordinates)"]
        RSSPoller["POST /api/pipeline/poll-rss"]
        SSEBroker["GET /api/stream (SSE Broadcast Broker)"]
    end

    subgraph Client ["3. 3D WebGL Visualization (app.js)"]
        Globe3D["WebGL 3D Earth (60fps Razor Arcs)"]
        Audio["Web Audio Radar Ping & Chimes"]
        HUD["Live News Wire & DEFCON Tension Gauge"]
    end

    Sources --> IngestAPI
    Sources --> RSSPoller
    IngestAPI --> SSEBroker
    RSSPoller --> SSEBroker
    SSEBroker -->|Server-Sent Events| Client
```

---

## 🚀 Quick Start (Under 60 Seconds)

### 1. Zero-Install Native Python Server (Recommended)
Spinning News requires **zero external pip or npm packages**. It runs on the Python 3.8+ standard library. Clone or download this repository, then in the project folder:

```bash
# Run the real-time ingestion server
python server.py 8080
```

Open your browser at **[http://localhost:8080](http://localhost:8080)**. By default the server listens on `127.0.0.1`, i.e. this computer only — see [Security](#-security) to open it to other devices.

### 2. Direct File Mode (no server)
Double-click `index.html` in your file explorer. The globe and every interactive feature work with the bundled demo stories, without the Python server (`countries-data.js` stands in for the border download). You still need an internet connection: three.js, globe.gl, the fonts and the flag images load from CDNs. Live ingestion (API, SSE, RSS) needs the server. The [live demo](https://souuul.github.io/spinning-news/) on GitHub Pages runs the same way.

---

## 📡 REST API & Webhook Reference

### 1. Ingest Custom Geopolitical Event (`POST /api/events`)
Send a JSON object. If `lat`/`lng` are omitted, the event is placed at its country's coordinates (2-letter ISO codes such as `KR`, `US`, `CN`, `UA`, `IR`, `IL`), and two country codes automatically get a bilateral arc. Locally no token is needed:

```bash
curl -X POST http://localhost:8080/api/events \
  -H "Content-Type: application/json" \
  -d '{
    "title": "호르무즈 해협 군사 억제 연합 순찰 전개",
    "category": "conflict",
    "primaryCountry": "IR",
    "countryCodes": ["US", "IR"],
    "summary": "다국적 연합 해군이 주요 해상 통로 순찰을 전면 개시했습니다.",
    "impactScore": 92
  }'
```

When the server is exposed (`--host 0.0.0.0`) or `SPINNING_NEWS_TOKEN` is set, add the token:

```bash
curl -X POST http://your-host:8080/api/events \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $SPINNING_NEWS_TOKEN" \
  -d '{"title": "서울 정상회담 개최", "category": "treaty", "primaryCountry": "KR"}'
```

* **Request rules**: `Content-Type: application/json`, a `Content-Length` header (no chunked uploads) and a body of at most 64 KB. Browser pages may write only from the app's own origin or from an origin listed in `SPINNING_NEWS_CORS_ORIGINS`; tools without an `Origin` header (curl, scripts) are fine.
* **Field rules**: the server rebuilds every event field by field before storing or broadcasting it. Country codes must be 2-letter ISO codes (anything else is dropped); `title` ≤ 200 characters, `summary` ≤ 1,000, `details` ≤ 5,000; `impactScore` 0–100; `date` as `YYYY-MM-DD`; at most 8 parties, arcs and sources and 10 tags; only `http(s)` source links are kept. Optional `brief` (short globe label, e.g. `"호르무즈 해상 대치"`) and `place` (place name shown in the feed), up to 60 characters each, are passed through. `"demo": true` marks a test event (the story panel shows a demo note). The server stamps `receivedAt` so stories keep their real age after a reload, and keeps the newest 200 events in memory.
* **Errors** come back as JSON `{"error": "...", "code": "..."}`: `400` (`bad_json`, `invalid_event`, `bad_request`), `401 unauthorized`, `403` (`forbidden_origin`, `bad_host`), `411 length_required`, `413 payload_too_large`, `415 unsupported_media_type`, `431` (headers over 64 KB), `503 server_busy` (too many connections, retry shortly).
* **Immediate Effect**:
  1. Unless you are reading a story or using the globe, it turns to the new location.
  2. A glowing, razor-thin luminous arc connects Washington and Tehran.
  3. A procedural radar ping audio chime sounds.
  4. The event appears at the top of the live news feed with a toast.

### 2. Live Server-Sent Events Stream (`GET /api/stream`)
Connect any frontend, mobile app, or terminal client to receive instantaneous event pushes. The first message is a `handshake`; every ingested story then arrives as `{"type": "new_event", "event": {...}}`:
```javascript
const sse = new EventSource("http://localhost:8080/api/stream");
sse.onmessage = (e) => {
  const msg = JSON.parse(e.data);
  if (msg.type === "new_event") console.log("⚡ New Geopolitical Event:", msg.event.title);
};
```
A browser page on another origin (for example a dashboard on `http://localhost:3000`) has to be allowed with `SPINNING_NEWS_CORS_ORIGINS=http://localhost:3000`; terminal and mobile clients are not affected by CORS.

### 3. One-Click RSS Feed Ingest (`POST /api/pipeline/poll-rss`)
Fetch an RSS or Atom feed (default: Google News, Korean edition) and turn its first 5 items into globe events. The country and category are guessed from keywords in each title:
```bash
curl -X POST http://localhost:8080/api/pipeline/poll-rss \
  -H "Content-Type: application/json" \
  -d '{"url": "https://news.google.com/rss/topics/CAAqJggKIiBDQkFTRWdvSUwyMHZNRGx1YlY4U0FtdHZHZ0pMVWlnQVAB"}'
```
* Only public `http(s)` feeds are fetched: private, loopback and link-local addresses are refused (`400 feed_not_allowed`), including after redirects. To poll a feed on your own network, set `SPINNING_NEWS_ALLOW_PRIVATE_FEEDS=1`.
* One poll every 5 seconds, refused URLs included (`429 rate_limited` with `Retry-After`); feeds up to 2 MB, about 20 seconds to download and no DTDs (`502 feed_fetch_failed` otherwise). The same write rules and token apply as for `POST /api/events`.

---

## 🤖 AI News-to-3D Pipeline

Turn unstructured raw news text into 3D globe events using AI. Complete scripts live in `pipeline/ai_extractor.py` and `pipeline/feeder_example.py`; both read `SPINNING_NEWS_URL` and `SPINNING_NEWS_TOKEN` from the environment:

```python
import json, os, urllib.request

BASE_URL = os.environ.get("SPINNING_NEWS_URL", "http://localhost:8080")
TOKEN = os.environ.get("SPINNING_NEWS_TOKEN")  # needed only when the server is exposed

def pipe_to_spinning_news(headline, country_from, country_to, category="conflict"):
    payload = {
        "title": headline,
        "category": category,
        "countryCodes": [country_from, country_to],
        "summary": "AI 자동 감지 지정학적 이상 징후",
        "impactScore": 88
    }
    headers = {"Content-Type": "application/json"}
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(
        f"{BASE_URL}/api/events",
        data=json.dumps(payload).encode(),
        headers=headers
    )
    urllib.request.urlopen(req)

# Example: Feed an alert from an LLM agent
pipe_to_spinning_news(
    headline="[AI 긴급 감지] 남중국해 스프래틀리 군도 해상 초계정 조우",
    country_from="PH",
    country_to="CN",
    category="conflict"
)
```

---

## 🔄 Automatic Updates (Wikipedia + AI)

`pipeline/auto_update.py` keeps the globe current. It uses the Python standard library only. The Korean text comes from a local model served by [Ollama](https://ollama.com) (the default, no paid API) or from an LLM API (see [Choosing the model](#choosing-the-model)).

**How a story is made**
1. **Where and what (rules)** — each item of Wikipedia's *Current events* page links to countries and places. Country links are mapped to ISO codes; linked places are looked up for coordinates and checked against the country map, so the story sits where it happened. The section heading gives the category (armed conflicts → 분쟁, disasters → 위기, politics and international relations → 외교, business → 경제, …).
2. **Korean text (AI)** — the model (`qwen3:8b` on the live demo) writes the Korean headline, a short map label, a one-line summary, a full Korean translation (the story panel's 상세 내용) and the relation between two countries, from the Wikipedia sentence only. Names of the linked people, places and organisations are given to it in their Korean Wikipedia spelling (from the articles' interlanguage links), so 로드리고 두테르테 is not guessed from "Rodrigo Duterte". Answers that are not clean Korean are retried once and otherwise dropped; the English original stays in the data file (`originalText`).
3. **Safety net** — if a run reads no page, keeps fewer than 5 stories or drops more than half, nothing is published: the previous `data/live-news.js` stays. Every run writes `pipeline/logs/last-run.json` (and `auto_update.log`) for monitoring.

```bash
# once: install Ollama, then
ollama pull qwen3:8b

python pipeline/auto_update.py           # writes data/live-news.js (last 7 days of events; --days 1-7)
python pipeline/auto_update.py --push    # ... and commits + pushes it when it changed (GitHub Pages redeploys)
```

Run it on a schedule, e.g. hourly with Windows Task Scheduler (`pythonw.exe pipeline\auto_update.py --push`) or cron. A local model only runs while that computer is on; in between, the site keeps the last published stories.

#### Running it on GitHub Actions (free Gemini API)

`.github/workflows/update-news.yml` runs the update every hour on GitHub, so no computer has to stay on. It uses the Gemini API's free tier through its OpenAI-compatible endpoint:

1. Create an API key at [Google AI Studio](https://aistudio.google.com/apikey).
2. In the repository: **Settings → Secrets and variables → Actions → New repository secret**, name `GEMINI_API_KEY`.
3. Optional: a repository variable `GEMINI_MODEL` to pin a model (default `gemini-flash-lite-latest`, the newest Flash-Lite, which has the most generous free limits).
4. **Actions → Update news → Run workflow** to try it; after that it runs hourly by itself. Tick **Self-test** to only let Gemini write one sample story (printed in the log) and request a Pages build, without committing anything.

Model answers and Korean Wikipedia names are cached between runs (`actions/cache`), so only new stories (about 15–30 a day) are sent to the API. Requests are spaced 5 s apart, HTTP 429 answers are retried after the delay Gemini asks for, and when the daily quota is used up the run stops asking and the remaining stories wait for the next run. Commits pushed with `GITHUB_TOKEN` don't start a Pages build, so the workflow requests one after a push. Without the secret the workflow does nothing. On the free tier Google may use the requests to improve its products; only the public Wikipedia sentences are sent.

#### Choosing the model

`--llm` (or `SPINNING_NEWS_LLM`) picks who writes the Korean text, `--model` (or `SPINNING_NEWS_MODEL`) the model. The rules, checks and safety net are the same for every backend.

| `--llm` | What it calls | Settings |
|---|---|---|
| `ollama` (default) | a local model in Ollama | `SPINNING_NEWS_OLLAMA` (default `http://127.0.0.1:11434`), model default `qwen3:8b` |
| `openai` | any OpenAI-compatible Chat Completions API: OpenAI, Gemini, Groq, OpenRouter, Mistral, DeepSeek, or LM Studio / vLLM on your computer | `SPINNING_NEWS_API_BASE` (default `https://api.openai.com/v1`), key in `SPINNING_NEWS_API_KEY` or `OPENAI_API_KEY`, `--model` required |
| `anthropic` | the Claude API | key in `SPINNING_NEWS_API_KEY` or `ANTHROPIC_API_KEY`, model default `claude-opus-5-5` |

```bash
# OpenAI
export OPENAI_API_KEY=...
python pipeline/auto_update.py --llm openai --model <model>

# Gemini, through its OpenAI-compatible endpoint
export SPINNING_NEWS_API_BASE=https://generativelanguage.googleapis.com/v1beta/openai
export SPINNING_NEWS_API_KEY=...
python pipeline/auto_update.py --llm openai --model <gemini model>

# Claude (a smaller model such as claude-haiku-5-5 costs less and is enough for short translations)
export ANTHROPIC_API_KEY=...
python pipeline/auto_update.py --llm anthropic --model claude-haiku-5-5

# LM Studio on this computer (no key needed)
export SPINNING_NEWS_API_BASE=http://localhost:1234/v1
python pipeline/auto_update.py --llm openai --model <loaded model>
```

With an API, each new story's Wikipedia sentence (or news headline, in RSS mode) is sent to that provider and billed by it. Answers are cached in `pipeline/.cache/`, so an hourly run only asks about new stories. The app's source note then says the text was written by "AI" instead of "로컬 AI".

**Reviewed text** — an editor (a person, or an AI checking each story against the original) can write the Korean text in `pipeline/editorial.json`; it wins over the model's text for those stories:

```json
{"editor": "편집부", "stories": {"wiki-20261130-93208080": {"title": "...", "brief": "...", "summary": "...", "detail": "...", "place": "...", "relation": "..."}}}
```

Every Wikipedia run lists the stories that have no reviewed text yet in `pipeline/logs/pending.json` (English original, countries and Korean Wikipedia names), ready for the editor. `pipeline/editorial.py` handles the file: `pending` prints those stories, `add NEW.json` checks new entries (length limits, clean Korean, no stray scripts or untranslated words) and merges the good ones, `check` re-checks everything and `prune` drops old stories. With `--reviewed-only` (or `SPINNING_NEWS_REVIEWED_ONLY=1`) no model is called and only reviewed stories are published; the app then credits the editor's name in the source note.

**Showing it on another site** — `python tools/export_static.py OUT_DIR` writes a static copy of the front end for any web host. The copy makes no `/api` calls and loads its stories from the GitHub Pages demo, so it follows the hourly updates without being redeployed (`--data-url` points it elsewhere).

**News articles through your own server (the existing API)** — the same rules + AI conversion can feed a news RSS feed into your server's `POST /api/events`, with any of the backends above:

```bash
python pipeline/auto_update.py --source rss --feed "https://example.com/rss.xml" --post http://localhost:8080
python pipeline/auto_update.py --source rss --feed "https://example.com/rss.xml" --llm anthropic   # same, Claude writes the text
```

Use this for your own, private server: news articles belong to their publishers, and most feeds (Google News included) allow personal use only and forbid republishing or AI processing. For that reason the public demo and the live demo use Wikipedia only.

**Licences** — Wikipedia text is [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). `data/live-news.js` contains machine translations and summaries of it, so that file is CC BY-SA 4.0 too (attribution is in the file, the 위키 badge and every story panel). The rest of the code stays MIT.

---

## 🔒 Security

Spinning News is safe to run on your own computer out of the box; opening it to other devices is one deliberate step.

* **Local by default** — `python server.py` listens on `127.0.0.1` only and accepts only local `Host` headers (a defence against DNS rebinding).
* **Only the app is served** — the server answers with a fixed list of front-end files (`index.html`, `app.js`, `styles.css`, …). Nothing else in the folder is reachable, and there are no directory listings.
* **Guarded writes** — `POST` endpoints take JSON only, from tools without an `Origin` header, from the app's own origin, or from origins you list. Every event is rebuilt field by field before it is stored or broadcast.
* **Exposing it** — `python server.py 8080 --host 0.0.0.0` makes every write require a token. If `SPINNING_NEWS_TOKEN` is not set, a random token is generated and printed in the startup banner; send it as `Authorization: Bearer <token>`.
* **RSS fetches stay public** — the poller refuses private, loopback and link-local addresses, re-checks the address it actually connected to (also after redirects), caps feeds at 2 MB and rejects DTDs.

| Setting | Default | Meaning |
| :--- | :--- | :--- |
| `PORT` (first argument) | `8080` | TCP port |
| `--host` / `SPINNING_NEWS_HOST` | `127.0.0.1` | Bind address; anything other than a loopback address is exposed mode (writes need a token) |
| `SPINNING_NEWS_TOKEN` | — | Write token (`Authorization: Bearer …`); required whenever it is set |
| `SPINNING_NEWS_CORS_ORIGINS` | — | Comma-separated origins allowed to call the API from a browser (`*` = any origin, read endpoints only) |
| `SPINNING_NEWS_ALLOWED_HOSTS` | — | Extra `Host` names to accept, e.g. a LAN host name |
| `SPINNING_NEWS_ALLOW_PRIVATE_FEEDS` | — | `1` lets the RSS poller fetch private addresses |

**Limits**: JSON bodies ≤ 64 KB · request headers ≤ 64 KB, and a request must arrive within 30 s · 256 connections at once (`503 server_busy` beyond) · newest 200 events kept in memory · 100 live SSE streams, at most 10 per remote address (`503 too_many_streams`; local clients are exempt from the per-address limit, and the app reconnects by itself) · one RSS poll per 5 s · feeds ≤ 2 MB.

**Public deployments**: put the server behind a reverse proxy with HTTPS, set a long random `SPINNING_NEWS_TOKEN`, and list only origins you trust in `SPINNING_NEWS_CORS_ORIGINS`. Events live in memory and reset when the server restarts.

---

## 🎨 Design System & Performance Highlights

* **Signature Razor Arcs**: Ultra-thin luminous fiber-optic filament curves (`stroke: 0.18 ~ 0.38`, slightly bolder for higher-impact stories) that hug the Earth's curvature. Long routes are lifted just enough that the middle of the line never dips under the globe.
* **Information-first globe**: one mark per story at the place it happened (dot size = impact, colour = category) with a short Korean headline; party terminals are small rings. A throttled label engine keeps labels off each other, off story dots and off the panels (priority, zoom budgets, placement slots, "+N" clusters, hysteresis). Hovering or opening a story raises its arcs, party names ("이란 · 테헤란") and relation chips ("미국 ↔ 이란 · 군사 대치"); stories are framed inside the visible area between the panels, and a filter whose stories are all out of view turns the globe to them.
* **Readable HUD (Pretendard + JetBrains Mono)**: one category palette everywhere; category chips with counts double as the legend; country picker; "지금 주요 이슈" brief with a 둘러보기 tour; day-grouped news feed; a detail drawer that keeps the globe visible (a bottom sheet on phones/tablets); a timeline with per-day category density.
* **Pure Procedural Audio Synthesizer**: Web Audio API generates tactical beeps, radar pings, and harmonic treaty chimes on the fly—zero external audio files or network latency. Toggle with `M` (remembered per browser).
* **Keyboard & accessibility**: `/` search · `Esc` close · `← →` dates (or previous/next story) · `Space` play · `R` rotation · `F` fullscreen · `?` help (single-key shortcuts can be switched off there). Visible focus rings, focus always returns to where you were, hidden panels leave the tab order, dialogs keep focus inside, `prefers-reduced-motion` support, phone/tablet bottom sheet.
* **High-Performance WebGL**: country fills share single-pass materials (~40% fewer draw calls per frame), arcs restyle without per-frame rebuilds, markers are reused across filter changes, label layout runs at most every ~120 ms, playback pauses in hidden tabs, no CSS runtime, and the High-DPI pixel ratio is capped.

---

## 💰 Commercial Monetization Roadmap

How to build a business or generate revenue around this repository:

| Tier / Model | Target Customers | Revenue Potential | Description |
| :--- | :--- | :--- | :--- |
| **1. Hosted SaaS Dashboard** | Crypto Macro Traders, Hedge Funds, Geopolitical Analysts | **\$29 ~ \$99 / month** | Pre-connected premium threat feeds (Twitter API firehose, ACLED, GDELT, AIS marine tracking) with AI instant impact analysis and SMS/Telegram alerts. |
| **2. Enterprise White-Label Displays** | Defense Contractors, Media Newsrooms, Trading Desks, University Labs | **\$1,500 ~ \$5,000 / setup** | Turnkey deployment for video walls and executive boardrooms with custom branding and private internal data streams. |
| **3. Enriched Geopolitical API** | FinTech apps, risk management systems, prediction markets | **Usage-based API pricing** | High-speed structured geopolitical feed with geo-coordinates, DEFCON stress indices, and source credibility scoring. |
| **4. GitHub Sponsors & Open Core** | Open source community, developers | **Sponsorships & Grants** | Premium enterprise plugins (e.g., Starlink real-time telemetry, ADS-B flight radar integration). |

---

## 🗺️ Roadmap & Contributing

- [x] Zero-dependency Python 3 Realtime Ingestion Server
- [x] Server-Sent Events (SSE) Live 3D Globe Streaming
- [x] In-App Developer API & Webhook Testing Console
- [x] RSS / Atom feed adapter (country guessed from title keywords)
- [x] Secure-by-default server (local only, token when exposed, SSRF-safe RSS)
- [x] Hourly auto-update from Wikipedia "Current events" with a local AI (rules + Qwen3 8B)
- [x] Korean text from a local model (Ollama) or an LLM API (OpenAI-compatible, Claude)
- [x] Hourly update on GitHub Actions with the free Gemini API; reviewed text kept per story
- [ ] GDELT Project live conflict database connector
- [ ] Twitter / X firehose keyword streaming agent
- [ ] Docker & Docker-Compose 1-click image
- [ ] Three.js bloom post-processing toggle

PRs, feature requests, and suggestions are welcome! Please check out [CONTRIBUTING.md](CONTRIBUTING.md).

---

## 🙏 Credits

* [three.js](https://threejs.org) (MIT) and [globe.gl](https://github.com/vasturiano/globe.gl) (MIT) for the 3D globe
* [Lucide](https://lucide.dev) icons (ISC)
* [Pretendard](https://github.com/orioncactus/pretendard) and [JetBrains Mono](https://www.jetbrains.com/lp/mono/) fonts (SIL Open Font License 1.1)
* Flag images from [flagcdn.com](https://flagcdn.com)
* Country borders from [Natural Earth](https://www.naturalearthdata.com) Admin-0 countries (public domain)
* World events from [Wikipedia: Current events](https://en.wikipedia.org/wiki/Portal:Current_events) by Wikipedia contributors ([CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)), machine-translated into Korean
* Korean text written by [Qwen3](https://github.com/QwenLM/Qwen3) (Apache 2.0) running locally in [Ollama](https://ollama.com)

---

## 📄 License

The code is distributed under the **MIT License**. See [LICENSE](LICENSE) for more information. The generated data file `data/live-news.js` is CC BY-SA 4.0 because it is derived from Wikipedia.
