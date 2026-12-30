"""Everything that differs between hospitals, read from one YAML file and checked strictly.

A setting that is missing, misspelled or of the wrong type stops the load with a message that names it. Nothing falls
back to a default silently: a check that is not mentioned is an error, not off."""

import re
import string
from collections.abc import Hashable
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

from .codes import UNITS
from .gaps import CHECKS
from .hl7 import Layout

FOLDER = Path("hospitals")
PLACES = {"home", "snf", "rehab", "hosp", "exp", "aadvice", "other-hcf", "long", "psy"}  # FHIR discharge dispositions
# What each sentence must say. A template may reorder and reword, but not leave a fact out.
TEMPLATES = {
    "reason": {"time", "reason"}, "principal_diagnosis": {"name"}, "other_diagnosis": {"name"}, "history": {"name"},
    "move": {"unit", "time"}, "procedure": {"name", "time"},
    "result_once": {"name", "value", "flag", "time"},
    "result_twice": {"name", "first", "first_flag", "first_time", "last", "last_time"},
    "text_result": {"name", "value", "time"}, "vital": {"name", "value", "time"},
    "latest_result": {"name", "value", "flag", "time"},
    "new_medicine_stopped": {"name", "start", "stop"}, "new_medicine_continued": {"name", "start"},
    "home_medicine_stopped": {"name"}, "home_medicine_stopped_why": {"name", "why"},
    "home_medicine_continued": {"name"},
    "current_medicine": {"name"}, "discharge": {"time"}, "discharge_to": {"time", "place"},
}
BOTH = {"reason", "diagnoses", "history", "moves", "procedures", "text_results"}
PARTS = {"discharge": BOTH | {"abnormal_results", "medicines", "discharge"},
         "progress": BOTH | {"vitals", "latest_abnormal_results", "current_medicines"}}
FIELDS = ("visit", "unit", "bed", "previous_unit", "previous_bed", "admit_time", "discharge_time", "disposition")


class ConfigError(ValueError):
    """The hospital file cannot be used. The message lists every problem found."""


@dataclass(frozen=True)
class Section:
    title: str
    parts: tuple[str, ...]


@dataclass(frozen=True)
class NoteFormat:
    title: str
    sections: tuple[Section, ...]

    def left_out(self, kind: str) -> list[str]:
        return sorted(PARTS[kind] - {p for s in self.sections for p in s.parts})


@dataclass(frozen=True)
class Hospital:
    id: str
    name: str
    messages: Path
    layout: Layout
    checks_off: frozenset[str]
    notes: dict[str, NoteFormat]
    sentences: dict[str, str]
    places: dict[str, str]


class Loader(yaml.SafeLoader):
    """YAML keeps the last of two equal keys without a word. Here that is an error."""

    def construct_mapping(self, node, deep=False):
        seen = set()
        for k, _ in node.value:
            key = self.construct_object(k, deep=True)
            if isinstance(key, Hashable) and key in seen:
                raise ConfigError(f"line {k.start_mark.line + 1}: {key!r} is listed twice")
            seen.add(key)
        return super().construct_mapping(node, deep)


def loinc_ok(code: str) -> bool:
    """LOINC codes end in a check digit, which catches most typing mistakes."""
    m = re.fullmatch(r"(\d{1,7})-(\d)", code)
    if not m:
        return False
    total = 0
    for i, ch in enumerate(reversed(m[1])):
        d = int(ch) * (2 if i % 2 == 0 else 1)
        total += d // 10 + d % 10
    return (10 - total % 10) % 10 == int(m[2])


class Check:
    def __init__(self):
        self.problems: list[str] = []

    def bad(self, where: str, what: str) -> None:
        self.problems.append(f"{where}: {what}")

    def mapping(self, data, where: str, need: set[str] | None = None) -> dict:
        if not isinstance(data, dict):
            self.bad(where, "should be a list of settings")
            return {}
        if need is not None:
            for k in sorted(need - data.keys()):
                self.bad(where, f"{k} is missing")
            for k in sorted(map(str, data.keys() - need)):
                self.bad(where, f"{k} is not a known setting")
        return data

    def text(self, value, where: str) -> str:
        if isinstance(value, str) and value.strip():
            return value.strip()
        self.bad(where, "should be text" + ("" if isinstance(value, str | None) else ", put it in quotes"))
        return ""

    def table(self, data, where: str) -> dict[str, str]:
        out = {}
        for k, v in self.mapping(data, where).items():
            if not isinstance(k, str):
                self.bad(where, f"put {k!r} in quotes")
            else:
                out[k] = self.text(v, f"{where}, {k}")
        return out


def braces(names: set[str]) -> str:
    return ", ".join(f"{{{x}}}" for x in sorted(names))


def template(c: Check, key: str, text: str) -> None:
    try:
        used = [(name, spec, conv) for _, name, spec, conv in string.Formatter().parse(text) if name is not None]
    except ValueError as e:
        return c.bad(f"sentences, {key}", str(e))
    names = {n for n, _, _ in used}
    if any(spec or conv for _, spec, conv in used) or names - TEMPLATES[key]:
        c.bad(f"sentences, {key}", f"may only use {braces(TEMPLATES[key])}")
    if missing := TEMPLATES[key] - names:
        c.bad(f"sentences, {key}", f"leaves out {braces(missing)}")
    if not text.endswith("."):
        c.bad(f"sentences, {key}", "should end with a full stop")


