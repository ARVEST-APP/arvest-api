"""What media and documents (manifests) have in common: their fields, address, updates, folder and data."""

import json
from urllib.parse import quote

from .connection import session, answer, clip, TIMEOUT, SERVERS
from .utils import debug_print_response_body

__all__ = ["ArvestItem", "path_in_url"]


def path_in_url(path):
    """A stored file name as it goes in an address: each part escaped. Arvest names a created
    manifest's file after its title already escaped ("Clé" → "Cl%C3%A9.json"): escaped again,
    the server finds that file instead of decoding it into another name."""
    return "/".join(quote(part, safe="") for part in str(path or "").split("/"))


class ArvestItem:
    """A media or a manifest of an Arvest account."""

    #: "media" or "manifest": the API's names (link-<type>-group, metadata/<type>/…).
    type = None

    def __init__(self, **kwargs) -> None:
        self.debug = kwargs.get("debug", False)
        self.id = kwargs.get("id", None)
        self.url = kwargs.get("url", None)
        self.path = kwargs.get("path", None)
        self.thumbnail_url = kwargs.get("thumbnail_url", None)
        self.hash = kwargs.get("hash", None)
        self.title = kwargs.get("title", None)
        self.metadata = kwargs.get("metadata", None)
        self.origin = kwargs.get("origin", None)
        self.description = kwargs.get("description", None)
        self.id_creator = kwargs.get("id_creator", None)
        self.created_at = kwargs.get("created_at", None)
        self.updated_at = kwargs.get("updated_at", None)
        #: The account's right on it ("admin", "editor", "reader") and whether it was shared with it.
        self.rights = kwargs.get("rights", None)
        self.shared = kwargs.get("shared", None)
        self._arvest_instance = kwargs.get("arvest_instance", None)
        servers = self._arvest_instance._servers if self._arvest_instance is not None else SERVERS["live"]
        self._arvest_resource_prefix = kwargs.get("arvest_resource_prefix", servers["resource"])
        self._arvest_viewer_prefix = kwargs.get("arvest_viewer_prefix", servers["viewer"])

        if "response_body" in kwargs:
            self._parse_response_body(kwargs.get("response_body"))

    def __repr__(self):
        return f"<{type(self).__name__} {self.id} {self.title!r}>"

    # ------------------------------------------------------------------ reading

    def _parse_response_body(self, response_body: dict) -> None:
        debug_print_response_body(response_body, self)
        get = response_body.get
        self.id = get("id")
        self.url = get("url")
        self.path = get("path")
        self.thumbnail_url = get("thumbnailUrl")
        self.hash = get("hash")
        self.title = get("title")
        self.metadata = get("metadata")
        self.origin = get("origin")
        self.description = get("description")
        self.id_creator = get("idCreator")
        self.created_at = get("created_at")
        self.updated_at = get("updated_at")
        self.rights = get("rights", self.rights)
        self.shared = get("shared", self.shared)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "url": self.url, "path": self.path, "thumbnailUrl": self.thumbnail_url,
            "hash": self.hash, "title": self.title, "metadata": self.metadata, "origin": self.origin,
            "description": self.description, "idCreator": self.id_creator,
            "created_at": self.created_at, "updated_at": self.updated_at,
        }

    @property
    def _meta(self) -> dict:
        """Its free metadata field as a dict (Arvest may give it as a JSON string, or nothing)."""
        m = self.metadata
        if isinstance(m, str):
            try:
                m = json.loads(m)
            except ValueError:
                m = {}
        return dict(m) if isinstance(m, dict) else {}

    @property
    def folder(self) -> str:
        """Its folder in Arvest ("Research/2024"), or "" when it is in none."""
        return str(self._meta.get("folder") or "")

    @property
    def data(self) -> dict:
        """Its data values (Arvest's Data tab: `{name: value}`), used by the lists' filters and the graph."""
        d = self._meta.get("dimensions")
        return dict(d) if isinstance(d, dict) else {}

    def get_full_url(self) -> str:
        """The address of its file (a manifest's JSON, a media's image), where Arvest or its source serves it."""
        if self.origin in ("upload", "create"):
            return f"{self._arvest_resource_prefix}/{self.hash}/{path_in_url(self.path)}"
        return self.url

    # ------------------------------------------------------------------ changing

    def update(self, **fields) -> bool:
        """
        Changes `title`, `description`, `thumbnail_url` and/or `metadata` (its free field: folder,
        data…). Only these are sent: Arvest refuses others. Titles and descriptions longer than
        Arvest keeps are cut. True when Arvest saved them.
        """
        names = {"title": "title", "description": "description", "thumbnail_url": "thumbnailUrl", "metadata": "metadata"}
        unknown = set(fields) - set(names)
        if unknown:
            raise ValueError(f"cannot change {', '.join(sorted(unknown))}: only {', '.join(names)}")
        if "title" in fields:
            fields["title"] = clip(fields["title"], "title")
        if "description" in fields:
            fields["description"] = clip(fields["description"], "description")
        if "metadata" in fields and not isinstance(fields["metadata"], dict):
            raise ValueError("metadata must be a dict")
        if self._arvest_instance is None:
            print(f"Unable to update this {self.type}: it belongs to no Arvest connection.")
            return False
        payload = {"id": self.id, **{names[k]: v for k, v in fields.items()}}
        r = session.patch(f"{self._arvest_instance._arvest_prefix}/link-{self.type}-group/{self.type}",
                          headers=self._arvest_instance._auth_header, json=payload, timeout=TIMEOUT)
        if answer(r, f"update the {self.type} {self.title!r}") is None:
            return False
        for k, v in fields.items():
            setattr(self, k, v)
        return True

    # The old names (one request each).
    def _update_distant_from_self(self) -> None:
        self.update(title=self.title, description=self.description, thumbnail_url=self.thumbnail_url)

    def update_title(self, new_title: str) -> None:
        """Changes its title."""
        self.update(title=new_title)

    def update_description(self, new_description: str) -> None:
        """Changes its description."""
        self.update(description=new_description)

    def update_thumbnail_url(self, new_thumbnail: str) -> None:
        """Changes the address of its thumbnail."""
        self.update(thumbnail_url=new_thumbnail)

    def set_folder(self, folder: str) -> bool:
        """Puts it in a folder of Arvest's Documents page ("Arvest Learn/Shots"); "" for none."""
        meta = self._meta
        folder = "/".join(p.strip() for p in str(folder or "").split("/") if p.strip())
        if folder:
            meta["folder"] = folder
        else:
            meta.pop("folder", None)
        return self.update(metadata=meta)

    def set_data(self, values: dict, replace: bool = False, types: dict = None) -> bool:
        """
        Sets data values (Arvest's Data tab: numbers, text, lists, ISO dates), merged with those it
        has (`replace=True`: instead of them). `types`: `{name: "number"|"date"|"list"|"text"}` when
        the value alone would be read otherwise. They appear in the lists' columns, filters and the graph.
        """
        meta = self._meta
        dims = {} if replace else dict(meta.get("dimensions") or {})
        dims.update(values)
        meta["dimensions"] = dims
        if types:
            info = dict(meta.get("dimension_info") or {})
            for key, kind in types.items():
                info[key] = {**info.get(key, {}), "type": kind}
            meta["dimension_info"] = info
        return self.update(metadata=meta)

    def mark(self, key: str, value) -> bool:
        """Keeps one value of your own in its free metadata field (`None` removes it)."""
        meta = self._meta
        if value is None:
            meta.pop(key, None)
        else:
            meta[key] = value
        return self.update(metadata=meta)

    def remove(self) -> bool:
        """Deletes it from Arvest. There is no going back."""
        r = session.delete(f"{self._arvest_instance._arvest_prefix}/link-{self.type}-group/{self.type}/{self.id}",
                           headers=self._arvest_instance._auth_header, timeout=TIMEOUT)
        return answer(r, f"delete the {self.type} {self.title!r}") is not None

    # ------------------------------------------------------------------ library metadata (older records)

    def get_metadata(self) -> dict:
        """
        Its metadata record in Arvest's metadata formats (Dublin Core…): `{term: value}`. When it
        has none yet, the terms of your first format, empty; `{}` when you have no format.
        """
        r = session.get(f"{self._arvest_instance._arvest_prefix}/metadata/{self.type}/{self.id}",
                        headers=self._arvest_instance._auth_header, timeout=TIMEOUT)
        rows = answer(r, f"read the {self.type}'s metadata")
        if rows is None:
            return None
        if rows:
            return rows[0].get("metadata") or {}
        formats = self._arvest_instance.get_metadata_formats() or []
        return formats[0].to_setter_dict()["metadata"] if formats else {}

    def update_metadata(self, fields: dict = None, **kwargs):
        """Saves its metadata record (`{term: value}`) in a metadata format (your first by default)."""
        fmt = kwargs.get("metadata_format")
        if fmt is None:
            formats = self._arvest_instance.get_metadata_formats() or []
            if not formats:
                print("You have no metadata format in Arvest: keep values with set_data() instead.")
                return None
            fmt = formats[0]
        setter = fmt.to_setter_dict(fields or {})
        setter["objectId"] = self.id
        setter["objectTypes"] = self.type
        r = session.post(f"{self._arvest_instance._arvest_prefix}/metadata", json=setter,
                         headers=self._arvest_instance._auth_header, timeout=TIMEOUT)
        return answer(r, f"update the {self.type}'s metadata")
