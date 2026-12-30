"""HL7 v2 parser for ADT^A01, ADT^A02, ADT^A03 and ORU^R01.

Two outcomes for bad input, never a crash and never a silent loss:
- Hl7Error: the message as a whole cannot be trusted (no patient, no visit, unknown type, ...).
- a warning on the message: one field or segment could not be read. The rest is kept.
Warnings name the place, not the content, so they are safe to log."""

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone, tzinfo
from zoneinfo import ZoneInfo

from .codes import DISPOSITION, SEX, to_ucum
from .model import Diagnosis, Move, Patient, Result, Stay

EVENTS = {("ADT", "A01"), ("ADT", "A02"), ("ADT", "A03"), ("ORU", "R01")}
KNOWN = {"MSH", "EVN", "PID", "PV1", "DG1", "OBR", "OBX"}
TS = re.compile(r"(\d{4})(\d\d)?(\d\d)?(?:(\d\d)(\d\d)?(\d\d)?(?:\.\d+)?)?([+-]\d{4})?")
STATUS = {"F": "final", "C": "corrected", "P": "preliminary"}
CHARSETS = {"UNICODE UTF-8": "utf-8", "UTF-8": "utf-8", "8859/1": "latin-1", "ASCII": "ascii", "": "utf-8"}


STANDARD = {"visit": "PV1-19", "unit": "PV1-3.1", "bed": "PV1-3.3", "previous_unit": "PV1-6.1",
            "previous_bed": "PV1-6.3", "admit_time": "PV1-44", "discharge_time": "PV1-45", "disposition": "PV1-36"}


@dataclass(frozen=True)
class Layout:
    """How one hospital fills in its messages. The defaults follow the standard positions."""
    tz: tzinfo = ZoneInfo("America/New_York")
    record_number_type: str = "MR"
    fields: dict[str, str] = field(default_factory=lambda: dict(STANDARD))
    lab_codes: dict[str, str] = field(default_factory=dict)  # local test code -> LOINC
    lab_units: dict[str, str] = field(default_factory=dict)  # local unit -> UCUM
    unit_names: dict[str, str] = field(default_factory=dict)  # local ward code -> name
    dispositions: dict[str, str] = field(default_factory=lambda: dict(DISPOSITION))


class Hl7Error(ValueError):
    """The message cannot be used."""


@dataclass
class Message:
    control_id: str
    event: str  # "A01", "A02", "A03", "R01"
    time: datetime
    patient: Patient = field(default_factory=Patient)
    visit: str = ""
    attending: str = ""
    here: Move | None = None
    before: Move | None = None
    admit: datetime | None = None
    discharge: datetime | None = None
    disposition: str = ""
    diagnoses: list[Diagnosis] = field(default_factory=list)
    diagnosis_kinds: list[str] = field(default_factory=list)  # A admitting, W working, F final
    results: list[Result] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def decode(raw: bytes | str) -> tuple[str, list[str]]:
    if isinstance(raw, str):
        return raw, []
    header = raw.split(b"\r", 1)[0].split(b"\n", 1)[0].decode("latin-1").strip("\x0b")
    parts = header.split(header[3]) if len(header) > 3 else []
    declared = parts[17].split("~")[0] if len(parts) > 17 else ""
    name = CHARSETS.get(declared.upper())
    notes = [] if name else ["MSH-18: unknown character set, read as UTF-8"]
    try:
        return raw.decode(name or "utf-8"), notes
    except UnicodeDecodeError:
        return raw.decode("latin-1"), notes + ["text is not valid in the declared character set, read as Latin-1"]


