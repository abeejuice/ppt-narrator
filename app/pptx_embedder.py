"""Embed per-slide narration audio into a .pptx with a clickable, replayable
audio shape, plus auto-advance timed to each clip's duration.

A .pptx is a ZIP of OOXML parts. There's no python-pptx API for inserting
audio (only `Slide.shapes.add_movie()` for video), so we manipulate the
zip/XML directly -- but we mirror python-pptx's *verified, tested* video-
embedding templates (`pptx/oxml/shapes/picture.py` `_pic_video_tmpl`,
`pptx/oxml/slide.py` `add_video`/`get_or_add_childTnLst`) almost verbatim,
swapping `<a:videoFile>` for `<a:audioFile>`. Audio and video embedding use
the identical <p:pic> + relationship + <p14:media> extension + <p:timing>
pattern in OOXML; reusing those exact templates eliminates the guesswork
that previously caused corruption ("Repaired" status, stripped slide content)
and non-functional shapes (PowerPoint treating the shape as a plain picture).
"""
import shutil
import zipfile
from pathlib import Path

from lxml import etree
from PIL import Image, ImageDraw

_NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "ct": "http://schemas.openxmlformats.org/package/2006/content-types",
}
_REL_AUDIO = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/audio"
_REL_IMAGE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
# Microsoft's own namespace -- NOT .../officeDocument/2006/relationships/media.
# This is the relationship type python-pptx uses for RT.MEDIA (see
# pptx/opc/constants.py): the <p14:media r:embed> extension below resolves
# through a relationship of *this* type, and PowerPoint silently corrupts the
# file ("Repaired", stripped slide content) if it points at a relationship of
# the wrong type.
_REL_MEDIA = "http://schemas.microsoft.com/office/2007/relationships/media"

_P14_NS = "http://schemas.microsoft.com/office/powerpoint/2010/main"
_P14_MEDIA_EXT_URI = "{DAA4B4D4-6D71-4841-9C94-3DE7FCFB9230}"

_ICON_FILENAME = "narration_icon.png"


