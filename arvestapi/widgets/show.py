"""Showing documents in a notebook: thumbnail, title, kind, and the address that opens them in Arvest."""

import html

__all__ = ["show"]


def _card(d):
    thumb = getattr(d, "thumbnail_url", None) or (d.get_thumbnail_url() if hasattr(d, "get_thumbnail_url") else None)
    url = d.view_url() if hasattr(d, "view_url") else None
    title = html.escape(str(getattr(d, "title", "") or ""))
    folder = html.escape(getattr(d, "folder", "") or "")
    pic = (f'<img src="{html.escape(thumb, quote=True)}" style="width:100%;height:120px;object-fit:cover;border-radius:4px;background:#eee">'
           if thumb else '<div style="height:120px;background:#f2f0ec;border-radius:4px"></div>')
    link = f'<a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener">Open in Arvest ↗</a>' if url else ""
    return (f'<div style="width:180px;border:1px solid #ddd;border-radius:6px;padding:6px;font-size:12px;line-height:1.35">{pic}'
            f'<div style="margin-top:4px"><b>{title}</b></div>'
            + (f'<div style="color:#777">{folder}</div>' if folder else "") + f"<div>{link}</div></div>")


def show(items, limit=24):
    """Shows one document (or project) or a list: in a notebook as cards, elsewhere as lines."""
    items = list(items) if isinstance(items, (list, tuple, set)) or hasattr(items, "__iter__") and not hasattr(items, "view_url") else [items]
    try:
        from IPython import get_ipython
        from IPython.display import HTML, display
        if get_ipython() is None or "Terminal" in type(get_ipython()).__name__:
            raise ImportError
    except ImportError:
        for d in items[:limit]:
            print(f" · {getattr(d, 'title', d)}  →  {d.view_url() if hasattr(d, 'view_url') else ''}")
        if len(items) > limit:
            print(f"   … and {len(items) - limit} more")
        return
    more = f"<div style='align-self:center;color:#777'>… and {len(items) - limit} more</div>" if len(items) > limit else ""
    display(HTML('<div style="display:flex;flex-wrap:wrap;gap:10px">' + "".join(_card(d) for d in items[:limit]) + more + "</div>"))
