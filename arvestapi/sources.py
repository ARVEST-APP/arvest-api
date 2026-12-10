"""
Where a document's media really is, and how to get its file.

A document's page shows a media by its address. For an image or a file Arvest keeps, that address
is the file. For a video or a sound uploaded with Arvest, it is not: Arvest puts it on PeerTube
and keeps the address of its PeerTube page (`https://<peertube>/w/<id>`), which is a web page.
`file_url()` finds the file behind such a page with PeerTube's own API (an unlisted video, as
Arvest makes them, needs no login; a private one needs a PeerTube token). YouTube's terms forbid
downloading its videos: `file_url()` says so instead.
"""

import os
import re
import time
import hashlib
from urllib.parse import urlparse, quote

import requests

from .connection import session, TIMEOUT

__all__ = ["platform", "peertube_id", "peertube_video", "peertube_file", "file_url", "download",
           "NotDownloadable", "NO_ROBOTS"]

#: Sites that ask programs not to download from them (their robots rules): their files are
#: saved by hand and uploaded instead.
NO_ROBOTS = ("siv.archives-nationales.culture.gouv.fr",)

_YOUTUBE = ("youtube.com", "youtu.be", "youtube-nocookie.com")
_PEERTUBE_PATH = re.compile(r"^/(?:w|videos/watch|videos/embed|videos/watch/playlist|v)/([A-Za-z0-9_-]+)/?$")


class NotDownloadable(Exception):
    """This media's file cannot be had (YouTube, a private video, one still being prepared…)."""


