"""Test NIM vision-capable models with the OpenAI SDK pointed at NVIDIA's
OpenAI-compatible endpoint -- mirrors draft_narration's request shape exactly."""
import os, sys, time, argparse
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from dotenv import load_dotenv
from openai import OpenAI
import common

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

MODELS = {
    "llama32-90b":  "meta/llama-3.2-90b-vision-instruct",
    "llama32-11b":  "meta/llama-3.2-11b-vision-instruct",
    "nemotron-vl":  "nvidia/nemotron-nano-12b-v2-vl",
    "nemotron-nano-vl-8b": "nvidia/llama-3.1-nemotron-nano-vl-8b-v1",
}

parser = argparse.ArgumentParser()
parser.add_argument("key", choices=list(MODELS.keys()))
parser.add_argument("--limit", type=int, default=None)
args = parser.parse_args()

model_id = MODELS[args.key]
client = OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=os.environ["NVIDIA_API_KEY"],
)

out_dir = Path(__file__).resolve().parent.parent / "outputs" / "scripts" / args.key
out_dir.mkdir(parents=True, exist_ok=True)

paths = common.slide_paths()
if args.limit:
    paths = paths[: args.limit]

for png in paths:
    idx = png.stem.split("_")[1]
    out_path = out_dir / f"slide_{idx}.txt"
    if out_path.exists():
        print(f"skip {png.name} (exists)")
        continue
    img_b64 = common.encode_image(png)
    t0 = time.time()
    try:
        resp = client.chat.completions.create(
            model=model_id,
            messages=common.build_messages(img_b64, common.NEUTRAL_CONTEXT),
            max_tokens=1024,
        )
        text = (resp.choices[0].message.content or "").strip()
        dt = time.time() - t0
        out_path.write_text(text)
        print(f"OK  {png.name}  ({dt:.1f}s, {len(text)} chars)")
    except Exception as e:
        dt = time.time() - t0
        out_path.write_text(f"ERROR: {e}")
        print(f"ERR {png.name} ({dt:.1f}s): {e}")
    time.sleep(1.5)  # stay well under the ~40 req/min free-tier limit
