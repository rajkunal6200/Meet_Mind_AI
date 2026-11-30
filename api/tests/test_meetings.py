"""
Comprehensive test suite for Meeting Lifecycle & Management.
Covers:
- Meeting creation (Mock auto-generation vs explicit external IDs)
- Listing user meetings
- Meeting connection & session tracking
- Real-time status inspection
- Simulating participant join & leave (Mock provider)
- Meeting disconnection & session cleanup
- User-level authorization & ownership protection (403 on cross-tenant access)
- Provider event idempotency (duplicate event suppression)
- Unauthorized access rejection (401)
"""

import uuid
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.provider_event import ProviderEvent
from app.services.meeting import MeetingService


async def create_user_and_headers(async_client: AsyncClient, email: str, name: str) -> tuple[dict[str, str], str]:
    payload = {
        "name": name,
        "email": email,
        "password": "Password123!",
        "confirm_password": "Password123!",
    }
    res = await async_client.post("/api/v1/auth/register", json=payload)
    data = res.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data["user"]["id"]


class TestMeetingLifecycle:
    """End-to-end lifecycle testing for meetings."""

    @pytest.mark.asyncio
    async def test_create_mock_meeting(self, async_client: AsyncClient) -> None:
        headers, _ = await create_user_and_headers(async_client, "alice_meet@meetmind.ai", "Alice")
        payload = {
            "title": "Quarterly Product Review",
            "platform": "mock",
        }
        res = await async_client.post("/api/v1/meetings", headers=headers, json=payload)
        assert res.status_code == 201
        data = res.json()
        assert data["title"] == "Quarterly Product Review"
        assert data["platform"] == "mock"
        assert data["status"] == "scheduled"
        assert data["external_meeting_id"].startswith("mock-meet-")
        assert "https://mock.meetmind.ai/join/" in data["meeting_url"]

    @pytest.mark.asyncio
    async def test_list_user_meetings(self, async_client: AsyncClient) -> None:
        headers, _ = await create_user_and_headers(async_client, "bob_meet@meetmind.ai", "Bob")
        # Create two meetings
        await async_client.post("/api/v1/meetings", headers=headers, json={"title": "M1", "platform": "mock"})
        await async_client.post("/api/v1/meetings", headers=headers, json={"title": "M2", "platform": "mock"})

        res = await async_client.get("/api/v1/meetings", headers=headers)
        assert res.status_code == 200
        meetings = res.json()
        assert len(meetings) == 2
        titles = [m["title"] for m in meetings]
        assert "M1" in titles
        assert "M2" in titles

    @pytest.mark.asyncio
    async def test_connect_and_disconnect_meeting(self, async_client: AsyncClient) -> None:
        headers, _ = await create_user_and_headers(async_client, "carol_meet@meetmind.ai", "Carol")
        # 1. Create
        create_res = await async_client.post(
            "/api/v1/meetings",
            headers=headers,
            json={"title": "Sprint Planning", "platform": "mock"},
        )
        meeting_id = create_res.json()["id"]

        # 2. Connect
        conn_res = await async_client.post(f"/api/v1/meetings/{meeting_id}/connect", headers=headers)
        assert conn_res.status_code == 200
        conn_data = conn_res.json()
        assert conn_data["is_connected"] is True
        assert conn_data["status"] == "connected"
        assert conn_data["session_id"] is not None

        # 3. Status check
        status_res = await async_client.get(f"/api/v1/meetings/{meeting_id}/status", headers=headers)
        assert status_res.status_code == 200
        status_data = status_res.json()
        assert status_data["is_connected"] is True
        assert status_data["active_participants_count"] >= 1  # Host seeded automatically

        # 4. Detail check
        detail_res = await async_client.get(f"/api/v1/meetings/{meeting_id}", headers=headers)
        assert detail_res.status_code == 200
        detail_data = detail_res.json()
        assert len(detail_data["participants"]) >= 1
        assert detail_data["participants"][0]["role"] == "host"
        assert len(detail_data["sessions"]) == 1
        assert detail_data["sessions"][0]["session_status"] == "active"

        # 5. Disconnect
        disc_res = await async_client.post(f"/api/v1/meetings/{meeting_id}/disconnect", headers=headers)
        assert disc_res.status_code == 200
        disc_data = disc_res.json()
        assert disc_data["is_connected"] is False
        assert disc_data["status"] == "completed"

        # 6. Verify status updated to completed
        status_res2 = await async_client.get(f"/api/v1/meetings/{meeting_id}/status", headers=headers)
        assert status_res2.json()["is_connected"] is False
        assert status_res2.json()["status"] == "completed"

    @pytest.mark.asyncio
    async def test_simulate_participants_flow(self, async_client: AsyncClient) -> None:
        headers, _ = await create_user_and_headers(async_client, "dan_meet@meetmind.ai", "Dan")
        # Create and connect
        m_res = await async_client.post(
            "/api/v1/meetings",
            headers=headers,
            json={"title": "Design Critique", "platform": "mock"},
        )
        meeting_id = m_res.json()["id"]
        await async_client.post(f"/api/v1/meetings/{meeting_id}/connect", headers=headers)

        # Simulate attendee joining
        join_res = await async_client.post(
            f"/api/v1/meetings/{meeting_id}/simulate/join",
            headers=headers,
            json={"display_name": "Elena Rostova", "email": "elena@meetmind.ai", "role": "attendee"},
        )
        assert join_res.status_code == 201
        participant = join_res.json()
        assert participant["display_name"] == "Elena Rostova"
        assert participant["role"] == "attendee"
        assert participant["left_at"] is None

        # Check detail reflects new participant
        detail_res = await async_client.get(f"/api/v1/meetings/{meeting_id}", headers=headers)
        names = [p["display_name"] for p in detail_res.json()["participants"]]
        assert "Elena Rostova" in names

        # Simulate attendee leaving
        leave_res = await async_client.post(
            f"/api/v1/meetings/{meeting_id}/simulate/leave?display_name=Elena%20Rostova",
            headers=headers,
        )
        assert leave_res.status_code == 200

        # Check status reflects active participant count decrease
        detail_res2 = await async_client.get(f"/api/v1/meetings/{meeting_id}", headers=headers)
        elena = next(p for p in detail_res2.json()["participants"] if p["display_name"] == "Elena Rostova")
        assert elena["left_at"] is not None


