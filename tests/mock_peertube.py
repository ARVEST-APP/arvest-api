"""
A PeerTube instance in miniature, for the checks: the pages Arvest's backend reads when a video is
linked (the og:platform tag, /api/v1/videos/<id>, the thumbnail) and the files PeerTube offers.

Videos: "vid480" (an unlisted video with 240p and 480p files in a streaming playlist, as Arvest's
PeerTube has them), "sound1" (a sound: an audio-only file), "private1" (401 without a token),
"busy1" (still being transcoded: no file yet). Served on 127.0.0.1; Arvest's backend, in its
container, reaches it as host.lima.internal.
"""

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
PUBLIC_HOST = "host.lima.internal"


def video_file():
    import tempfile
    path = os.path.join(tempfile.gettempdir(), "arvestapi-check-video.mp4")
    if not os.path.exists(path):
        import cv2
        import numpy as np
        os.makedirs(os.path.dirname(path), exist_ok=True)
        w = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 10, (320, 240))
        for i in range(40):
            f = np.zeros((240, 320, 3), np.uint8)
            f[:, :] = (40 + i * 4, 90, 200 - i * 3)
            w.write(f)
        w.release()
    return path


def make_server(port=9339):
    origin = f"http://{PUBLIC_HOST}:{port}"
    seen = []

    def video(vid):
        base = {"id": hash(vid) % 1000, "uuid": f"uuid-{vid}", "shortUUID": vid, "name": f"Video {vid}",
                "duration": 4, "privacy": {"id": 2, "label": "Unlisted"}, "state": {"id": 1, "label": "Published"},
                "thumbnailPath": "/lazy-static/thumbnails/t.jpg", "previewPath": "/lazy-static/previews/t.jpg",
                "files": [], "streamingPlaylists": []}
        if vid == "vid480":
            base["streamingPlaylists"] = [{"type": 1, "playlistUrl": f"{origin}/static/hls/master.m3u8", "files": [
                {"resolution": {"id": 240, "label": "240p"}, "width": 320, "height": 240, "size": 1000,
                 "fileUrl": f"{origin}/static/v-240.mp4", "fileDownloadUrl": f"{origin}/download/v-240.mp4"},
                {"resolution": {"id": 480, "label": "480p"}, "width": 640, "height": 480, "size": 2000,
                 "fileUrl": f"{origin}/static/v-480.mp4", "fileDownloadUrl": f"{origin}/download/v-480.mp4"}]}]
        elif vid == "sound1":
            base["files"] = [{"resolution": {"id": 0, "label": "Audio"}, "size": 500,
                              "fileUrl": f"{origin}/static/a.m4a", "fileDownloadUrl": f"{origin}/download/a.m4a"}]
        elif vid == "busy1":
            base["state"] = {"id": 2, "label": "To transcode"}
        return base

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, code, body, kind):
            data = body if isinstance(body, bytes) else body.encode()
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def do_HEAD(self):   # Arvest's server asks for an address's type first
            self.do_GET()

        def do_GET(self):
            p = self.path.split("?")[0]
            seen.append(p)
            parts = p.strip("/").split("/")
            if parts[0] == "w" or parts[:2] == ["videos", "watch"]:
                return self.send(200, '<html><head><meta property="og:platform" content="PeerTube"></head><body>video</body></html>', "text/html; charset=utf-8")
            if parts[:3] == ["api", "v1", "videos"] and len(parts) == 4:
                vid = parts[3]
                if vid == "private1" and not self.headers.get("Authorization"):
                    return self.send(401, json.dumps({"error": "private"}), "application/json")
                if vid not in ("vid480", "sound1", "private1", "busy1"):
                    return self.send(404, json.dumps({"error": "not found"}), "application/json")
                return self.send(200, json.dumps(video(vid)), "application/json")
            if parts[0] == "iiif" and p.endswith(".json"):   # a library's IIIF manifest
                name = parts[-1][:-5]
                m = {"@context": "http://iiif.io/api/presentation/3/context.json", "id": f"{origin}{p}", "type": "Manifest",
                     "label": {"en": [f"Library manuscript {name}"]},
                     "metadata": [{"label": {"en": ["Lieux"]}, "value": {"en": ["Paris; Lyon"]}}],
                     "items": [{"id": f"{origin}/iiif/{name}/canvas/1", "type": "Canvas", "width": 160, "height": 90,
                                "items": [{"id": f"{origin}/iiif/{name}/page/1", "type": "AnnotationPage", "items": [
                                    {"id": f"{origin}/iiif/{name}/anno/1", "type": "Annotation", "motivation": "painting",
                                     "target": f"{origin}/iiif/{name}/canvas/1",
                                     "body": {"id": f"{origin}/img/{name}.jpg", "type": "Image", "format": "image/jpeg", "width": 160, "height": 90}}]}]}]}
                return self.send(200, json.dumps(m), "application/json")
            if p.endswith(".jpg"):
                import cv2
                import numpy as np
                ok, jpg = cv2.imencode(".jpg", np.full((90, 160, 3), 120, np.uint8))
                return self.send(200, jpg.tobytes(), "image/jpeg")
            if p.endswith(".mp4"):
                return self.send(200, open(video_file(), "rb").read(), "video/mp4")
            if p.endswith(".m4a"):
                return self.send(200, b"\x00\x00\x00\x18ftypM4A " + b"\x00" * 64, "audio/mp4")
            return self.send(404, "not found", "text/plain")

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    server.origin = origin
    server.seen = seen
    return server
