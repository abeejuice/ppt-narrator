"""Extract per-slide text and speaker notes from a .pptx file."""
from pptx import Presentation


def extract_slides(pptx_path):
    """Return a list of {index, text, notes} dicts, one per slide."""
    presentation = Presentation(pptx_path)
    slides = []
    for index, slide in enumerate(presentation.slides):
        text_chunks = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                frame_text = "\n".join(
                    paragraph.text for paragraph in shape.text_frame.paragraphs if paragraph.text
                )
                if frame_text:
                    text_chunks.append(frame_text)

        notes = ""
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text.strip()

        slides.append({
            "index": index,
            "text": "\n".join(text_chunks),
            "notes": notes,
        })
    return slides
