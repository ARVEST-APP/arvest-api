"""An Arvest project: one or more workspaces, each a canvas of documents, notes, links and annotations.

Projects saved by today's Arvest (`arvestVersion` 2) keep their content in `userWorkspace`:
`{name, description, workspaces: [{id, name, date, items, edges, annotations, groups, drawings…}],
current_workspace, documents}`. A document on a workspace is an item of type "iiif_manifest" with
its manifest's address (`manifest_url`). Older projects (Mirador workspaces) are read as before.
"""

import os
import time
import uuid
import urllib.parse
from typing import List

from .connection import session, answer, clip, TIMEOUT
from .utils import debug_print_response_body
from .user_workspace import Annotation

__all__ = ["Project", "new_workspace", "document_item", "note_item"]


def new_workspace(name="Main workspace", date=None):
    """An empty workspace, as the editor saves one."""
    return {"id": str(uuid.uuid4()), "name": name, "date": date or time.strftime("%Y-%m-%d"),
            "workspace_mode": "edit", "world_translate_x": 0, "world_translate_y": 0, "world_zoom": 1,
            "snap_to_grid": False, "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "items": [], "edges": [], "annotations": [], "groups": [], "drawings": []}


def document_item(x, y, w, h, manifest_url, controls=True, sound_view=None):
    """
    A document placed on a workspace (the editor fits it in its box when it opens), its player's
    controls shown (`controls=False`: folded). `sound_view`: how a sound shows ("waveform",
    "spectrogram" or "both"; None: as the document itself says).
    """
    item = {"uuid": str(uuid.uuid4()), "x": round(x), "y": round(y), "z": 0, "width": round(w), "height": round(h),
            "rotation": 0, "selected": False, "item_type": "iiif_manifest", "manifest_url": manifest_url,
            "current_canvas": 0, "embed_controller": bool(controls), "adapt_on_resize": True, "translate_on_init": False}
    if sound_view:
        item["sound_view"] = sound_view
    return item


def note_item(x, y, html, width=600, font_size=20):
    """A note (its text in HTML), sized to its text when the editor first shows it."""
    return {"uuid": str(uuid.uuid4()), "x": round(x), "y": round(y), "z": 10, "width": width, "height": 200,
            "rotation": 0, "selected": False, "item_type": "comment", "comment_content": html,
            "background_col": "rgb(255, 255, 255)", "font_size": font_size, "opacity": 1, "fit_content": True}


class Project:
    def __init__(self, **kwargs) -> None:
        """Represents an Arvest project."""
        self.debug = kwargs.get("debug", False)
        self.arvest_version = kwargs.get("arvest_version", None)
        self.id = kwargs.get("id", None)
        self.title = kwargs.get("title", None)
        self.owner_id = kwargs.get("owner_id", None)
        self.thumbnail_url = kwargs.get("thumbnail_url", None)
        self.description = kwargs.get("description", None)
        self.user_workspace = kwargs.get("user_workspace", None)
        self.metadata = kwargs.get("metadata", None)
        self.created_at = kwargs.get("created_at", None)
        self.snapshot_hash = kwargs.get("snapshot_hash", None)
        self.locked_by_user_id = kwargs.get("locked_by_user_id", None)
        self.locked_at = kwargs.get("locked_at", None)
        self.rights = kwargs.get("rights", None)
        self._arvest_instance = kwargs.get("arvest_instance", None)

        if "response_body" in kwargs:
            self._parse_response_body(kwargs.get("response_body"))

    def __repr__(self):
        return f"<Project {self.id} {self.title!r}>"

    def _parse_response_body(self, response_body: dict) -> None:
        debug_print_response_body(response_body, self)
        p = response_body.get("project", response_body)
        self.id = p.get("id")
        self.arvest_version = p.get("arvestVersion")
        self.title = p.get("title")
        self.description = p.get("description")
        self.thumbnail_url = p.get("thumbnailUrl")
        self.owner_id = p.get("ownerId")
        self.user_workspace = p.get("userWorkspace")
        self.metadata = p.get("metadata")
        self.created_at = p.get("created_at")
        self.snapshot_hash = p.get("snapShotHash")
        self.locked_by_user_id = p.get("lockedByUserId")
        self.locked_at = p.get("lockedAt")
        self.rights = response_body.get("rights", self.rights)

    def to_dict(self) -> dict:
        return {"project": {
            "arvestVersion": self.arvest_version, "id": self.id, "title": self.title, "description": self.description,
            "thumbnailUrl": self.thumbnail_url, "ownerId": self.owner_id, "userWorkspace": self.user_workspace,
            "metadata": self.metadata, "created_at": self.created_at, "snapShotHash": self.snapshot_hash,
            "lockedByUserId": self.locked_by_user_id, "lockedAt": self.locked_at}}

    # ------------------------------------------------------------------ reading

    @property
    def is_current(self) -> bool:
        """Saved by today's Arvest (its workspaces can be read here)."""
        return (self.arvest_version or 0) >= 2 and isinstance(self.user_workspace, dict) and "workspaces" in self.user_workspace

    def workspaces(self) -> list:
        """Its workspaces (dicts: id, name, date, items, edges, annotations…)."""
        if not self.is_current:
            return []
        return list(self.user_workspace.get("workspaces") or [])

    def documents(self, workspace=None) -> list:
        """The addresses of the documents on its workspaces (or one, by index or name), each once."""
        out = []
        for n, ws in enumerate(self.workspaces()):
            if workspace is not None and workspace not in (n, ws.get("name"), ws.get("id")):
                continue
            for item in ws.get("items") or []:
                url = item.get("manifest_url") if item.get("item_type") == "iiif_manifest" else None
                if url and url not in out:
                    out.append(url)
        return out

    def workspace_annotations(self, workspace=None) -> list:
        """The annotations kept by its workspaces (not those inside documents), as written."""
        out = []
        for n, ws in enumerate(self.workspaces()):
            if workspace is None or workspace in (n, ws.get("name"), ws.get("id")):
                out += [a for a in ws.get("annotations") or [] if isinstance(a, dict)]
        return out

    def view_url(self) -> str:
        """The project in Arvest's editor."""
        viewer = self._arvest_instance._servers["viewer"] if self._arvest_instance else "https://workspace.arvest.app/playground"
        return f"{viewer}/workspace-editor?project={self.id}"

    # ------------------------------------------------------------------ changing

    def _update(self, **fields) -> bool:
        payload = {"id": self.id, "arvestVersion": self.arvest_version or 2, **fields}
        r = session.patch(f"{self._arvest_instance._arvest_prefix}/link-group-project/updateProject",
                          headers=self._arvest_instance._auth_header, json={"project": payload}, timeout=TIMEOUT)
        return answer(r, f"update the project {self.title!r}") is not None

    def _update_distant_from_self(self) -> None:
        self._update(title=self.title, description=self.description, thumbnailUrl=self.thumbnail_url, userWorkspace=self.user_workspace)

    def update_title(self, new_title: str) -> None:
        self.title = clip(new_title, "title")[:100]
        if isinstance(self.user_workspace, dict) and "name" in self.user_workspace:
            self.user_workspace["name"] = self.title
        self._update(title=self.title, userWorkspace=self.user_workspace)

    def update_description(self, new_description: str) -> None:
        self.description = clip(new_description, "description")
        self._update(description=self.description)

    def update_thumbnail_url(self, new_thumbnail: str) -> None:
        self.thumbnail_url = new_thumbnail
        self._update(thumbnailUrl=new_thumbnail)

    def update_workspace(self, new_workspace) -> None:
        """Saves its content (`userWorkspace`)."""
        self.arvest_version = 2
        self.user_workspace = new_workspace
        self._update(userWorkspace=new_workspace)

    def remove(self) -> bool:
        r = session.delete(f"{self._arvest_instance._arvest_prefix}/link-group-project/delete/project/{self.id}",
                           headers=self._arvest_instance._auth_header, timeout=TIMEOUT)
        return answer(r, f"delete the project {self.title!r}") is not None

    def get_metadata(self):
        r = session.get(f"{self._arvest_instance._arvest_prefix}/metadata/project/{self.id}", headers=self._arvest_instance._auth_header, timeout=TIMEOUT)
        rows = answer(r, "read the project's metadata")
        if rows is None:
            return None
        if rows:
            return rows[0].get("metadata") or {}
        formats = self._arvest_instance.get_metadata_formats() or []
        return formats[0].to_setter_dict()["metadata"] if formats else {}

    def update_metadata(self, fields: dict = None, **kwargs):
        fmt = kwargs.get("metadata_format") or next(iter(self._arvest_instance.get_metadata_formats() or []), None)
        if fmt is None:
            print("You have no metadata format in Arvest.")
            return None
        setter = fmt.to_setter_dict(fields or {})
        setter["objectId"], setter["objectTypes"] = self.id, "project"
        r = session.post(f"{self._arvest_instance._arvest_prefix}/metadata", json=setter, headers=self._arvest_instance._auth_header, timeout=TIMEOUT)
        return answer(r, "update the project's metadata")

    # ------------------------------------------------------------------ older projects (Mirador)

    def get_annotations(self) -> List[Annotation]:
        """
        A project's annotations. Today's projects: those of its workspaces (as written). Older
        (Mirador) projects: those Arvest kept for each page of its documents.
        """
        if self.is_current:
            return self.workspace_annotations()
        ws = self.user_workspace or {}
        catalog = ws.get("catalog", []) if isinstance(ws, dict) else []
        manifests = ws.get("manifests", {}) if isinstance(ws, dict) else {}
        canvas_list = []
        for item in catalog:
            man = (manifests.get(item.get("manifestId")) or {}).get("json") or {}
            ctx = str(man.get("@context") or man.get("context") or "")
            if "presentation/2" in ctx:
                canvas_list += [c["@id"] for c in man.get("sequences", [{}])[0].get("canvases", [])]
            else:
                canvas_list += [c["id"] for c in man.get("items", [])]
        out = []
        for canvas_id in canvas_list:
            page = urllib.parse.quote(os.path.join(canvas_id, "annotationPage"), safe="")
            r = session.get(f"{self._arvest_instance._arvest_prefix}/annotation-page/{page}/{self.id}", headers=self._arvest_instance._auth_header, timeout=TIMEOUT)
            if r.status_code == 200 and r.json():
                out += [Annotation(response_body=i) for i in r.json()[0]["content"]["items"]]
        return out
