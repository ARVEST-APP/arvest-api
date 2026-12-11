"""
Checks arvestapi against a local Arvest (mirador-multi-user run on this computer, API on
localhost:3100, files on localhost:9100) and a mock PeerTube (mock_peertube.py). Nothing else is
reached: every request is checked first, and one to another host stops the run.

    python tests/run.py            # needs the local Arvest up, and a test account:
                                   # ARVEST_TEST_ACCOUNT=<file with mail=… and password=… lines>
                                   # (default ~/.config/arvest-local/test-account)

Everything made is deleted at the end.
"""

import os
import sys
import json
import shutil
import tempfile
import traceback
from urllib.parse import urlparse, urlunparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import requests

# ---- nothing leaves this computer ----------------------------------------------------------
_send = requests.Session.request
ALLOWED = {"localhost", "127.0.0.1"}
REWRITE = {"host.lima.internal": "127.0.0.1"}   # the mock PeerTube, as the backend's container names it
blocked = []


def guarded(self, method, url, *a, **k):
    u = urlparse(url)
    host = u.hostname or ""
    if host in REWRITE:
        url = urlunparse(u._replace(netloc=u.netloc.replace(host, REWRITE[host])))
    elif host not in ALLOWED:
        blocked.append(url)
        raise RuntimeError(f"BLOCKED: a request to {host}")
    return _send(self, method, url, *a, **k)


requests.Session.request = guarded

import arvestapi
from arvestapi import iiif, sources
from mock_peertube import make_server

results = []


def check(ok, what, detail=""):
    results.append((bool(ok), what))
    print(("PASS  " if ok else "FAIL  ") + what + (f"  ({detail})" if detail and not ok else ""))
    return ok


def account():
    path = os.environ.get("ARVEST_TEST_ACCOUNT") or os.path.expanduser("~/.config/arvest-local/test-account")
    kv = dict(line.split("=", 1) for line in open(path).read().split() if "=" in line)
    return kv["mail"], kv["password"]


