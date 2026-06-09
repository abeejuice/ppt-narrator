# PPT Narrator

Upload a `.pptx`, get back a narrated version: AI drafts a spoken script for
each slide (using both the slide text and a rendered image, so it can describe
charts and photos), you review/edit the scripts, then it generates per-slide
audio and produces two outputs — a downloadable `.pptx` with narration embedded
(auto-advancing per slide) and a browser-based web player.

## One-time setup

```bash
brew install --cask libreoffice   # provides the `soffice` CLI used to render slides

cd ppt-narrator
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# edit .env — add your OPENAI_API_KEY and choose an APP_PASSWORD
```

## Run

```bash
source venv/bin/activate
uvicorn app.main:app --reload
```

Open http://localhost:8000, log in with any username and your `APP_PASSWORD`,
upload a `.pptx`, watch live progress while AI drafts narration, review/edit
the scripts, then download the narrated deck or open the web player.

## Deploy (Railway)

A `Dockerfile` is included. Connect the GitHub repo to Railway, set
`OPENAI_API_KEY` and `APP_PASSWORD` as environment variables in the Railway
dashboard, and deploy. Railway injects `$PORT` automatically.

---

## What's new in v2

### GalenAI brand UI
- **Space Grotesk** font throughout
- **Orange-coral palette** (`#f36d41`) derived from GalenAI brand icons
- Card-based layout with warm off-white background
- Stethoscope icon in the site header

### Mascot characters
- **Dr. Mira** appears on the upload and script-drafting loading page — she
  animates gently as if reading and writing, next to a mini slide-preview prop
- **Dr. Kai** appears on the audio synthesis loading page — he bobs as if
  speaking into a microphone, next to animated orange sound-wave bars

### Real-time per-step progress
Previously the pipeline ran synchronously inside the HTTP request (browser
froze for 2–3+ minutes). Now:
- Each pipeline stage runs in a **background daemon thread**
- A `/status/{job_id}` polling endpoint returns live JSON `{stage, progress}`
- Dedicated loading pages (`/uploading/` and `/processing/`) poll every 2s and
  update the progress bar and slide counter in real time
- Example: "Drafting narration for slide 4 of 11…" / "Synthesizing audio for
  slide 7 of 11…"

### "Still working" UX
If a single TTS call takes more than 8 seconds (OpenAI tts-1 can take up to
30s per slide), a pulsing sub-message appears: *"⏳ Still generating… OpenAI
TTS can take up to 30s per slide."* It disappears automatically when the next
slide starts.

### Graceful server-restart handling
All job routes (`/review/`, `/result/`, `/download/`) now return a clean
HTTP 404 with a helpful message if the server restarts and in-memory job state
is lost, instead of a raw 500 traceback.

---

## Architecture

```
Upload .pptx
  └─ pptx_parser  → extract slide text/notes
  └─ (background thread)
       └─ slide_renderer  → LibreOffice → PNG per slide
       └─ narration_generator  → GPT-4o vision → script per slide
  └─ /uploading/{id} polls /status/{id} every 2s → redirects to /review

Review & edit scripts
  └─ (background thread)
       └─ tts_generator  → OpenAI tts-1 → MP3 per slide
       └─ pptx_embedder  → embed audio into deck
       └─ player_builder → self-contained HTML web player
  └─ /processing/{id} polls /status/{id} every 2s → redirects to /result

Result
  └─ download narrated .pptx
  └─ open web player (seek bar, speed control, fullscreen, thumbnails, auto-advance)
```
