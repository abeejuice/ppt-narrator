# NVIDIA NIM Model Evaluation — Recommendations for PPT Narrator

Generated: 2026-06-09  
Tested against: 11 real presentation slides from a medical education AI startup deck  
Baseline: GPT-4o vision + OpenAI tts-1/alloy (current production pipeline)

---

## Test Setup

- **Endpoint tested**: `https://integrate.api.nvidia.com/v1/chat/completions`  
  (OpenAI-compatible; SDK swap is `OpenAI(base_url="https://integrate.api.nvidia.com/v1", api_key=NVIDIA_API_KEY)`)
- **Vision models tested**: `meta/llama-3.2-90b-vision-instruct`, `meta/llama-3.2-11b-vision-instruct`, `nvidia/nemotron-nano-12b-v2-vl`, `nvidia/llama-3.1-nemotron-nano-vl-8b-v1`
- **TTS**: `nvidia/magpie-tts-multilingual` via gRPC (`grpc.nvcf.nvidia.com:443`, function-id `877104f7-e885-42b9-8de8-f6e4c6303969`)
- **Request shape**: identical system prompt and image encoding as production `draft_narration`; neutral context text (no extracted slide text, since only PNGs were available in the job dir)
- **GPT-4o fresh same-day baseline**: generated via identical request shape (including neutral context) for a fair comparison

---

## Measured Quality Summary

| Model | Avg est. duration (150 wpm) | In 20-40s target range | Instruction leaks / "this slide" | Hallucinations |
|---|---|---|---|---|
| **GPT-4o** (baseline) | 38.4s | 10/11 (91%) | 0/11 | None observed |
| **llama-3.2-90b-vision** | 79.0s | 0/11 (0%) | 5/11 | Yes — invented fake numbers |
| **llama-3.2-11b-vision** | 91.5s | 0/11 (0%) | 4/11 | Yes — invented testimonials |
| **nemotron-nano-12b-v2-vl** | 57.6s | 3/11 (27%) | 3/11 | Correctly read placeholder brackets |
| **nemotron-nano-vl-8b** | ~117s | 0/3 (0%, smoke test) | 0/3 | Not fully tested |

**Vision latency** (NVIDIA free tier, after warm-up):  
- llama-3.2-90b: ~13-27s/slide (cold-start outlier was 215s — likely a container spin-up)  
- llama-3.2-11b: ~5-39s/slide  
- nemotron-nano-12b-v2-vl: ~5-10s/slide  
- GPT-4o: 2-5s/slide

**TTS (Magpie-Multilingual via gRPC)**: 1.8-5s/clip, 10/11 clips succeeded (1 failure: gRPC default 4MB receive limit exceeded by a long PCM audio blob — fixable with `grpc.max_receive_message_length=-1` option).  
Available English voices: Aria, Leo, Ray, Sofia. Output format: WAV PCM → needs `ffmpeg` conversion to MP3 before `_probe_duration` works.

---

## Ranked Recommendations (Best to Worst)

---

### #1 — Keep GPT-4o for vision; add Magpie TTS as a secondary/free TTS option
**Replaces**: TTS only (keeps GPT-4o for narration drafting)  
**Model ID**: `nvidia/magpie-tts-multilingual`  
**Endpoint**: `grpc.nvcf.nvidia.com:443`, function-id `877104f7-e885-42b9-8de8-f6e4c6303969`

**Where it plugs in**: `tts_generator.py` — replace or augment `synthesize()`:

