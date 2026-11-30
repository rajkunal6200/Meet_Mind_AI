"""
Meeting lifecycle and management API endpoints:
- POST /api/v1/meetings
- GET  /api/v1/meetings
- GET  /api/v1/meetings/{meeting_id}
- POST /api/v1/meetings/{meeting_id}/connect
- POST /api/v1/meetings/{meeting_id}/disconnect
- GET  /api/v1/meetings/{meeting_id}/status
- POST /api/v1/meetings/{meeting_id}/simulate/join
- POST /api/v1/meetings/{meeting_id}/simulate/leave
"""

from typing import Annotated, Literal
import uuid

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.assistant import Answer, Question, ask
from app.api.deps import get_current_active_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.meeting import (
    ConnectMeetingResponse,
    CreateMeetingRequest,
    MeetingDetailResponse,
    MeetingResponse,
    MeetingStatusResponse,
    ParticipantResponse,
    SimulateLeaveRequest,
    SimulateParticipantRequest,
)
from app.services.meeting import MeetingService

router = APIRouter(prefix="/meetings", tags=["Meetings"])


class AssistantExportCitation(BaseModel):
    speaker: str | None = None
    text: str = Field(min_length=1, max_length=2000)
    start: float = Field(ge=0)


class AssistantExportRequest(BaseModel):
    question: str = Field(default="", max_length=500)
    answer: str = Field(min_length=1, max_length=5000)
    citations: list[AssistantExportCitation] = Field(default_factory=list, max_length=12)


def _mermaid_safe_label(value: str) -> str:
    return value.replace('"', "'").replace("\n", " ")


