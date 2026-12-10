# arvest-api

`arvestapi`: a Python package for [Arvest](https://arvest.app). Your account, documents, media
and projects; the files behind documents (a video uploaded to Arvest is on PeerTube: you get its
file, not its page); annotations written as Arvest writes them; and small interfaces for
notebooks (`arvestapi.widgets`). The [examples](examples/) show more.

```bash
pip install "arvestapi[widgets] @ git+https://github.com/ARVEST-APP/arvest-api.git"
```

## Connecting

```python
import arvestapi

ar = arvestapi.Arvest("my_arvest@email.com", "my password")
print(ar.profile.name)
```

`server="local"` (or `ARVEST_SERVER=local`) uses an Arvest run on this computer (API on
localhost:3100, files on localhost:9100, the playground on localhost:3000).

## Documents

A document is a IIIF manifest. Arvest's Documents page lists documents; the media they are
made from are not shown there.

```python
docs = ar.get_documents(folder="PictorIA")          # a folder and its subfolders
videos = ar.get_documents(kind="video")             # reads each manifest to know its kind
for d in docs:
    print(d.title, d.folder, d.data, d.view_url())  # data: the Data tab's values

doc = ar.add_document("photo.jpg", folder="Workshop", data={"year": 1936})   # a file or an address
doc = ar.link_document("https://iiif.example.org/manifest.json")             # a library's manifest
doc = ar.upload_document(manifest_dict, title="My manifest")                  # a manifest you made

doc.set_folder("Workshop/Day 1")
doc.set_data({"year": 1936, "place": "Iowa"})
doc.update(title="…", description="…")              # cut to Arvest's 255 characters if longer
```

## Media files (PeerTube included)

```python
doc.painted()            # what its first page shows: id, type, format, size, duration
doc.media_url()          # for an uploaded video: its PeerTube page
doc.file_url()           # the file behind it (an unlisted video needs no login)
path = doc.download_media(folder="_downloads", max_height=720)
```

A YouTube video cannot be downloaded (YouTube's terms); a private PeerTube video needs a PeerTube
token (`arvestapi.peertube`); a video PeerTube is still preparing says so. Each raises
`arvestapi.NotDownloadable` with the reason.

## Annotations

```python
from arvestapi import iiif

doc.add_annotations([
    iiif.annotation("Shot 1", canvas=0, t=(0, 4.2), kind="machine", machine="TransNet", confidence=0.9),
    iiif.annotation("The cast", canvas=0, xywh=(200, 620, 560, 400), tags=["cast"]),
    iiif.annotation("See the programme", canvas=0, xywh=(10, 10, 80, 80), kind="link", link=other.get_full_url()),
])
```

A program's results (`machine=`) show in Arvest as results to check. A linked document cannot
be changed: `doc.copy()` makes your own.

## Projects

```python
project = ar.create_project(title="Two productions", documents=[a, b], note="<h2>Café Müller</h2>")
print(project.view_url(), project.documents())
```

## Notebooks

```python
from arvestapi.widgets import pick_documents, show

picker = pick_documents(ar, kind="video")   # a list with thumbnails, folders, kinds, a search
# next cell:
docs = picker.documents
show(docs)
```

Outside a notebook (or without ipywidgets) the same calls ask in words; `ARVEST_PICK="1,3"`
answers for an unattended run.

## Checks

`python tests/run.py` runs against a local Arvest and a mock PeerTube, nothing else (every
request is checked); `python tests/widgets_check.py` drives the widgets without a browser.