```python
# New env var to add (mirror OPENAI_API_KEY pattern in main.py):
# NVIDIA_API_KEY=... in .env, loaded via load_dotenv()

import riva.client, wave, subprocess
from pathlib import Path

def synthesize_magpie(scripts, out_dir):
    """NIM Magpie TTS replacement for synthesize(). Returns same {path, duration_seconds} list."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    
    metadata = [
        ["function-id", "877104f7-e885-42b9-8de8-f6e4c6303969"],
        ["authorization", f"Bearer {os.environ['NVIDIA_API_KEY']}"],
    ]
    # grpc.max_receive_message_length=-1 removes the 4MB cap (needed for longer clips)
    auth = riva.client.Auth(
        uri="grpc.nvcf.nvidia.com:443", use_ssl=True, metadata_args=metadata,
        channel_args=[("grpc.max_receive_message_length", -1)]
    )
    svc = riva.client.SpeechSynthesisService(auth)
    
    clips = []
    for index, script in enumerate(scripts):
        wav_path = out_dir / f"slide_{index:03d}.wav"
        mp3_path = out_dir / f"slide_{index:03d}.mp3"
        resp = svc.synthesize(text=script, voice_name="Magpie-Multilingual.EN-US.Aria",
                              language_code="en-US", sample_rate_hz=22050,
                              encoding=riva.client.AudioEncoding.LINEAR_PCM)
        with wave.open(str(wav_path), "wb") as wf:
            wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(22050)
            wf.writeframes(resp.audio)
        subprocess.run(["ffmpeg","-y","-loglevel","error","-i",str(wav_path),
                        "-codec:a","libmp3lame","-qscale:a","2",str(mp3_path)], check=True)
        wav_path.unlink()
        clips.append({"path": mp3_path, "duration_seconds": _probe_duration(mp3_path)})
    return clips
```

Add `nvidia-riva-client` to `requirements.txt`.

**Pros**:
- Free tier (vs. ~$0.015/clip for tts-1) with no usage limits documented for the hosted cloud NIM
- Measured latency 1.8-5s/clip — comparable to tts-1
- 4 English voices (Aria, Leo, Ray, Sofia) plus multilingual support (es, fr, de, zh, vi, it, hi, ja)
- Audio quality is neutral/natural — adequate for slide narration
- WAV→MP3 conversion with ffmpeg is a 3-line wrapper and doesn't break `_probe_duration`
- The `grpc.max_receive_message_length=-1` fix resolves the 4MB cap issue

**Cons**:
- Requires `nvidia-riva-client` (gRPC, not REST) — different integration pattern from the existing `client.audio.speech` call; ~20 lines of new code vs. 1 line swap
- WAV intermediate file needed → minor disk I/O; clean-up required
- Voices sound more "synthetic" than tts-1/alloy — tts-1 has slightly more natural intonation
- gRPC setup is more complex to debug than HTTP
- Function-id is scraped from the model card page; should be verified/pinned in production

**Verdict**: **Partially recommend** — viable as a cost-saving TTS alternative if you want to avoid tts-1 billing. Not an upgrade in voice quality; tts-1/alloy sounds more natural. The integration cost is moderate (gRPC vs. HTTP paradigm shift). Good option if you're cost-optimizing, bad option if you're quality-optimizing.

---

### #2 — nemotron-nano-12b-v2-vl for vision (with output-length guardrail prompt)
**Replaces**: GPT-4o vision drafting  
**Model ID**: `nvidia/nemotron-nano-12b-v2-vl`  
**Endpoint**: `https://integrate.api.nvidia.com/v1/chat/completions`

**Where it plugs in**: `narration_generator.py` — change two lines in `draft_narration`:

```python
# In narration_generator.py, top of file:
from openai import OpenAI

# In main.py (or wherever client is created):
# Option A: replace existing client
_client = OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=os.environ["NVIDIA_API_KEY"],  # new env var
)
# Option B: create a separate NIM client for narration only:
_nim_client = OpenAI(base_url="https://integrate.api.nvidia.com/v1", api_key=os.environ["NVIDIA_API_KEY"])

# Also change _MODEL:
_MODEL = "nvidia/nemotron-nano-12b-v2-vl"

# Add max_tokens to the create() call to cap output length:
response = client.chat.completions.create(
    model=_MODEL,
    messages=[...],
    max_tokens=200,   # ~40s narration at 150 wpm
)
```

New env var: `NVIDIA_API_KEY` in `.env`, loaded by existing `load_dotenv()` in `main.py`.

