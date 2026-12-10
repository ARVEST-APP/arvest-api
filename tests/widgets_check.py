"""Checks arvestapi.widgets without a browser or an Arvest: the widgets are built and driven in Python."""

import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ipywidgets
from arvestapi import Manifest
from arvestapi.widgets import picker as P
from arvestapi.widgets import pick_documents, NothingChosen, choose

results = []


def check(ok, what):
    results.append(ok)
    print(("PASS  " if ok else "FAIL  ") + what)


def doc(i, title, folder, kind):
    d = Manifest(response_body={"id": i, "title": title, "metadata": {"folder": folder} if folder else {}, "origin": "upload",
                                "hash": "h", "path": f"{i}.json", "thumbnailUrl": "https://example.org/t.webp" if i % 2 else None})
    return d, kind


pairs = [doc(1, "Café Müller, 1985", "Café Müller/Excerpts", "video"), doc(2, "Programme 1980", "Café Müller/Programmes", "image"),
         doc(3, "Plan Vasserot 12", "PictorIA/Plans cadastraux", "image"), doc(4, "Interview", "", "audio"),
         doc(5, "Café Müller, 2024", "Café Müller/Excerpts", "video")]
docs = [d for d, _ in pairs]

# -- the text fallback (no notebook): ARVEST_PICK answers --------------------------------------
os.environ["ARVEST_PICK"] = "1,3-4"
p = pick_documents(docs)
check([d.id for d in p.documents] == [1, 3, 4], "in words: '1,3-4' chooses those")
os.environ["ARVEST_PICK"] = "cafe muller"
check([d.id for d in pick_documents(docs).documents] == [1, 2, 5], "in words: words of a title, accents ignored")
os.environ["ARVEST_PICK"] = "2,5"
check([d.id for d in pick_documents(docs, multiple=False).documents] == [2], "in words, one: the first answer only")
del os.environ["ARVEST_PICK"]

# -- the widgets, driven -----------------------------------------------------------------------
P._widgets = lambda: ipywidgets
picker = P.DocumentPicker(docs)
picker._kinds = {d.id: k for d, k in pairs}
box = picker.widget()
w = picker._w
check(len(w["grid"].children) == 5, "all documents shown at first")
try:
    picker.documents
    check(False, "nothing chosen: says what to do")
except NothingChosen as e:
    check("choose some in the list above" in str(e), "nothing chosen: says what to do")
w["boxes"][1][1].value = True
w["boxes"][5][1].value = True
check([d.id for d in picker.documents] == [1, 5] and "2 chosen" in w["status"].value, "ticking chooses, and the count says so")
w["folder"].value = "Café Müller/Programmes"
check([c for c in w["grid"].children] == [w["boxes"][2][0]], "the folder menu shows one folder")
check(any(o[1] == "Café Müller" and "(3)" in o[0] for o in w["folder"].options), "folders are listed with their counts, parents included")
w["folder"].value = ""
w["kind"].value = "video"
check(len(w["grid"].children) == 2, "the kind buttons keep videos only")
w["kind"].value = ""
w["query"].value = "plan"
check(len(w["grid"].children) == 1, "the search keeps matching titles")
w["query"].value = ""
[b for b in w["box"].children[-1].children if getattr(b, "description", "") == "Choose none"][0].click()
check(len(picker) == 0 and not w["boxes"][1][1].value, "Choose none clears the choice and the ticks")
[b for b in w["box"].children[-1].children if getattr(b, "description", "") == "Choose all shown"][0].click()
check(len(picker) == 5, "Choose all shown")

one = P.DocumentPicker(docs, multiple=False)
one._kinds = picker._kinds
one.widget()
one._w["boxes"][2][1].value = True
one._w["boxes"][3][1].value = True
check([d.id for d in one.documents] == [3] and not one._w["boxes"][2][1].value, "choosing one: a new tick replaces the last")

two = P.DocumentPicker(docs, kind=["video", "audio"])
two._kinds = picker._kinds
two.widget()
check(two._w["kind"].value == "video,audio" and len(two._w["grid"].children) == 3, "two kinds asked: a button of their own, chosen")
two._w["kind"].value = ""
check(len(two._w["grid"].children) == 5, "… and All shows every document again")

many = P.DocumentPicker([doc(100 + i, f"Doc {i}", "", "image")[0] for i in range(60)])
many.widget()
check(len(many._w["grid"].children) == 48 and many._w["more"].layout.display == "flex", "a long list shows 48, then Show more")
many._w["more"].click()
check(len(many._w["grid"].children) == 60 and many._w["more"].layout.display == "none", "Show more shows the rest")
html_ = many._w["boxes"][100][0].children[0].value
check("<img" not in html_ and "📄" in html_, "no thumbnail: an icon instead")
esc = P.DocumentPicker([doc(9, "<b>x</b>", "", "image")[0]])
esc.widget()
card = esc._w["boxes"][9][0].children[0].value
check("&lt;b&gt;x&lt;/b&gt;" in card and "<b>x</b>" not in card, "titles are escaped")

print(f"\n{sum(results)} passed, {len(results) - sum(results)} failed")
sys.exit(0 if all(results) else 1)
