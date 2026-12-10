"""Choosing documents and folders, with widgets in a notebook or in words elsewhere."""

import html
import os
import re
import unicodedata

__all__ = ["pick_documents", "pick_folder", "DocumentPicker", "FolderPicker", "NothingChosen", "choose"]

KIND_NAMES = {"image": "Images", "video": "Videos", "audio": "Sounds", "text": "Texts", "pdf": "PDFs", "mixed": "Mixed", "other": "Other"}
KIND_ICONS = {"image": "🖼️", "video": "🎞️", "audio": "🔊", "text": "📝", "pdf": "📄", "mixed": "🗂️", "other": "📦"}


class NothingChosen(ValueError):
    """Nothing was chosen yet."""


def _fold(s):
    return "".join(c for c in unicodedata.normalize("NFD", str(s or "").lower()) if unicodedata.category(c) != "Mn")


def _widgets():
    """ipywidgets, when this runs in a notebook that can show them; else None."""
    if os.environ.get("ARVEST_PICK") is not None:
        return None
    try:
        from IPython import get_ipython
        shell = get_ipython()
        if shell is None or "Terminal" in type(shell).__name__:
            return None
        import ipywidgets
        return ipywidgets
    except ImportError:
        return None


def choose(items, label=lambda x: x.title, what="documents", answer=None, multiple=True):
    """
    In words: numbers the items and asks which ("1,3,5-8", "all", or words of their titles; one
    number when `multiple` is False). `answer`, or ARVEST_PICK, answers without asking.
    """
    items = list(items)
    if not items:
        print(f"No {what} found.")
        return []
    for n, it in enumerate(items, 1):
        print(f"{n:>4}  {label(it)}")
    if answer is None:
        answer = os.environ.get("ARVEST_PICK")
    if answer is None:
        answer = input(f"\nWhich {what}? " + ("(1,3,5-8 · all · or words of a title) " if multiple else "(its number, or words of its title) "))
    answer = str(answer).strip()
    if answer.lower() in ("", "all", "*"):
        picked = list(items)
    elif re.fullmatch(r"[\d,\s-]+", answer):
        chosen = set()
        for part in answer.split(","):
            a, _, b = part.strip().partition("-")
            if a:
                chosen.update(range(int(a), int(b or a) + 1))
        picked = [items[i - 1] for i in sorted(chosen) if 0 < i <= len(items)]
    else:
        words = _fold(answer).split()
        picked = [it for it in items if all(w in _fold(label(it)) for w in words)]
    if not multiple:
        picked = picked[:1]
    print(f"\n✔ {len(picked)} chosen")
    return picked


def _label(d):
    return f"{d.folder} · {d.title}" if d.folder else str(d.title)


