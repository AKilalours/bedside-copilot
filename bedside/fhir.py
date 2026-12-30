"""FHIR R4 client and reader for Patient, Encounter, Condition, Observation, MedicationRequest, Procedure.

`read_stay` works on anything with read() and search(): a live server (FhirClient) or a saved bundle (Bundle)."""

import json
import time as clock
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta

from .model import Diagnosis, Medication, Move, Patient, Procedure, Result, Stay


class FhirError(RuntimeError):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # a redirect could carry the access token to another host


_opener = urllib.request.build_opener(_NoRedirect)


def origin(url: str) -> tuple:
    u = urllib.parse.urlsplit(url)
    return u.scheme, u.hostname, u.port


class FhirClient:
    def __init__(self, base: str, token: str | None = None, timeout: float = 20, retries: int = 2,
                 max_pages: int = 50):
        self.base, self.token = base.rstrip("/"), token
        self.timeout, self.retries, self.max_pages = timeout, retries, max_pages
        host = urllib.parse.urlsplit(self.base)
        if host.scheme != "https" and host.hostname not in ("127.0.0.1", "localhost"):
            raise FhirError("FHIR server must use https")

    def get(self, url: str) -> dict:
        if origin(url) != origin(self.base):
            raise FhirError("server pointed to a different host, not followed")
        headers = {"Accept": "application/fhir+json", "User-Agent": "bedside-copilot"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        for attempt in range(self.retries + 1):
            try:
                with _opener.open(urllib.request.Request(url, headers=headers), timeout=self.timeout) as r:
                    return json.load(r)
            except urllib.error.HTTPError as e:
                if e.code in (429, 502, 503, 504) and attempt < self.retries:
                    clock.sleep(min(float(e.headers.get("Retry-After") or 2**attempt), 10))
                    continue
                raise FhirError(f"server answered {e.code}") from None
            except (urllib.error.URLError, TimeoutError) as e:
                if attempt == self.retries:
                    raise FhirError(f"server not reachable: {getattr(e, 'reason', e)}") from None
                clock.sleep(2**attempt)
            except json.JSONDecodeError:
                raise FhirError("server did not answer with JSON") from None
        raise FhirError("no answer")

    def read(self, kind: str, rid: str) -> dict:
        return self.get(f"{self.base}/{kind}/{urllib.parse.quote(rid, safe='')}")

    def search(self, kind: str, params: list[tuple[str, str]]) -> list[dict]:
        url, out = f"{self.base}/{kind}?{urllib.parse.urlencode([*params, ('_count', '200')])}", []
        for _ in range(self.max_pages):
            page = self.get(url)
            out += [e["resource"] for e in page.get("entry", []) if e.get("search", {}).get("mode") != "include"
                    and e.get("resource", {}).get("resourceType") == kind]
            url = next((x["url"] for x in page.get("link", []) if x.get("relation") == "next"), None)
            if not url:
                return out
        raise FhirError(f"more than {self.max_pages} pages of {kind}, stopped instead of returning part of them")


class Bundle:
    """A saved bundle with the same read() and search() as a server."""

    def __init__(self, bundle: dict):
        self.items = [e["resource"] for e in bundle["entry"]]

    def read(self, kind: str, rid: str) -> dict:
        for r in self.items:
            if r["resourceType"] == kind and r["id"] == rid:
                return r
        raise FhirError(f"{kind} not found")

    def search(self, kind: str, params: list[tuple[str, str]]) -> list[dict]:
        out = [r for r in self.items if r["resourceType"] == kind]
        for name, value in params:
            if name == "patient":
                out = [r for r in out if ref_id(r.get("subject")) == value]
            elif name == "encounter":
                out = [r for r in out if ref_id(r.get("encounter")) == value]
            elif name == "date":
                op, limit = value[:2], datetime.fromisoformat(value[2:])
                keep = (lambda t, x=limit: t >= x) if op == "ge" else (lambda t, x=limit: t <= x)
                out = [r for r in out if (t := when(r.get("effectiveDateTime"))) and keep(t)]
            else:
                raise FhirError(f"search by {name} not supported on a bundle")
        return out


def ref_id(ref: dict | None) -> str:
    return (ref or {}).get("reference", "").split("/")[-1].split(":")[-1]


def when(text: str | None) -> datetime | None:
    """FHIR dateTime with at least a day. A plain date gets midnight UTC."""
    if not text or len(text) < 10:
        return None
    t = datetime.fromisoformat(text)
    return t if t.tzinfo else datetime.fromisoformat(text + "T00:00:00+00:00")


def coding(concept: dict | None) -> tuple[str, str]:
    codes = (concept or {}).get("coding") or [{}]
    return codes[0].get("code", ""), codes[0].get("display") or (concept or {}).get("text", "")


def codes_of(items: list | dict | None) -> set[str]:
    items = [items] if isinstance(items, dict) else items or []
    return {c.get("code", "") for x in items for c in x.get("coding", [])}


def read_stay(source, patient_id: str, encounter_id: str, look_back_days: int = 365) -> Stay:
    stay = Stay("fhir")
    warn = stay.warnings.append
    p = source.read("Patient", patient_id)
    names = p.get("name") or [{}]
    name = next((n for n in names if n.get("use") == "official"), names[0])
    ids = p.get("identifier", [])
    mrn = next((i.get("value") for i in ids if "MR" in codes_of(i.get("type"))), None)
    stay.patient = Patient(mrn, name.get("family", ""), " ".join(name.get("given", [])), p.get("birthDate"),
                           p.get("gender", "unknown"), f"Patient/{p['id']}")
    if not mrn:
        warn("Patient: no medical record number")

    enc = source.read("Encounter", encounter_id)
    eref = f"Encounter/{enc['id']}"
    if ref_id(enc.get("subject")) != patient_id:
        raise FhirError("encounter belongs to another patient")
    stay.visit = next((i.get("value") for i in enc.get("identifier", [])), None)
    stay.attending = next((x["individual"].get("display", "") for x in enc.get("participant", [])
                           if "individual" in x), "")
    period = enc.get("period", {})
    stay.admit, stay.discharge = when(period.get("start")), when(period.get("end"))
    stay.admit_source = stay.discharge_source = eref
    dispo = enc.get("hospitalization", {}).get("dischargeDisposition")
    stay.disposition = coding(dispo)[0]
    if enc.get("reasonCode"):
        stay.reason = Diagnosis(*coding(enc["reasonCode"][0]), stay.admit, eref)
    for loc in enc.get("location", []):
        unit, _, bed = loc["location"].get("display", "").partition(", bed ")
        lp = loc.get("period", {})
        stay.moves.append(Move(unit, bed, when(lp.get("start")), eref, when(lp.get("end"))))
    ranks = {ref_id(d["condition"]): d.get("rank") for d in enc.get("diagnosis", [])}

    def usable(r: dict) -> bool:
        ref = f"{r['resourceType']}/{r['id']}"
        if r.get("status") in ("entered-in-error", "cancelled", "not-done", "draft") or \
                codes_of(r.get("verificationStatus")) & {"entered-in-error", "refuted"}:
            warn(f"{ref}: cancelled or entered in error, not used")
            return False
        return True

    for r in source.search("Condition", [("patient", patient_id)]):
        here = ref_id(r.get("encounter")) == encounter_id
        if not usable(r) or not (here or "active" in codes_of(r.get("clinicalStatus"))):
            continue
        time = when(r.get("recordedDate")) or when(r.get("onsetDateTime"))
        if not here and time and stay.discharge and time > stay.discharge:
            continue
        background = not here or "problem-list-item" in codes_of(r.get("category"))
        stay.diagnoses.append(Diagnosis(*coding(r.get("code")), time, f"Condition/{r['id']}",
                                        ranks.get(r["id"]) == 1, background))

    window = [("patient", patient_id)]
    if stay.admit:
        window.append(("date", "ge" + (stay.admit - timedelta(days=look_back_days)).isoformat()))
    if stay.discharge:
        window.append(("date", "le" + (stay.discharge + timedelta(days=1)).isoformat()))
    for r in source.search("Observation", window):
        if not usable(r):
            continue
        rows = read_observation(r)
        if not rows:
            warn(f"Observation/{r['id']}: no value, not used")
        (stay.results if ref_id(r.get("encounter")) == encounter_id else stay.prior_results).extend(rows)

    undated = 0
    for r in source.search("MedicationRequest", [("patient", patient_id)]):
        here = ref_id(r.get("encounter")) == encounter_id
        start = when(r.get("authoredOn"))
        if not here and (r.get("status") not in ("active", "stopped", "on-hold")
                         or (start and stay.discharge and start > stay.discharge)):
            continue
        if not usable(r):
            continue
        concept = r.get("medicationCodeableConcept")
        if not concept and "medicationReference" in r:
            concept = resolve_medication(source, r, warn)
        timing = (r.get("dosageInstruction") or [{}])[0].get("timing", {}).get("repeat", {})
        end = when(timing.get("boundsPeriod", {}).get("end"))
        if not here and end and stay.admit and end < stay.admit:
            continue  # stopped before this stay
        if not here and not end and r.get("status") == "stopped":
            undated += 1
            continue
        stay.medications.append(Medication(
            *coding(concept), start, f"MedicationRequest/{r['id']}", end, r.get("status", ""),
            not here or "community" in codes_of(r.get("category")), r.get("statusReason", {}).get("text", "")))

    if undated:
        warn(f"MedicationRequest: {undated} stopped home order(s) with no stop date, not used")

    for r in source.search("Procedure", [("patient", patient_id), ("encounter", encounter_id)]):
        if usable(r):
            code, name = coding(r.get("code"))
            t = when(r.get("performedDateTime") or r.get("performedPeriod", {}).get("start"))
            stay.procedures.append(Procedure(code, r["code"].get("text") or name, t, f"Procedure/{r['id']}"))
    for group in (stay.diagnoses, stay.medications, stay.procedures, stay.results):
        for x in group:
            if not x.code:
                warn(f"{x.source}: no code")
    return stay


def read_observation(r: dict) -> list[Result]:
    category = next(iter(codes_of(r.get("category")) or {""}))
    time = when(r.get("effectiveDateTime") or r.get("effectivePeriod", {}).get("start") or r.get("issued"))
    span = (r.get("referenceRange") or [{}])[0]
    out = []
    for part in [r, *r.get("component", [])]:  # blood pressure holds its two numbers in components
        value, unit, comparator = None, "", ""
        if "valueQuantity" in part:
            q = part["valueQuantity"]
            value, unit, comparator = q.get("value"), q.get("code") or q.get("unit", ""), q.get("comparator", "")
        elif "valueString" in part:
            value = part["valueString"]
        elif "valueCodeableConcept" in part:
            value = coding(part["valueCodeableConcept"])[1]
        if value is None:
            continue
        code, name = coding(part["code"])
        out.append(Result(code, name, float(value) if isinstance(value, int) else value, unit, time,
                          f"Observation/{r['id']}", category, comparator,
                          span.get("low", {}).get("value"), span.get("high", {}).get("value"),
                          next(iter(codes_of(r.get("interpretation"))), ""),
                          {"preliminary": "preliminary", "corrected": "corrected",
                           "amended": "corrected"}.get(r.get("status"), "final")))
    return out


def resolve_medication(source, r: dict, warn) -> dict | None:
    ref = r["medicationReference"].get("reference", "")
    if ref.startswith("#"):
        return next((c.get("code") for c in r.get("contained", []) if c.get("id") == ref[1:]), None)
    try:
        return source.read("Medication", ref_id(r["medicationReference"])).get("code")
    except FhirError:
        warn(f"MedicationRequest/{r['id']}: medicine could not be looked up")
        return None