class Reader:
    """Field access that respects the delimiters the message declares."""

    def __init__(self, raw: bytes | str, layout: Layout):
        text, self.warnings = decode(raw)
        self.layout, self.tz = layout, layout.tz
        text = text.strip("\x0b\x1c\r\n \t\ufeff")
        if not text:
            raise Hl7Error("empty message")
        if not text.startswith("MSH"):
            raise Hl7Error("message does not start with MSH")
        lines = [line for line in re.split(r"\r\n|\r|\n", text) if line.strip("\x1c\x0b ")]
        head = lines[0]
        if len(head) < 8 or head[3].isalnum() or head[3].isspace():
            raise Hl7Error("MSH is cut off or has no field separator")
        self.sep = head[3]
        marks = head[4:].split(self.sep, 1)[0]
        if len(marks) < 4 or len(set(marks[:4]) | {self.sep}) < 5:
            raise Hl7Error("MSH-2 must define four different delimiters")
        self.comp, self.rep, self.esc, self.sub = marks[:4]
        if sum(line.startswith("MSH") for line in lines) > 1:
            raise Hl7Error("more than one MSH: split the batch into messages first")
        self.lines = [line.split(self.sep) for line in lines]
        self.lines[0].insert(1, self.sep)  # MSH-1 is the separator itself, so MSH numbering is off by one

    def raw(self, seg: list[str], n: int) -> str:
        return seg[n].strip() if len(seg) > n else ""

    def place(self, name: str) -> tuple[str, list[str], int, int]:
        """Where this hospital keeps a value: label, segment (empty if absent), field, component."""
        where = self.layout.fields[name]
        seg, _, spot = where.partition("-")
        n, _, comp = spot.partition(".")
        return where, next((x for x in self.lines if x[0].strip() == seg), []), int(n), int(comp or 1)

    def find(self, name: str) -> str:
        _, seg, n, comp = self.place(name)
        return self.get(seg, n, comp)

    def find_time(self, name: str) -> datetime | None:
        where, seg, n, _ = self.place(name)
        return self.time(seg, n, where)

    def get(self, seg: list[str], n: int, comp: int = 1) -> str:
        """Component of the first repetition, unescaped. HL7 null ("") reads as empty."""
        return self.part(self.raw(seg, n).split(self.rep)[0], comp)

    def part(self, text: str, comp: int) -> str:
        bits = text.split(self.comp)
        value = bits[comp - 1].strip() if len(bits) >= comp else ""
        return "" if value == '""' else self.unescape(value)

    def unescape(self, text: str) -> str:
        if self.esc not in text:
            return text
        plain = {"F": self.sep, "S": self.comp, "T": self.sub, "R": self.rep, "E": self.esc, ".br": "\n"}

        def swap(m: re.Match) -> str:
            code = m[1]
            if code in plain:
                return plain[code]
            if re.fullmatch(r"X([0-9A-Fa-f]{2})+", code):
                return bytes.fromhex(code[1:]).decode("latin-1")
            return m[0]  # unknown escape: leave it visible

        e = re.escape(self.esc)
        return re.sub(f"{e}([^{e}]*){e}", swap, text)

    def time(self, seg: list[str], n: int, where: str) -> datetime | None:
        text = self.get(seg, n)
        if not text:
            return None
        m = TS.fullmatch(text)
        if not m or not m[3]:
            self.warnings.append(f"{where}: unreadable time")
            return None
        y, mo, d, h, mi, s, zone = m.groups()
        tz = self.tz
        if zone:
            sign = -1 if zone[0] == "-" else 1
            tz = timezone(sign * timedelta(hours=int(zone[1:3]), minutes=int(zone[3:])))
        elif h:
            self.warnings.append(f"{where}: no time zone, hospital time zone assumed")
        if not h:
            self.warnings.append(f"{where}: date without a time")
        try:
            return datetime(int(y), int(mo), int(d), int(h or 0), int(mi or 0), int(s or 0), tzinfo=tz)
        except ValueError:
            self.warnings.append(f"{where}: impossible time")
            return None


def number(text: str) -> tuple[str, float] | None:
    m = re.fullmatch(r"([<>]=?)?\s*([+-]?(?:\d+\.?\d*|\.\d+))", text.strip())
    return (m[1] or "", float(m[2])) if m else None