class DocumentPicker:
    """
    A list of documents to choose from. `documents` is what is chosen (read it in a later cell:
    a notebook runs the next cell only when you run it). Shown in a notebook by displaying it.
    """

    page_size = 48

    def __init__(self, documents, multiple=True, kind=None, folder=None, what="documents", chosen=None, arvest=None):
        self.all = list(documents)
        self._arvest = arvest or next((d._arvest_instance for d in self.all if getattr(d, "_arvest_instance", None)), None)
        self.multiple = multiple
        self.what = what
        self._chosen = [d for d in (chosen or []) if d in self.all]
        self._kind = kind
        self._folder = folder or ""
        self._query = ""
        self._shown = self.page_size
        self._kinds = {}
        self._w = None

    # ---------------------------------------------------------------- what was chosen

    @property
    def documents(self):
        """The documents chosen. Raises NothingChosen (saying what to do) when there are none."""
        if not self._chosen:
            raise NothingChosen(f"No {self.what} chosen yet: choose some in the list above, then run this cell again.")
        return list(self._chosen)

    @property
    def document(self):
        """The one document chosen (the first, when several are)."""
        return self.documents[0]

    value = documents

    def __iter__(self):
        return iter(self._chosen)

    def __len__(self):
        return len(self._chosen)

    def __repr__(self):
        return f"<DocumentPicker {len(self._chosen)} of {len(self.all)} {self.what} chosen>"

    # ---------------------------------------------------------------- filtering

    def kind_of(self, d):
        if d.id not in self._kinds:
            try:
                self._kinds[d.id] = d.kind
            except Exception:
                self._kinds[d.id] = "other"
        return self._kinds[d.id]

    def visible(self):
        out = self.all
        if self._folder:
            out = [d for d in out if d.folder == self._folder or d.folder.startswith(self._folder + "/")]
        if self._query:
            words = _fold(self._query).split()
            out = [d for d in out if all(w in _fold(_label(d)) for w in words)]
        if self._kind:
            kinds = {self._kind} if isinstance(self._kind, str) else set(self._kind)
            out = [d for d in out if self.kind_of(d) in kinds]
        return out

    def folders(self):
        names = set()
        for d in self.all:
            parts = d.folder.split("/") if d.folder else []
            for i in range(1, len(parts) + 1):
                names.add("/".join(parts[:i]))
        return sorted(names)

    # ---------------------------------------------------------------- the widgets

    def widget(self):
        w = _widgets()
        if w is None:
            raise RuntimeError("ipywidgets is not available here.")
        if self._w is None:
            self._build(w)
        return self._w["box"]

    def _ipython_display_(self):
        from IPython.display import display
        try:
            display(self.widget())
        except RuntimeError:
            print(repr(self))

    def _build(self, w):
        counts = {f: sum(1 for d in self.all if d.folder == f or d.folder.startswith(f + "/")) for f in self.folders()}
        folder = w.Dropdown(options=[(f"All folders ({len(self.all)})", "")] + [(f"{'  ' * f.count('/')}{f.split('/')[-1]} ({counts[f]})", f) for f in self.folders()],
                            value=self._folder if self._folder in counts else "", description="Folder", layout=w.Layout(width="320px"))
        kinds = [("All", "")] + [(KIND_NAMES[k], k) for k in ("image", "video", "audio", "text", "pdf")]
        start = self._kind if isinstance(self._kind, str) and self._kind in KIND_NAMES else ""
        if self._kind and not isinstance(self._kind, str):   # several kinds asked for: a button of their own
            start = ",".join(self._kind)
            kinds.insert(1, (" & ".join(KIND_NAMES.get(k, k) for k in self._kind), start))
        kind = w.ToggleButtons(options=kinds, value=start, style={"button_width": "auto"},
                               tooltips=["All kinds"] + [f"Only {n.lower()}" for n, _ in kinds[1:]])
        query = w.Text(placeholder="Words of a title or folder", description="Find", continuous_update=True, layout=w.Layout(width="320px"))
        status = w.HTML()
        progress = w.IntProgress(min=0, max=1, layout=w.Layout(width="320px", display="none"), description="Reading")
        grid = w.GridBox(layout=w.Layout(grid_template_columns="repeat(auto-fill, minmax(150px, 1fr))", grid_gap="10px", margin="8px 0"))
        more = w.Button(description="Show more", layout=w.Layout(display="none"))
        all_btn = w.Button(description="Choose all shown", layout=w.Layout(display="flex" if self.multiple else "none"))
        none_btn = w.Button(description="Choose none")
        self._w = {"w": w, "folder": folder, "kind": kind, "query": query, "status": status, "grid": grid, "more": more,
                   "progress": progress, "boxes": {}}

        def on_folder(change):
            self._folder, self._shown = change["new"], self.page_size
            self._render()

        def on_kind(change):
            new = change["new"]
            self._kind, self._shown = (new.split(",") if "," in new else new or None), self.page_size
            self._read_kinds()
            self._render()

        def on_query(change):
            self._query, self._shown = change["new"], self.page_size
            self._render()

        def on_more(_):
            self._shown += self.page_size
            self._render()

        def on_all(_):
            for d in self.visible():
                if d not in self._chosen:
                    self._chosen.append(d)
            self._render()

        def on_none(_):
            self._chosen.clear()
            self._render()

        folder.observe(on_folder, "value")
        kind.observe(on_kind, "value")
        query.observe(on_query, "value")
        more.on_click(on_more)
        all_btn.on_click(on_all)
        none_btn.on_click(on_none)
        head = w.HTML(f"<b>Choose {'the ' + self.what if self.multiple else 'one of your ' + self.what}</b>, then run the next cell.")
        self._w["box"] = w.VBox([head, w.HBox([folder, query]), kind, progress, grid, more,
                                 w.HBox([all_btn, none_btn, status])])
        if self._kind:
            self._read_kinds()
        self._render()

    def _read_kinds(self):
        """Reads the kind of the documents not known yet (one manifest each), with a progress bar."""
        if not self._kind:
            return
        todo = [d for d in self.all if d.id not in self._kinds]
        if self._folder:
            todo = [d for d in todo if d.folder == self._folder or d.folder.startswith(self._folder + "/")]
        if not todo:
            return
        bar = self._w["progress"] if self._w else None
        if bar is not None:
            bar.max, bar.value, bar.layout.display = len(todo), 0, "flex"
        if self._arvest is not None and hasattr(self._arvest, "kinds"):   # several at a time, kept by the connection
            self._kinds.update(self._arvest.kinds(todo, progress=(lambda n, total: setattr(bar, "value", n)) if bar is not None else None))
        else:
            for d in todo:
                self.kind_of(d)
                if bar is not None:
                    bar.value += 1
        if bar is not None:
            bar.layout.display = "none"

    def _card(self, d):
        w = self._w["w"]
        if d.id in self._w["boxes"]:
            box, tick = self._w["boxes"][d.id]
            tick.value = d in self._chosen
            return box
        thumb = d.thumbnail_url
        icon = KIND_ICONS.get(self._kinds.get(d.id), "📄")
        pic = (f'<img src="{html.escape(thumb, quote=True)}" style="width:100%;height:110px;object-fit:cover;border-radius:4px;background:#eee" loading="lazy">'
               if thumb else f'<div style="height:110px;display:flex;align-items:center;justify-content:center;font-size:36px;background:#f2f0ec;border-radius:4px">{icon}</div>')
        text = (f'{pic}<div style="font-size:12px;line-height:1.3;margin-top:4px;overflow:hidden;max-height:3.9em" title="{html.escape(_label(d), quote=True)}">'
                f'{html.escape(str(d.title))}</div>'
                + (f'<div style="font-size:11px;color:#777;overflow:hidden;white-space:nowrap;text-overflow:ellipsis">{html.escape(d.folder)}</div>' if d.folder else ""))
        tick = w.Checkbox(value=d in self._chosen, description="Chosen" if self.multiple else "This one", indent=False)

        def on_tick(change, d=d):
            if change["new"] and d not in self._chosen:
                if not self.multiple:
                    self._chosen.clear()
                self._chosen.append(d)
            elif not change["new"] and d in self._chosen:
                self._chosen.remove(d)
            if not self.multiple and change["new"]:   # one only: the tick before goes
                for other_id, (_, other_tick) in self._w["boxes"].items():
                    if other_id != d.id and other_tick.value:
                        other_tick.value = False
            self._status()

        tick.observe(on_tick, "value")
        box = w.VBox([w.HTML(text), tick], layout=w.Layout(border="1px solid #ddd", padding="6px"))
        self._w["boxes"][d.id] = (box, tick)
        return box

    def _render(self):
        if not self._w:
            return
        visible = self.visible()
        self._w["grid"].children = [self._card(d) for d in visible[: self._shown]]
        self._w["more"].layout.display = "flex" if len(visible) > self._shown else "none"
        self._w["more"].description = f"Show more ({len(visible) - self._shown} left)"
        self._status(len(visible))

    def _status(self, n_visible=None):
        if not self._w:
            return
        n_visible = len(self.visible()) if n_visible is None else n_visible
        self._w["status"].value = (f"<span style='margin-left:12px'>{n_visible} shown · <b>{len(self._chosen)} chosen</b></span>")


