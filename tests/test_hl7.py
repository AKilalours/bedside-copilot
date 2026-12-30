import json
import random
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from bedside.hl7 import Hl7Error, build_stay, parse, split_batch
from datagen.generate import render
from tests import malformed as bad


@pytest.fixture(scope="session")
def dev():
    return {k: v for k, v in render().items() if v["split"] == "dev"}


def texts(a):
    return [a["files"][n] for n in sorted(a["files"]) if n.startswith("hl7/")]


@pytest.mark.parametrize("name", bad.NAMES)
def test_malformed(name):
    assert bad.check(name) is None


def test_comparator_and_custom_delimiter_details():
    m = parse(bad.oru(bad.OBX.replace("|4.1|", "|<0.5|")))
    assert (m.results[0].comparator, m.results[0].value) == ("<", 0.5)
    m = parse(bad.GOOD.replace("DOE", r"O\T\DOE\X41\\Zq\ "[:-1]))
    assert m.patient.family == r"O&DOEA\Zq\ "[:-1]


def test_warnings_never_contain_patient_data():
    for _, raw, _, _ in bad.KEEPS:
        for w in parse(raw).warnings:
            assert not any(x in w for x in ("DOE", "PAT", "123", "hemolyzed", "1950", "4.1", "139", "V9")), w


def test_damaged_messages_never_crash_and_never_lose_a_result_silently(dev):
    """Damage real-looking messages 4,000 times: cut, delete, swap and duplicate pieces."""
    rng = random.Random(7)
    pool = [t for a in dev.values() for t in texts(a) if "ORU^R01" in t]
    read = 0
    for _ in range(4000):
        t = rng.choice(pool)
        for _ in range(rng.randint(1, 3)):
            i, j = sorted((rng.randrange(len(t)), min(len(t), rng.randrange(len(t)) + 1)))
            j = min(j, i + 40)
            kind = rng.randrange(4)
            t = (t[:i] if kind == 0 else t[:i] + t[j:] if kind == 1 else t[:i] + rng.choice("|^~\\&\r\n\"x9") + t[i:]
                 if kind == 2 else t[:j] + t[i:j] + t[j:])
            if not t:
                break
        try:
            m = parse(t)
        except Hl7Error:
            continue
        read += 1
        lines = [x for x in t.replace("\r", "\n").split("\n") if x.strip()]
        for n, line in enumerate(lines, 1):
            if line.split("|")[0].strip() == "OBX":
                k = sum(x.split("|")[0].strip() == "OBX" for x in lines[:n])
                kept = any(r.source.endswith(f"/OBX-{k}") for r in m.results)
                assert kept or any(w.startswith(f"line {n} ") for w in m.warnings), line
            elif line.split("|")[0].strip() not in ("MSH", "PID", "PV1", "EVN", "OBR"):
                assert any(w.startswith(f"line {n}:") or "DG1" in w for w in m.warnings), line
    assert read > 1000


def test_order_of_arrival_does_not_matter(dev):
    rng = random.Random(1)
    for a in list(dev.values())[:10]:
        msgs = [parse(t) for t in texts(a)]
        first = build_stay(msgs)
        again = [parse(t) for t in texts(a)]
        rng.shuffle(again)
        second = build_stay(again)
        def view(s):
            return ({(r.code, r.time): (r.value, r.source) for r in s.results}, s.moves, s.diagnoses, s.discharge)
        assert view(first) == view(second)


def test_correction_replaces_the_first_result(dev):
    seen = 0
    for a in dev.values():
        key = json.loads(a["files"]["truth.json"])
        for d in key["decoys"]:
            if d["type"] == "corrected_lab_result":
                r = next(r for r in build_stay([parse(t) for t in texts(a)]).results
                         if r.source == d["evidence"]["hl7"][0])
                assert r.status == "corrected" and len(r.replaces) == 1
                seen += 1
    assert seen == 10


def test_build_stay_problems():
    m = parse(bad.GOOD)
    with pytest.raises(Hl7Error, match="more than one patient"):
        build_stay([m, replace(m, control_id="X2", visit="V8")])
    s = build_stay([m, parse(bad.GOOD), parse(bad.GOOD.replace("|139|", "|131|"))])
    assert sum("sent twice" in w for w in s.warnings) == 2 and len(s.results) == 2
    s = build_stay([m, parse(bad.GOOD.replace("|X1|", "|X2|").replace("|139|", "|131|"))])
    assert any("without being marked corrected" in w for w in s.warnings)
    assert any("no admission message" in w for w in s.warnings)


def test_batch_file_is_split():
    parts = split_batch(bad.GOOD + bad.GOOD.replace("X1", "X2"))
    assert [parse(p).control_id for p in parts] == ["X1", "X2"]


def test_times_keep_their_zone():
    assert parse(bad.GOOD).time == datetime(2026, 1, 5, 13, tzinfo=UTC)


def test_product_code_does_not_import_the_generator():
    for p in Path("bedside").rglob("*.py"):
        assert "datagen" not in p.read_text(), p