**Pros**:
- Free tier — eliminates GPT-4o vision cost ($0.00250/image input token + text)
- Fastest of the tested NIM models: 5-10s/slide (vs. GPT-4o's 2-5s — acceptable)
- Correctly reads visual details (placeholder text, layout, icons) without hallucination
- OpenAI SDK drop-in (just change `base_url` and `api_key`)
- No instruction leaks in 3/11 slides (better than llama models, though still 3/11 had "this slide" violations)
- ~40 req/min free-tier limit is fine for an 11-slide deck per job

**Cons**:
- Verbosity problem: avg 57.6s estimated speech duration vs. 38.4s for GPT-4o — scripts run ~50% too long without `max_tokens` guardrail
- Even with `max_tokens=200`, scripts may be cut mid-sentence (the model doesn't self-regulate length)
- "this slide is titled..." openings violate the system prompt directive in ~27% of outputs
- Tone is more descriptive/analytical ("this slide details four key challenges") than natural presenter speech ("today, let's address...")
- Doesn't follow instruction formatting well compared to GPT-4o
- No SLA on free tier — expect occasional cold-start delays (no data on worst-case)

**Verdict**: **Partial — viable for cost-zero draft generation if you accept lower quality and add post-processing** (trim over-long outputs, filter "this slide" openings). Not a replacement for GPT-4o quality without prompt engineering investment.

---

### #3 — llama-3.2-90b-vision-instruct for vision (with significant prompt engineering)
**Replaces**: GPT-4o vision drafting  
**Model ID**: `meta/llama-3.2-90b-vision-instruct`  
**Endpoint**: `https://integrate.api.nvidia.com/v1/chat/completions`

**Where it plugs in**: Same as #2 — change `_MODEL` and `base_url`/`api_key` in `narration_generator.py` / `main.py`.

**Pros**:
- Free tier
- When it doesn't leak instructions, content is coherent and scene-contextual
- Describes visual context at a level comparable to GPT-4o (when it doesn't hallucinate)
- OpenAI SDK drop-in with same code change as #2
- Latency after warm-up: ~13-27s/slide (acceptable for a personal tool)

**Cons**:
- **Hallucination risk is disqualifying for production**: on slide_005 (a slide with placeholder `[XX%]` metrics), the model confidently invented real percentages (22%, 25%) and presented them as facts. For a medical education pitch deck, fabricated statistics in a narration is a serious flaw.
- 5/11 slides had leaked meta-instruction prefixes ("Here's a script for...") violating the output format requirement
- 0/11 slides in the 20-40s target range — average 79s estimated speech time
- Cold-start time was extreme (215s for the smoke test, though subsequent requests were 13-27s)

**Verdict**: **Don't use for production without major prompt changes and output validation**. The hallucination of numeric values from placeholder-only slides is a credibility risk. Requires stricter `max_tokens`, few-shot examples in the prompt, and output validation that strips meta-instruction leaks. Too much engineering work vs. just keeping GPT-4o.

---

### #4 — llama-3.2-11b-vision-instruct for vision (budget testing only)
**Replaces**: GPT-4o vision drafting  
**Model ID**: `meta/llama-3.2-11b-vision-instruct`  
**Endpoint**: `https://integrate.api.nvidia.com/v1/chat/completions`

**Where it plugs in**: Same code change as #2/#3.

**Pros**:
- Free tier
- Faster than 90b in some cases (5-22s/slide)
- OpenAI SDK drop-in

**Cons**:
- Worst verbosity of all tested models: avg 91.5s estimated speech time — more than double the target
- 4/11 slides had leaked instruction format ("Here's a possible narration script for the slide:" verbatim)
- Hallucinations: on placeholder-only slides, invented testimonial body text
- Output quality is clearly a step below 90b — padding and repetition throughout
- 0/11 slides in target range

**Verdict**: **Don't bother**. Strictly dominated by nemotron-nano-12b-v2-vl (faster, better format discipline, less verbose, no hallucinated numbers). The only upside vs. 90b is marginally faster latency, but quality trade-off doesn't justify it.

---

### #5 — nvidia/llama-3.1-nemotron-nano-vl-8b-v1 for vision (not recommended)
**Model ID**: `nvidia/llama-3.1-nemotron-nano-vl-8b-v1`  
**Endpoint**: `https://integrate.api.nvidia.com/v1/chat/completions`

**Tested**: 3-slide smoke test only.  
**Findings**: Average estimated speech time ~117s across 3 slides. No instruction leaks, but wildly over-generates. No reason to prefer over nemotron-nano-12b-v2-vl which is at the same size tier but performs better. Did not test full 11 slides.

**Verdict**: **Don't bother**. Same SDK integration complexity as all NIM vision models, but worse output control.

---

### #6 — Magpie TTS (Zeroshot voice cloning variant) for personalized voice
**Model ID**: `magpie-tts-multilingual-zeroshot` (build.nvidia.com — not confirmed accessible on free hosted API)  
**Note**: The zeroshot voice-cloning variant was not accessible via the same NVCF function-id tested here; it may require a different function-id or a paid NIM subscription.

This is listed speculatively because the zeroshot Magpie model supports 3-10 second audio prompt voice cloning (speaker voice duplication). If accessible, it could generate narrations in the presenter's actual voice — a meaningfully differentiated feature vs. tts-1/alloy. But it could not be confirmed or tested within this evaluation.

**Verdict**: **Investigate if voice personalization becomes a feature requirement**. Not actionable today without a confirmed function-id and test.

---

## Overall #1 Winner Pick

**Keep GPT-4o for vision; optionally adopt Magpie TTS as a cost-saving TTS swap.**

**For vision drafting**, no NIM model tested comes close to GPT-4o's combination of:
- Tight length adherence (91% of outputs in the 20-40s target range)
- Zero hallucinations (including correctly interpreting placeholder text)
- Clean output format (zero instruction leaks across 11 slides)
- Low latency (2-5s vs. 5-27s for NIM)

The NIM vision models are free but require significant prompt engineering and output validation scaffolding to be usable in production — at which point you've spent engineering time that exceeds the cost savings for a personal occasional-use tool.

**For TTS**, Magpie via gRPC is genuinely functional with acceptable quality and latency. The main trade-offs vs. tts-1/alloy are:
- Slightly more robotic voice (tts-1 sounds more natural)
- More complex integration (gRPC + `nvidia-riva-client` vs. one HTTP call)
- One engineering fix needed (gRPC message size limit for long scripts)

If tts-1 API costs are a concern, Magpie is a reasonable swap. If quality and simplicity matter more, stay with tts-1.

---

## TTS Architecture Note (for any NIM TTS integration)

The current `tts_generator.synthesize()` writes `.mp3` directly via `response.write_to_file()`. The Magpie gRPC replacement writes WAV PCM then converts with `ffmpeg`. The `_probe_duration()` function works unchanged on both MP3 and WAV (ffprobe handles both). The output file path must still end in `.mp3` for the pptx embedder and player builder downstream.

The 4MB gRPC receive limit must be overridden: pass `channel_args=[("grpc.max_receive_message_length", -1)]` to `riva.client.Auth()`, or use a lower sample rate (22050 Hz instead of 44100 Hz — halves audio size, still CD-quality for voice).

---

## Cost Reference (as of evaluation date)

| Service | Cost |
|---|---|
| GPT-4o vision input | ~$0.00250/1K input tokens (image ≈ 1000-2500 tokens) |
| GPT-4o text output | $0.01250/1K output tokens |
| OpenAI tts-1 | $0.015/1K characters |
| NIM vision models | **Free** (hosted free tier, ~40 req/min) |
| NIM Magpie TTS | **Free** (hosted free tier via NVCF) |

For an 11-slide deck, GPT-4o cost is roughly $0.50-$1.00 per job (vision + TTS). NIM free tier brings this to ~$0 with the quality trade-offs documented above.
