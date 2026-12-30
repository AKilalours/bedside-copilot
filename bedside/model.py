"""One hospital stay, whichever system it came from. Every item keeps the place it was read from:
"<message id>/<segment>-<n>" for HL7 v2, "<ResourceType>/<id>" for FHIR."""

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class Patient:
    mrn: str | None = None
    family: str = ""
    given: str = ""
    birth_date: str | None = None  # YYYY-MM-DD
    sex: str = "unknown"  # male, female, other, unknown
    source: str = ""


@dataclass
class Move:
    unit: str
    bed: str
    start: datetime | None
    source: str
    end: datetime | None = None


@dataclass
class Diagnosis:
    code: str
    name: str
    time: datetime | None
    source: str
    principal: bool = False
    background: bool | None = None  # chronic problem rather than a diagnosis of this stay; None if not stated


@dataclass
class Result:
    code: str
    name: str
    value: float | str | None
    unit: str
    time: datetime | None
    source: str
    category: str = "laboratory"
    comparator: str = ""  # "<" or ">" when the lab reports a limit instead of a number
    low: float | None = None
    high: float | None = None
    flag: str = ""
    status: str = "final"  # preliminary, final, corrected
    replaces: list[str] = field(default_factory=list)  # sources of earlier versions of this result


@dataclass
class Medication:
    code: str
    name: str
    start: datetime | None
    source: str
    end: datetime | None = None
    status: str = ""
    home: bool = False
    stop_reason: str = ""


@dataclass
class Procedure:
    code: str
    name: str
    time: datetime | None
    source: str


@dataclass
class Stay:
    origin: str  # "hl7" or "fhir"
    patient: Patient = field(default_factory=Patient)
    visit: str | None = None
    attending: str = ""
    admit: datetime | None = None
    admit_source: str = ""
    discharge: datetime | None = None
    discharge_source: str = ""
    disposition: str = ""  # home, snf, rehab, hosp, ...
    reason: Diagnosis | None = None
    moves: list[Move] = field(default_factory=list)
    diagnoses: list[Diagnosis] = field(default_factory=list)
    results: list[Result] = field(default_factory=list)
    prior_results: list[Result] = field(default_factory=list)  # before this stay
    medications: list[Medication] = field(default_factory=list)
    procedures: list[Procedure] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
