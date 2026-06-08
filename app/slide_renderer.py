"""Render each slide of a .pptx to a PNG image via headless LibreOffice."""
import shutil
import subprocess
from pathlib import Path

import fitz  # PyMuPDF

_MAC_SOFFICE = "/Applications/LibreOffice.app/Contents/MacOS/soffice"


def _soffice_binary():
    if Path(_MAC_SOFFICE).exists():
        return _MAC_SOFFICE
    found = shutil.which("soffice")
    if found:
        return found
    raise RuntimeError(
        "LibreOffice 'soffice' not found. Install it with: brew install --cask libreoffice"
    )


def render_slides_to_png(pptx_path, out_dir):
    """Convert pptx -> pdf -> per-slide PNGs. Returns a list of PNG paths in slide order."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    subprocess.run(
        [_soffice_binary(), "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(pptx_path)],
        check=True,
        capture_output=True,
    )

    pdf_path = out_dir / (Path(pptx_path).stem + ".pdf")
    if not pdf_path.exists():
        raise RuntimeError(f"LibreOffice did not produce expected PDF at {pdf_path}")

    png_paths = []
    doc = fitz.open(pdf_path)
    try:
        for page_index, page in enumerate(doc):
            pixmap = page.get_pixmap(dpi=150)
            png_path = out_dir / f"slide_{page_index:03d}.png"
            pixmap.save(png_path)
            png_paths.append(png_path)
    finally:
        doc.close()

    return png_paths