class TestMeetingSecurityAndOwnership:
    """Tests for authorization checks, cross-tenant isolation, and idempotency."""

    @pytest.mark.asyncio
    async def test_user_cannot_access_another_users_meeting(self, async_client: AsyncClient) -> None:
        # User 1 creates meeting
        headers1, _ = await create_user_and_headers(async_client, "user1@meetmind.ai", "User One")
        m_res = await async_client.post(
            "/api/v1/meetings",
            headers=headers1,
            json={"title": "Confidential Board Meeting", "platform": "mock"},
        )
        meeting_id = m_res.json()["id"]

        # User 2 tries to access
        headers2, _ = await create_user_and_headers(async_client, "user2@meetmind.ai", "User Two")
        res_get = await async_client.get(f"/api/v1/meetings/{meeting_id}", headers=headers2)
        assert res_get.status_code == 403
        assert "You do not have access to this meeting resource" in res_get.json()["detail"]

        res_conn = await async_client.post(f"/api/v1/meetings/{meeting_id}/connect", headers=headers2)
        assert res_conn.status_code == 403

        res_disc = await async_client.post(f"/api/v1/meetings/{meeting_id}/disconnect", headers=headers2)
        assert res_disc.status_code == 403

    @pytest.mark.asyncio
    async def test_unauthenticated_request_rejected(self, async_client: AsyncClient) -> None:
        fake_id = uuid.uuid4()
        res = await async_client.get(f"/api/v1/meetings/{fake_id}")
        assert res.status_code == 401

    @pytest.mark.asyncio
    async def test_event_idempotency(self, db_session: AsyncSession) -> None:
        """Verify duplicate events with identical event_id are rejected to avoid replay bugs."""
        service = MeetingService(db_session)
        event_id = "evt_unique_12345"

        first_insert = await service.record_event(
            provider="mock",
            event_id=event_id,
            event_type="meeting.started",
            meeting_id=None,
            payload={"action": "started"},
        )
        await db_session.commit()
        assert first_insert is True

        # Replaying same event ID
        second_insert = await service.record_event(
            provider="mock",
            event_id=event_id,
            event_type="meeting.started",
            meeting_id=None,
            payload={"action": "started"},
        )
        assert second_insert is False