def pick_documents(ar_or_documents, kind=None, folder=None, multiple=True, what="documents"):
    """
    Lets you choose documents: in a notebook, a list with thumbnails, a folder menu, kinds and a
    search (read `.documents` in the next cell); elsewhere, a question in words (the documents
    chosen are then known at once).

    - `ar_or_documents`: your Arvest connection (its documents are listed) or a list of documents.
    - `kind`: only this kind at first ("image", "video", "audio", "text", "pdf").
    - `folder`: only this folder at first. `multiple`: several (True) or one (False).
    """
    docs = ar_or_documents.get_documents() if hasattr(ar_or_documents, "get_documents") else list(ar_or_documents)
    picker = DocumentPicker(docs or [], multiple=multiple, kind=kind, folder=folder, what=what)
    if _widgets() is None:
        if kind:
            picker._read_kinds()
        shown = picker.visible()
        picker._chosen = choose(shown, label=_label, what=what, multiple=multiple)
    return picker


class FolderPicker:
    """A menu of your folders; `folder` is the one chosen ("" for all)."""

    def __init__(self, folders, value=""):
        self.folders = list(folders)
        self.folder = value
        self._widget = None

    def __repr__(self):
        return f"<FolderPicker {self.folder or '(all)'}>"

    def _ipython_display_(self):
        from IPython.display import display
        w = _widgets()
        if w is None:
            print(repr(self))
            return
        if self._widget is None:
            self._widget = w.Dropdown(options=[("All documents", "")] + [(f, f) for f in self.folders], value=self.folder, description="Folder")
            self._widget.observe(lambda c: setattr(self, "folder", c["new"]), "value")
        display(self._widget)


def pick_folder(ar):
    """Lets you choose one of your folders (read `.folder` in the next cell)."""
    names = set()
    for d in ar.get_documents() or []:
        parts = d.folder.split("/") if d.folder else []
        for i in range(1, len(parts) + 1):
            names.add("/".join(parts[:i]))
    picker = FolderPicker(sorted(names))
    if _widgets() is None:
        got = choose(picker.folders, label=str, what="folder", multiple=False)
        picker.folder = got[0] if got else ""
    return picker
