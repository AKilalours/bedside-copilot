"""Serves the screen and its API from one address. Everything except the sign-in page needs a session."""

import json
import re
from html import escape
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qs

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

from .store import SESSION_HOURS, Conflict, Store, digest

COOKIE = "bedside_session"
HEADERS = {
    "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin", "X-Frame-Options": "DENY",
    "Content-Security-Policy": "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                               "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                               "frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
}
SIGN_IN = """<!doctype html><html lang="en"><meta charset="utf-8"><title>Sign in, Bedside Copilot</title>
<meta name="viewport" content="width=device-width"><style>
:root {{ color-scheme: light dark; font: 16px/1.45 system-ui, sans-serif; }}
body {{ max-width: 340px; margin: 12vh auto; padding: 0 16px; }} h1 {{ font-size: 26px; }}
label {{ display: block; margin-top: 16px; }}
input {{ width: 100%; box-sizing: border-box; padding: 8px; font: inherit; }}
button {{ margin-top: 20px; padding: 8px 20px; font: inherit; }}</style>
<main><h1>Bedside Copilot</h1><p>Sample patients only. Your name is recorded with every decision you make.</p>
{message}<form method="post" action="/api/sign-in">
<label>Username <input name="username" autocomplete="username" required autofocus></label>
<label>Password <input name="password" type="password" autocomplete="current-password" required></label>
<button>Sign in</button></form></main></html>"""


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["accepted", "edited", "removed", "dismissed", "open"]
    text: str | None = Field(None, max_length=2000)
    shown: str  # the draft as the reviewer saw it
    version: int = Field(ge=0)


class Copied(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: Literal["discharge", "progress"]


class Drafts:
    """What was drafted for each patient, read from disk. The browser never supplies the original text."""

    def __init__(self, folder: Path):
        self.items: dict[str, dict[str, str]] = {}
        self.marks: dict[str, dict[str, str]] = {}
        for p in sorted(folder.glob("ADM-*.json")):
            a = json.loads(p.read_text())
            text, mark = {}, {}
            for s in a["notes"]["discharge"] + a["notes"]["progress"]:
                text[s["id"]], mark[s["id"]] = s["text"], digest(json.dumps([s["text"], s["sources"]]))
            for i, g in enumerate(a["gaps"]):
                text[f"gap-{i}"] = g["title"]
                mark[f"gap-{i}"] = digest(json.dumps([g["title"], g["question"], g["sources"]]))
            self.items[a["id"]], self.marks[a["id"]] = text, mark


def create_app(store: Store, site: Path, data: Path, port: int) -> FastAPI:
    app = FastAPI(openapi_url=None)
    drafts, site = Drafts(data), site.resolve()
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    @app.middleware("http")
    async def guard(request: Request, call_next):
        path, host = request.scope["path"], request.headers.get("host", "")  # path is already decoded
        if ".." in path.split("/"):  # must come first: the sign-in rule below trusts how the path starts
            return JSONResponse({"detail": "not found"}, 404)
        if host not in hosts:  # stops another website from reaching this server through its own name
            return JSONResponse({"detail": "unknown host"}, 400)
        if request.method not in ("GET", "HEAD") and request.headers.get("origin") != f"http://{host}":
            return JSONResponse({"detail": "request came from another site"}, 403)
        request.state.user = store.session(request.cookies.get(COOKIE, ""))
        shared = path.startswith("/_next/static/")  # code and fonts, no patient data
        if not request.state.user and path not in ("/sign-in", "/api/sign-in") and not shared:
            response = (JSONResponse({"detail": "sign in first"}, 401) if path.startswith("/api/")
                        else RedirectResponse("/sign-in", 303))
        else:
            response = await call_next(request)
        response.headers.update(HEADERS | {"Cache-Control": "max-age=3600" if shared else "no-store"})
        return response

    @app.get("/sign-in")
    def sign_in_page(failed: bool = False):
        message = f'<p role="alert"><strong>{escape("Sign-in failed. Check both fields and try again.")}</strong></p>'
        return HTMLResponse(SIGN_IN.format(message=message if failed else ""))

    @app.post("/api/sign-in")
    async def sign_in(request: Request):
        body = await request.body()
        if len(body) > 4096:
            raise HTTPException(413)
        form = {k: v[0] for k, v in parse_qs(body.decode("utf-8", "replace")).items()}
        token = store.sign_in(form.get("username", ""), form.get("password", ""))
        if not token:
            return RedirectResponse("/sign-in?failed=true", 303)
        response = RedirectResponse("/", 303)
        response.set_cookie(COOKIE, token, max_age=SESSION_HOURS * 3600, httponly=True, samesite="strict")
        return response

    @app.post("/api/sign-out")
    def sign_out(request: Request):
        store.sign_out(request.cookies[COOKIE], request.state.user)
        response = JSONResponse({})
        response.delete_cookie(COOKIE)
        return response

    @app.get("/api/me")
    def me(request: Request):
        return {"name": request.state.user["name"]}

    def known(admission: str) -> dict[str, str]:
        if admission not in drafts.items:
            raise HTTPException(404, "no such patient")
        return drafts.items[admission]

    @app.get("/api/admissions/{admission}/decisions")
    def read(admission: str):
        known(admission)
        return store.decisions(admission, drafts.marks[admission])

    @app.put("/api/admissions/{admission}/decisions/{item}")
    def write(admission: str, item: str, change: Change, request: Request):
        original = known(admission).get(item)
        if original is None:
            raise HTTPException(404, "no such sentence")
        if change.shown != original:  # the log must never hold a "before" the reviewer did not see
            raise HTTPException(412, "the page is out of date")
        text = (change.text or "").strip()
        allowed = ("dismissed", "open") if item.startswith("gap-") else ("accepted", "edited", "removed", "open")
        if change.status not in allowed or (change.status == "edited") != bool(text):
            raise HTTPException(422, "that decision does not fit this item")
        mark = drafts.marks[admission][item]
        try:
            return store.decide(request.state.user, admission, item, original, mark, change.status, text or None,
                                change.version)
        except Conflict:
            now = store.decisions(admission, {item: mark}).get(item)
            return JSONResponse({"detail": "changed by someone else", "current": now}, 409)

    @app.post("/api/admissions/{admission}/copied")
    def copied(admission: str, body: Copied, request: Request):
        known(admission)
        store.log("copied note", request.state.user, admission, body.note)
        return {}

    @app.get("/api/admissions/{admission}/history")
    def history(admission: str):
        known(admission)
        keep = ("seq", "at", "name", "action", "item", "before_text", "after_text")
        return [{k: r[k] for k in keep} for r in reversed(store.entries(admission))]

    @app.get("/{path:path}")
    def page(path: str, request: Request):
        file = (site / path).resolve()
        if not file.is_relative_to(site):
            raise HTTPException(404)
        if file.is_dir():
            if path and not path.endswith("/"):
                return RedirectResponse(f"/{path}/", 308)
            file = file / "index.html"
        if not file.is_file():
            missing = site / "404.html"
            return FileResponse(missing, 404) if missing.is_file() else HTMLResponse("Not found", 404)
        first = re.match(r"(ADM-\d+)(?:/|\.)", path)
        if first and first[1] in drafts.items:
            store.log_opened(request.state.user, first[1])
        return FileResponse(file)

    return app
