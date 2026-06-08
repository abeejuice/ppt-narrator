"""Draft a spoken narration script per slide using a vision-capable LLM."""
import base64
from pathlib import Path

from openai import OpenAI

_MODEL = "gpt-4o"

_SYSTEM_PROMPT = (
    "You write spoken narration scripts for presentation slides. "
    "You will see an image of the rendered slide and any text extracted from it. "
    "Write a natural, spoken-word narration (roughly 20-40 seconds when read aloud) "
    "that explains the slide as a presenter would say it out loud. "
    "If the slide contains a chart, photo, diagram, or other visual, describe what "
    "it shows and what it means -- don't just read the on-slide text verbatim. "
    "Do not say things like 'this slide shows' -- speak directly to the audience. "
    "Return only the narration text, with no labels or formatting."
)


def _encode_image(png_path):
    with open(png_path, "rb") as image_file:
        return base64.b64encode(image_file.read()).decode("utf-8")


def draft_narration(client: OpenAI, slide, png_path):
    """Return a draft narration string for one slide.

    `slide` is a dict from pptx_parser.extract_slides (has 'text' and 'notes').
    `png_path` is the rendered slide image used to give the model visual context.
    """
    image_b64 = _encode_image(png_path)
    extracted = slide.get("text", "").strip()
    notes = slide.get("notes", "").strip()

    context_lines = []
    if extracted:
        context_lines.append(f"On-slide text:\n{extracted}")
    if notes:
        context_lines.append(f"Speaker notes:\n{notes}")
    context = "\n\n".join(context_lines) or "(No extracted text -- rely on the image.)"

    response = client.chat.completions.create(
        model=_MODEL,
        messages=[
            {"role": "system", "content": _SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": context},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{image_b64}"}},
                ],
            },
        ],
    )
    return response.choices[0].message.content.strip()


def draft_all(client: OpenAI, slides, png_paths):
    """Draft narration for every slide. Returns a list of strings, indexed like `slides`."""
    return [draft_narration(client, slide, png_paths[slide["index"]]) for slide in slides]