def parse(raw: bytes | str, layout: Layout = Layout()) -> Message:  # noqa: B008 - frozen
    r = Reader(raw, layout)
    msh = r.lines[0]
    kind, event = r.get(msh, 9, 1), r.get(msh, 9, 2)
    if (kind, event) not in EVENTS:
        raise Hl7Error(f"unsupported message type {kind or '?'}^{event or '?'}")
    cid = r.get(msh, 10)
    if not cid:
        raise Hl7Error("MSH-10 control id is missing, so nothing in the message could be cited")
    if not r.get(msh, 12).startswith("2."):
        r.warnings.append("MSH-12: missing or unexpected version")
    by: dict[str, list[list[str]]] = {}
    for i, seg in enumerate(r.lines, 1):
        name = seg[0].strip()
        by.setdefault(name, []).append(seg)
        if name not in KNOWN and not any(w.startswith(f"{name}-") for w in layout.fields.values()):
            r.warnings.append(f"line {i}: segment {name[:3]!r} not used")
    for name in ("PID", "PV1"):
        if name not in by:
            raise Hl7Error(f"{name} segment is missing")
        if len(by[name]) > 1:
            raise Hl7Error(f"more than one {name} segment")
    sent = r.time(msh, 7, "MSH-7") or (r.time(by["EVN"][0], 2, "EVN-2") if "EVN" in by else None)
    if not sent:
        raise Hl7Error("no usable message time in MSH-7 or EVN-2")

    msg = Message(cid, event, sent, patient=read_patient(r, by["PID"][0], cid))
    read_visit(r, by["PV1"][0], msg)
    if event != "R01":
        for name in ("OBR", "OBX"):
            if name in by:
                r.warnings.append(f"{len(by[name])} {name} segment(s) in an ADT message not used")
    else:
        if "DG1" in by:
            r.warnings.append(f"{len(by['DG1'])} DG1 segment(s) in an ORU message not used")
        if "OBX" not in by:
            r.warnings.append("result message has no OBX")
    drawn: datetime | None = None
    for i, seg in enumerate(r.lines, 1):
        if seg[0] == "DG1" and event != "R01":
            read_diagnosis(r, seg, i, msg)
        elif seg[0] == "OBR" and event == "R01":
            drawn = r.time(seg, 7, f"line {i} OBR-7")
        elif seg[0] == "OBX" and event == "R01":
            read_result(r, seg, i, drawn, msg)
    msg.warnings = r.warnings
    return msg


def read_patient(r: Reader, pid: list[str], cid: str) -> Patient:
    ids = [x for x in r.raw(pid, 3).split(r.rep) if r.part(x, 1)]
    mrn = next((r.part(x, 1) for x in ids if r.part(x, 5) == r.layout.record_number_type), "")
    if not mrn and len(ids) == 1 and not r.part(ids[0], 5):
        mrn = r.part(ids[0], 1)
        r.warnings.append("PID-3: identifier has no type, used as the medical record number")
    if not mrn:
        raise Hl7Error("PID-3 has no medical record number")
    p = Patient(mrn=mrn, family=r.get(pid, 5, 1), given=r.get(pid, 5, 2), source=f"{cid}/PID-1")
    if not p.family:
        r.warnings.append("PID-5: no family name")
    born = r.get(pid, 7)
    if re.fullmatch(r"\d{8}.*", born):
        try:
            p.birth_date = datetime.strptime(born[:8], "%Y%m%d").date().isoformat()
        except ValueError:
            pass
    if not p.birth_date:
        r.warnings.append("PID-7: missing or unreadable birth date")
    sex = r.get(pid, 8).upper()
    p.sex = SEX.get(sex, "unknown")
    if sex not in SEX:
        r.warnings.append("PID-8: unknown sex code")
    return p


def read_visit(r: Reader, pv1: list[str], msg: Message) -> None:
    at = r.layout.fields
    msg.visit = r.find("visit")
    if not msg.visit:
        raise Hl7Error(f"{at['visit']} visit number is missing, so the message cannot be tied to a stay")
    source = f"{msg.control_id}/PV1-1"
    msg.attending = " ".join(x for x in (r.get(pv1, 7, 6), r.get(pv1, 7, 3), r.get(pv1, 7, 2)) if x)
    if r.find("unit"):
        msg.here = Move(unit_name(r, "unit"), r.find("bed"), msg.time, source)
    elif msg.event in ("A01", "A02"):
        r.warnings.append(f"{at['unit'].split('.')[0]}: location is missing")
    if r.find("previous_unit"):
        msg.before = Move(unit_name(r, "previous_unit"), r.find("previous_bed"), None, source)
    msg.admit = r.find_time("admit_time")
    msg.discharge = r.find_time("discharge_time")
    if msg.event == "A01" and not msg.admit:
        r.warnings.append(f"{at['admit_time']}: no admit time, message time used")
        msg.admit = msg.time
    if msg.event == "A03":
        if not msg.discharge:
            r.warnings.append(f"{at['discharge_time']}: no discharge time, message time used")
            msg.discharge = msg.time
        msg.disposition = r.layout.dispositions.get(r.find("disposition"), "")
        if not msg.disposition:
            r.warnings.append(f"{at['disposition']}: missing or unknown discharge disposition")
    if msg.admit and msg.discharge and msg.discharge < msg.admit:
        r.warnings.append(f"{at['discharge_time']}: discharge is before admission")


