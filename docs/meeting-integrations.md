# MeetMind AI — Meeting Integrations & Lifecycle

## Overview

The Meeting Integration system in MeetMind AI allows users to connect with conferencing platforms, spawn real-time media capture sessions, track participant attendance and speaking status, and audit all platform events with replay protection.

---

## 1. Database Schema

```
┌──────────────┐       1:N       ┌────────────────────────┐
│    users     ├────────────────►│  meeting_integrations  │ (OAuth tokens, encrypted)
└──────┬───────┘                 └────────────────────────┘
       │
       │ 1:N
       ▼
┌──────────────┐       1:N       ┌────────────────────────┐
│   meetings   ├────────────────►│    meeting_sessions    │ (Active capture runs)
└──────┬───────┘                 └────────────────────────┘
       │
       ├───────────────► 1:N ────┌────────────────────────┐
       │                         │  meeting_participants  │ (Attendees, joined/left)
       │                         └────────────────────────┘
       │
       └───────────────► 1:N ────┌────────────────────────┐
                                 │    provider_events     │ (Idempotency audit log)
                                 └────────────────────────┘
```

### Table Definitions

| Table | Primary Purpose | Key Fields |
| :--- | :--- | :--- |
| `meetings` | Top-level meeting record | `user_id`, `platform`, `title`, `external_meeting_id`, `meeting_url`, `status`, `started_at`, `ended_at` |
| `meeting_integrations` | Encrypted platform OAuth credentials | `user_id`, `provider`, `access_token_enc`, `refresh_token_enc`, `token_expires_at`, `scopes` |
| `meeting_sessions` | Granular media capture runs | `meeting_id`, `session_status`, `started_at`, `ended_at`, `provider_session_id`, `metadata_json` |
| `meeting_participants` | Meeting attendees and speaking state | `meeting_id`, `session_id`, `display_name`, `email`, `role`, `joined_at`, `left_at`, `is_speaking` |
| `provider_events` | Webhook & lifecycle idempotency audit | `provider`, `event_id`, `event_type`, `meeting_id`, `raw_payload`, `received_at` |

---

## 2. API Endpoints

### Integrations
- `POST /api/v1/integrations/{provider}/connect` — Generates OAuth URL with CSRF state
- `GET /api/v1/integrations/{provider}/callback` — Handles code exchange, encrypts and stores credentials
- `GET /api/v1/integrations` — Lists supported platforms with user connection status
- `DELETE /api/v1/integrations/{provider}/disconnect` — Revokes and purges platform credentials

### Meetings
- `POST /api/v1/meetings` — Creates a meeting (supports mock synthesis or external URLs)
- `GET /api/v1/meetings` — Lists user meetings with attendee counts
- `GET /api/v1/meetings/{meeting_id}` — Detailed meeting inspection (attendees + sessions)
- `POST /api/v1/meetings/{meeting_id}/connect` — Connects capture bot / activates session
- `POST /api/v1/meetings/{meeting_id}/disconnect` — Disconnects and concludes session
- `GET /api/v1/meetings/{meeting_id}/status` — Returns live connection state & active count
- `POST /api/v1/meetings/{meeting_id}/simulate/join` — (Mock) Simulates attendee joining
- `POST /api/v1/meetings/{meeting_id}/simulate/leave` — (Mock) Simulates attendee leaving

---

## 3. Mock Meeting Provider (Local Development)

MeetMind AI includes a fully featured **Mock Meeting Provider** designed for local development and automated testing without requiring paid third-party API credentials.

### Testing the Complete Lifecycle:
1. Navigate to `/integrations` and click **"Enable Mock Provider"**.
2. Navigate to `/meetings` and click **"Quick Create Mock Session"**.
3. Click **"Connect Bot"** — this creates an active `MeetingSession` and seeds the meeting host.
4. Click **"View Details"** to open `/meetings/:id`.
5. Under **"Mock Event Simulation Panel"**:
   - Enter an attendee name (e.g. `Jordan Lee`) and click **"Simulate Join"**.
   - Notice the attendee appears with an active badge in the attendees list.
   - Click the departure icon next to any attendee to simulate them leaving.
6. Click **"End Connection"** to disconnect the session. The meeting status updates to `completed`.
