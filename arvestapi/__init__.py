"""
# arvestapi

A Python package for Arvest (https://arvest.app): your account, documents, media and projects.

    import arvestapi
    ar = arvestapi.Arvest("my_arvest@email.com", "my password")
    for doc in ar.get_documents(folder="PictorIA"):
        print(doc.title, doc.kind, doc.view_url())

- `arvestapi.sources`: the file behind a document's media (a PeerTube video's file), downloads.
- `arvestapi.iiif`: manifests as dicts, and annotations written as Arvest writes them.
- `arvestapi.widgets`: small interfaces for notebooks (choose documents, show them); needs ipywidgets.
- `arvestapi.peertube`: a PeerTube account (upload videos with its login).
"""

__version__ = "0.2.4"

from .arvest import Arvest
from .media import Media
from .manifest import Manifest
from .project import Project
from .user_workspace import UserWorkspace
from .utils import manifest_parser
from .connection import ArvestError, SERVERS
from .sources import NotDownloadable
from . import iiif, sources