def unit_name(r: Reader, which: str) -> str:
    code, names = r.find(which), r.layout.unit_names
    if names and code not in names:
        r.warnings.append(f"{r.layout.fields[which]}: hospital unit code is not in the config, kept as sent")
    return names.get(code, code)


def set_id(r: Reader, seg: list[str], line: int, expected: int) -> str:
    n = r.get(seg, 1)
    if n != str(expected):
        r.warnings.append(f"line {line}: {seg[0]} set id is not {expected}, position used")
    return str(expected)


def read_diagnosis(r: Reader, seg: list[str], line: int, msg: Message) -> None:
    n = set_id(r, seg, line, sum(s[0] == "DG1" for s in r.lines[:line]))
    code = r.get(seg, 3)
    if not code:
        r.warnings.append(f"line {line} DG1-3: no diagnosis code, diagnosis not used")
        return
    msg.diagnoses.append(Diagnosis(code, r.get(seg, 3, 2), r.time(seg, 5, f"line {line} DG1-5"),
                                   f"{msg.control_id}/DG1-{n}", principal=r.get(seg, 15) == "1"))
    msg.diagnosis_kinds.append(r.get(seg, 6))


def read_result(r: Reader, seg: list[str], line: int, drawn: datetime | None, msg: Message) -> None:
    where = f"line {line}"
    n = set_id(r, seg, line, sum(s[0] == "OBX" for s in r.lines[:line]))
    code, name = r.get(seg, 3), r.get(seg, 3, 2)
    if r.get(seg, 3, 3) not in ("LN", "") and r.get(seg, 3, 6) == "LN":
        code, name = r.get(seg, 3, 4), r.get(seg, 3, 5)
    elif r.get(seg, 3, 3) != "LN" and code in r.layout.lab_codes:
        code = r.layout.lab_codes[code]
    elif r.get(seg, 3, 3) != "LN":
        r.warnings.append(f"{where} OBX-3: no LOINC code, local code kept")
    if not code:
        r.warnings.append(f"{where} OBX-3: no test code, result not used")
        return
    status = r.get(seg, 11).upper()
    if status in ("X", "D", "W"):
        r.warnings.append(f"{where} OBX-11: result cancelled, deleted or wrong, not used")
        return
    if status not in STATUS:
        r.warnings.append(f"{where} OBX-11: missing or unknown status, treated as preliminary")
    raw_value = r.raw(seg, 5)
    if r.rep in raw_value:
        r.warnings.append(f"{where} OBX-5: several values, kept as text")
    kind, value, comparator = r.get(seg, 2), r.get(seg, 5), ""
    if kind == "SN":
        value = r.get(seg, 5, 1) + r.get(seg, 5, 2)
        if len(raw_value.split(r.comp)) > 2:
            value = raw_value.replace(r.comp, " ").strip()
    if not value:
        r.warnings.append(f"{where} OBX-5: no value, result not used")
        return
    if r.rep in raw_value:
        value = "; ".join(r.part(x, 1) for x in raw_value.split(r.rep))
    elif kind in ("NM", "SN"):
        parsed = number(value)
        if parsed:
            comparator, value = parsed
        else:
            r.warnings.append(f"{where} OBX-5: not a number, kept as text")
    elif kind not in ("ST", "TX", "FT", "CE", "CWE"):
        r.warnings.append(f"{where} OBX-2: unexpected value type, kept as text")
    raw_unit = r.get(seg, 6)
    if isinstance(value, float) and not raw_unit:
        r.warnings.append(f"{where} OBX-6: number without a unit")
    time = r.time(seg, 14, f"{where} OBX-14") or drawn
    if not time:
        r.warnings.append(f"{where}: no collection time")
    low = high = None
    span = r.get(seg, 7)
    if m := re.fullmatch(r"\s*(-?[\d.]+)\s*-\s*(-?[\d.]+)\s*", span):
        low, high = number(m[1]), number(m[2])
        low, high = low and low[1], high and high[1]
    elif parsed := number(span):
        low, high = (parsed[1], None) if parsed[0].startswith(">") else (None, parsed[1])
    elif span:
        r.warnings.append(f"{where} OBX-7: reference range not readable")
    unit = r.layout.lab_units.get(raw_unit) or to_ucum(raw_unit, code)
    msg.results.append(Result(
        code, name, value, unit, time, f"{msg.control_id}/OBX-{n}", comparator=comparator,
        low=low, high=high, flag=r.get(seg, 8), status=STATUS.get(status, "preliminary")))