def _generate_speaker_icon(path, size=128):
    """Draw a simple speaker glyph -- <a:blip> needs an actual image relationship,
    it cannot point at the audio part itself (PowerPoint silently strips shapes
    whose blip relationship type doesn't resolve to an image)."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse([4, 4, size - 4, size - 4], fill=(37, 99, 235, 255))
    cx, cy = size / 2, size / 2
    draw.rectangle([cx - 30, cy - 14, cx - 12, cy + 14], fill="white")
    draw.polygon(
        [(cx - 12, cy - 14), (cx - 12, cy + 14), (cx + 16, cy + 30), (cx + 16, cy - 30)],
        fill="white",
    )
    draw.arc([cx + 10, cy - 26, cx + 38, cy + 26], start=300, end=60, fill="white", width=4)
    img.save(path, "PNG")


def _qn(tag):
    prefix, local = tag.split(":")
    return f"{{{_NS[prefix]}}}{local}"


def _next_rel_id(rels_root):
    existing = [
        int(rel.get("Id")[3:])
        for rel in rels_root.findall(_qn("rel:Relationship"))
        if rel.get("Id", "").startswith("rId") and rel.get("Id")[3:].isdigit()
    ]
    return f"rId{(max(existing) + 1) if existing else 1}"


def _next_shape_id(slide_root):
    existing = [
        int(cnv_pr.get("id"))
        for cnv_pr in slide_root.iter(_qn("p:cNvPr"))
        if cnv_pr.get("id", "").isdigit()
    ]
    return (max(existing) + 1) if existing else 2


def _add_audio_shape(slide_root, shape_id, audio_rid, icon_rid, media_rid):
    """Append a <p:pic> shape wired up exactly like python-pptx's verified
    `CT_Picture._pic_video_tmpl()` (pptx/oxml/shapes/picture.py) -- the
    template its tested `Slide.shapes.add_movie()` uses to embed playable
    video. Audio uses the identical <p:pic> + relationship + extension
    pattern; only the inner tag differs (<a:audioFile> vs <a:videoFile>).

    Three relationships feed this shape, each pointing at a different part
    (or, for two of them, the SAME part via different relationship types --
    see get_or_add_video_media_part's "two relationships ... for legacy
    support" comment in pptx/parts/slide.py):
      - audio_rid (Type=RT.AUDIO) -> <a:audioFile r:link>, the legacy media ref
      - media_rid (Type=RT.MEDIA, Microsoft's own namespace -- see _REL_MEDIA)
        -> <p14:media r:embed>, what wires the shape into PowerPoint's modern
        media engine and makes it show real audio transport controls instead
        of being treated as a plain picture
      - icon_rid  (Type=RT.IMAGE) -> <a:blip r:embed>, the on-slide speaker
        glyph (must be a real image relationship -- pointing it at audio is
        what made PowerPoint report "couldn't read some content" and strip
        the shape entirely)

    <a:hlinkClick action="ppaction://media"> is PowerPoint's *native*
    click-to-play trigger for media shapes -- this one line replaces the
    elaborate hand-rolled <p:timing> "clickEffect/mediacall/playFrom" tree
    that turned out to be a broken one-shot (played once, never again).
    """
    spTree = slide_root.find(f"{_qn('p:cSld')}/{_qn('p:spTree')}")

    pic = etree.SubElement(spTree, _qn("p:pic"))

    nvPicPr = etree.SubElement(pic, _qn("p:nvPicPr"))
    cNvPr = etree.SubElement(nvPicPr, _qn("p:cNvPr"))
    cNvPr.set("id", str(shape_id))
    cNvPr.set("name", f"Narration {shape_id}")
    hlinkClick = etree.SubElement(cNvPr, _qn("a:hlinkClick"))
    hlinkClick.set(_qn("r:id"), "")
    hlinkClick.set("action", "ppaction://media")

    nvPicPr_picLocks = etree.SubElement(nvPicPr, _qn("p:cNvPicPr"))
    etree.SubElement(nvPicPr_picLocks, _qn("a:picLocks")).set("noChangeAspect", "1")

    nvPr = etree.SubElement(nvPicPr, _qn("p:nvPr"))
    audioFile = etree.SubElement(nvPr, _qn("a:audioFile"))
    audioFile.set(_qn("r:link"), audio_rid)

    extLst = etree.SubElement(nvPr, _qn("p:extLst"))
    ext = etree.SubElement(extLst, _qn("p:ext"))
    ext.set("uri", _P14_MEDIA_EXT_URI)
    media = etree.SubElement(ext, f"{{{_P14_NS}}}media", nsmap={"p14": _P14_NS})
    media.set(_qn("r:embed"), media_rid)

    blipFill = etree.SubElement(pic, _qn("p:blipFill"))
    etree.SubElement(blipFill, _qn("a:blip")).set(_qn("r:embed"), icon_rid)
    stretch = etree.SubElement(blipFill, _qn("a:stretch"))
    etree.SubElement(stretch, _qn("a:fillRect"))

    spPr = etree.SubElement(pic, _qn("p:spPr"))
    xfrm = etree.SubElement(spPr, _qn("a:xfrm"))
    etree.SubElement(xfrm, _qn("a:off"), {"x": "0", "y": "0"})
    etree.SubElement(xfrm, _qn("a:ext"), {"cx": "370840", "cy": "370840"})
    prstGeom = etree.SubElement(spPr, _qn("a:prstGeom"), {"prst": "rect"})
    etree.SubElement(prstGeom, _qn("a:avLst"))

    return cNvPr


def _add_media_timing(slide_root, shape_id):
    """Add a minimal <p:timing> tree containing a <p:video>/<p:cMediaNode>
    element for the audio shape.

    This mirrors python-pptx's verified `CT_TimeNodeList.add_video()` /
    `CT_Slide.get_or_add_childTnLst()` (pptx/oxml/slide.py) -- whose own
    docstring says this element "causes play controls to appear under a
    [media] shape". Its absence is exactly why a previous attempt (v5, audio
    shape with no timing element at all) showed PowerPoint's plain "Picture
    Format" ribbon tools and a dead Play button: PowerPoint didn't recognize
    the shape as a real media object.

    This is dramatically simpler than -- and replaces -- an earlier hand-rolled
    <p:timing> "clickEffect/mediacall/playFrom" tree, which turned out to be a
    broken one-shot (fired once on first click, then permanently held its
    completed end-state and never fired again).
    """
    for existing in slide_root.findall(_qn("p:timing")):
        slide_root.remove(existing)

    timing_xml = f"""
    <p:timing xmlns:p="{_NS['p']}">
      <p:tnLst>
        <p:par>
          <p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot">
            <p:childTnLst>
              <p:video>
                <p:cMediaNode vol="80000">
                  <p:cTn id="2" fill="hold" display="0">
                    <p:stCondLst><p:cond delay="indefinite"/></p:stCondLst>
                  </p:cTn>
                  <p:tgtEl><p:spTgt spid="{shape_id}"/></p:tgtEl>
                </p:cMediaNode>
              </p:video>
            </p:childTnLst>
          </p:cTn>
        </p:par>
      </p:tnLst>
    </p:timing>
    """
    timing_node = etree.fromstring(timing_xml.encode("utf-8"))
    slide_root.append(timing_node)


def _set_transition(slide_root, duration_seconds):
    """Add/replace <p:transition advClick="0" advTm="{ms}"> so the slide auto-advances."""
    for existing in slide_root.findall(_qn("p:transition")):
        slide_root.remove(existing)

    transition = etree.Element(_qn("p:transition"))
    transition.set("advClick", "0")
    transition.set("advTm", str(int(duration_seconds * 1000)))

    # CT_Slide element order is (cSld, clrMapOvr?, transition?, timing?, txStyles?),
    # so <p:transition> must sit immediately before <p:timing>.
    timing_node = slide_root.find(_qn("p:timing"))
    if timing_node is not None:
        timing_node.addprevious(transition)
    else:
        slide_root.append(transition)


def _ensure_content_type(content_types_root, extension, content_type):
    for default in content_types_root.findall(_qn("ct:Default")):
        if default.get("Extension") == extension:
            return
    default = etree.SubElement(content_types_root, _qn("ct:Default"))
    default.set("Extension", extension)
    default.set("ContentType", content_type)


def _ensure_override_content_type(content_types_root, partname, content_type):
    """Register a part-specific <Override> content-type entry.

    python-pptx's `add_movie()` (the only tested, working media-embedding code
    in our toolchain) registers each media part with a *per-part* Override --
    e.g. `<Override PartName="/ppt/media/media1.mp3" ContentType="audio/mpeg"/>`
    -- not a generic `<Default Extension="mp3">`. Diffing its output against
    ours was what finally made `narrated_v6.pptx` stop showing "Repaired":
    PowerPoint's media engine apparently needs the content type bound to the
    exact part it resolves through the <p14:media> extension, not just inferred
    from the file extension.
    """
    for override in content_types_root.findall(_qn("ct:Override")):
        if override.get("PartName") == partname:
            return
    override = etree.SubElement(content_types_root, _qn("ct:Override"))
    override.set("PartName", partname)
    override.set("ContentType", content_type)


def embed_narration(pptx_path, clips, output_path):
    """Build a new .pptx with each clip's audio embedded into its slide.

    `clips` is a list aligned with slide order: [{"path": Path, "duration_seconds": float}, ...]
    """
    pptx_path = Path(pptx_path)
    output_path = Path(output_path)

    work_dir = output_path.parent / f"_embed_work_{output_path.stem}"
    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True)

    try:
        with zipfile.ZipFile(pptx_path) as zf:
            zf.extractall(work_dir)

        content_types_path = work_dir / "[Content_Types].xml"
        content_types_root = etree.parse(str(content_types_path)).getroot()
        _ensure_content_type(content_types_root, "png", "image/png")
        # NOTE: mp3 content type is registered per-part below (Override), not
        # via a generic Default -- see _ensure_override_content_type.

        media_dir = work_dir / "ppt" / "media"
        media_dir.mkdir(parents=True, exist_ok=True)

        icon_path = media_dir / _ICON_FILENAME
        _generate_speaker_icon(icon_path)

        slides_dir = work_dir / "ppt" / "slides"
        rels_dir = slides_dir / "_rels"

        slide_files = sorted(
            slides_dir.glob("slide*.xml"),
            key=lambda p: int("".join(filter(str.isdigit, p.stem))),
        )

        for slide_index, slide_path in enumerate(slide_files):
            if slide_index >= len(clips):
                break
            clip = clips[slide_index]

            media_name = f"narration_{slide_index:03d}.mp3"
            shutil.copy(clip["path"], media_dir / media_name)
            _ensure_override_content_type(
                content_types_root, f"/ppt/media/{media_name}", "audio/mpeg"
            )

            rels_path = rels_dir / f"{slide_path.name}.rels"
            rels_root = etree.parse(str(rels_path)).getroot()

            audio_rid = _next_rel_id(rels_root)
            audio_rel = etree.SubElement(rels_root, _qn("rel:Relationship"))
            audio_rel.set("Id", audio_rid)
            audio_rel.set("Type", _REL_AUDIO)
            audio_rel.set("Target", f"../media/{media_name}")

            icon_rid = _next_rel_id(rels_root)
            icon_rel = etree.SubElement(rels_root, _qn("rel:Relationship"))
            icon_rel.set("Id", icon_rid)
            icon_rel.set("Type", _REL_IMAGE)
            icon_rel.set("Target", f"../media/{_ICON_FILENAME}")

            # Two relationships to the SAME mp3 -- "for legacy support",
            # per get_or_add_video_media_part's comment in pptx/parts/slide.py.
            # The <p14:media> extension's r:embed resolves through media_rid;
            # the legacy <a:audioFile> r:link resolves through audio_rid.
            media_rid = _next_rel_id(rels_root)
            media_rel = etree.SubElement(rels_root, _qn("rel:Relationship"))
            media_rel.set("Id", media_rid)
            media_rel.set("Type", _REL_MEDIA)
            media_rel.set("Target", f"../media/{media_name}")

            etree.ElementTree(rels_root).write(
                str(rels_path), xml_declaration=True, encoding="UTF-8", standalone=True
            )

            slide_root = etree.parse(str(slide_path)).getroot()
            shape_id = _next_shape_id(slide_root)
            _add_audio_shape(slide_root, shape_id, audio_rid, icon_rid, media_rid)
            _add_media_timing(slide_root, shape_id)
            _set_transition(slide_root, clip["duration_seconds"])
            etree.ElementTree(slide_root).write(
                str(slide_path), xml_declaration=True, encoding="UTF-8", standalone=True
            )

        etree.ElementTree(content_types_root).write(
            str(content_types_path), xml_declaration=True, encoding="UTF-8", standalone=True
        )

        if output_path.exists():
            output_path.unlink()
        with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for file_path in work_dir.rglob("*"):
                if file_path.is_file():
                    zf.write(file_path, file_path.relative_to(work_dir))
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)

    return output_path
