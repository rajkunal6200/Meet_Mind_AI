# Live meeting workspace

MeetMind is a meeting audio capture and transcript workspace. It processes live
audio into interim and confirmed transcript lines, broadcasts those lines to
the meeting page, and saves confirmed segments in the account's meeting
history. The history page supports search, catch-up windows, older-page loading,
and full PDF, DOCX, or Markdown exports.

## Capturing calls and streams

Connect a meeting session, then choose an audio source on its detail page:

- **Microphone** captures the selected input.
- **Shared browser tab or screen audio** uses the browser picker. Select the
  tab playing the call, YouTube video, or live stream and enable **Share tab
  audio**. MeetMind sends audio only; it does not send the shared video.
- **Quick voice note** creates a short voice-note session and starts microphone
  capture automatically after the browser permission prompt.

For a native desktop app, the picker can offer system audio depending on the
browser and OS. If it does not, select an OS loopback device (for example,
BlackHole on macOS) from the audio input list. A web page cannot silently tap
every app's output; the OS requires an explicit sharing permission or loopback
input. Browser system-audio support varies by platform.

Native Zoom, Google Meet, and Teams bot media connections are not fully wired
to their provider APIs in this repository. Their OAuth and lifecycle adapters
are partly implemented, but the current provider `connect` hooks create local
session records; they do not join a call or receive its audio. Capture those
calls by sharing the call tab in the browser. Direct bot capture needs the
platform's media API, app registration, permissions, and a provider-specific
media adapter.

## Language and speakers

WhisperLive is the local speech-to-text default and now starts with the faster
multilingual `tiny` model. This improves CPU responsiveness with some accuracy
trade-off; `base` and `small` remain configurable. The meeting controls offer
automatic language detection for mixed speech or a language code for
single-language sessions. Committed lines preserve the recognized words in the
transcript. Per-speaker labels depend on WhisperLive diarization support, which
is optional and disabled by default; labels are not automatically mapped to
attendee names.

## Long sessions, saved history, and deletion

Audio is processed in bounded chunks and client queues. The interface reports
backpressure drops and reconnects a lost audio WebSocket. The Compose
WhisperLive server's connection lifetime is seven days by default
(`WHISPERLIVE_MAX_CONNECTION_TIME`), replacing the previous one-hour cap.
Transcript segments are stored independently of the live page's short rolling
view. Older transcript pages can be loaded as needed, and exports include the
complete saved transcript.

Use **Delete history** on a meeting to stop capture and permanently delete that
meeting and its transcript, participants, sessions, and other meeting records.
Reports are generated from the saved transcript, so deleting the meeting also
removes the data used to generate them. Raw audio is not saved as a recording.

## Briefs, answers, and stack map

The meeting page shows recent transcript evidence, decision/task matches, and
a technology/business map with definitions and source quotes. The map uses a
small local vocabulary: it is a helpful index, not a claim that every stack
mention or rationale has been detected. It reports when a matching quote does
not state why a tool was chosen.

Choose **Generate meeting overview** to summarize across the full saved
transcript. Ollama is the no-key local model provider; install Ollama, download
`qwen3:4b`, and set `MEETING_AI_PROVIDER=ollama`. The model runs on your own
computer and does not charge per request. `qwen3:1.7b` is a smaller/faster
option. Install the Ollama app on macOS or use its local installer on other
platforms. For the Docker Compose backend on macOS, Ollama can run as a normal Mac
app and MeetMind reaches it at `host.docker.internal:11434`; for a native
backend, it uses `localhost:11434`. Pull the model once with
`ollama pull qwen3:4b`. To switch to paid providers later, set
`MEETING_AI_PROVIDER=openai` or `gemini` and add the matching API key. With the
`local` provider, Q&A returns transcript evidence rather than generated
answers. Source quotes stay in the language originally recognized.

All AI answers are grounded in retrieved transcript excerpts and include
citations when the configured model returns valid evidence references. Local
meeting briefs and the technology/business map work without cloud model
credentials.
