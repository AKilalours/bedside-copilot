"""Config loading, and every config in hospitals/ against its own sample messages (needs `make data`)."""

import copy
from pathlib import Path

import pytest
import yaml

import bedside.setup_hospital as setup
from bedside.gaps import CHECKS
from bedside.hl7 import Layout, parse
from bedside.hospital import FOLDER, PARTS, TEMPLATES, ConfigError, load, loinc_ok
from bedside.ui_export import export
from tests import malformed as bad

BASE = yaml.safe_load((FOLDER / "hospital-a.yaml").read_text())
CONFIGS = sorted(FOLDER.glob("*.yaml"))


def write(tmp_path, change=None, text=None) -> Path:
    d = copy.deepcopy(BASE)
    if change:
        change(d)
    p = tmp_path / "test-hospital.yaml"
    p.write_text(text if text is not None else yaml.safe_dump(d, sort_keys=False))
    return p


def test_the_standard_hospital_reads_messages_like_the_parser_default():
    assert load(FOLDER / "hospital-a.yaml").layout == Layout()


def put(*path, value):
    def change(d):
        for k in path[:-1]:
            d = d[k]
        d[path[-1]] = value
    return change


def drop(*path):
    def change(d):
        for k in path[:-1]:
            d = d[k]
        del d[path[-1]]
    return change


@pytest.mark.parametrize(("change", "message"), [
    (drop("checks", "abnormal_lab"), "abnormal_lab is missing"),
    (put("checks", "abnormal_labs", value=True), "abnormal_labs is not a known setting"),
    (put("checks", "abnormal_lab", value="maybe"), "should be on or off"),
    (drop("sentences"), "sentences is missing"),
    (put("colour", value="blue"), "colour is not a known setting"),
    (put("sentences", "vital", value="{name}: {value}."), "leaves out {time}"),
    (put("sentences", "vital", value="{name.__class__}: {value}, {time}."), "may only use"),
    (put("sentences", "vital", value="{name!r}: {value}, {time}."), "may only use"),
    (put("sentences", "vital", value="{name: {value}, {time}."), "sentences, vital"),
    (put("sentences", "vital", value="{name}: {value}, {time}"), "full stop"),
    (put("notes", "discharge", "sections", 0, "parts", value=["reason", "resaon"]), "resaon is not one of"),
    (put("notes", "discharge", "sections", 1, "parts", value=["reason"]), "reason is already used"),
    (put("notes", "progress", "sections", 0, "parts", value=["discharge"]), "discharge is not one of"),
    (put("notes", "discharge", "sections", 1, "title", value="Results"), "two sections are called"),
    (put("hl7", "time_zone", value="Boston"), "not a known time zone"),
    (put("hl7", "fields", "visit", value="PV1.19"), "should name a place"),
    (put("hl7", "fields", "visit", value="OBX-5"), "should name a place"),
    (put("hl7", "lab_codes", value={"NA": "2951-3"}), "not a valid LOINC code"),
    (put("hl7", "lab_units", value={"thou": "K/uL"}), "not a unit this tool knows"),
    (put("hl7", "dispositions", value={"01": "house"}), "should be one of"),
    (put("hl7", "dispositions", value={1: "home"}), "in quotes"),
    (put("hl7", "unit_names", value={"4E": 4}), "in quotes"),
    (put("places", "home", value=None), "should be text"),
])
def test_mistakes_are_named(tmp_path, change, message):
    with pytest.raises(ConfigError) as e:
        load(write(tmp_path, change))
    assert message in str(e.value)


@pytest.mark.parametrize("text", ["", "- a", "name: [", "name: A\nname: B", "name: !!python/object/apply:os.getcwd []"])
def test_broken_files_give_a_clear_error(tmp_path, text):
    with pytest.raises(ConfigError):
        load(write(tmp_path, text=text))


def test_every_problem_is_listed_at_once(tmp_path):
    def two(d):
        del d["places"]["snf"]
        del d["checks"]["ckd_stage"]
    with pytest.raises(ConfigError, match="2 problem"):
        load(write(tmp_path, two))


def test_loinc_check_digit():
    assert all(map(loinc_ok, ("2951-2", "718-7", "89579-7", "98979-8", "600-7")))
    assert not any(map(loinc_ok, ("2951-3", "7187", "NA", "718-", "")))


def test_every_part_and_check_can_be_configured():
    assert set(BASE["checks"]) == set(CHECKS) and set(BASE["sentences"]) == set(TEMPLATES)
    for kind, parts in PARTS.items():
        used = {p for s in BASE["notes"][kind]["sections"] for p in s["parts"]}
        assert parts - used <= {"history"}


def test_values_can_sit_elsewhere():
    fields = Layout().fields | {"visit": "ZVN-2.1", "unit": "PV1-3.4"}
    raw = bad.GOOD.replace("PV1|", "ZVN|1|Z77^X\rPV1|", 1)
    m = parse(raw, Layout(fields=fields))
    assert m.visit == "Z77" and not any("ZVN" in w for w in m.warnings)


@pytest.mark.parametrize("path", CONFIGS, ids=lambda p: p.stem)
def test_each_hospital_covers_its_messages_and_gets_its_own_note(path):
    h = load(path)
    folders = sorted(p for p in h.messages.iterdir() if p.is_dir())
    assert folders, "run make data"
    n, missing = setup.uncovered(folders, h)
    assert n > 0 and not missing
    a = export(folders[0], h)
    for kind, note in h.notes.items():
        rows, titles = a["notes"][kind], [s.title for s in note.sections]
        assert rows and all(x["sources"] and set(x["sources"]) <= a["sources"].keys() for x in rows)
        order = [titles.index(x["section"]) for x in rows]
        assert order == sorted(order)


def test_a_missing_mapping_stops_setup(tmp_path, monkeypatch, capsys):
    p = write(tmp_path, put("hl7", "dispositions", value={"06": "home"}))
    monkeypatch.setattr("sys.argv", ["setup", str(p)])
    with pytest.raises(SystemExit) as e:
        setup.main()
    assert "no entry for 01" in str(e.value)


def test_a_check_turned_off_flags_nothing(tmp_path):
    def none(d):
        d["checks"] = dict.fromkeys(CHECKS, False)
    h = load(write(tmp_path, none))
    assert all(not export(f, h)["gaps"] for f in sorted(h.messages.iterdir())[:5])
