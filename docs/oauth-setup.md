# MeetMind AI — Platform OAuth & Developer Setup Guide

This guide details the prerequisites, scopes, and app configuration required to connect MeetMind AI to official conferencing APIs.

---

## 1. Zoom Video Communications

### App Registration
1. Visit the [Zoom App Marketplace](https://marketplace.zoom.us/).
2. Create a **General App** (User-managed or Account-level).
3. Set OAuth Redirect URL to:
   ```
   https://<your-domain>/api/v1/integrations/zoom/callback
   ```

### Required OAuth Scopes
- `meeting:read:admin` / `meeting:read` — Access meeting topics, join links, and host details
- `meeting:write:admin` / `meeting:write` — Update meeting settings and enable RTMS
- `user:read:admin` / `user:read` — Inspect organizer account profile

### Real-Time Media Streaming (RTMS)
- Zoom RTMS allows server-to-server WebSocket streaming of raw PCM audio and video frames directly from active meetings.
- RTMS requires enabling the **Real-Time Media Streams** feature flag in your Zoom Marketplace App settings.
- Prepare your Webhook endpoint to listen for `meeting.rtms.started` and `meeting.rtms.stopped` events.

### Environment Variables
```env
ZOOM_CLIENT_ID=your_zoom_client_id
ZOOM_CLIENT_SECRET=your_zoom_client_secret
ZOOM_WEBHOOK_SECRET_TOKEN=your_zoom_secret_token
```

---

## 2. Google Meet

### App Registration
1. Open the [Google Cloud Console](https://console.cloud.google.com/).
2. Enable the **Google Meet API** and **Google Calendar API**.
3. Configure your OAuth 2.0 Client ID under **APIs & Services > Credentials**.
4. Set Authorized Redirect URI:
   ```
   https://<your-domain>/api/v1/integrations/google_meet/callback
   ```

### Required OAuth Scopes
- `https://www.googleapis.com/auth/meetings.space.readonly` — View meeting spaces
- `https://www.googleapis.com/auth/meetings.space.created` — Create and schedule spaces
- `https://www.googleapis.com/auth/userinfo.email` — Identify linked Google account

### Media Access Restrictions & Developer Preview
- Standard Google Meet REST APIs provide space metadata and participant lists, but **do not stream raw audio directly via REST**.
- Media streaming requires the **Google Meet Media API** (currently in restricted Developer Preview) or joining via an authorized WebRTC bot client.

### Environment Variables
```env
GOOGLE_MEET_CLIENT_ID=your_google_client_id.apps.googleusercontent.com
GOOGLE_MEET_CLIENT_SECRET=your_google_client_secret
```

---

## 3. Microsoft Teams

### App Registration
1. Open the [Microsoft Entra Admin Center](https://entra.microsoft.com/) (formerly Azure Active Directory).
2. Register a new application under **App registrations**.
3. Set the Redirect URI (Web):
   ```
   https://<your-domain>/api/v1/integrations/microsoft_teams/callback
   ```

### Required Microsoft Graph Scopes & Permissions
- Delegated Scopes:
  - `OnlineMeetings.ReadWrite` — Schedule and query online meetings
  - `User.Read` — Read user profile
- Application Permissions (Required for Media Bot access):
  - `Calls.AccessMedia.All` — Access real-time audio and video streams (**requires Tenant Admin Consent**)
  - `Calls.JoinGroupCall.All` — Allow bot to join scheduled group calls

### Media Access Architecture
- Direct audio capture requires registering an **Azure Bot Service** using the Microsoft Graph Calling SDK, deployed on an Azure Virtual Machine or App Service with public TCP endpoints for media negotiation.

### Environment Variables
```env
TEAMS_CLIENT_ID=your_teams_client_id
TEAMS_CLIENT_SECRET=your_teams_client_secret
TEAMS_TENANT_ID=common  # or your specific Azure AD tenant ID
```
