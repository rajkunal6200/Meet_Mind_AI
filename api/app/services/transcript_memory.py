import hashlib
import json
import uuid

from sqlalchemy.dialects.postgresql import insert

from app.audio.transcription.events import TranscriptionEvent
from app.db.session import AsyncSessionLocal
from app.models.transcript_segment import TranscriptSegment


async def save_final(event: TranscriptionEvent) -> None:
    if not event.is_final or not event.transcript_text.strip():
        return
    identity = [event.meeting_id, event.stream_id, event.speaker, event.start_timestamp,
                event.end_timestamp, event.transcript_text]
    key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    async with AsyncSessionLocal.begin() as db:
        await db.execute(insert(TranscriptSegment).values(
            id=key, meeting_id=uuid.UUID(event.meeting_id), stream_id=event.stream_id,
            speaker=event.speaker, text=event.transcript_text, start=event.start_timestamp,
            end=event.end_timestamp, observed=event.event_timestamp,
        ).on_conflict_do_nothing(index_elements=["id"]))