def main():
    tmp = tempfile.mkdtemp(prefix="arvestapi-check-")
    made_docs, made_media, made_projects = [], [], []
    pt = make_server()
    try:
        mail, password = account()
        check(arvestapi.Arvest(mail, "wrong password " * 2, server="local").profile is None, "a wrong password is refused, said plainly")
        ar = arvestapi.Arvest(mail, password, server="local")
        if not check(ar.connected, "connects to the local Arvest"):
            return
        check(ar._servers["resource"] == "http://localhost:9100" and ar._servers["viewer"] == "http://localhost:3000", "server='local' sets every address")
        before = {d.id for d in ar.get_documents()}

        # -- an image file, as Arvest's upload makes it ----------------------------------
        import cv2
        import numpy as np
        img = os.path.join(tmp, "Clé de sol.jpg")
        cv2.imwrite(img, np.full((300, 400, 3), (30, 120, 200), np.uint8))
        doc = ar.add_document(img, title="Clé de sol, 1904", folder="Checks/Images", data={"year": 1904}, mark={"made_by": "checks"})
        if doc:
            made_docs.append(doc)
        if check(doc is not None, "add_document: an image file becomes a document"):
            check(doc.kind == "image", "its kind is image", doc.kind)
            check(doc.folder == "Checks/Images" and doc.data.get("year") == 1904, "it is in its folder, with its data")
            listed = {d.id: d for d in ar.get_documents(folder="Checks")}
            check(doc.id in listed and listed[doc.id].folder == "Checks/Images", "get_documents(folder=) finds it again, from Arvest's list")
            check(doc.get_content() is not None, "an accented title's manifest can be read (its file name escaped)", doc.get_full_url())
            check(doc.view_url().startswith("http://localhost:3000/view/"), "view_url: the page that shows it alone", doc.view_url())
            path = doc.download_media(folder=tmp)
            check(cv2.imread(path) is not None, "download_media: its image file")
            marked = ar.marked("made_by", "checks")
            check([d.id for d in marked["documents"]] == [doc.id] and len(marked["media"]) == 1 and marked["media"][0].get_full_url() == doc.media_url(),
                  "mark: the document and its media are found again from the lists")
            made_media += marked["media"]

        # -- a result image, with its annotations at once ---------------------------------------
        res = ar.add_document(img, title="Map", folder="Checks/Results", mark={"made_by": "checks"},
                              annotations=[iiif.annotation("Box", canvas=0, xywh=(10, 20, 30, 40), kind="link", link="https://example.org/m.json")])
        if res:
            made_docs.append(res)
        if check(res is not None, "add_document(annotations=): a result image with its annotations"):
            page = res.get_content(refresh=True)["items"][0]
            check((page.get("width"), page.get("height")) == (400, 300), "its page has the image's size (the boxes fall right)", f"{page.get('width')}x{page.get('height')}")
            check(len(res.annotations()) == 1 and res.annotations()[0]["target"]["source"] == page["id"], "its annotation is on its page")
            made_media += [m for m in ar.marked("made_by", "checks")["media"] if m.id not in {x.id for x in made_media}]

        # -- a PeerTube video, as Arvest makes it when a video is uploaded -------------------
        watch = f"{pt.origin}/w/vid480"
        vdoc = ar.add_document(watch, title="Répétition", folder="Checks/Videos")
        if vdoc:
            made_docs.append(vdoc)
        if check(vdoc is not None, "add_document: a PeerTube video becomes a document"):
            check(vdoc.kind == "video", "its kind is video", vdoc.kind)
            check(vdoc.media_url() == watch, "its page shows the PeerTube page, as for Arvest's uploads", vdoc.media_url())
            check(sources.platform(vdoc.media_url()) == "peertube", "the address is recognised as PeerTube")
            check(vdoc.file_url().endswith("/download/v-480.mp4"), "file_url: the 480p file behind the page", vdoc.file_url())
            check(vdoc.file_url(max_height=300).endswith("v-240.mp4"), "max_height picks a smaller file")
            path = vdoc.download_media(folder=tmp)
            cap = cv2.VideoCapture(path)
            check(cap.isOpened() and int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) == 40, "download_media: a video file, not the PeerTube page", path)
            cap.release()
            videos = ar.get_documents(kind="video")
            check(any(d.id == vdoc.id for d in videos), "get_documents(kind='video') finds it")
            made_media += [m for m in ar.get_medias() if m.get_full_url() == watch]
            m = made_media[-1] if made_media else None
            check(m is not None and m.is_video and m.platform == "peertube", "its media is a video on PeerTube")
            vcopy = vdoc.copy(title="Répétition (copy)", folder="Checks/Videos")
            if vcopy:
                made_docs.append(vcopy)
            check(vcopy is not None and vcopy.kind == "video" and vcopy.get_thumbnail_url() == vdoc.get_thumbnail_url(),
                  "copy() of a document Arvest made (its thumbnail is one object, not a list)")

        # -- a manifest with "annotations": null and "items": null (as Arvest may write them) --------
        nul = iiif.new_manifest("Nulls", watch, {"type": "Video", "format": "video/mp4", "width": 640, "height": 480, "duration": 4})
        iiif.pages(nul)[0]["annotations"] = None
        iiif.add_annotations(nul, [iiif.annotation("x", canvas=0, t=1)])
        page = iiif.pages(nul)[0]
        check(len(iiif.annotations_of(nul)) == 1 and page["annotations"][0]["items"][0]["target"]["source"] == page["id"],
              "add_annotations on a page whose annotations are null")
        iiif.pages(nul)[0]["annotations"] = [{"id": "p", "type": "AnnotationPage", "items": None}]
        iiif.add_annotations(nul, [iiif.annotation("y", canvas=0, t=2)])
        check(len(iiif.annotations_of(nul)) == 1, "… and on an annotation page whose items are null")

        # -- what cannot be downloaded says why --------------------------------------------
        for url, words, what in [
            (f"{pt.origin}/w/private1", "private", "a private PeerTube video"),
            (f"{pt.origin}/w/busy1", "preparing", "a video PeerTube is still preparing"),
            (f"{pt.origin}/w/gone1", "does not have", "a deleted PeerTube video"),
            ("https://www.youtube.com/watch?v=abc", "YouTube", "a YouTube video"),
        ]:
            try:
                sources.download(url, folder=tmp)
                check(False, f"{what} is refused")
            except sources.NotDownloadable as e:
                check(words in str(e), f"{what}: refused, saying why", str(e))
        a_ = sources.download(f"{pt.origin}/one/default.jpg", folder=tmp)
        b_ = sources.download(f"{pt.origin}/two/default.jpg", folder=tmp)
        check(a_ != b_ and os.path.exists(a_) and os.path.exists(b_), "two addresses ending alike (IIIF default.jpg) are two files")
        for bad, what in [("http://127.0.0.1:1/x.jpg", "an unreachable address"), ("not an address", "something that is not an address")]:
            try:
                sources.download(bad, folder=tmp)
                check(False, f"{what}: NotDownloadable")
            except sources.NotDownloadable:
                check(True, f"{what}: NotDownloadable (a loop can skip it)")
        sound = sources.peertube_file(f"{pt.origin}/w/sound1")
        check(sound["audio_only"] and sound["name"].endswith("-audio.m4a"), "a sound on PeerTube: its audio file")
        try:
            sources.download("https://www.siv.archives-nationales.culture.gouv.fr/siv/x.jpg", folder=tmp)
            check(False, "a site that asks robots not to download is refused")
        except sources.NotDownloadable:
            check(True, "a site that asks robots not to download is refused, before any request")

        # -- a manifest made here: uploaded, annotated as Arvest annotates ----------------------
        man = iiif.new_manifest("Shots of Répétition", watch, {"type": "Video", "format": "video/mp4", "width": 640, "height": 480, "duration": 4})
        iiif.add_annotations(man, [
            iiif.annotation("<p>Shot 1</p>", canvas="x", t=(0, 1.5), kind="machine", machine="TransNet", confidence=0.91, tags=["shot"]),
            iiif.annotation("Opens the image", canvas="x", xywh=(10, 20, 100, 80), kind="link", link=doc.get_full_url() if doc else "https://example.org/m.json"),
        ])
        up = ar.upload_document(man, title="Shots of Répétition", folder="Checks/Results", data={"shots": 1})
        if up:
            made_docs.append(up)
        if check(up is not None, "upload_document: a manifest made here becomes a document"):
            content = up.get_content(refresh=True)
            check(content["id"] == up.get_full_url(), "it has its own address", content["id"])
            anns = up.annotations()
            check(len(anns) == 2 and all(a["target"]["source"] == content["items"][0]["id"] for a in anns), "its annotations target its page, at its new address")
            check(anns[0]["arvest:status"] == "proposed" and anns[0]["creator"]["type"] == "Software", "a program's annotation is a result to check")
            check(anns[1]["body"][-1] == {"type": "SpecificResource", "purpose": "linking", "source": anns[1]["body"][-1]["source"]}, "a link is written as Arvest reads it")
            check(up.folder == "Checks/Results" and up.data == {"shots": 1}, "folder and data set on upload")
            up.add_annotations([iiif.annotation("Later note", canvas="x", t=2)])
            check(len(ar.get_manifest(up.id).annotations()) == 3, "add_annotations: saved into the document")
            long = "A" * 300
            check(up.update(title=long) and len(ar.get_manifest(up.id).title) == 255, "a title longer than Arvest keeps is cut, not refused")
            check(up.set_data({"shots": 2, "kind": "test"}) and ar.get_manifest(up.id).data == {"shots": 2, "kind": "test"}, "set_data merges data values")
            check(up.set_folder("") and ar.get_manifest(up.id).folder == "", "set_folder('') takes it out of its folder")
            cp = up.copy(title="Shots (copy)", folder="Checks")
            if cp:
                made_docs.append(cp)
            check(cp is not None and len(cp.annotations()) == 3 and cp.get_content()["id"] == cp.get_full_url(), "copy(): a document of your own, with its annotations")

        # -- a library's manifest, linked --------------------------------------------------------
        lib = ar.link_document(f"{pt.origin}/iiif/ms1.json", folder="Checks/Library", data={"pages": 1})
        if lib:
            made_docs.append(lib)
        if check(lib is not None, "link_document: a library's manifest becomes a document"):
            check(lib.title == "Library manuscript ms1", "its title is the manifest's own", lib.title)
            check(lib.folder == "Checks/Library" and lib.data == {"pages": 1}, "in its folder, with its data")
            check(not lib.editable and lib.update_content(lib.get_content()) is None, "a linked document is not changed (it stays the library's)")
            check(lib.set_data({"pages": 2}) and ar.get_manifest(lib.id).data == {"pages": 2}, "but its data can be (Arvest keeps them)")

        # -- the old names still work --------------------------------------------------------
        legacy = ar.add_manifest(path=os.path.join(tmp, "legacy.json")) if False else None
        path = os.path.join(tmp, "legacy.json")
        json.dump(iiif.new_manifest("Legacy", "https://example.org/a.jpg", {"type": "Image", "format": "image/jpeg", "width": 10, "height": 10}), open(path, "w"))
        legacy = ar.add_manifest(path=path)
        if legacy:
            made_docs.append(legacy)
        check(legacy is not None and legacy.get_content()["id"] == legacy.get_full_url(), "add_manifest(path=<file>) (old name) uploads and gives the address")
        check(ar.get_latest_manifest().id == max(d.id for d in ar.get_manifests()), "get_latest_manifest")
        if legacy:
            legacy.update_title("Legacy renamed")
            legacy.update_description("Its description")
            again = ar.get_manifest(legacy.id)
            check(again.title == "Legacy renamed" and again.description == "Its description", "update_title / update_description (old names)")
            check(legacy.get_preview_url() == legacy.view_url(), "get_preview_url gives the new view page")

        # -- a project with the documents, as the editor saves them ----------------------------
        docs = [d for d in made_docs if d is not None][:3]
        if docs:
            ar._kinds[docs[0].id] = "audio"   # as kinds() would say of a sound document
        project = ar.create_project(title="Checks project", documents=docs, note="<h2>Made by the checks</h2>", metadata={"made_by": "checks"})
        if project:
            made_projects.append(project)
        if check(project is not None and project.id is not None, "create_project(documents=…) makes a project"):
            again = ar.get_project(project.id)
            check(again.is_current and again.documents() == [d.get_full_url() for d in docs], "it holds the documents, in today's format")
            check(again.user_workspace.get("project_id") == project.id, "its content knows its id (as the editor saves it)")
            placed = [i for i in again.workspaces()[0]["items"] if i["item_type"] == "iiif_manifest"]
            check(all(i["embed_controller"] for i in placed), "its documents show their player's controls")
            check(placed[0].get("sound_view") == "both" and all("sound_view" not in i for i in placed[1:]), "a sound shows its waveform and spectrogram, nothing else does")
            check([p.id for p in ar.marked("made_by", "checks")["projects"]] == [project.id], "a marked project is found again (marked())")
            again.update_title("Checks project, renamed")
            check(ar.get_project(project.id).title == "Checks project, renamed", "update_title on a project")

        new = {d.id for d in ar.get_documents()} - before
        check(new == {d.id for d in made_docs if d}, "only what the checks made was added", f"{sorted(new)} vs {sorted(d.id for d in made_docs if d)}")
    except Exception:
        traceback.print_exc()
        check(False, "the checks ran to the end")
    finally:
        for p in made_projects:
            p.remove()
        for d in made_docs:
            if d:
                d.remove()
        for m in made_media:
            m.remove()
        pt.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    check(not blocked, "no request left this computer", ", ".join(blocked))
    failed = [w for ok, w in results if not ok]
    print(f"\n{len(results) - len(failed)} passed, {len(failed)} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