@router.post(
    "",
    response_model=MeetingResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new meeting session",
)
async def create_meeting(
    body: CreateMeetingRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MeetingResponse:
    """
    Register a meeting under the authenticated user.
    Supports mock generation or linking existing external meeting links (Zoom, Meet, Teams).
    """
    service = MeetingService(db)
    return await service.create_meeting(user_id=current_user.id, request=body)


@router.get(
    "",
    response_model=list[MeetingResponse],
    summary="List all meetings for current user",
)
async def list_meetings(
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[MeetingResponse]:
    """
    Returns all meeting records owned by the authenticated user, ordered by creation date descending.
    """
    service = MeetingService(db)
    return await service.list_user_meetings(user_id=current_user.id)


@router.get(
    "/{meeting_id}",
    response_model=MeetingDetailResponse,
    summary="Get detailed meeting view with attendees and sessions",
)
async def get_meeting(
    meeting_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MeetingDetailResponse:
    """
    Retrieve full meeting metadata, active sessions, and participant logs.
    Enforces strict user ownership verification (returns 403 Forbidden on mismatch).
    """
    service = MeetingService(db)
    return await service.get_meeting_detail(user_id=current_user.id, meeting_id=meeting_id)


@router.delete("/{meeting_id}", response_model=dict[str, bool], summary="Delete a meeting and all saved history")
async def delete_meeting(
    meeting_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, bool]:
    """Stop live capture, then permanently delete the meeting and cascaded transcript data."""
    from app.audio.manager import get_audio_stream_manager

    await MeetingService(db).get_meeting_detail(user_id=current_user.id, meeting_id=meeting_id)
    await get_audio_stream_manager().stop_stream_for_meeting(str(meeting_id))
    await MeetingService(db).delete_meeting(user_id=current_user.id, meeting_id=meeting_id)
    return {"deleted": True}


@router.post(
    "/{meeting_id}/connect",
    response_model=ConnectMeetingResponse,
    summary="Connect bot/capture adapter to meeting",
)
async def connect_meeting(
    meeting_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ConnectMeetingResponse:
    """
    Dispatches connection request to the designated meeting provider.
    Initiates audio streaming pipeline and records active session state.
    """
    service = MeetingService(db)
    return await service.connect_meeting(user_id=current_user.id, meeting_id=meeting_id)


@router.post(
    "/{meeting_id}/disconnect",
    response_model=ConnectMeetingResponse,
    summary="Disconnect capture and end active meeting session",
)
async def disconnect_meeting(
    meeting_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ConnectMeetingResponse:
    """
    Gracefully disconnects audio streaming and closes all associated session records.
    """
    service = MeetingService(db)
    return await service.disconnect_meeting(user_id=current_user.id, meeting_id=meeting_id)


@router.get(
    "/{meeting_id}/status",
    response_model=MeetingStatusResponse,
    summary="Get real-time meeting connection and participant status",
)
async def get_meeting_status(
    meeting_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MeetingStatusResponse:
    """
    Queries live provider connection status and active participant count.
    """
    service = MeetingService(db)
    return await service.get_meeting_status(user_id=current_user.id, meeting_id=meeting_id)


@router.post(
    "/{meeting_id}/simulate/join",
    response_model=ParticipantResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Simulate participant join event (Mock provider)",
)
async def simulate_join(
    meeting_id: uuid.UUID,
    body: SimulateParticipantRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> ParticipantResponse:
    """
    Simulates a participant joining a mock meeting session.
    Emits participant.joined event and logs idempotency records.
    """
    service = MeetingService(db)
    return await service.simulate_participant_joined(
        user_id=current_user.id,
        meeting_id=meeting_id,
        request=body,
    )


@router.post(
    "/{meeting_id}/simulate/leave",
    response_model=dict[str, str],
    summary="Simulate participant leave event (Mock provider)",
)
async def simulate_leave(
    meeting_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    body: SimulateLeaveRequest | None = None,
    display_name: str | None = Query(default=None, description="Participant display name"),
) -> dict[str, str]:
    """
    Simulates a participant leaving a mock meeting session.
    Marks participant as left and emits participant.left event.
    """
    name = (body.display_name if body else None) or display_name
    if not name:
        return {"error": "display_name required"}

    service = MeetingService(db)
    return await service.simulate_participant_left(
        user_id=current_user.id,
        meeting_id=meeting_id,
        display_name=name,
    )


@router.get("/{meeting_id}/memory")
async def meeting_memory(
    meeting_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    minutes: Annotated[int | None, Query(ge=1, le=1440)] = None,
    search: Annotated[str, Query(max_length=200)] = "",
    cursor: Annotated[str | None, Query(max_length=64)] = None,
):
    from datetime import timedelta
    from sqlalchemy import select, func, or_, and_
    from app.models.transcript_segment import TranscriptSegment as Segment

    await MeetingService(db).get_meeting_detail(user_id=current_user.id, meeting_id=meeting_id)
    query = select(Segment).where(Segment.meeting_id == meeting_id)
    if cursor:
        anchor = await db.scalar(select(Segment).where(Segment.meeting_id == meeting_id, Segment.id == cursor))
        if anchor:
            query = query.where(or_(
                Segment.observed < anchor.observed,
                and_(Segment.observed == anchor.observed, Segment.start < anchor.start),
                and_(Segment.observed == anchor.observed, Segment.start == anchor.start, Segment.id < anchor.id),
            ))
    if minutes:
        latest = await db.scalar(select(func.max(Segment.observed)).where(Segment.meeting_id == meeting_id))
        if latest:
            query = query.where(Segment.observed >= latest - timedelta(minutes=minutes))
    if search.strip():
        query = query.where(Segment.text.icontains(search.strip(), autoescape=True))
    rows = await db.scalars(query.order_by(Segment.observed.desc(), Segment.start.desc(), Segment.id.desc()).limit(200))
    return [dict(id=row.id, stream=row.stream_id, speaker=row.speaker, text=row.text,
                 start=row.start, end=row.end, observed=row.observed.isoformat()) for row in reversed(rows.all())]


async def _load_full_transcript(
    db: AsyncSession, meeting_id: uuid.UUID, minutes: int | None = None, limit: int | None = None,
) -> list[dict]:
    from datetime import timedelta
    from sqlalchemy import func, select
    from app.models.transcript_segment import TranscriptSegment as Segment

    query = select(Segment).where(Segment.meeting_id == meeting_id)
    if minutes:
        latest = await db.scalar(select(func.max(Segment.observed)).where(Segment.meeting_id == meeting_id))
        if latest:
            query = query.where(Segment.observed >= latest - timedelta(minutes=minutes))
    if limit:
        query = query.order_by(Segment.observed.desc(), Segment.start.desc(), Segment.id.desc()).limit(limit)
        rows = list((await db.scalars(query)).all())[::-1]
    else:
        rows = (await db.scalars(query.order_by(Segment.observed, Segment.start, Segment.id))).all()
    return [dict(id=row.id, stream=row.stream_id, speaker=row.speaker, text=row.text,
                 start=row.start, end=row.end, observed=row.observed.isoformat()) for row in rows]


@router.get("/{meeting_id}/brief")
async def meeting_brief(
    meeting_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    question: Annotated[str, Query(max_length=300)] = "",
    minutes: Annotated[int | None, Query(ge=1, le=1440)] = None,
):
    from app.agents.orchestrator import analysis, find_stack_insights

    meeting = await MeetingService(db).get_meeting_detail(user_id=current_user.id, meeting_id=meeting_id)
    segments = await _load_full_transcript(
        db, meeting_id, minutes, limit=200 if meeting.status == "connected" else None,
    )
    result = await analysis.ainvoke({"segments": segments, "question": question})
    insights = find_stack_insights(segments)
    return {**{key: result[key] for key in ("overview", "decisions", "tasks", "answers")}, **insights}


@router.get("/{meeting_id}/report.{extension}")
async def meeting_report(
    extension: Literal["md", "docx", "pdf"],
    meeting_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    include_diagram: bool = Query(default=False),
):
    from fastapi.responses import Response
    from starlette.concurrency import run_in_threadpool
    from app.services.report import render_report
    from sqlalchemy import select
    from app.agents.orchestrator import find_decisions, find_stack_insights, find_tasks
    from app.models.transcript_segment import TranscriptSegment as Segment

    meeting = await MeetingService(db).get_meeting_detail(user_id=current_user.id, meeting_id=meeting_id)
    rows = await db.scalars(select(Segment).where(Segment.meeting_id == meeting_id)
                            .order_by(Segment.observed, Segment.start, Segment.id))
    segments = [dict(id=s.id, stream=s.stream_id, text=s.text, start=s.start, end=s.end,
                     speaker=s.speaker) for s in rows]
    lines = [f"# {meeting.title}"]
    stack = find_stack_insights(segments)
    graph = {
        "technology": [entry["topic"] for entry in stack["technology"]],
        "business": [entry["topic"] for entry in stack["business"]],
    }
    sections = [
        ("Decision statements", find_decisions({"segments": segments})["decisions"]),
        ("Task statements", find_tasks({"segments": segments})["tasks"]),
        ("Technology stack", stack["technology"]),
        ("Business topics", stack["business"]),
        ("Transcript", segments),
    ]
    for heading, entries in sections:
        lines.extend(["", f"## {heading}", ""])
        for segment in entries:
            if "topic" in segment:
                lines.append(f"- {segment['topic']}: {segment['explanation']}")
                lines.append(f"  Why used: {segment['reason']}")
                for source in segment["sources"]:
                    lines.append(f"  - [{source['start']:.1f}s · {source['speaker'] or 'Unknown speaker'}] {source['text']}")
            else:
                lines.append(f"- [{segment['start']:.1f}s · {segment['speaker'] or 'Unknown speaker'}] {segment['text']}")
        if not entries:
            lines.append("No recorded evidence.")
    if include_diagram:
        lines.extend(["", "## Technology and business concept map", ""])
        if extension == "md":
            lines.extend([
                "Concepts are grouped from transcript mentions; links show grouping, not cause and effect.",
                "", "```mermaid", "flowchart LR", '  meeting["Meeting discussion"]',
            ])
            for index, topic in enumerate(graph["technology"]):
                lines.append(f'  tech{index}["{_mermaid_safe_label(topic)}"] --> meeting')
            for index, topic in enumerate(graph["business"]):
                lines.append(f'  meeting --> business{index}["{_mermaid_safe_label(topic)}"]')
            lines.extend(["```", ""])
    content = await run_in_threadpool(render_report, lines, extension, graph if include_diagram else None)
    types = {"md": "text/markdown", "pdf": "application/pdf",
             "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
    return Response(content, media_type=types[extension],
                    headers={"Content-Disposition": f'attachment; filename="meeting-{meeting_id}.{extension}"'})


@router.post("/{meeting_id}/assistant/export.{extension}")
async def export_assistant_response(
    extension: Literal["md", "docx", "pdf"],
    meeting_id: uuid.UUID,
    body: AssistantExportRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    from fastapi.responses import Response
    from starlette.concurrency import run_in_threadpool
    from app.services.report import render_report

    meeting = await MeetingService(db).get_meeting_detail(user_id=current_user.id, meeting_id=meeting_id)
    lines = [f"# {meeting.title}", "", "## AI response", ""]
    if body.question.strip():
        lines.extend(["## Question", body.question.strip(), ""])
    lines.extend(body.answer.strip().splitlines())
    if body.citations:
        lines.extend(["", "## Transcript sources", ""])
        for citation in body.citations:
            timestamp = f"{int(citation.start // 60)}:{int(citation.start % 60):02d}"
            speaker = citation.speaker or "Unidentified speaker"
            lines.append(f"- [{timestamp} · {speaker}] {citation.text}")
    content = await run_in_threadpool(render_report, lines, extension)
    media_types = {
        "md": "text/markdown",
        "pdf": "application/pdf",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }
    return Response(
        content,
        media_type=media_types[extension],
        headers={"Content-Disposition": f'attachment; filename="meeting-{meeting_id}-ai-response.{extension}"'},
    )



@router.post("/{meeting_id}/assistant", response_model=Answer)
async def ask_assistant(
    meeting_id: uuid.UUID, body: Question,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    minutes: Annotated[int | None, Query(ge=1, le=1440)] = None,
):
    await MeetingService(db).get_meeting_detail(user_id=current_user.id, meeting_id=meeting_id)
    segments = await _load_full_transcript(db, meeting_id, minutes)
    return await ask(body.question, segments, body.answer_language)


@router.get("/history/search")
async def search_history(
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    term: Annotated[str, Query(min_length=2, max_length=200)],
):
    from sqlalchemy import select
    from app.models.meeting import Meeting
    from app.models.transcript_segment import TranscriptSegment as Segment

    result = await db.execute(select(Segment, Meeting.title).join(Meeting, Meeting.id == Segment.meeting_id)
                              .where(Meeting.user_id == current_user.id, Segment.text.icontains(term, autoescape=True))
                              .order_by(Segment.observed.desc()).limit(50))
    return [dict(id=s.id, meeting_id=s.meeting_id, title=title, speaker=s.speaker, start=s.start, text=s.text)
            for s, title in result]
