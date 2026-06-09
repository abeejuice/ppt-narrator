"""Synthesize the GPT-4o baseline scripts with NIM Magpie TTS (gRPC), convert WAV->MP3,
and probe duration the same way tts_generator._probe_duration does -- for apples-to-apples
TTS comparison against the existing tts-1/alloy baseline mp3s."""
import os, sys, time, json, subprocess, wave
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parent.parent / ".env")
import riva.client

NVIDIA_API_KEY = os.environ["NVIDIA_API_KEY"]
FUNCTION_ID = "877104f7-e885-42b9-8de8-f6e4c6303969"
SERVER = "grpc.nvcf.nvidia.com:443"
VOICE = "Magpie-Multilingual.EN-US.Aria"

baseline_dir = Path(__file__).resolve().parent.parent / "outputs" / "baseline_scripts"
out_dir = Path(__file__).resolve().parent.parent / "outputs" / "audio" / "magpie_on_gpt4o_scripts"
out_dir.mkdir(parents=True, exist_ok=True)

metadata = [["function-id", FUNCTION_ID], ["authorization", f"Bearer {NVIDIA_API_KEY}"]]
auth = riva.client.Auth(uri=SERVER, use_ssl=True, metadata_args=metadata)
svc = riva.client.SpeechSynthesisService(auth)

def probe_duration(p):
    r = subprocess.run(["ffprobe","-v","error","-show_entries","format=duration","-of","json",str(p)],
                       check=True, capture_output=True, text=True)
    return float(json.loads(r.stdout)["format"]["duration"])

for txt_path in sorted(baseline_dir.glob("slide_*.txt")):
    idx = txt_path.stem.split("_")[1]
    wav_path = out_dir / f"slide_{idx}.wav"
    mp3_path = out_dir / f"slide_{idx}.mp3"
    if mp3_path.exists():
        print(f"skip slide_{idx} (exists) -- {probe_duration(mp3_path):.1f}s")
        continue
    text = txt_path.read_text().strip()
    t0 = time.time()
    try:
        resp = svc.synthesize(text=text, voice_name=VOICE, language_code="en-US",
                              sample_rate_hz=44100, encoding=riva.client.AudioEncoding.LINEAR_PCM)
        dt = time.time() - t0
        with wave.open(str(wav_path), "wb") as wf:
            wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(44100)
            wf.writeframes(resp.audio)
        subprocess.run(["ffmpeg","-y","-loglevel","error","-i",str(wav_path),
                        "-codec:a","libmp3lame","-qscale:a","2",str(mp3_path)], check=True)
        wav_path.unlink()
        dur = probe_duration(mp3_path)
        print(f"OK   slide_{idx}  synth={dt:.1f}s  duration={dur:.1f}s  chars={len(text)}")
    except Exception as e:
        print(f"ERR  slide_{idx}: {type(e).__name__}: {e}")
