"""A media: a file Arvest keeps (an uploaded image) or an address it links to (an image on the web,
a video on PeerTube or YouTube). Arvest's pages show documents, made from media: see Manifest."""

from .item import ArvestItem
from . import sources

__all__ = ["Media"]

_VIDEO_EXT = (".mp4", ".mov", ".webm", ".m4v", ".mkv", ".mp3", ".wav", ".ogg", ".m4a")
_IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".gif")


class Media(ArvestItem):
    """Represents an Arvest media."""

    type = "media"

    def __init__(self, **kwargs) -> None:
        #: "image", "video", "audio", "document", "other": what Arvest found it to be.
        self.media_types = kwargs.get("media_types", None)
        super().__init__(**kwargs)

    def _parse_response_body(self, response_body: dict) -> None:
        super()._parse_response_body(response_body)
        self.media_types = response_body.get("mediaTypes", self.media_types)

    def to_dict(self) -> dict:
        return {**super().to_dict(), "mediaTypes": self.media_types}

    @property
    def platform(self):
        """"peertube" (a video or sound on PeerTube, as Arvest's uploads are), "youtube", or "file"."""
        return sources.platform(self.get_full_url())

    def _ends(self, exts):
        return str(self.get_full_url() or "").lower().split("?")[0].endswith(exts)

    @property
    def is_video(self) -> bool:
        """A video or a sound (Arvest files both as videos)."""
        return self.media_types in ("video", "audio") or self.platform in ("peertube", "youtube") or self._ends(_VIDEO_EXT)

    @property
    def is_image(self) -> bool:
        return self.media_types == "image" or (not self.is_video and self._ends(_IMAGE_EXT))

    def get_thumbnail_url(self) -> str:
        """Its thumbnail: the one Arvest made, else its own address for an image."""
        if self.thumbnail_url:
            return self.thumbnail_url
        if self.hash:
            return f"{self._arvest_resource_prefix}/{self.hash}/thumbnail.webp"
        return self.get_full_url() if self.is_image else None

    def file_url(self, max_height=720, token=None) -> str:
        """The address of the file itself (for a PeerTube video, its file: see arvestapi.sources)."""
        return sources.file_url(self.get_full_url(), max_height=max_height, token=token)

    def download(self, folder="_downloads", name=None, max_height=720, token=None) -> str:
        """Downloads its file (once) and returns its path; a PeerTube video's file, not its page."""
        return sources.download(self.get_full_url(), folder=folder, name=name, max_height=max_height, token=token)
