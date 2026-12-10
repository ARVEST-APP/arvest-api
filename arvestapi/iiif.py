"""
IIIF manifests as plain dictionaries: what a document's pages show, what kind of document it is,
a manifest around one media, and annotations written as Arvest writes them.

Annotations are W3C Web Annotations with Arvest's extensions (the playground's
annotation_model.js): a `body` list (the text, tags, a link to another document), a target on
the page with a region (`xywh`) and/or a moment (`t`), an `arvest:kind` (comment, tag,
transcription, identification, detail, link, question, machine). A result made by a program
says so (`creator` of type Software, `arvest:status` "proposed", `arvest:confidence`): Arvest
draws it dotted until someone checks it.
"""

import json
import mimetypes
import uuid
from datetime import datetime, timezone

__all__ = ["pages", "painted", "painted_all", "kind_of", "label_of", "file_info", "new_manifest",
           "annotation", "add_annotations", "annotations_of", "MOTIVATIONS", "KINDS"]

#: Arvest's built-in kinds and the motivation each writes.
KINDS = {"comment": "commenting", "tag": "tagging", "transcription": "transcribing",
         "identification": "identifying", "detail": "highlighting", "link": "linking",
         "question": "questioning", "machine": "describing"}
MOTIVATIONS = sorted(set(KINDS.values()) | {"classifying", "bookmarking"})

W3C_CONTEXT = "http://www.w3.org/ns/anno.jsonld"
PRESENTATION_3 = "http://iiif.io/api/presentation/3/context.json"
PLACEHOLDER = "https://placeholder.org"

mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("audio/mp4", ".m4a")


def _is_v2(manifest):
    ctx = manifest.get("@context") or ""
    ctx = " ".join(ctx) if isinstance(ctx, list) else str(ctx)
    return "presentation/2" in ctx or "sequences" in manifest


def pages(manifest):
    """A manifest's pages (canvases), IIIF 3 or 2."""
    if not isinstance(manifest, dict):
        return []
    if _is_v2(manifest):
        seq = (manifest.get("sequences") or [{}])[0]
        return seq.get("canvases") or []
    return [c for c in manifest.get("items") or [] if isinstance(c, dict)]


def _body_of(page):
    """What one page paints: `{"id", "type", "format", "width", "height", "duration", "value"}`."""
    if "images" in page:  # IIIF 2
        try:
            res = page["images"][0]["resource"]
        except (KeyError, IndexError, TypeError):
            return {}
        return {"id": res.get("@id"), "type": "Image", "format": res.get("format"),
                "width": res.get("width") or page.get("width"), "height": res.get("height") or page.get("height"),
                "service": res.get("service")}
    try:
        body = page["items"][0]["items"][0]["body"]
    except (KeyError, IndexError, TypeError):
        return {}
    if isinstance(body, list):
        body = body[0] if body else {}
    if body.get("type") == "Choice":
        body = (body.get("items") or [{}])[0]
    out = dict(body)
    for key in ("width", "height", "duration"):
        if out.get(key) is None and page.get(key) is not None:
            out[key] = page.get(key)
    return out


def painted(manifest, page=0):
    """What a page shows (the first by default): its media's id (address), type, format, size, duration."""
    all_pages = pages(manifest)
    return _body_of(all_pages[page]) if 0 <= page < len(all_pages) else {}


def painted_all(manifest):
    """What every page shows."""
    return [_body_of(p) for p in pages(manifest)]


_SOUND_EXT = (".mp3", ".wav", ".ogg", ".oga", ".m4a", ".flac", ".aac", ".opus")


def _kind_of_body(body):
    t = str(body.get("type") or "").lower().replace("dctypes:", "")
    fmt = str(body.get("format") or "").lower()
    url = str(body.get("id") or "").lower().split("?")[0]
    if t == "image":
        return "image"
    if t in ("sound", "audio") or fmt.startswith("audio/") or url.endswith(_SOUND_EXT):
        return "audio"
    if t == "video":
        return "video"   # a sound uploaded with Arvest is a Video body on PeerTube: told apart only by PeerTube
    if t in ("text", "textualbody"):
        return "text"
    if fmt == "application/pdf" or url.endswith(".pdf"):
        return "pdf"
    return "other"


