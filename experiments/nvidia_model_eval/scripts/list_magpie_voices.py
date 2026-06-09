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
try:
    cfg = svc.stub.GetRivaSynthesisConfig(riva.client.proto.riva_tts_pb2.RivaSynthesisConfigRequest())
    voices = set()
    for m in cfg.model_config:
        params = dict(m.parameters)
        if 'voice_name' in params:
            voices.add((params['voice_name'], params.get('language_code','?')))
    for v in sorted(voices):
        print(v)
except Exception as e:
    print("ERR", type(e).__name__, e)
