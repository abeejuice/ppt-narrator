import os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parent.parent / ".env")
import riva.client

NVIDIA_API_KEY = os.environ["NVIDIA_API_KEY"]
FUNCTION_ID = "877104f7-e885-42b9-8de8-f6e4c6303969"
metadata = [["function-id", FUNCTION_ID], ["authorization", f"Bearer {NVIDIA_API_KEY}"]]
auth = riva.client.Auth(uri="grpc.nvcf.nvidia.com:443", use_ssl=True, metadata_args=metadata)
svc = riva.client.SpeechSynthesisService(auth)

candidates = [
    "Magpie-Multilingual.EN-US.Aria",
    "Magpie-Multilingual.EN-US.Leo",
    "Magpie-Multilingual.EN-US.Ray",
    "Magpie-Multilingual.EN-US.Sofia",
]
for v in candidates:
    try:
        r = svc.synthesize(text="Hello, this is a quick voice test.", voice_name=v, language_code="en-US",
                           sample_rate_hz=44100, encoding=riva.client.AudioEncoding.LINEAR_PCM)
        print(f"OK   {v}  ({len(r.audio)} bytes)")
    except Exception as e:
        print(f"FAIL {v}: {type(e).__name__}: {str(e)[:120]}")