def kind_of(manifest):
    """"image", "video", "audio", "text", "pdf", "mixed" (pages of different kinds) or "other"."""
    kinds = {_kind_of_body(b) for b in painted_all(manifest)}
    if not kinds:
        return "other"
    return kinds.pop() if len(kinds) == 1 else "mixed"


def label_of(value, default=""):
    """A IIIF label (`{"en": ["…"]}`, a list or a string) as one string."""
    if isinstance(value, dict):
        for texts in value.values():
            if texts:
                return str(texts[0] if isinstance(texts, list) else texts)
        return default
    if isinstance(value, list):
        return str(value[0]) if value else default
    return str(value) if value else default


def file_info(path):
    """
    A media file's IIIF type, format, size, and a video's or sound's duration (reading images
    needs Pillow; videos and sounds OpenCV).
    """
    mime = mimetypes.guess_type(path)[0] or ""
    if mime.startswith("image"):
        from PIL import Image
        with Image.open(path) as im:
            return {"type": "Image", "format": mime, "width": im.width, "height": im.height}
    if mime.startswith(("video", "audio")):
        import cv2
        cap = cv2.VideoCapture(path)
        fps = cap.get(cv2.CAP_PROP_FPS) or 0
        frames = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
        info = {"type": "Video" if mime.startswith("video") else "Sound", "format": mime}
        if mime.startswith("video"):
            info.update(width=int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), height=int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
        if fps and frames:
            info["duration"] = round(frames / fps, 3)
        cap.release()
        return info
    raise ValueError(f"{path}: not an image, a video or a sound")


def thumbnail_of(resource):
    """The address of a manifest's (or a page's) thumbnail: IIIF writes it as a list, Arvest's own manifests as one object."""
    thumbs = (resource or {}).get("thumbnail") if isinstance(resource, dict) else None
    if isinstance(thumbs, list):
        thumbs = thumbs[0] if thumbs else None
    if isinstance(thumbs, dict):
        return thumbs.get("id") or thumbs.get("@id")
    return thumbs if isinstance(thumbs, str) and thumbs else None


def new_manifest(label, media_url, info, thumbnail=None, metadata=None, summary=None):
    """
    A one-page manifest showing the media at `media_url`. `info`: its `type`, `format`, `width`,
    `height` (and `duration`), as `file_info()` gives them. Its ids are placeholders: Arvest gives
    it its own address when it is uploaded (`Arvest.upload_document`).
    """
    canvas_id = f"{PLACEHOLDER}/canvas/1"
    canvas = {"id": canvas_id, "type": "Canvas", "label": {"none": [label]},
              **{k: info[k] for k in ("width", "height", "duration") if info.get(k) is not None},
              "items": [{"id": f"{canvas_id}/page/1", "type": "AnnotationPage", "items": [{
                  "id": f"{canvas_id}/page/1/1", "type": "Annotation", "motivation": "painting", "target": canvas_id,
                  "body": {"id": media_url, **{k: v for k, v in info.items() if v is not None}}}]}]}
    manifest = {"@context": PRESENTATION_3, "id": f"{PLACEHOLDER}/manifest.json", "type": "Manifest",
                "label": {"none": [label]}, "items": [canvas]}
    if summary:
        manifest["summary"] = {"none": [summary]}
    if metadata:
        manifest["metadata"] = [{"label": {"none": [str(k)]}, "value": {"none": [str(v)]}} for k, v in metadata.items()]
    if thumbnail:
        manifest["thumbnail"] = canvas["thumbnail"] = [{"id": thumbnail, "type": "Image",
                                                        "format": mimetypes.guess_type(thumbnail.split("?")[0])[0] or "image/jpeg"}]
    return manifest


def _num(v):
    v = round(float(v), 3)
    return int(v) if v == int(v) else v


