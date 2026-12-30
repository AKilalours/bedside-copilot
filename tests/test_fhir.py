"""FHIR client, SMART launch and reconciliation, against a small local server that behaves like a real one:
paging, a token check, a temporary failure."""

import base64
import hashlib
import http.client
import json
import threading
import time
import urllib.parse
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from bedside import smart
from bedside.fhir import Bundle, FhirClient, FhirError, read_stay
from bedside.hl7 import build_stay, parse
from bedside.reconcile import reconcile
from datagen.generate import render


@pytest.fixture(scope="module")
def dev():
    return [v for v in render().values() if v["split"] == "dev"]


def ids(bundle):
    enc = next(e["resource"] for e in bundle["entry"] if e["resource"]["resourceType"] == "Encounter")
    return enc["subject"]["reference"].split("/")[1], enc["id"]


@pytest.fixture
def server(dev):
    bundle = json.loads(dev[0]["files"]["fhir.json"])
    state = {"bundle": bundle, "fail": 1, "evil_next": False, "challenge": None, "requests": [], "pages": 0}

    class Handler(BaseHTTPRequestHandler):
        def reply(self, code, body, **headers):
            self.send_response(code)
            for k, v in headers.items():
                self.send_header(k.replace("_", "-"), v)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def do_POST(self):
            form = dict(urllib.parse.parse_qsl(self.rfile.read(int(self.headers["Content-Length"])).decode()))
            digest = hashlib.sha256(form["code_verifier"].encode()).digest()
            if base64.urlsafe_b64encode(digest).rstrip(b"=").decode() != state["challenge"]:
                return self.reply(400, {"error": "invalid_grant"})
            patient, enc = ids(state["bundle"])
            self.reply(200, {"access_token": "secret-token", "token_type": "Bearer", "expires_in": 60,
                             "scope": "patient/*.read", "patient": patient, "encounter": enc})

        def do_GET(self):
            url = urllib.parse.urlsplit(self.path)
            base = f"http://127.0.0.1:{self.server.server_port}"
            if url.path == "/.well-known/smart-configuration":
                return self.reply(200, {"authorization_endpoint": base + "/auth", "token_endpoint": base + "/token",
                                        "code_challenge_methods_supported": ["S256"]})
            state["requests"].append(self.path)
            if self.headers.get("Authorization") != "Bearer secret-token":
                return self.reply(401, {})
            if state["fail"]:
                state["fail"] -= 1
                return self.reply(503, {}, Retry_After="0")
            parts = url.path.strip("/").split("/")
            src = Bundle(state["bundle"])
            if len(parts) == 2:
                return self.reply(200, src.read(*parts))
            q = urllib.parse.parse_qsl(url.query)
            start = int(dict(q).get("_start", 0))
            rows = src.search(parts[0], [(k, v) for k, v in q if not k.startswith("_")])
            page = {"resourceType": "Bundle", "entry": [{"resource": r} for r in rows[start:start + 20]], "link": []}
            if start + 20 < len(rows):
                state["pages"] += 1
                keep = [(k, v) for k, v in q if k != "_start"] + [("_start", str(start + 20))]
                host = "https://elsewhere.example" if state["evil_next"] else base
                page["link"] = [{"relation": "next", "url": f"{host}{url.path}?{urllib.parse.urlencode(keep)}"}]
            self.reply(200, page)

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    state["url"] = f"http://127.0.0.1:{httpd.server_port}"
    yield state
    httpd.shutdown()
    httpd.server_close()


def test_server_and_bundle_give_the_same_stay(server):
    patient, enc = ids(server["bundle"])
    live = read_stay(FhirClient(server["url"], "secret-token"), patient, enc)
    assert live == read_stay(Bundle(server["bundle"]), patient, enc)
    assert server["pages"] >= 2 and len(live.results) > 20


def test_client_refuses_to_send_the_token_elsewhere(server):
    server["evil_next"] = True
    with pytest.raises(FhirError, match="different host"):
        read_stay(FhirClient(server["url"], "secret-token"), *ids(server["bundle"]))
    with pytest.raises(FhirError, match="https"):
        FhirClient("http://hospital.example/fhir")


def test_client_errors_are_clear(server):
    with pytest.raises(FhirError, match="401"):
        FhirClient(server["url"], "wrong").read("Patient", "x")
    client = FhirClient(server["url"], "secret-token", max_pages=1)
    with pytest.raises(FhirError, match="stopped instead of returning part"):
        client.search("Observation", [("patient", ids(server["bundle"])[0])])


def launch(server):
    go = smart.begin(server["url"], "app", "http://127.0.0.1:1/callback")
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(go.url()).query))
    server["challenge"] = q["code_challenge"]
    assert q["code_challenge_method"] == "S256" and q["aud"] == server["url"]
    return go, q["state"]


