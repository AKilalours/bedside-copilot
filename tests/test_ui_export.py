import json
import re

import pytest

from bedside.hospital import FOLDER, load
from bedside.ui_export import export
from datagen.generate import render

HOSPITAL = load(FOLDER / "hospital-a.yaml")


@pytest.fixture(scope="module")
def stays(tmp_path_factory):
    """Export from folders that hold no answer key, so it cannot be used by accident."""
    root, out = tmp_path_factory.mktemp("in"), []
    for adm, a in render().items():
        if a["split"] == "dev":
            for name, text in a["files"].items():
                if name != "truth.json":
                    p = root / adm / name
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(text.encode())
            out.append((export(root / adm, HOSPITAL), a))
    return out


def test_every_sentence_and_event_has_sources_that_open(stays):
    for s, _ in stays:
        for item in s["notes"]["discharge"] + s["notes"]["progress"] + s["timeline"]:
            assert item["sources"], item
            assert all(ref in s["sources"] for ref in item["sources"])
        for note in s["notes"].values():
            assert len({x["id"] for x in note}) == len(note) > 5


def test_numbers_in_result_sentences_are_in_the_cited_source(stays):
    checked = 0
    for s, _ in stays:
        for x in s["notes"]["discharge"] + s["notes"]["progress"]:
            for v in re.findall(r"(?:was|and|: ) ?(\d+(?:\.\d+)?)(?=[ %])", x["text"]):
                raw = " ".join(s["sources"][r]["raw"] for r in x["sources"])
                assert re.search(rf"\b{re.escape(v)}(?:\.0)?\b", raw), (x["text"], v)
                checked += 1
    assert checked > 300


def test_progress_note_uses_nothing_from_later(stays):
    from bedside.fhir import when
    for s, a in stays:
        limit = when(json.loads(a["files"]["truth.json"])["progress_note_as_of"])
        for x in s["notes"]["progress"]:
            for ref in x["sources"]:
                if s["sources"][ref]["system"] == "FHIR" and not ref.startswith("Encounter/"):
                    r = json.loads(s["sources"][ref]["raw"])
                    t = next(r[k] for k in ("effectiveDateTime", "performedDateTime", "authoredOn", "recordedDate")
                             if k in r)
                    assert when(t) <= limit, x


def test_differences_match_what_was_planted(stays):
    for s, a in stays:
        assert len(s["differences"]) == len(json.loads(a["files"]["truth.json"])["mismatches"])


def test_screen_text_has_no_generator_words(stays):
    for s, _ in stays:
        text = json.dumps(s).lower()
        assert not any(w in text for w in ("planted", "decoy", "synthea", "truth"))
