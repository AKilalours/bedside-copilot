"""Standalone SMART launch against the SMART Health IT public test sandbox. Sample patients only, no account.

  python -m bedside.sandbox          opens the browser: pick any login and patient
  python -m bedside.sandbox --auto   no browser: the sandbox is told to pre-approve one sample patient,
                                     and the summary is saved to results/sandbox_launch.json"""

import argparse
import base64
import json
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from .fhir import FhirClient, _opener, read_stay
from .smart import SmartError, begin, wait_for_callback

HOST = "https://launch.smarthealthit.org"
LABEL = "SMART Health IT public test sandbox"
PORT = 8765
PATIENT = "6bb3d38f-ae2e-40cf-a31e-baaea0b8bcc1"  # sample patient with a hospital stay
ENCOUNTER = "eb052e33-12d5-4b7c-8d46-aa1637b7813d"
OUT = Path("results/sandbox_launch.json")


def sandbox_iss(auto: bool) -> str:
    """The sandbox reads its settings from the URL. Order fixed by its source code (codec.ts)."""
    skip = 1 if auto else 0
    settings = [3, PATIENT if auto else "", "", ENCOUNTER if auto else "MANUAL", skip, skip, 0,
                "", "", "", "", "", "", "", 0, 2, ""]  # 3 patient standalone, 0 public client, 2 PKCE required
    raw = json.dumps(settings, separators=(",", ":")).encode()
    return f"{HOST}/v/r4/sim/{base64.urlsafe_b64encode(raw).rstrip(b'=').decode()}/fhir"


def follow(url: str, redirect_uri: str) -> str:
    """Stand in for the browser: follow redirects inside the sandbox until it sends us back."""
    for _ in range(6):
        if url.startswith(redirect_uri):
            return url
        if urllib.parse.urlsplit(url).netloc != urllib.parse.urlsplit(HOST).netloc:
            raise SmartError("sandbox redirected somewhere unexpected")
        try:
            _opener.open(urllib.request.Request(url, headers={"User-Agent": "bedside-copilot"}), timeout=20)
            raise SmartError("sandbox asked for a person to click: run without --auto")
        except urllib.error.HTTPError as e:
            if e.code not in (301, 302, 303, 307) or "Location" not in e.headers:
                raise SmartError(f"sandbox answered {e.code}") from None
            url = urllib.parse.urljoin(url, e.headers["Location"])
    raise SmartError("too many redirects")


def main() -> None:
    ap = argparse.ArgumentParser(description=f"Standalone launch against the {LABEL}")
    ap.add_argument("--auto", action="store_true")
    auto = ap.parse_args().auto
    redirect = f"http://127.0.0.1:{PORT}/callback"
    launch = begin(sandbox_iss(auto), "bedside-copilot", redirect)
    if auto:
        callback = follow(launch.url(), redirect)
    else:
        print(f"Opening the {LABEL} in your browser.")
        webbrowser.open(launch.url())
        callback = wait_for_callback(PORT)
    session = launch.finish(callback)
    if not (session.patient and session.encounter):
        raise SmartError("the sandbox did not return a patient and an encounter")
    stay = read_stay(FhirClient(session.iss, session.token), session.patient, session.encounter)
    summary = {
        "server": LABEL, "launch": "standalone, public client, PKCE S256",
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "scopes_granted": sorted(session.scope.split()),
        "read": {"stay": [str(stay.admit), str(stay.discharge)], "diagnoses": len(stay.diagnoses),
                 "results_this_stay": len(stay.results), "results_before_stay": len(stay.prior_results),
                 "medications": len(stay.medications), "procedures": len(stay.procedures),
                 "locations": len(stay.moves)},
        "warnings": dict(Counter(w.split(": ", 1)[-1] for w in stay.warnings)),
    }
    print(json.dumps(summary, indent=1))
    if auto:
        OUT.write_text(json.dumps(summary, indent=1) + "\n")


if __name__ == "__main__":
    main()