def read_layout(c: Check, data) -> Layout:
    d = c.mapping(data, "hl7", {"time_zone", "record_number_type", "fields", "lab_codes", "lab_units", "unit_names",
                                "dispositions"})
    try:
        tz = ZoneInfo(c.text(d.get("time_zone"), "hl7, time_zone") or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        c.bad("hl7, time_zone", "is not a known time zone, use a name like America/New_York")
        tz = ZoneInfo("UTC")
    fields = c.table(c.mapping(d.get("fields"), "hl7, fields", set(FIELDS)), "hl7, fields")
    for k, v in fields.items():
        if not re.fullmatch(r"(PID|PV1|PV2|Z[A-Z0-9]{2})-[1-9]\d?(\.[1-9]\d?)?", v):
            c.bad(f"hl7, fields, {k}", "should name a place such as PV1-19 or PV1-3.1, in PID, PV1, PV2 or a Z segment")
    codes = c.table(d.get("lab_codes"), "hl7, lab_codes")
    for k, v in codes.items():
        if not loinc_ok(v):
            c.bad(f"hl7, lab_codes, {k}", f"{v} is not a valid LOINC code")
    units = c.table(d.get("lab_units"), "hl7, lab_units")
    for k, v in units.items():
        if v not in UNITS.values():
            c.bad(f"hl7, lab_units, {k}", f"{v} is not a unit this tool knows")
    places = c.table(d.get("dispositions"), "hl7, dispositions")
    for k, v in places.items():
        if v not in PLACES:
            c.bad(f"hl7, dispositions, {k}", f"{v} should be one of {', '.join(sorted(PLACES))}")
    return Layout(tz=tz, record_number_type=c.text(d.get("record_number_type"), "hl7, record_number_type"),
                  fields=fields, lab_codes=codes, lab_units=units, unit_names=c.table(d.get("unit_names"),
                  "hl7, unit_names"), dispositions=places)


def read_note(c: Check, kind: str, data) -> NoteFormat:
    where = f"notes, {kind}"
    d = c.mapping(data, where, {"title", "sections"})
    rows, seen = d.get("sections"), set()
    if not isinstance(rows, list) or not rows:
        c.bad(where, "sections should be a list")
        rows = []
    sections = []
    for i, row in enumerate(rows, 1):
        here = f"{where}, section {i}"
        row = c.mapping(row, here, {"title", "parts"})
        parts = row.get("parts")
        if not isinstance(parts, list) or not parts:
            c.bad(here, "parts should be a list")
            parts = []
        for p in parts:
            if p not in PARTS[kind]:
                c.bad(here, f"{p} is not one of {', '.join(sorted(PARTS[kind]))}")
            elif p in seen:
                c.bad(here, f"{p} is already used in this note")
            seen.add(p)
        sections.append(Section(c.text(row.get("title"), f"{here}, title"), tuple(map(str, parts))))
    titles = [s.title for s in sections]
    for t in sorted({t for t in titles if titles.count(t) > 1}):
        c.bad(where, f"two sections are called {t!r}")
    return NoteFormat(c.text(d.get("title"), f"{where}, title"), tuple(sections))


def load(path: Path) -> Hospital:
    try:
        data = yaml.load(path.read_text(encoding="utf-8"), Loader)  # noqa: S506 - Loader is a SafeLoader
    except yaml.YAMLError as e:
        raise ConfigError(f"{path} is not valid YAML: {e}") from None
    except OSError as e:
        raise ConfigError(f"{path} cannot be read: {e.strerror}") from None
    c = Check()
    d = c.mapping(data, "file", {"name", "messages", "hl7", "checks", "notes", "sentences", "places"})
    checks = c.mapping(d.get("checks"), "checks", set(CHECKS))
    for k, v in checks.items():
        if not isinstance(v, bool):
            c.bad(f"checks, {k}", "should be on or off")
    notes = c.mapping(d.get("notes"), "notes", set(PARTS))
    sentences = c.table(c.mapping(d.get("sentences"), "sentences", set(TEMPLATES)), "sentences")
    for k, v in sentences.items():
        if k in TEMPLATES and v:
            template(c, k, v)
    places = c.table(c.mapping(d.get("places"), "places", PLACES), "places")
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", path.stem):
        c.bad("file name", "use lower-case letters, digits and dashes")
    h = Hospital(path.stem, c.text(d.get("name"), "name"), Path(c.text(d.get("messages"), "messages")),
                 read_layout(c, d.get("hl7")), frozenset(k for k, v in checks.items() if v is False),
                 {k: read_note(c, k, notes.get(k)) for k in PARTS}, sentences, places)
    if c.problems:
        raise ConfigError(f"{path} has {len(c.problems)} problem(s):\n" + "\n".join(f"  - {p}" for p in c.problems))
    return h
