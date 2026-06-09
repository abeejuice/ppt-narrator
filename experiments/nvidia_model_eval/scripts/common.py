"""Shared helpers mirroring app/narration_generator.py request shape exactly."""
import base64
from pathlib import Path

SYSTEM_PROMPT = (
    "You write spoken narration scripts for presentation slides. "
    "You will see an image of the rendered slide and any text extracted from it. "
    "Write a natural, spoken-word narration (roughly 20-40 seconds when read aloud) "
    "that explains the slide as a presenter would say it out loud. "
    "If the slide contains a chart, photo, diagram, or other visual, describe what "
    "it shows and what it means -- don't just read the on-slide text verbatim. "
    "Do not say things like 'this slide shows' -- speak directly to the audience. "
    "Return only the narration text, with no labels or formatting."
)

JOB_DIR = Path("/Users/apple/projects/ppt-narrator/jobs/c2999d1f5139400c8c16f6421fca3582")
SLIDES_DIR = JOB_DIR / "slides"


def encode_image(png_path):
    with open(png_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def slide_paths():
    return sorted(SLIDES_DIR.glob("slide_*.png"))


def build_messages(image_b64, context_text):
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": context_text},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{image_b64}"}},
            ],
        },
    ]


# We don't have the original `slides` dicts (with extracted text/notes) from the
# pptx parse step here -- only rendered PNGs survive in the job dir. Use a
# neutral context placeholder identical for every model so the comparison is fair
# (this slightly under-informs every model equally vs. the live app, which also
# falls back to this exact string when there's no extracted text).
NEUTRAL_CONTEXT = "(No extracted text -- rely on the image.)"
