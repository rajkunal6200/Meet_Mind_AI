# Browser microphone and tab audio capture

Audio capture is available for a connected meeting from its detail page. It does
not start when a meeting is connected or when the page is opened. Choose
**Start capture** and grant the browser's audio permission. The page shows the
active capture state and provides an immediate **Stop capture** control.

For spoken notes, choose **Quick voice note** from the meetings page. MeetMind
creates a note session, opens the detail page, and requests microphone access.

For a microphone or virtual loopback input, MeetMind uses `getUserMedia`. For a
browser call, YouTube video, or live stream, choose **Share tab audio** in the
browser picker. To capture a native app, choose the entire screen and enable
system audio if the browser and operating system offer it. This uses
`getDisplayMedia`; video tracks are not sent to MeetMind. Browser/OS support for
system audio varies. If it is unavailable, install a system loopback audio
device and select it as the audio input.

Audio is downmixed to mono, resampled to 16 kHz, and encoded as 100 ms PCM16
chunks by an `AudioWorklet`. Chunks travel over the authenticated meeting audio
WebSocket. A bounded client buffer and send acknowledgements limit queued audio
during network backpressure; stale chunks may be dropped and are reported in
the controls.

The backend validates the PCM format and forwards chunks through the existing
audio stream and transcription managers. Local WhisperLive is the default
transcription provider. Language detection defaults to automatic, which works
for mixed speech; a language code can also be selected in the meeting controls.
Deepgram remains an optional backend-configured provider, and its key is never
sent to the browser. The mock provider is for demos only and does not recognize
actual speech.

Raw audio is not written to the application database or saved as a recording
file. It is held temporarily in bounded in-memory buffers while it is processed.
Transcript events continue through the live transcript channel and committed
segments are saved as meeting history.

Choosing **Stop capture** stops the selected source tracks, closes the audio
processor and WebSocket, and asks the backend to stop the audio stream. If the
source ends, capture stops and the page reports the failure. Microphone capture
requires `getUserMedia`; tab audio requires `getDisplayMedia` (supported in
current desktop browsers); both require `AudioWorklet` and a secure context
(HTTPS or localhost).
