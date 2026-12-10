"""
Talking to Arvest: which servers, one HTTP session, and what to do with Arvest's answers.

Arvest is three addresses: its API (accounts, documents, projects), the server of the files
it keeps (manifests, uploaded images), and the page that shows a document alone (the viewer).
`SERVERS` names the usual sets: "live" (arvest.app) and "local" (a mirador-multi-user backend
run on this computer). The environment can set them too: ARVEST_SERVER (live | local), or each
address with ARVEST_API, ARVEST_RESOURCES and ARVEST_VIEWER.
"""

import os
import requests

__all__ = ["SERVERS", "servers", "session", "ArvestError", "answer", "fail", "TEXT_MAX", "clip"]

SERVERS = {
    "live": {
        "api": "https://api.arvest.app",
        "resource": "https://resource.arvest.app",
        "viewer": "https://workspace.arvest.app/playground",
    },
    "local": {
        "api": "http://localhost:3100",
        "resource": "http://localhost:9100",
        "viewer": "http://localhost:3000",
    },
}

#: Seconds before a request is given up (uploads get more).
TIMEOUT = 60
UPLOAD_TIMEOUT = 600

#: Arvest keeps titles and descriptions in columns of 255 characters: a longer one fails the
#: whole update (with a bare error 500), so they are cut first.
TEXT_MAX = 255

session = requests.Session()
session.headers["User-Agent"] = "arvestapi (+https://github.com/ARVEST-APP/arvest-api)"


def servers(server=None, **addresses):
    """
    The addresses to use: `server` ("live", "local" or None for the environment's choice, else
    live), then each address given (`api`, `resource`, `viewer`) or set in the environment.
    """
    name = server or os.environ.get("ARVEST_SERVER") or "live"
    if name not in SERVERS:
        raise ValueError(f"Unknown Arvest server {name!r}: choose one of {', '.join(SERVERS)}")
    out = dict(SERVERS[name])
    env = {"api": "ARVEST_API", "resource": "ARVEST_RESOURCES", "viewer": "ARVEST_VIEWER"}
    for key, var in env.items():
        value = addresses.get(key) or (None if server else os.environ.get(var))
        if value:
            out[key] = value
    return {k: v.rstrip("/") for k, v in out.items()}


class ArvestError(Exception):
    """Arvest refused a request: `status` is its HTTP status, `body` what it answered."""

    def __init__(self, message, status=0, body=None):
        super().__init__(message)
        self.status = status
        self.body = body


def _said(response):
    """What Arvest said, in a few words."""
    try:
        body = response.json()
        if isinstance(body, dict):
            return str(body.get("message") or body.get("error") or body)[:300]
        return str(body)[:300]
    except ValueError:
        return (response.text or "").strip()[:300]


def fail(response, what):
    """Says why a request failed (Arvest's status and message), and returns None."""
    status = getattr(response, "status_code", 0)
    hint = {
        401: " Your login has expired or was refused: connect again.",
        403: " This account may not do that.",
        404: " Arvest does not have it (any more).",
        413: " The file is too large for Arvest.",
    }.get(status, "")
    print(f"Unable to {what} (Arvest answered {status}: {_said(response)}).{hint}")
    return None


def answer(response, what, ok=(200, 201)):
    """The JSON Arvest answered when the status is one of `ok`; else says why and returns None."""
    if response.status_code not in ok:
        return fail(response, what)
    if not response.content:
        return {}
    try:
        return response.json()
    except ValueError:
        return {}


def clip(text, what="text"):
    """Cuts a title or description to what Arvest keeps, and says so."""
    if text is None:
        return None
    text = str(text)
    if len(text) > TEXT_MAX:
        print(f"Note: this {what} is longer than Arvest keeps ({TEXT_MAX} characters): it was cut.")
        return text[: TEXT_MAX - 1] + "…"
    return text