RANK = {"preliminary": 0, "final": 1, "corrected": 2}


def build_stay(messages: list[Message]) -> Stay:
    """Combine the messages of one visit. Order of arrival does not matter."""
    if not messages:
        raise Hl7Error("no messages")
    if len({(m.patient.mrn, m.visit) for m in messages}) > 1:
        raise Hl7Error("messages belong to more than one patient or visit")
    stay = Stay("hl7")
    unique: dict[str, Message] = {}
    for m in messages:
        if m.control_id in unique:
            same = unique[m.control_id] == m
            stay.warnings.append(f"{m.control_id}: sent twice{'' if same else ' with different content'}, "
                                 "first copy used")
        else:
            unique[m.control_id] = m
    ordered = sorted(unique.values(), key=lambda m: m.time)
    stay.warnings += [f"{m.control_id}: {w}" for m in ordered for w in m.warnings]
    results: dict[tuple, Result] = {}
    for m in ordered:
        for name in ("family", "given", "birth_date", "sex"):
            old, new = getattr(stay.patient, name), getattr(m.patient, name)
            if stay.patient.source and old != new:
                stay.warnings.append(f"{m.control_id}: patient {name} changed during the stay, newest used")
        stay.patient, stay.visit = m.patient, m.visit
        stay.attending = m.attending or stay.attending
        if m.event == "A01":
            stay.admit, stay.admit_source = m.admit, f"{m.control_id}/PV1-1"
            if m.diagnoses:
                stay.reason = m.diagnoses[0]
        if m.event in ("A01", "A02") and m.here:
            if stay.moves:
                stay.moves[-1].end = m.here.start
                if m.before and m.before.unit != stay.moves[-1].unit:
                    stay.warnings.append(f"{m.control_id}: previous unit does not match the last known unit")
            stay.moves.append(Move(m.here.unit, m.here.bed, m.here.start, m.here.source))
        if m.event == "A03":
            stay.discharge, stay.discharge_source = m.discharge, f"{m.control_id}/PV1-1"
            stay.disposition, stay.diagnoses = m.disposition, list(m.diagnoses)
            if stay.moves:
                stay.moves[-1].end = m.discharge
        for res in m.results:
            key = (res.code, res.time)
            old = results.get(key)
            if old is None:
                results[key] = res
                continue
            new, gone = (res, old) if RANK[res.status] >= RANK[old.status] else (old, res)
            if new.status == gone.status and new.value != gone.value:
                stay.warnings.append(f"{new.source}: replaces {gone.source} without being marked corrected")
            new.replaces += [gone.source, *gone.replaces]
            results[key] = new
    stay.results = list(results.values())
    if not stay.admit:
        stay.admit = next((m.admit for m in ordered if m.admit), None)
        stay.warnings.append("no admission message (A01) for this visit")
    return stay


def split_batch(text: str) -> list[str]:
    """Split a file that holds several messages."""
    return [p for p in re.split(r"(?=^MSH)", re.sub(r"\r\n|\r|\n", "\n", text), flags=re.M) if p.strip()]
