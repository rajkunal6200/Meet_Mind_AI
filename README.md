# MeetMind AI

MeetMind AI is a local-first meeting and voice-note workspace. It captures audio that you explicitly share, turns it into a live transcript, saves confirmed transcript segments, and lets you review a meeting with summaries, questions, reports, and a technology/business concept map.

> **Current status:** local microphone and browser-tab audio capture, YouTube stream sessions, saved transcript history, local Ollama assistance, and report exports are implemented. Zoom, Google Meet, and Microsoft Teams cards are integration scaffolding: connecting an account does not currently make MeetMind automatically join those calls or receive their media. See [Supported capture methods](#supported-capture-methods) before relying on a provider connection.

## Contents

- [Features](#features)
- [Supported capture methods](#supported-capture-methods)
- [Architecture](#architecture)
- [Requirements](#requirements)
- [Run locally with Docker Compose](#run-locally-with-docker-compose)
- [Set up local AI without an API key](#set-up-local-ai-without-an-api-key)
- [Use MeetMind](#use-meetmind)
- [Configuration](#configuration)
- [Data, privacy, and long sessions](#data-privacy-and-long-sessions)
- [API and developer commands](#api-and-developer-commands)
- [Troubleshooting](#troubleshooting)
- [Project layout](#project-layout)
- [Detailed documentation](#detailed-documentation)

## Features

- **Live voice notes and meeting capture:** capture a microphone, browser-tab audio, or screen audio when offered by the browser/operating system. You must grant the browser permission.
- **YouTube Live and video sessions:** paste a YouTube URL, open its meeting page, then share the tab with **Share tab audio** enabled. Embedding may be unavailable when the stream owner blocks it; sharing the original YouTube tab is the fallback.
- **Live transcript and saved history:** interim text appears during capture; confirmed segments are saved with timestamps. Search and review the transcript after capture.
- **Multilingual transcription:** local WhisperLive uses a multilingual faster-whisper model and can auto-detect speech. A language hint can be selected for mostly single-language sessions. Accuracy and latency depend on language, model, audio quality, and computer hardware.
- **Meeting overview and Q&A:** generate an overview or ask questions about the saved transcript. Ollama runs on your computer without a per-request API charge. OpenAI and Gemini are optional providers that require their own keys.
- **AI answer exports:** download a generated AI response as PDF, DOCX, or Markdown. Overview exports omit source citations; ordinary transcript questions can include citations when available.
- **Full meeting reports:** export the transcript and meeting report as PDF, DOCX, or Markdown. An optional concept graph/diagram can be included in the report.
- **Meeting memory and brief:** inspect recent discussion, search saved transcript evidence, and review extracted decision and task statements.
- **Technology and business map:** view recognized concepts and the transcript text associated with them. The map uses a limited vocabulary and may not identify every tool or explain every reason a tool was selected.
- **Mock provider:** simulate a meeting lifecycle and attendee events without third-party credentials. Mock sessions do not transcribe real speech.
- **Account features:** registration, sign-in, password reset, meeting history, and deleting a meeting with its stored transcript and related records.

## Supported capture methods

MeetMind captures audio from a source you choose; a meeting URL by itself does not grant access to the call's audio.

| Source | How it works | Current limits |
| --- | --- | --- |
| Microphone / voice note | The browser requests microphone permission and streams audio to MeetMind. | Requires a working microphone and browser permission. |
| Browser call or YouTube tab | Choose **Share browser tab, app, or screen**, select the tab, and enable **Share tab audio** in the browser picker. | The picker must remain active. MeetMind receives audio, not the shared video. |
| Native desktop app | Share the screen with system audio if the browser and OS provide that option, or select an OS loopback input device. | System-audio capture varies by browser and operating system. It cannot silently capture every app. |
| Zoom, Google Meet, Microsoft Teams | Capture the call tab using browser-tab audio, or use the microphone/loopback source. | The integration cards and OAuth setup do **not** currently provide a fully working provider bot that joins a call and streams its media. Platform media APIs and credentials are separate work. |
| YouTube Live | Create a YouTube Live session from a pasted URL, then share the stream tab's audio. | This is browser audio capture, not an official YouTube media/API connection. Private, age-restricted, or embedding-disabled streams may need to be opened in YouTube directly. |
| Mock meeting | Create a mock session and start the simulated discussion. | It generates sample lifecycle/transcript activity and does not recognize actual audio. |

## Architecture

```text
Browser (React app)
  ├─ microphone / shared-tab audio
  ├─ 16 kHz mono PCM audio chunks over an authenticated WebSocket
  └─ live transcript, meeting history, AI and export controls
            │
            ▼
FastAPI backend ── PostgreSQL (accounts, meetings, transcript segments)
       │     ├── Redis (rate limiting / runtime support)
       │     ├── WhisperLive + faster-whisper (local speech-to-text)
       │     └── Ollama on host (local summaries and answers; optional)
       └── Optional OpenAI / Gemini API providers
```

The browser downsamples audio to mono 16 kHz PCM and streams short chunks to the backend. The backend forwards them to the configured transcription provider and broadcasts interim/final transcript events. Confirmed segments are persisted. The browser does not connect directly to WhisperLive.

## Requirements

- Docker Desktop / Docker Engine with Docker Compose v2.
- A current desktop browser that supports `getUserMedia`, `getDisplayMedia`, WebSockets, and `AudioWorklet` (Chrome or Edge is recommended for tab-audio sharing).
- Microphone access for voice notes, or permission to share the browser tab/screen and its audio.
- Internet access for the initial Docker image and speech-model downloads. Once the images and local models are present, speech inference runs locally.
- For local AI summaries and answers: [Ollama](https://ollama.com/) installed on the host and enough memory/CPU for the model you choose. Ollama is optional for capture and transcription.

## Run locally with Docker Compose

Run these commands from the repository root. The copy commands leave existing local `.env` files untouched:

```bash
test -f .env || cp .env.example .env
test -f api/.env || cp api/.env.example api/.env
```

Review the generated files. In particular, set a private `SECRET_KEY` and non-default database password in `api/.env` and `.env` before using the app beyond local development. Keep `.env` files private and never commit them.

Start the services:

```bash
docker compose up --build
```

On the first start, Docker builds the app services and WhisperLive downloads/caches the configured transcription model. This can take a while and uses disk space. Later starts reuse Docker images and the persistent model cache.

Open:

- Frontend: [http://localhost:5173](http://localhost:5173)
- Backend health: [http://localhost:8000/api/v1/ping](http://localhost:8000/api/v1/ping)
- Interactive API docs in development: [http://localhost:8000/docs](http://localhost:8000/docs)

Stop the stack with `Ctrl+C`, or from another terminal run:

```bash
docker compose down
```

Meeting/database data and the Whisper model cache are stored in named Docker volumes and remain after `docker compose down`. To remove all local database and cache volumes as well, use `docker compose down -v`; this permanently deletes that local data.

## Set up local AI without an API key

MeetMind's default generative AI provider is Ollama. Install and run Ollama on your computer, then download the default model once:

```bash
ollama pull qwen3:4b
```

Docker Compose configures the backend to reach host Ollama at `http://host.docker.internal:11434` on macOS/Windows. On Linux, if that hostname is unavailable, configure a reachable Ollama address in the Compose environment. For a smaller/faster model, choose a model available in Ollama and set its exact tag in `api/.env`, for example:

```dotenv
MEETING_AI_PROVIDER=ollama
OLLAMA_MODEL=qwen3:1.7b
```

The model runs on your computer and does not require an API key or charge per request. The first model download needs internet and local storage; inference still uses your computer's CPU/GPU and memory. Small models may respond more quickly but can produce less detailed summaries. MeetMind does not automatically fall back to a cloud provider if Ollama is stopped or the model is missing; start Ollama and download the configured model first.

To use an optional API provider later, set `MEETING_AI_PROVIDER=openai` or `gemini` in `api/.env` and provide the corresponding `OPENAI_API_KEY` or `GEMINI_API_KEY`. Those providers may incur provider charges. Keep keys on the backend; do not put them in frontend environment variables.

## Use MeetMind

1. Start the Compose services and open the frontend.
2. Register or sign in.
3. From **Meetings**, choose **Quick voice note** for a personal note, or create a meeting. For a YouTube stream, paste its public video/Live URL in the YouTube flow.
4. Open the meeting details. Choose a microphone or **Share browser tab, app, or screen** as the audio source.
5. For tab capture, select the tab playing the call/stream and enable **Share tab audio** in the browser dialog. Select the language as `auto` for mixed speech, or enter a language code if appropriate.
6. Click **Start capture** and confirm the browser permission. Watch the live transcript. Click **Stop capture** when finished.
7. Review the saved transcript and meeting memory. Ask a transcript question or generate a meeting overview. Local AI requires Ollama and the configured model to be ready.
8. Download the AI answer, or download the full PDF/DOCX/Markdown report. Enable the diagram/graph option for a report with the concept map.
9. Use **Delete history** on the meeting when you want to permanently remove that meeting and its saved transcript data.

The **Start capture** action captures audio. A separate meeting connection/session control records the meeting lifecycle; enabling one does not grant the browser audio permission for the other.

## Configuration

The root `.env.example` configures Docker Compose. `api/.env.example` configures FastAPI, transcription, AI, OAuth, and email. `web/.env.example` configures the frontend API URL and app metadata. Copy and edit the relevant file locally; environment changes generally require restarting the affected service.

| Setting | Purpose |
| --- | --- |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_PORT` | Local PostgreSQL container and backend database connection. |
| `REDIS_PORT` | Local Redis port. Backend defaults to the Compose Redis service. |
| `TRANSCRIPTION_PROVIDER` | `local` (WhisperLive, default), `mock` (sample output), or optional legacy `deepgram`. |
| `LOCAL_STT_SERVER_URL` | WhisperLive WebSocket URL. Compose uses `ws://whisperlive:9090`; native backend uses `ws://localhost:9090`. |
| `LOCAL_STT_MODEL`, `WHISPERLIVE_MODEL` | Model selected for a transcription session and model preloaded by Compose. Keep them aligned. Default is multilingual `tiny` for lower CPU latency. |
| `WHISPERLIVE_CPU_THREADS` | CPU worker thread count. Tune to the available hardware. |
| `WHISPERLIVE_MAX_CONNECTION_TIME` | WhisperLive connection lifetime in seconds. Compose defaults to 604800 seconds (7 days). |
| `LOCAL_STT_LANGUAGE` | Optional language hint; leave unset/automatic for mixed or unknown speech. |
| `MEETING_AI_PROVIDER` | `ollama` (default, local), `local` (non-generative local evidence behavior), `openai`, or `gemini`. |
| `OLLAMA_BASE_URL`, `OLLAMA_MODEL` | Local Ollama server address and installed model tag. |
| `OPENAI_API_KEY`, `OPENAI_MODEL` | Optional OpenAI provider configuration. |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Optional Gemini provider configuration. |
| `SECRET_KEY` | Backend signing key. Generate a unique secret for each deployment; do not use the example value. |
| `ALLOWED_ORIGINS`, `FRONTEND_URL` | Browser CORS allowlist and links used by the backend. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL` | Optional email delivery for password resets. Without SMTP, local development can show a reset link in the app instead of emailing it. |
| `ZOOM_*`, `GOOGLE_MEET_*`, `TEAMS_*` | Optional OAuth app credentials. OAuth connection alone does not currently implement provider-native meeting audio capture. |
| `VITE_API_BASE_URL` | Frontend's backend base URL; Compose sets it to `http://localhost:8000`. |

For all supported settings and defaults, see the two environment example files rather than copying secrets from another environment.

## Data, privacy, and long sessions

- MeetMind does not save raw audio as a recording. Audio is held temporarily in bounded processing buffers and streamed to the local transcription service in the default configuration.
- Confirmed transcript segments, meeting records, and derived reports/answers are saved in the app's database. Optional OpenAI/Gemini calls send transcript excerpts to the selected provider when you request AI assistance.
- Deleting a meeting in the app stops its capture and permanently deletes the meeting and related saved transcript/session data. Database backups or exports you created separately are not deleted by this action.
- Audio is chunked and the capture client uses a bounded queue with reconnect/backpressure handling. The default WhisperLive client lifetime is seven days, so it exceeds a ten-hour session. This does not guarantee uninterrupted capture: browser tab closure, network loss, host sleep, resource exhaustion, or service restarts can interrupt audio or create gaps. Confirmed transcript segments already saved remain available.
- Automatic transcription language detection supports multilingual speech, but no system recognizes every language equally well. Speaker labels are not guaranteed; diarization is optional and labels may remain unidentified.

## API and developer commands

The backend API is versioned under `/api/v1`. Useful routes include:

| Route | Purpose |
| --- | --- |
| `GET /api/v1/ping` | Liveness check. |
| `/api/v1/auth/*` | Register, login, refresh/logout sessions, password reset. |
| `/api/v1/meetings` | Create, list, inspect, and delete meetings. |
| `/api/v1/meetings/{id}/audio/*` | Start, stop, or inspect audio capture. |
| `GET /api/v1/meetings/{id}/memory` | Search or page through saved transcript history. |
| `GET /api/v1/meetings/{id}/brief` | Retrieve meeting brief and extracted transcript evidence. |
| `POST /api/v1/meetings/{id}/assistant` | Ask a transcript-grounded question or request an overview. |
| `POST /api/v1/meetings/{id}/assistant/export.{pdf,docx,md}` | Export the most recent AI response. |
| `GET /api/v1/meetings/{id}/report.{pdf,docx,md}?include_diagram=true` | Export the full meeting report, optionally with a diagram. |
| `/ws/meetings/{id}/audio` | Authenticated live audio WebSocket. |

In development, browse the generated schema and try requests at [http://localhost:8000/docs](http://localhost:8000/docs). Meeting endpoints require authentication and enforce meeting ownership.

### Frontend development outside Docker

```bash
cd web
npm install
cp .env.example .env.local  # only if you do not already have a local file
npm run dev
```

The Vite app runs on port `5173`. Ensure the API is reachable at the URL in `VITE_API_BASE_URL` and that the backend allows that origin.

### Backend development outside Docker

The backend needs Python 3.12+, PostgreSQL, Redis, and a running WhisperLive service for the normal local-transcription path. Compose is the simplest way to start all dependencies. For a native backend, create a virtual environment, install the pinned requirements, configure `api/.env` with local service addresses, run migrations, and start FastAPI:

```bash
cd api
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

For native WhisperLive setup and model tuning, see [Local transcription](docs/local-transcription.md).

### Build and checks

```bash
cd web
npm run build       # TypeScript check and production Vite build
npm run lint        # ESLint
npm run test        # Vitest suite
```

Backend tests are under `api/tests`; run them from `api` with `python -m pytest`. Some integration flows require running services.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| “Unable to reach the server” or meetings do not load | Confirm `docker compose ps`, backend health at `/api/v1/ping`, and `VITE_API_BASE_URL`. Review logs with `docker compose logs api`. |
| WhisperLive not ready / transcription service cannot connect | Wait for the first model download and the WhisperLive health check. Check `docker compose logs whisperlive`, available disk/RAM, and alignment between `LOCAL_STT_MODEL` and `WHISPERLIVE_MODEL`. |
| “Shared browser audio ended” | The selected tab may have been closed or sharing stopped. Start capture again and enable **Share tab audio** in the browser picker. |
| No transcript or speech is missed | Confirm that capture is active and the correct mic/tab is selected; check OS/browser permissions, input volume, network/service status, and model size. A smaller model is faster but may be less accurate. |
| Ollama is not ready / AI could not produce an answer | Start Ollama, run `ollama pull qwen3:4b` (or pull your configured tag), verify `OLLAMA_BASE_URL`, and check `MEETING_AI_PROVIDER` / `OLLAMA_MODEL` in `api/.env`. |
| Password reset email does not arrive | SMTP is not configured by default. Configure the `SMTP_*` settings, verify the sender and credentials, then restart the backend. In local development, use the reset link shown in the app when available. |
| Provider OAuth cannot connect or no call audio appears | Configure that provider's OAuth app and redirect URI. Account connection does not itself enable provider-native media capture; share the call tab or use a microphone/loopback source. |
| YouTube stream will not play inside MeetMind | Open the original YouTube URL in a tab and share that tab's audio. The owner may have disabled embedding, or the stream may require sign-in. |

To inspect service logs:

```bash
docker compose logs -f api
docker compose logs -f whisperlive
```

## Project layout

```text
.
├── api/
│   ├── app/                 # FastAPI API, auth, meetings, audio, AI, reports
│   ├── alembic/             # Database schema migrations
│   ├── tests/               # Backend tests
│   ├── Dockerfile
│   └── .env.example
├── web/
│   ├── src/                 # React, TypeScript pages, components and services
│   ├── package.json
│   └── .env.example
├── docker/whisperlive/      # Local streaming transcription image
├── docker/postgres/         # PostgreSQL initialization SQL
├── docs/                    # Feature and setup guides
├── docker-compose.yml
└── README.md
```

## Detailed documentation

- [Live meeting workspace](docs/live-meeting-workspace.md) — capture flow, transcript history, overview, exports, limitations.
- [Browser microphone and tab audio](docs/microphone-audio-capture.md) — permissions, audio format, buffering, privacy.
- [Local transcription](docs/local-transcription.md) — WhisperLive installation, model choice, language, long-session settings.
- [Meeting integrations](docs/meeting-integrations.md) — provider catalog and lifecycle.
- [OAuth setup](docs/oauth-setup.md) — provider app configuration and redirect setup.
- [Provider architecture](docs/provider-architecture.md) — integration interface and implementation structure.

---

MeetMind AI is intended for local development and personal workflows in its current configuration. Before deploying it for a team, review authentication secrets, HTTPS, SMTP, OAuth/provider media permissions, database backups, retention, and the privacy requirements that apply to your use case.