def test_smart_launch(server):
    go, state = launch(server)
    session = go.finish(f"/callback?code=abc&state={state}")
    assert (session.patient, session.encounter) == ids(server["bundle"])
    assert "secret-token" not in repr(session) and go.verifier not in repr(go)
    assert read_stay(FhirClient(session.iss, session.token), session.patient, session.encounter).results


def test_smart_launch_refuses_bad_answers(server):
    go, state = launch(server)
    for answer, message in ((f"?code=abc&state={state}x", "state does not match"),
                            ("?code=abc", "state does not match"),
                            (f"?error=access_denied&state={state}", "access_denied"), (f"?state={state}", "no auth")):
        with pytest.raises(smart.SmartError, match=message):
            go.finish("/callback" + answer)
    go.verifier = "someone else"
    with pytest.raises(smart.SmartError, match="400"):
        go.finish(f"/callback?code=abc&state={state}")


def test_reconcile_finds_exactly_the_planted_mismatches_in_dev(dev):
    for a in dev:
        h, f = both(a)
        want = sorted((m["kind"], m.get("code")) for m in json.loads(a["files"]["truth.json"])["mismatches"])
        assert sorted(((m.kind, m.code) for m in reconcile(h, f)), key=str) == sorted(want, key=str)


def both(a):
    b = json.loads(a["files"]["fhir.json"])
    msgs = [parse(a["files"][n]) for n in sorted(a["files"]) if n.startswith("hl7/")]
    return build_stay(msgs), read_stay(Bundle(b), *ids(b))


def test_reconcile_other_differences(dev):
    a = next(a for a in dev if not json.loads(a["files"]["truth.json"])["mismatches"])
    h, f = both(a)
    assert reconcile(h, f) == []
    g = deepcopy(f)
    g.patient.mrn, g.disposition, g.visit = "0", "snf", "V0"
    gone = g.diagnoses.pop()
    g.moves.pop(1)
    g.results[0].unit = "g/L"
    kinds = {m.kind: m for m in reconcile(h, g)}
    assert kinds.keys() == {"mrn_differs", "disposition_differs", "visit_differs", "diagnosis_missing_in_fhir",
                            "unit_missing_in_fhir", "lab_unit_differs"}
    assert kinds["diagnosis_missing_in_fhir"].code == gone.code


def test_reader_handles_shapes_real_servers_use(dev):
    b = json.loads(dev[0]["files"]["fhir.json"])
    patient, enc = ids(b)
    here = {"subject": {"reference": f"Patient/{patient}"}, "encounter": {"reference": f"Encounter/{enc}"}}
    code = {"coding": [{"code": "85354-9", "display": "Blood pressure"}]}
    t = next(e["resource"] for e in b["entry"] if e["resource"]["resourceType"] == "Encounter")["period"]["start"]

    def part(c, v):
        return {"code": {"coding": [{"code": c}]}, "valueQuantity": {"value": v, "code": "mm[Hg]"}}
    extra = [
        {"resourceType": "Observation", "id": "bp", "status": "final", "code": code, "effectiveDateTime": t, **here,
         "component": [part("8480-6", 120), part("8462-4", 70)]},
        {"resourceType": "Observation", "id": "wrong", "status": "entered-in-error", "code": code,
         "effectiveDateTime": t, "valueString": "x", **here},
        {"resourceType": "Observation", "id": "none", "status": "final", "code": code, "effectiveDateTime": t, **here},
        {"resourceType": "Medication", "id": "m1",
         "code": {"coding": [{"code": "313782", "display": "acetaminophen"}]}},
        {"resourceType": "MedicationRequest", "id": "mr", "status": "active", "authoredOn": t,
         "medicationReference": {"reference": "Medication/m1"}, **here},
        {"resourceType": "MedicationRequest", "id": "old", "status": "stopped", "authoredOn": "2001-01-01",
         "medicationReference": {"reference": "Medication/m1"}, "subject": here["subject"]},
    ]
    b["entry"] += [{"resource": r} for r in extra]
    s = read_stay(Bundle(b), patient, enc)
    assert [r.value for r in s.results if r.source == "Observation/bp"] == [120.0, 70.0]
    assert next(m for m in s.medications if m.source.endswith("/mr")).code == "313782"
    assert not any(m.source.endswith("/old") for m in s.medications)
    assert sum(x in w for w in s.warnings for x in ("/wrong", "/none", "no stop date")) == 3


def test_callback_page_ignores_other_requests_and_returns_the_answer():
    with HTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler) as s:
        port = s.server_port
    got = []
    t = threading.Thread(target=lambda: got.append(smart.wait_for_callback(port, timeout=10)))
    t.start()
    statuses = []
    for path in ("/favicon.ico", "/callback?code=abc&state=s"):
        for _ in range(50):
            try:
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                c.request("GET", path)
                statuses.append(c.getresponse().status)
                break
            except ConnectionRefusedError:
                time.sleep(0.05)
    t.join(10)
    assert statuses == [404, 200] and got == ["/callback?code=abc&state=s"]
