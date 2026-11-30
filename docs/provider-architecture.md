# MeetMind AI — Provider Architecture

## Overview

MeetMind AI uses a provider-independent meeting integration architecture designed to decouple the core transcription, speaker diarization, and meeting intelligence pipelines from specific conferencing vendors (Zoom, Google Meet, Microsoft Teams, or local desktop/mock environments).

---

## 1. Core Abstractions

All meeting platform integrations inherit from the abstract base class `MeetingProvider` defined in `app/integrations/base.py`.

```
                    ┌─────────────────────────┐
                    │  Base MeetingProvider   │ (ABC)
                    └────────────┬────────────┘
                                 │
         ┌───────────────────────┼────────────────────────┬────────────────────────┐
         ▼                       ▼                        ▼                        ▼
┌──────────────────┐   ┌──────────────────┐   ┌──────────────────────┐   ┌──────────────────────┐
│   MockProvider   │   │   ZoomProvider   │   │  GoogleMeetProvider  │   │ MicrosoftTeamsProvider│
│  (Zero-Cred Dev) │   │ (OAuth 2.0/RTMS) │   │ (Workspace REST API) │   │  (Graph/Bot Services)│
└──────────────────┘   └──────────────────┘   └──────────────────────┘   └──────────────────────┘
```

### The `MeetingProvider` Interface Contract

Each provider must implement the following lifecycle methods:

| Method | Signature | Responsibility |
| :--- | :--- | :--- |
| `get_authorization_url` | `(state: str, redirect_uri: str) -> OAuthAuthorizationDetails` | Generates OAuth consent URL with CSRF state token. |
| `handle_oauth_callback` | `(code: str, redirect_uri: str) -> OAuthTokenResponse` | Exchanges auth code for access & refresh tokens. |
| `fetch_meeting_metadata`| `(external_id: str, access_token: str | None) -> MeetingMetadata` | Resolves topic, schedule, and join URLs. |
| `connect_to_meeting`    | `(meeting_id: str, external_id: str, access_token: str | None) -> ConnectionStatus` | Spawns bot or activates RTMS WebSocket stream. |
| `disconnect_from_meeting`| `(meeting_id: str, external_id: str, access_token: str | None) -> ConnectionStatus` | Gracefully closes streams and session state. |
| `get_connection_status` | `(meeting_id: str) -> ConnectionStatus` | Checks live heartbeat and media reception status. |
| `parse_webhook_event`   | `(headers: dict, body: bytes) -> MeetingLifecycleEvent | MeetingParticipantEvent | None` | Verifies signatures and parses vendor events. |

---

## 2. Registry Pattern (`ProviderRegistry`)

Providers are registered as singletons in `app/integrations/registry.py`:

```python
from app.integrations.registry import get_provider_registry

registry = get_provider_registry()
provider = registry.get("zoom")  # or "mock", "google_meet", "microsoft_teams"
catalog = registry.list_available()
```

### Supported Platforms Enum (`MeetingPlatform`)
- `mock` — Fully functional in-memory development provider
- `zoom` — Zoom Video Communications (OAuth 2.0 + RTMS hooks)
- `google_meet` — Google Meet (REST API + Meet Media API preview)
- `microsoft_teams` — Microsoft Teams (Microsoft Graph + Azure Bot Service)
- `desktop_audio` — Reserved for future local system audio loopback

---

## 3. Security & Credential Encryption

1. **Encrypted Token Storage:**
   OAuth access tokens and refresh tokens are encrypted at rest using Fernet (AES-128-CBC with HMAC-SHA256 authenticated encryption) derived from the application `SECRET_KEY`. No plaintext tokens ever touch the database.

2. **CSRF State Validation:**
   Every OAuth authorization flow generates a 32-byte cryptographically random token (`secrets.token_urlsafe(32)`). States are persisted in Redis with a 15-minute TTL (falling back to memory in tests) and validated on callback before code exchange.

3. **Event Idempotency & Replay Protection:**
   Incoming provider webhooks and simulated events are audited in the `provider_events` table using unique vendor event IDs. Duplicate event deliveries are detected and safely skipped without re-triggering downstream actions.

4. **User-Level Ownership Verification:**
   All meetings, sessions, and participant records are strictly scoped to `user_id`. Cross-tenant access attempts return HTTP 403 Forbidden.

---

## 4. How to Add a New Provider

To integrate a new conferencing service (e.g. Cisco Webex):

1. **Create the Provider Package:**
   ```
   app/integrations/webex/
   ├── __init__.py
   ├── provider.py
   └── oauth.py
   ```
2. **Implement `MeetingProvider`:**
   Inherit from `MeetingProvider` in `app/integrations/base.py` and implement all abstract methods.
3. **Register in `app/integrations/registry.py`:**
   Add `registry.register(WebexMeetingProvider())`.
4. **Update Frontend UI:**
   Add metadata to `PROVIDER_METADATA` in `web/src/pages/IntegrationsPage.tsx`.