def _host(url):
    try:
        return (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""


def platform(url):
    """"youtube", "peertube" (a PeerTube page), "file" (any other address), or None (no address)."""
    if not url or not isinstance(url, str) or not url.startswith(("http://", "https://")):
        return None
    host = _host(url)
    if any(host == d or host.endswith("." + d) for d in _YOUTUBE):
        return "youtube"
    if _PEERTUBE_PATH.match(urlparse(url).path):
        return "peertube"
    return "file"


def peertube_id(url):
    """The video's id in a PeerTube page's address (/w/<id>, /videos/watch/<id>, /videos/embed/<id>)."""
    m = _PEERTUBE_PATH.match(urlparse(url).path)
    return m.group(1) if m else None


def peertube_video(url, token=None):
    """
    PeerTube's description of the video at `url` (its API: name, duration, state, files…).
    `token`: a PeerTube access token, for a private video (see arvestapi.peertube).
    """
    vid = peertube_id(url)
    if not vid:
        raise NotDownloadable(f"{url}: not the address of a PeerTube video.")
    origin = f"{urlparse(url).scheme}://{urlparse(url).netloc}"
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        r = session.get(f"{origin}/api/v1/videos/{quote(vid)}", headers=headers, timeout=TIMEOUT)
    except requests.RequestException as e:
        raise NotDownloadable(f"{url}: PeerTube could not be reached ({type(e).__name__}).") from e
    if r.status_code in (401, 403):
        raise NotDownloadable(f"{url}: this PeerTube video is private. Make it unlisted on PeerTube, "
                              "or give a PeerTube token (arvestapi.peertube.Peertube).")
    if r.status_code == 404:
        raise NotDownloadable(f"{url}: PeerTube does not have this video (any more).")
    if r.status_code != 200:
        raise NotDownloadable(f"{url}: PeerTube answered {r.status_code}.")
    video = r.json()
    video["_origin"] = origin
    return video


def _files(video):
    """Every file of a PeerTube video: its web videos, then its streaming playlists' files."""
    files = list(video.get("files") or [])
    for playlist in video.get("streamingPlaylists") or []:
        files += playlist.get("files") or []
    out = []
    for f in files:
        url = f.get("fileDownloadUrl") or f.get("fileUrl")
        if not url:
            continue
        res = (f.get("resolution") or {}).get("id")
        out.append({"url": url, "height": res if isinstance(res, int) else (f.get("height") or 0),
                    "width": f.get("width"), "size": f.get("size") or 0, "audio_only": res == 0})
    return out


def peertube_file(url, max_height=720, token=None):
    """
    The file to download for the PeerTube video at `url`: `{"url", "height", "size", "audio_only",
    "name", "duration"}`. The tallest one no taller than `max_height` (None: the tallest); a
    sound uploaded with Arvest has only an audio file, which is taken.
    """
    video = peertube_video(url, token)
    state = (video.get("state") or {}).get("id")
    files = _files(video)
    if not files:
        if state not in (None, 1):
            label = (video.get("state") or {}).get("label") or "being prepared"
            raise NotDownloadable(f"{url}: PeerTube has not finished preparing this video ({label}). Try again in a few minutes.")
        raise NotDownloadable(f"{url}: PeerTube offers no file for this video (its owner may have turned downloads off).")
    pictures = [f for f in files if not f["audio_only"]]
    if not pictures:
        chosen = files[0]
    else:
        fitting = [f for f in pictures if max_height is None or f["height"] <= max_height]
        chosen = max(fitting, key=lambda f: f["height"]) if fitting else min(pictures, key=lambda f: f["height"])
    ext = os.path.splitext(urlparse(chosen["url"]).path)[1] or (".m4a" if chosen["audio_only"] else ".mp4")
    name = f"{video.get('shortUUID') or video.get('uuid') or peertube_id(url)}-{'audio' if chosen['audio_only'] else str(chosen['height']) + 'p'}{ext}"
    return {**chosen, "name": name, "duration": video.get("duration"), "title": video.get("name")}


def file_url(url, max_height=720, token=None):
    """The address of the file itself: the same address, or the file behind a PeerTube page."""
    kind = platform(url)
    if kind == "youtube":
        raise NotDownloadable(f"{url}: YouTube's terms forbid downloading its videos. Upload the file to Arvest "
                              "instead (it goes to Arvest's PeerTube), or work on it where it is.")
    if kind == "peertube":
        return peertube_file(url, max_height, token)["url"]
    if kind is None:
        raise NotDownloadable(f"{url!r} is not a web address.")
    return url


def _safe_name(url):
    """A file name for an address, unique to it: many addresses end alike (IIIF images in
    default.jpg, Arvest's thumbnails in thumbnail.webp), so a short hash of the address is added."""
    stem, ext = os.path.splitext(urlparse(url).path.rstrip("/").split("/")[-1])
    stem = re.sub(r"[^\w.-]", "_", stem)[:60] or "file"
    ext = re.sub(r"[^\w.]", "", ext)[:6]
    return f"{stem}-{hashlib.sha1(url.encode('utf-8')).hexdigest()[:8]}{ext}"


def download(url, folder="_downloads", name=None, max_height=720, token=None, pause=0.0):
    """
    Downloads the file at `url` once into `folder` (later calls reuse it) and returns its path.
    A PeerTube page gives its video's file; YouTube and sites that ask programs not to download
    from them are refused with the reason. `pause`: seconds to wait after a download (be gentle
    with a library's server).
    """
    if any(host in (url or "") for host in NO_ROBOTS):
        raise NotDownloadable(f"{url}: this site asks programs not to download from it. Save the file by hand and upload it.")
    kind = platform(url)
    if kind is None:
        raise NotDownloadable(f"{url!r} is not a web address.")
    if kind == "youtube":
        file_url(url)  # raises with the reason
    if kind == "peertube":
        chosen = peertube_file(url, max_height, token)
        target, name = chosen["url"], name or chosen["name"]
    else:
        target, name = url, name or _safe_name(url)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name)
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return path
    partial = path + ".part"
    try:
        with session.get(target, stream=True, timeout=TIMEOUT) as r:
            if r.status_code != 200:
                raise NotDownloadable(f"{target}: the server answered {r.status_code}.")
            if r.headers.get("Content-Type", "").startswith("text/html"):
                raise NotDownloadable(f"{url}: this address is a web page, not a file. For a video on a platform, "
                                      "use the address of its PeerTube page or upload the file to Arvest.")
            with open(partial, "wb") as f:
                for chunk in r.iter_content(1 << 16):
                    f.write(chunk)
    except requests.RequestException as e:   # unreachable, cut off: one bad address does not stop a loop
        raise NotDownloadable(f"{target}: could not be downloaded ({type(e).__name__}).") from e
    os.replace(partial, path)
    if pause:
        time.sleep(pause)
    return path
