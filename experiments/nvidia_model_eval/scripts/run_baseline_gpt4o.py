"""Regenerate a fresh GPT-4o baseline (same shape as draft_narration) for fair same-day comparison."""
import os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from dotenv import load_dotenv
from openai import OpenAI
import common

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])
out_dir = Path(__file__).resolve().parent.parent / "outputs" / "baseline_scripts"
out_dir.mkdir(parents=True, exist_ok=True)

for png in common.slide_paths():
    idx = png.stem.split("_")[1]
    out_path = out_dir / f"slide_{idx}.txt"
    if out_path.exists():
        print(f"skip {png.name} (exists)")
        continue
    img_b64 = common.encode_image(png)
    t0 = time.time()
    try:
        resp = client.chat.completions.create(
            model="gpt-4o",
            messages=common.build_messages(img_b64, common.NEUTRAL_CONTEXT),
        )
        text = resp.choices[0].message.content.strip()
        dt = time.time() - t0
        out_path.write_text(text)
        print(f"OK  {png.name}  ({dt:.1f}s, {len(text)} chars)")
    except Exception as e:
        print(f"ERR {png.name}: {e}")
