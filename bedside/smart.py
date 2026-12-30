"""SMART on FHIR standalone launch: authorization code with PKCE, as a public client.

The access token stays in memory. It is never written to disk, logged or printed."""

import base64
import hashlib
import json
import secrets
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer

from .fhir import _opener

SCOPES = ("launch/patient launch/encounter patient/Patient.read patient/Encounter.read patient/Condition.read "
          "patient/Observation.read patient/MedicationRequest.read patient/Procedure.read")


class SmartError(RuntimeError):
    pass


@dataclass
class Session:
    iss: str
    token: str = field(repr=False)
    scope: str
    expires_in: int
    patient: str | None
    encounter: str | None


@dataclass
class Launch:
    """One launch attempt. `state` ties the answer to this attempt; `verifier` proves we started it."""
    iss: str
    client_id: str
    redirect_uri: str
    authorize: str
    token_url: str
    state: str = field(default_factory=lambda: secrets.token_urlsafe(32), repr=False)
    verifier: str = field(default_factory=lambda: secrets.token_urlsafe(64), repr=False)

    def url(self, scope: str = SCOPES) -> str:
        digest = hashlib.sha256(self.verifier.encode()).digest()
        return self.authorize + "?" + urllib.parse.urlencode({
            "response_type": "code", "client_id": self.client_id, "redirect_uri": self.redirect_uri,
            "scope": scope, "state": self.state, "aud": self.iss,
            "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
            "code_challenge_method": "S256"})

    def finish(self, callback_url: str) -> Session:
        q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(callback_url).query).items()}
        if not secrets.compare_digest(q.get("state", ""), self.state):
            raise SmartError("state does not match: this answer does not belong to our launch")
        if "error" in q:
            raise SmartError(f"sign-in refused: {q['error']}")
        if "code" not in q:
            raise SmartError("no authorization code in the answer")
        t = _json(self.token_url, {"grant_type": "authorization_code", "code": q["code"],
                                   "redirect_uri": self.redirect_uri, "client_id": self.client_id,
                                   "code_verifier": self.verifier})
        if str(t.get("token_type", "")).lower() != "bearer" or not t.get("access_token"):
            raise SmartError("token answer has no bearer token")
        return Session(self.iss, t["access_token"], t.get("scope", ""), int(t.get("expires_in", 0)),
                       t.get("patient"), t.get("encounter"))


def _json(url: str, form: dict | None = None) -> dict:
    body = urllib.parse.urlencode(form).encode() if form else None
    req = urllib.request.Request(url, body, {"Accept": "application/json", "User-Agent": "bedside-copilot"})
    try:
        with _opener.open(req, timeout=20) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise SmartError(f"authorization server answered {e.code}") from None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
        raise SmartError(f"authorization server problem: {type(e).__name__}") from None


def begin(iss: str, client_id: str, redirect_uri: str) -> Launch:
    iss = iss.rstrip("/")
    cfg = _json(f"{iss}/.well-known/smart-configuration")
    if "S256" not in cfg.get("code_challenge_methods_supported", []):
        raise SmartError("server does not support PKCE with S256")
    for key in ("authorization_endpoint", "token_endpoint"):
        u = urllib.parse.urlsplit(cfg.get(key, ""))
        if u.scheme != "https" and u.hostname not in ("127.0.0.1", "localhost"):
            raise SmartError(f"{key} is missing or not https")
    return Launch(iss, client_id, redirect_uri, cfg["authorization_endpoint"], cfg["token_endpoint"])


def wait_for_callback(port: int, timeout: float = 300) -> str:
    """Wait on this computer only for the browser to come back from sign-in."""
    got: list[str] = []
    expired: list[bool] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if urllib.parse.urlsplit(self.path).path == "/callback":
                got.append(self.path)
            self.send_response(200 if got else 404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"Signed in to the public test sandbox. You can close this tab." if got else b"")

        def log_message(self, *args):
            pass  # the path holds the authorization code

    with HTTPServer(("127.0.0.1", port), Handler) as server:
        server.timeout = timeout
        server.handle_timeout = lambda: expired.append(True)
        while not got:
            server.handle_request()
            if expired:
                raise SmartError("no answer from the browser")
    return got[0]
