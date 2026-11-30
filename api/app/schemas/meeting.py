"""
Pydantic schemas for meetings, participants, and session lifecycle management.
"""

from datetime import datetime
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict, Field


class CreateMeetingRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=255, description="Title or topic of the meeting")
    platform: str = Field(default="mock", description="Platform identifier: mock, zoom, google_meet, microsoft_teams, youtube_live")
    external_meeting_id: str | None = Field(default=None, description="External meeting ID or room code")
    meeting_url: str | None = Field(default=None, description="Direct URL to join the meeting")


class ParticipantResponse(BaseModel):
    id: uuid.UUID
    display_name: str
    email: str | None
    role: str
    joined_at: datetime
    left_at: datetime | None
    is_speaking: bool

    model_config = ConfigDict(from_attributes=True)


class SessionResponse(BaseModel):
    id: uuid.UUID
    session_status: str
    started_at: datetime | None
    ended_at: datetime | None
    provider_session_id: str | None
    error_message: str | None

    model_config = ConfigDict(from_attributes=True)


class MeetingResponse(BaseModel):
    id: uuid.UUID
    title: str
    platform: str
    status: str
    external_meeting_id: str | None
    meeting_url: str | None
    started_at: datetime | None
    ended_at: datetime | None
    created_at: datetime
    participants_count: int = 0

    model_config = ConfigDict(from_attributes=True)


class MeetingDetailResponse(MeetingResponse):
    participants: list[ParticipantResponse] = []
    sessions: list[SessionResponse] = []


class ConnectMeetingResponse(BaseModel):
    status: str
    is_connected: bool
    session_id: str | None
    started_at: datetime | None
    details: dict[str, Any] = {}


class MeetingStatusResponse(BaseModel):
    meeting_id: uuid.UUID
    status: str
    is_connected: bool
    session_id: str | None
    active_participants_count: int
    started_at: datetime | None
    ended_at: datetime | None


class SimulateParticipantRequest(BaseModel):
    display_name: str = Field(..., min_length=2, max_length=100)
    email: str | None = None
    role: str = Field(default="attendee")


class SimulateLeaveRequest(BaseModel):
    display_name: str = Field(..., min_length=1, max_length=100)


class SimulateSpeakingRequest(BaseModel):
    display_name: str = Field(..., min_length=1)
    is_speaking: bool = True