def annotation(text=None, *, canvas, xywh=None, t=None, kind="comment", tags=(), link=None,
               description=None, language=None, machine=None, confidence=None, id=None):
    """
    One annotation on a page (`canvas`: the page's id, or the page itself).

    - `text`: what it says (HTML allowed); `tags`: words to find it by; `description`: more text.
    - `xywh`: a region, `(x, y, w, h)` or `{"x", "y", "w", "h"}`; `t`: a moment, `(start, end)`
      in seconds (or one number); both: a region during a moment; neither: the whole page.
    - `kind`: one of Arvest's kinds (comment, tag, transcription, identification, detail, link,
      question, machine); `link`: the address of a document it opens (a manifest).
    - `machine`: the name of the program that made it; with `confidence` (0-1). Arvest shows it
      as a result to check.
    """
    canvas_id = canvas.get("id") if isinstance(canvas, dict) else canvas
    motivation = KINDS.get(kind, "commenting")
    body = []
    if text not in (None, ""):
        purpose = {"transcribing": "transcribing", "identifying": "identifying"}.get(motivation, "commenting")
        b = {"type": "TextualBody", "purpose": purpose, "value": str(text), "format": "text/html"}
        if language:
            b["language"] = language
        body.append(b)
    if description:
        body.append({"type": "TextualBody", "purpose": "describing", "value": str(description)})
    for tag in tags or ():
        body.append({"type": "TextualBody", "purpose": "tagging", "value": str(tag)})
    if link:
        body.append({"type": "SpecificResource", "purpose": "linking", "source": link})

    frag = []
    if xywh is not None:
        if isinstance(xywh, dict):
            xywh = (xywh["x"], xywh["y"], xywh["w"], xywh["h"])
        frag.append("xywh=" + ",".join(str(int(round(float(v)))) for v in xywh))
    if t is not None:
        start, end = (t, None) if isinstance(t, (int, float)) else (t[0], t[1] if len(t) > 1 else None)
        frag.append(f"t={_num(start)}" + (f",{_num(end)}" if end is not None else ""))
    target = ({"type": "SpecificResource", "source": canvas_id,
               "selector": {"type": "FragmentSelector", "conformsTo": "http://www.w3.org/TR/media-frags/", "value": "&".join(frag)}}
              if frag else canvas_id)

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = {"@context": W3C_CONTEXT, "id": id or f"urn:uuid:{uuid.uuid4()}", "type": "Annotation",
           "motivation": motivation, "body": body, "target": target, "created": now, "modified": now,
           "arvest:kind": kind}
    if machine:
        out["creator"] = {"type": "Software", "name": str(machine)}
        out["arvest:status"] = "proposed"
        if confidence is not None:
            out["arvest:confidence"] = round(float(confidence), 3)
    return out


def add_annotations(manifest, annotations, page=0):
    """
    Adds annotations to a page of the manifest (IIIF 3), in its first annotation page (made when
    missing). Each one's target page is set to this page. Returns the manifest.
    """
    canvas = pages(manifest)[page]
    if _is_v2(manifest):
        raise ValueError("This is a IIIF 2 manifest: open it in Arvest's document editor and save it as your own copy first.")
    if not isinstance(canvas.get("annotations"), list):   # missing, or null as Arvest's own manifests may write it
        canvas["annotations"] = []
    lists = canvas["annotations"]
    if not lists or not isinstance(lists[0], dict):
        lists.insert(0, {"id": f"{canvas['id']}/annotations/1", "type": "AnnotationPage", "items": []})
    if not isinstance(lists[0].get("items"), list):
        lists[0]["items"] = []
    items = lists[0]["items"]
    for a in annotations:
        a = json.loads(json.dumps(a))
        if isinstance(a.get("target"), dict):
            a["target"]["source"] = canvas["id"]
        else:
            a["target"] = canvas["id"]
        items.append(a)
    return manifest


def annotations_of(manifest, page=None):
    """The annotations kept in a manifest (on one page, or all), as they are written."""
    out = []
    for n, canvas in enumerate(pages(manifest)):
        if page is not None and n != page:
            continue
        for ap in canvas.get("annotations") or []:
            out += [a for a in ap.get("items") or [] if isinstance(a, dict)]
    return out
