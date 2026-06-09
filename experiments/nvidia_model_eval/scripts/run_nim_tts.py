"""Attempt NIM-hosted Magpie TTS via gRPC (riva client) using NVCF function-id routing."""
import os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

import riva.client

NVIDIA_API_KEY = os.environ["NVIDIA_API_KEY"]
FUNCTION_ID = "877104f7-e885-42b9-8de8-f6e4c6303969"  # magpie-tts-multilingual, scraped from build.nvidia.com modelcard
SERVER = "grpc.nvcf.nvidia.com:443"

text = "Good morning everyone, and welcome to our presentation on the AI Powered Medical Education Pilot Partnership Proposal."

out_dir = Path(__file__).resolve().parent.parent / "outputs" / "audio"
out_dir.mkdir(parents=True, exist_ok=True)
out_path = out_dir / "magpie_test.wav"

metadata = [
    ["function-id", FUNCTION_ID],
    ["authorization", f"Bearer {NVIDIA_API_KEY}"],
]

try:
    auth = riva.client.Auth(uri=SERVER, use_ssl=True, metadata_args=metadata)
    tts_service = riva.client.SpeechSynthesisService(auth)

    t0 = time.time()
    resp = tts_service.synthesize(
        text=text,
        voice_name="Magpie-Multilingual.EN-US.Aria",
        language_code="en-US",
        sample_rate_hz=44100,
        encoding=riva.client.AudioEncoding.LINEAR_PCM,
    )
    dt = time.time() - t0
    audio = resp.audio
    import wave
    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(44100)
        wf.writeframes(audio)
    print(f"OK wrote {out_path} ({len(audio)} bytes audio, {dt:.1f}s)")
except Exception as e:
    print(f"ERR: {type(e).__name__}: {e}")
