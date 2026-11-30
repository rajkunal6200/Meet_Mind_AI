# Local real-time transcription

MeetMind defaults to local transcription through a WhisperLive server using its
faster-whisper backend. The browser still sends microphone chunks to the
authenticated MeetMind audio WebSocket. `AudioStreamManager` forwards those
chunks to the provider, which relays them to the local WhisperLive process and
maps partial and committed segments back into MeetMind's existing transcript
events. The browser never connects directly to WhisperLive.

WhisperLive is a separate local process because its upstream streaming server
owns its model lifecycle and inference workers. It supports a streaming client
that accepts mono 16 kHz PCM and emits in-progress and committed segments. The
MeetMind adapter sends the existing PCM16 frames and does not store or record
audio. See the [WhisperLive project](https://github.com/collabora/WhisperLive)
for its upstream protocol and engine details.

## Run with Docker Compose

The Compose stack builds WhisperLive for the host architecture, keeps its CPU
model in a persistent cache, and loads the model before the service becomes
healthy:

```sh
# On first setup, create the local configuration files.
cp -n .env.example .env
cp -n api/.env.example api/.env
docker compose up --build
```

The first startup downloads the configured model into the
`meetmind_whisperlive_cache` volume. Later microphone sessions reuse the model
already held in memory. Audio stays on the local Compose network between the
backend and WhisperLive; no Deepgram key is used in local mode.

## Run WhisperLive natively

WhisperLive's Python package supports Python 3.12, which matches the backend.
Its native installation needs PortAudio for the package's microphone client
dependency, even though MeetMind supplies audio over the network. Install
PortAudio for your OS, then install and run WhisperLive in a separate virtual
environment so its ML dependencies do not change MeetMind's pinned FastAPI
environment:

```sh
# macOS
brew install portaudio

# Debian or Ubuntu instead of the macOS command:
# sudo apt-get install portaudio19-dev

# Fedora instead of the macOS command:
# sudo dnf install portaudio-devel

git clone https://github.com/collabora/WhisperLive.git
cd WhisperLive
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install .
python run_server.py --port 9090 --backend faster_whisper \
  --max_clients 40 --max_connection_time 604800
```

For a backend running outside Docker, set `LOCAL_STT_SERVER_URL=ws://localhost:9090`.
For the Compose backend, the service URL is `ws://whisperlive:9090` and is set
by `docker-compose.yml`.

## Model, cache, and hardware

`LOCAL_STT_MODEL` now defaults to the multilingual `tiny` model to prioritize
CPU live latency. This trades some accuracy for speed; change both model
settings to `base` or `small` if your hardware can keep up and accuracy matters
more. The root `.env` uses `WHISPERLIVE_MODEL=Systran/faster-whisper-tiny` for
the same model. Automatic language detection is the default for
multilingual and mixed speech. The meeting controls can set a language code
when a call is mostly in one language.
WhisperLive also supports model sizes such
as `tiny`, `base`, `medium`, and `large` variants. Model weights are downloaded
on first use and cached locally. Larger models use more disk and memory and can
take longer to load. No model files are committed to this repository.

WhisperLive's faster-whisper server automatically selects CUDA when available
and otherwise uses CPU. Its current upstream implementation selects int8 on
CPU and a GPU precision based on device capability; `LOCAL_STT_DEVICE` and
`LOCAL_STT_COMPUTE_TYPE` are not exposed by the upstream streaming protocol, so
MeetMind does not advertise settings that it cannot apply. The default Compose
image is CPU-only. Upstream also publishes a GPU image for hosts configured
with NVIDIA Container Toolkit. Actual latency depends on the host, model, and
number of concurrent meetings; MeetMind has not benchmarked hardware here.

The Compose image uses CPU PyTorch and faster-whisper and builds for the
machine running Docker, including ARM64 Macs. It also configures WhisperLive to
accept the PCM16 audio MeetMind sends and loads one shared model at startup.
For details about supported backends and model behavior, see the
[WhisperLive install guide](https://github.com/collabora/WhisperLive#installation)
and [CPU/GPU container instructions](https://github.com/collabora/WhisperLive#whisper-live-server-in-docker).

## Configuration and provider selection

Backend settings are in `api/.env.example`:

| Setting | Default | Purpose |
|---|---|---|
| `TRANSCRIPTION_PROVIDER` | `local` | Select `local`, `mock`, or legacy `deepgram` |
| `LOCAL_STT_ENABLED` | `true` | Enable or disable local sessions |
| `LOCAL_STT_ENGINE` | `whisperlive` | Local engine adapter |
| `LOCAL_STT_SERVER_URL` | `ws://localhost:9090` | Local WhisperLive WebSocket address |
| `LOCAL_STT_MODEL` | `tiny` | Multilingual model requested for each session; larger models trade latency for accuracy |
| `WHISPERLIVE_MODEL` | `Systran/faster-whisper-tiny` | Faster-whisper model repo preloaded by Compose; keep aligned with `LOCAL_STT_MODEL` |
| `WHISPERLIVE_CPU_THREADS` | `4` | CPU worker threads; tune to available cores |
| `WHISPERLIVE_MAX_CONNECTION_TIME` | `604800` seconds (7 days) | Upstream client lifetime; avoids the previous one-hour cap breaking long meetings |
| `LOCAL_STT_LANGUAGE` | empty | Language hint; leave empty for automatic detection of multilingual or mixed speech |
| `LOCAL_STT_VAD_ENABLED` | `true` | Enable WhisperLive voice activity detection |
| `LOCAL_STT_DIARIZATION_ENABLED` | `false` | Request optional speaker diarization |
| `LOCAL_STT_SAME_OUTPUT_THRESHOLD` | `2` | Number of repeated partial results before a phrase is confirmed; lower values confirm phrases sooner |
| `LOCAL_STT_WORD_TIMESTAMPS` | `false` | Enable slower per-word alignment when word-level timing is needed |
| `LOCAL_STT_CONNECT_TIMEOUT_SECONDS` | `10` | WebSocket connect timeout |
| `LOCAL_STT_READY_TIMEOUT_SECONDS` | `120` | Maximum wait for model initialization |
| `LOCAL_STT_SHUTDOWN_TIMEOUT_SECONDS` | `30` | Maximum wait while flushing the final segment |

Use `TRANSCRIPTION_PROVIDER=mock` for deterministic tests. It emits scripted
sample text and does not recognize microphone speech. Use
`TRANSCRIPTION_PROVIDER=deepgram` only for the optional legacy integration and
configure `DEEPGRAM_API_KEY` on the backend. Local mode does not read or require
that key. If the local server or model fails to initialize, MeetMind reports
the error and does not switch to mock. Diarization is off by default and
requires the optional diarization support to be installed in the WhisperLive
environment.

No inference audio is sent to a cloud provider in local mode. The initial model
download does require internet access; subsequent inference is handled by the
local WhisperLive process. Raw audio is not written to the MeetMind database or
saved as a recording.
