"""A document of an Arvest account: a IIIF manifest, kept by Arvest (uploaded or made there) or
linked from where it is published."""

import os
import copy as _copy
from urllib.parse import quote

from .item import ArvestItem
from .connection import session, answer, TIMEOUT
from . import iiif, sources

__all__ = ["Manifest"]


class Manifest(ArvestItem):
    """Represents an Arvest document (a IIIF manifest)."""

    type = "manifest"

    def __init__(self, **kwargs) -> None:
        self._content = None
        super().__init__(**kwargs)

    # ------------------------------------------------------------------ its IIIF document

    @property
    def editable(self) -> bool:
        """Its IIIF document can be changed (kept by Arvest, and the account may edit it)."""
        return self.origin in ("upload", "create") and self.rights in (None, "admin", "editor")

    def get_content(self, refresh: bool = False) -> dict:
        """Its IIIF manifest as a dict (read once, then kept: `refresh=True` reads it again)."""
        if self._content is None or refresh:
            url = self.get_full_url()
            try:
                r = session.get(url, timeout=TIMEOUT)
            except Exception as e:  # an unreachable library server
                print(f"Unable to read the document at {url}: {e}")
                return None
            if r.status_code != 200:
                print(f"Unable to read the document at {url} (the server answered {r.status_code}).")
                return None
            try:
                self._content = r.json()
            except ValueError:
                print(f"The address {url} does not give a IIIF manifest.")
                return None
        return self._content

    def update_content(self, content: dict, **kwargs):
        """
        Replaces its IIIF manifest (only for a document Arvest keeps: a linked one belongs to its
        library). `update_id=True` then gives its ids its own address. Returns itself, or None.
        """
        if self.origin == "link":
            print("Cannot change a linked document: it stays as its library publishes it. Make your own copy first (copy()).")
            return None
        if self._arvest_instance is None:
            print("Unable to update this document: it belongs to no Arvest connection.")
            return None
        payload = {"json": content, "manifestId": self.id, "origin": self.origin, "path": self.path, "hash": self.hash}
        r = session.patch(f"{self._arvest_instance._arvest_prefix}/link-manifest-group/manifest/updateJson",
                          headers=self._arvest_instance._auth_header, json=payload, timeout=TIMEOUT)
        if answer(r, f"save the document {self.title!r}") is None:
            return None
        self._content = content
        known = getattr(self._arvest_instance, "_kinds", None)
        if known is not None:
            known.pop(self.id, None)   # what it shows may have changed
        if kwargs.get("update_id", False):
            self.update_id(self.get_full_url())
        return self

    def update_id(self, new_id):
        """
        Gives the manifest the address `new_id`, and its pages and annotations addresses under it:
        every id or target with "/canvas/" in it becomes `<new_id without .json>/canvas/…`.
        """
        content = self.get_content(refresh=True)
        if content is None:
            return None
        content["id"] = new_id
        prefix = os.path.splitext(new_id)[0]

        def moved(value):
            if isinstance(value, str) and "/canvas/" in value:
                return prefix + "/canvas/" + value.split("/canvas/", 1)[1]
            return value

        def walk(node):
            if isinstance(node, dict):
                for key in ("id", "target", "source", "partOf"):
                    if key in node and isinstance(node[key], str):
                        node[key] = moved(node[key])
                for key, value in node.items():
                    if key != "body":   # what a page shows, and links to other documents, stay
                        walk(value)
            elif isinstance(node, list):
                for item in node:
                    walk(item)

        for key in ("items", "annotations", "structures"):
            walk(content.get(key))
        return self.update_content(content)

    # ------------------------------------------------------------------ what it shows

    def pages(self) -> list:
        """Its pages (canvases)."""
        return iiif.pages(self.get_content() or {})

    def painted(self, page: int = 0) -> dict:
        """What a page shows: its media's `id` (address), `type`, `format`, size, duration."""
        return iiif.painted(self.get_content() or {}, page)

    @property
    def kind(self) -> str:
        """"image", "video", "audio", "text", "pdf", "mixed" or "other" (reads the manifest once per connection)."""
        known = getattr(self._arvest_instance, "_kinds", None)
        if self._content is None and known is not None and self.id in known:
            return known[self.id]
        k = iiif.kind_of(self.get_content() or {})
        if known is not None and self._content is not None:
            known[self.id] = k
        return k

    def media_url(self, page: int = 0) -> str:
        """The address of what a page shows (for a video uploaded with Arvest: its PeerTube page)."""
        return self.painted(page).get("id")

    def file_url(self, page: int = 0, max_height=720, token=None) -> str:
        """The address of the file a page shows (a PeerTube video's file, not its page)."""
        return sources.file_url(self.media_url(page), max_height=max_height, token=token)

    def download_media(self, page: int = 0, folder="_downloads", name=None, max_height=720, token=None) -> str:
        """Downloads the file a page shows (once) and returns its path. YouTube videos cannot be downloaded."""
        url = self.media_url(page)
        if not url:
            raise sources.NotDownloadable(f"{self.title!r}: its page {page + 1} shows no media.")
        return sources.download(url, folder=folder, name=name, max_height=max_height, token=token)

    def annotations(self, page: int = None) -> list:
        """The annotations kept in the document (on one page, or all)."""
        return iiif.annotations_of(self.get_content() or {}, page)

    def add_annotations(self, annotations, page: int = 0, save: bool = True):
        """
        Adds annotations (made with arvestapi.iiif.annotation) to one of its pages and saves the
        document. For a linked document, make your own copy first (`copy()`).
        """
        content = _copy.deepcopy(self.get_content(refresh=True))
        if content is None:
            return None
        iiif.add_annotations(content, list(annotations), page)
        return self.update_content(content) if save else content

    def copy(self, title: str = None, content: dict = None, folder: str = None, data: dict = None, mark: dict = None):
        """A new document of your own with its manifest (or `content`), "… (copy)" by default."""
        content = _copy.deepcopy(content if content is not None else self.get_content())
        if content is None:
            return None
        made = self._arvest_instance.upload_document(content, title=title or f"{self.title} (copy)", folder=folder, data=data, mark=mark)
        if made is not None and self.thumbnail_url and not made.thumbnail_url:
            made.update_thumbnail_url(self.thumbnail_url)
        return made

    def get_thumbnail_url(self) -> str:
        """Its thumbnail's address (Arvest's, else the manifest's)."""
        if self.thumbnail_url:
            return self.thumbnail_url
        return iiif.thumbnail_of(self.get_content())

    # ------------------------------------------------------------------ viewing

    def view_url(self) -> str:
        """The page that shows this document alone, open to anyone with the address."""
        url = self.get_full_url()
        if not url:
            return None
        kept = f"{self._arvest_resource_prefix}/"
        if url.startswith(kept):
            return f"{self._arvest_viewer_prefix}/view/{url[len(kept):]}"
        return f"{self._arvest_viewer_prefix}/view?manifest={quote(url, safe='')}"

    def get_preview_url(self) -> str:
        """The page that shows this document alone (the old name of view_url)."""
        return self.view_url()
