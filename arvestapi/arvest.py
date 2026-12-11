import os
import json
import mimetypes
import collections
from datetime import datetime

from .connection import session, servers, answer, fail, clip, TIMEOUT, UPLOAD_TIMEOUT
from .profile import Profile
from .group import Group
from .project import Project, new_workspace, document_item, note_item
from .media import Media
from .manifest import Manifest
from .metadata_format import MetadataFormat
from . import iiif


class Arvest:
    def __init__(self, email: str = None, password: str = None, **kwargs) -> None:
        """
        Your Arvest account: the main point of entry.

        ## kwargs
        - server (str): "live" (arvest.app, the default) or "local" (an Arvest run on this computer);
          the environment can choose too (ARVEST_SERVER, or each address: ARVEST_API,
          ARVEST_RESOURCES, ARVEST_VIEWER).
        - arvest_prefix, resource_prefix, viewer_prefix (str): other addresses for the API, the
          files Arvest keeps, the page that shows a document.
        - access_token (str): a token you already have, instead of the email and password.
        - debug (bool): prints Arvest's answers.
        """
        self.debug = kwargs.get("debug", False)
        self.email = email
        self.password = password
        self._servers = servers(kwargs.get("server"), api=kwargs.get("arvest_prefix"),
                                resource=kwargs.get("resource_prefix"), viewer=kwargs.get("viewer_prefix"))
        self._arvest_prefix = self._servers["api"]
        self.access_token = kwargs.get("access_token", None)
        self._auth_header = None
        self._kinds = {}   # document id -> kind, once read (see kinds())

        if self.access_token is None:
            self.access_token = self._get_access_token()
        if self.access_token is not None:
            self._auth_header = {"Authorization": f"Bearer {self.access_token}"}

        self.profile = self._get_profile() if self._auth_header else None
        self._personal_group = self._get_personal_group()

    def __repr__(self):
        who = self.profile.name if self.profile else "not connected"
        return f"<Arvest {who} on {self._arvest_prefix}>"

    @property
    def connected(self) -> bool:
        return self.profile is not None

    # ------------------------------------------------------------------ the account

    def _get_access_token(self):
        """Logs in and returns the access token, or None."""
        if not self.email or not self.password:
            print("Give your Arvest email and password (or an access_token).")
            return None
        r = session.post(f"{self._arvest_prefix}/auth/login", json={"mail": self.email, "password": self.password}, timeout=TIMEOUT)
        if r.status_code in (200, 201):
            return r.json().get("access_token")
        if r.status_code == 401:
            print("Arvest did not accept this email and password. Check them (and that the account's email was confirmed).")
        else:
            fail(r, "connect to Arvest")
        return None

    def _get_profile(self) -> Profile:
        body = answer(session.get(f"{self._arvest_prefix}/auth/profile", headers=self._auth_header, timeout=TIMEOUT), "read your profile")
        return Profile(response_body=body, debug=self.debug) if body else None

    def _get_personal_group(self) -> Group:
        if self.profile is None:
            return None
        body = answer(session.get(f"{self._arvest_prefix}/link-user-group/user-personal-group/{self.profile.id}",
                                  headers=self._auth_header, timeout=TIMEOUT), "read your personal group")
        return Group(response_body=body, debug=self.debug) if body else None

    def _get(self, path, what):
        if self._personal_group is None:
            print(f"Unable to {what}: not connected to Arvest.")
            return None
        return answer(session.get(f"{self._arvest_prefix}{path}", headers=self._auth_header, timeout=TIMEOUT), what)

    # ------------------------------------------------------------------ lists

    def get_projects(self, **kwargs) -> list:
        """
        Your projects.

        ## kwargs
        - group_id (int): a group's projects instead of yours.
        """
        group = kwargs.get("group_id", self._personal_group.id if self._personal_group else None)
        rows = self._get(f"/link-group-project/{group}", "list your projects")
        return None if rows is None else [Project(response_body=r, debug=self.debug, arvest_instance=self) for r in rows]

    def get_project(self, project_id) -> Project:
        """One of your projects, by its id."""
        for p in self.get_projects() or []:
            if p.id == project_id:
                return p
        print(f"No project {project_id} in this account.")
        return None

    def get_medias(self, **kwargs) -> list:
        """Your media: the files and addresses your documents are made from."""
        rows = self._get("/link-media-group/medias", "list your media")
        return None if rows is None else [Media(response_body=r, debug=self.debug, arvest_instance=self) for r in rows]

    def get_manifests(self, folder: str = None, kind: str = None, **kwargs) -> list:
        """
        Your documents (IIIF manifests), as Arvest's Documents page lists them.

        - folder: only those in this folder or its subfolders ("PictorIA", "PictorIA/Plans").
        - kind: only documents of this kind ("image", "video", "audio", "text", "pdf", "mixed"):
          each manifest is read to know it (slower).
        """
        rows = self._get("/link-manifest-group/manifests", "list your documents")
        if rows is None:
            return None
        docs = [Manifest(response_body=r, debug=self.debug, arvest_instance=self) for r in rows]
        if folder:
            f = folder.strip("/")
            docs = [d for d in docs if d.folder == f or d.folder.startswith(f + "/")]
        if kind:
            kinds = {kind} if isinstance(kind, str) else set(kind)
            known = self.kinds(docs)
            docs = [d for d in docs if known.get(d.id) in kinds]
        return docs

    def kinds(self, docs, workers: int = 8, progress=None) -> dict:
        """
        The kind of each document (`{id: "image" | "video" | …}`): each manifest is read once per
        connection, several at a time. `progress(n_done, n_total)` is called as they come.
        """
        from concurrent.futures import ThreadPoolExecutor
        todo = [d for d in docs if d.id not in self._kinds]
        if todo:
            def read(d):
                try:
                    return d.id, iiif.kind_of(d.get_content() or {})
                except Exception:
                    return d.id, "other"
            with ThreadPoolExecutor(max_workers=workers) as pool:
                for n, (doc_id, k) in enumerate(pool.map(read, todo), 1):
                    self._kinds[doc_id] = k
                    if progress:
                        progress(n, len(todo))
        return {d.id: self._kinds.get(d.id, "other") for d in docs}

    #: Arvest calls them documents.
    get_documents = get_manifests

    def get_manifest(self, manifest_id) -> Manifest:
        """One of your documents, by its id."""
        for d in self.get_manifests() or []:
            if d.id == manifest_id:
                return d
        print(f"No document {manifest_id} in this account.")
        return None

    def get_latest_manifest(self) -> Manifest:
        """Your most recently made document."""
        docs = self.get_manifests() or []
        return max(docs, key=lambda d: d.id or 0) if docs else None

    def folders(self) -> dict:
        """Your documents' folders, each with how many documents are right in it: `{"a/b": n}`."""
        return dict(sorted(collections.Counter(d.folder for d in self.get_manifests() or [] if d.folder).items()))

    # ------------------------------------------------------------------ adding media

    def upload_media(self, path: str) -> Media:
        """Sends a file from this computer to your media (Arvest keeps it); returns the media."""
        name = os.path.basename(path)
        mime = mimetypes.guess_type(path)[0] or "application/octet-stream"
        with open(path, "rb") as f:
            r = session.post(f"{self._arvest_prefix}/link-media-group/media/upload", headers=self._auth_header,
                             files={"file": (name, f, mime)},
                             data={"idCreator": str(self.profile.id), "user_group": json.dumps(self._personal_group.to_dict())},
                             timeout=UPLOAD_TIMEOUT)
        body = answer(r, f"upload {name}")
        return Media(response_body=body.get("media", body), debug=self.debug, arvest_instance=self) if body else None

    def link_media(self, url: str) -> Media:
        """Adds a media by its address (an image, a video on PeerTube or YouTube); Arvest makes its thumbnail."""
        r = session.post(f"{self._arvest_prefix}/link-media-group/media/link", headers=self._auth_header, timeout=TIMEOUT,
                         json={"url": url, "idCreator": self.profile.id, "user_group": self._personal_group.to_dict()})
        body = answer(r, f"link {url}")
        return Media(response_body=body.get("media", body), debug=self.debug, arvest_instance=self) if body else None

    def add_media(self, **kwargs) -> Media:
        """
        Adds a media: a file of this computer (uploaded) or an address (linked). Arvest's pages
        show documents, not media: to see it there, use add_document().

        ## kwargs
        - path (str): a file's path, or an address.
        """
        path = kwargs.get("path")
        if path and os.path.isfile(path):
            return self.upload_media(path)
        return self.link_media(path)

    # ------------------------------------------------------------------ adding documents

    def _manifest_ids(self):
        docs = self.get_manifests()
        return None if docs is None else {d.id for d in docs}

    def _made(self, before, title=None):
        """The document Arvest just made: Arvest does not say which, so it is the new one in the list."""
        new = [d for d in self.get_manifests() or [] if d.id not in before]
        if not new:
            print("Arvest answered, but no new document is in your list.")
            return None
        if title and len(new) > 1:
            named = [d for d in new if d.title == title]
            new = named or new
        return max(new, key=lambda d: d.id)

    def _finish(self, doc, title=None, description=None, folder=None, data=None, mark=None):
        if doc is None:
            return None
        fields = {}
        if title and doc.title != clip(title):
            fields["title"] = title
        if description:
            fields["description"] = description
        meta = doc._meta
        if folder:
            meta["folder"] = "/".join(p.strip() for p in folder.split("/") if p.strip())   # as set_folder writes it
        if data:
            meta["dimensions"] = {**meta.get("dimensions", {}), **data}
        if mark:
            meta.update(mark)
        if folder or data or mark:
            fields["metadata"] = meta
        if fields:
            doc.update(**fields)
        return doc

    def add_document(self, path: str, title: str = None, description: str = None, folder: str = None, data: dict = None,
                     mark: dict = None, annotations: list = None) -> Manifest:
        """
        Adds a document as Arvest's upload does: a file of this computer (image, video, sound) or
        an address (an image, a PeerTube or YouTube video) becomes a media, and a document is
        made to show it. Returns the document (a Manifest), in `folder` when given. `data`: its
        Data values; `mark`: keys of your own kept in its metadata, and its media's (see marked());
        `annotations`: made with arvestapi.iiif.annotation, saved on its page.
        """
        media = self.add_media(path=path)
        if media is None:
            return None
        if mark:
            media.update(metadata={**media._meta, **mark})
        name = title or (os.path.basename(path) if os.path.isfile(path) else path.rstrip("/").split("/")[-1])
        name = clip(name, "title")
        kind = "Video" if media.is_video else "Image"
        before = self._manifest_ids()
        if before is None:
            return None
        thumb = media.get_thumbnail_url() or ""
        r = session.post(f"{self._arvest_prefix}/link-manifest-group/manifest/creation", headers=self._auth_header, timeout=UPLOAD_TIMEOUT,
                         json={"idCreator": self.profile.id, "title": name, "manifestThumbnail": thumb,
                               "manifestMedias": [{"media": [{"title": name, "type": kind, "value": media.get_full_url(), "thumbnailUrl": thumb}]}]})
        if answer(r, f"make a document of {name}") is None:
            return None
        doc = self._made(before, name)
        if doc is not None and thumb and not doc.thumbnail_url:
            doc.update(thumbnail_url=thumb)   # Arvest's creation drops the thumbnail it is given
        doc = self._finish(doc, None, description, folder, data, mark)
        if doc is not None and annotations:
            doc.add_annotations(annotations)
        return doc

    def upload_document(self, manifest, title: str = None, description: str = None, folder: str = None, data: dict = None,
                        mark: dict = None) -> Manifest:
        """
        Adds a IIIF manifest you made (a dict, or the path of its JSON file) as a document: Arvest
        keeps it and gives it its own address (its ids are rewritten to it). Returns the document.
        """
        if isinstance(manifest, (str, os.PathLike)):
            with open(manifest, encoding="utf-8") as f:
                content = json.load(f)
        else:
            content = manifest
        label = iiif.label_of(content.get("label"), "document")
        name = clip(title or label, "title")
        data_bytes = json.dumps(content, ensure_ascii=False).encode("utf-8")
        if len(data_bytes) > 5 * 1024 * 1024:
            print(f"This manifest is {len(data_bytes) / 1e6:.1f} MB: Arvest takes up to 5 MB. Split it, or keep fewer annotations.")
            return None
        before = self._manifest_ids()
        if before is None:
            return None
        filename = "".join(c if c.isalnum() or c in " -_." else "-" for c in name)[:80].strip() or "document"
        r = session.post(f"{self._arvest_prefix}/link-manifest-group/manifest/upload", headers=self._auth_header, timeout=UPLOAD_TIMEOUT,
                         files={"file": (f"{filename}.json", data_bytes, "application/json")},
                         data={"idCreator": str(self.profile.id), "user_group": json.dumps(self._personal_group.to_dict())})
        if answer(r, f"upload the document {name!r}") is None:
            return None
        doc = self._made(before)
        if doc is None:
            return None
        doc.update_id(doc.get_full_url())
        thumb = iiif.thumbnail_of(content)
        if thumb and not doc.thumbnail_url:
            doc.thumbnail_url = thumb
            doc.update(thumbnail_url=thumb)
        return self._finish(doc, name, description, folder, data, mark)

    def link_document(self, url: str, title: str = None, folder: str = None, data: dict = None, mark: dict = None) -> Manifest:
        """
        Adds a IIIF manifest published elsewhere (a library's, a museum's) by its address: it stays
        where it is, and opens in Arvest. Its title is the manifest's label unless you give one.
        """
        if title is None:
            try:
                title = iiif.label_of(session.get(url, timeout=TIMEOUT).json().get("label"), None)
            except Exception:
                title = None
        name = clip(title or url.rstrip("/").split("/")[-1], "title")
        before = self._manifest_ids()
        if before is None:
            return None
        r = session.post(f"{self._arvest_prefix}/link-manifest-group/manifest/link", headers=self._auth_header, timeout=TIMEOUT,
                         json={"url": url, "path": url, "idCreator": self.profile.id, "title": name, "rights": "admin"})
        if answer(r, f"link {url}") is None:
            return None
        return self._finish(self._made(before, name), None, None, folder, data, mark)

    def marked(self, key: str, value) -> dict:
        """What carries `key: value` in its metadata (see `mark`): `{"documents", "media", "projects"}`, read from the lists."""
        def meta(x):
            m = x if isinstance(x, dict) else None
            if isinstance(x, str):
                try:
                    m = json.loads(x)
                except ValueError:
                    m = None
            return m if isinstance(m, dict) else {}
        return {"documents": [d for d in self.get_documents() or [] if d._meta.get(key) == value],
                "media": [m for m in self.get_medias() or [] if m._meta.get(key) == value],
                "projects": [p for p in self.get_projects() or [] if meta(p.metadata).get(key) == value]}

    def add_manifest(self, **kwargs) -> Manifest:
        """
        Adds a IIIF manifest: a JSON file of this computer (uploaded) or an address (linked).

        ## kwargs
        - path (str): the file's path or the manifest's address.
        - title (str): its title (a linked manifest's label by default).
        - update_id (bool): ignored (an uploaded manifest always gets its own address now).
        """
        path = kwargs.get("path")
        if path and os.path.isfile(path):
            return self.upload_document(path, title=kwargs.get("title"))
        return self.link_document(path, title=kwargs.get("title"))

    # ------------------------------------------------------------------ projects

    def create_project(self, **kwargs) -> Project:
        """
        Makes a project.

        ## kwargs
        - title (str), description (str)
        - user_workspace (dict): its content (by default, one empty workspace).
        - metadata (dict)
        - documents (list of Manifest): lays them out in its workspace, in a grid.
        """
        title = clip(kwargs.get("title") or "Untitled project", "title")[:100]
        workspace = kwargs.get("user_workspace")
        if workspace is None:
            ws = new_workspace("Main workspace")
            docs = kwargs.get("documents") or []
            columns = kwargs.get("columns") or max(1, min(6, round(len(docs) ** 0.5 + 0.49)))
            size, gap = kwargs.get("size", 600), 80
            if kwargs.get("note"):
                ws["items"].append(note_item(0, -260, kwargs["note"]))
            kinds = self.kinds(docs) if docs else {}
            for n, d in enumerate(docs):   # a sound shows its waveform and spectrogram
                ws["items"].append(document_item((n % columns) * (size + gap), (n // columns) * (size + gap), size, size, d.get_full_url(),
                                                 sound_view="both" if kinds.get(d.id) == "audio" else None))
            workspace = {"name": title, "description": kwargs.get("description") or "", "authors": [], "thumbnail_url": None,
                         "workspaces": [ws], "current_workspace": 0, "documents": None}
        r = session.post(f"{self._arvest_prefix}/link-group-project/project", headers=self._auth_header, timeout=TIMEOUT,
                         json={"arvestVersion": 2, "title": title, "description": clip(kwargs.get("description") or "", "description"),
                               "thumbnailUrl": kwargs.get("thumbnail_url") or "", "ownerId": kwargs.get("owner_id", self.profile.id),
                               "userWorkspace": workspace, "metadata": kwargs.get("metadata") or {}})
        body = answer(r, f"make the project {title!r}")
        if body is None:
            return None
        project = Project(response_body=body if "project" in body else {"project": body}, debug=self.debug, arvest_instance=self)
        if isinstance(project.user_workspace, dict) and project.user_workspace.get("project_id") is None:
            project.user_workspace["project_id"] = project.id
            project.update_workspace(project.user_workspace)
        return project

    # ------------------------------------------------------------------ metadata formats

    def get_metadata_formats(self) -> list:
        """Your metadata formats (Dublin Core…)."""
        if self.profile is None:
            return None
        rows = answer(session.get(f"{self._arvest_prefix}/link-metadata-format-group/{self.profile.id}", headers=self._auth_header, timeout=TIMEOUT),
                      "read your metadata formats")
        return None if rows is None else [MetadataFormat(response_body=r, debug=self.debug, arvest_instance=self) for r in rows]

    def create_metadata_format(self, title, content) -> MetadataFormat:
        r = session.post(f"{self._arvest_prefix}/link-metadata-format-group", headers=self._auth_header, timeout=TIMEOUT,
                         json={"title": title, "metadata": content, "creatorId": self.profile.id})
        made = r.status_code == 201
        for fmt in self.get_metadata_formats() or []:
            if fmt.title == title:
                if not made:
                    print("This metadata format exists already.")
                return fmt
        fail(r, "make the metadata format")
        return None
