"""Broken and unusual HL7 v2 messages. Each case says what must happen: an error, or a warning plus the
values that must survive. Used by the tests and by the PR B scoring script."""

MSH = "MSH|^~\\&|LAB|HOSP_A|COPILOT|HOSP_A|20260105080000-0500||{}|X1|T|2.5.1"
ORU, ADT = MSH.format("ORU^R01^ORU_R01"), MSH.format("ADT^A01^ADT_A01")
PID = "PID|1||123^^^HOSP_A^MR||DOE^PAT^^^^^L||19500203|F"
PV1 = "PV1|1|I|ED^^04^HOSP_A||||^Lee^Ana^^^Dr." + "|" * 12 + "V9" + "|" * 25 + "20260105070000-0500"
OBR = "OBR|1|||51990-0^Basic metabolic panel^LN|||20260105071500-0500"
OBX = "OBX|1|NM|2823-3^Potassium^LN||4.1|mEq/L|3.5-5.1||||F|||20260105071500-0500"
OBX2 = OBX.replace("OBX|1", "OBX|2").replace("2823-3^Potassium", "2951-2^Sodium").replace("4.1", "139")


def msg(*segments: str, end: str = "\r") -> str:
    return end.join(segments) + end


def oru(obx: str) -> str:
    return msg(ORU, PID, PV1, OBR, obx, OBX2)


GOOD = msg(ORU, PID, PV1, OBR, OBX, OBX2)

# name, message, text the error must contain
ERRORS = [
    ("empty", "", "empty"),
    ("only whitespace", "\r\n \r\n", "empty"),
    ("not HL7", '{"resourceType": "Bundle"}', "does not start with MSH"),
    ("first segment missing", msg(PID, PV1, OBR, OBX), "does not start with MSH"),
    ("cut off inside MSH", "MSH|^~", "cut off"),
    ("delimiters repeated", GOOD.replace("^~\\&", "^^\\&", 1), "delimiters"),
    ("message type missing", GOOD.replace("ORU^R01^ORU_R01", ""), "unsupported message type"),
    ("type we do not handle", GOOD.replace("ORU^R01^ORU_R01", "ORM^O01"), "unsupported message type ORM^O01"),
    ("control id missing", GOOD.replace("|X1|", "||"), "control id"),
    ("PID missing", msg(ORU, PV1, OBR, OBX), "PID segment is missing"),
    ("PV1 missing", msg(ORU, PID, OBR, OBX), "PV1 segment is missing"),
    ("two patients in one message", msg(ORU, PID, PID.replace("123", "456"), PV1, OBR, OBX), "more than one PID"),
    ("two messages in one", GOOD + GOOD, "more than one MSH"),
    ("no medical record number", GOOD.replace("123^^^HOSP_A^MR", ""), "medical record number"),
    ("only an insurance number", GOOD.replace("123^^^HOSP_A^MR", "123^^^PLAN^MB"), "medical record number"),
    ("visit number missing", GOOD.replace("V9", ""), "visit number"),
    ("message time unreadable", GOOD.replace("20260105080000-0500||", "yesterday||"), "message time"),
]

# name, message, warning text (None: no warning expected), {code: (value, unit, status)} that must be read
K, NA = ("2823-3", (4.1, "mmol/L", "final")), ("2951-2", (139.0, "mmol/L", "final"))
KEEPS = [
    ("line feeds instead of carriage returns", GOOD.replace("\r", "\n"), None, [K, NA]),
    ("Windows line ends", GOOD.replace("\r", "\r\n"), None, [K, NA]),
    ("network framing left on", "\x0b" + GOOD + "\x1c\r", None, [K, NA]),
    ("different delimiters", GOOD.replace("^", "$").replace("|", "#"), None, [K, NA]),
    ("extra custom segment", msg(ORU, PID, PV1, OBR, OBX, OBX2, "ZXX|1|local"), "'ZXX' not used", [K, NA]),
    ("comment segment", msg(ORU, PID, PV1, OBR, OBX, "NTE|1||hemolyzed", OBX2), "'NTE' not used", [K, NA]),
    ("damaged segment name", msg(ORU, PID, PV1, OBR, "O X|1|NM|2823-3", OBX2), "not used", [NA]),
    ("text in a number field", oru(OBX.replace("|4.1|", "|hemolyzed|")), "not a number",
     [("2823-3", ("hemolyzed", "mmol/L", "final")), NA]),
    ("below the limit", oru(OBX.replace("|4.1|", "|<0.5|")), None, [("2823-3", (0.5, "mmol/L", "final")), NA]),
    ("structured number", oru(OBX.replace("|NM|", "|SN|").replace("|4.1|", "|>^9|")), None,
     [("2823-3", (9.0, "mmol/L", "final")), NA]),
    ("value missing", oru(OBX.replace("|4.1|", "||")), "OBX-5: no value", [NA]),
    ("explicit null value", oru(OBX.replace("|4.1|", '|""|')), "OBX-5: no value", [NA]),
    ("two values", oru(OBX.replace("|4.1|", "|4.1~4.4|")), "several values",
     [("2823-3", ("4.1; 4.4", "mmol/L", "final")), NA]),
    ("test code missing", oru(OBX.replace("2823-3^Potassium^LN", "")), "no test code", [NA]),
    ("local code only", oru(OBX.replace("2823-3^Potassium^LN", "K^Potassium^L")), "local code kept",
     [("K", (4.1, "mEq/L", "final")), NA]),
    ("LOINC in second place", oru(OBX.replace("2823-3^Potassium^LN", "K^POT^L^2823-3^Potassium^LN")), None, [K, NA]),
    ("unit missing", oru(OBX.replace("|mEq/L|", "||")), "without a unit", [("2823-3", (4.1, "", "final")), NA]),
    ("magnesium in mEq/L keeps its unit", oru(OBX.replace("2823-3^Potassium", "19123-9^Magnesium")), None,
     [("19123-9", (4.1, "mEq/L", "final")), NA]),
    ("reference range unreadable", oru(OBX.replace("3.5-5.1", "see note")), "reference range", [K, NA]),
    ("status missing", oru(OBX.replace("|F|", "||")), "status", [("2823-3", (4.1, "mmol/L", "preliminary")), NA]),
    ("result deleted by the lab", oru(OBX.replace("|F|", "|D|")), "cancelled, deleted", [NA]),
    ("cut off after the value", msg(ORU, PID, PV1, OBR, "OBX|1|NM|2823-3^Potassium^LN||4.1"), "without a unit",
     [("2823-3", (4.1, "", "preliminary"))]),
    ("no time zone", oru(OBX.replace("20260105071500-0500", "20260105071500")), "no time zone", [K, NA]),
    ("collection time missing, order time used", oru(OBX.replace("20260105071500-0500", "")), None, [K, NA]),
    ("impossible date", oru(OBX.replace("20260105071500-0500", "20261345071500-0500")), "impossible time", [K, NA]),
    ("set ids repeated", msg(ORU, PID, PV1, OBR, OBX, OBX2.replace("OBX|2", "OBX|1")), "set id", [K, NA]),
    ("birth date unreadable", GOOD.replace("19500203", "Feb 1950"), "birth date", [K, NA]),
    ("unknown sex code", GOOD.replace("|F\r", "|Q\r"), "sex code", [K, NA]),
    ("no family name", GOOD.replace("DOE^PAT", "^PAT"), "family name", [K, NA]),
    ("identifier without a type", GOOD.replace("123^^^HOSP_A^MR", "123"), "no type", [K, NA]),
    ("record number listed second", GOOD.replace("123^^^", "77^^^PLAN^MB~123^^^"), None, [K, NA]),
    ("bytes that are not UTF-8", GOOD.replace("DOE", "MUÑOZ").encode("latin-1"), "Latin-1", [K, NA]),
    ("result message without results", msg(ORU, PID, PV1, OBR), "no OBX", []),
    ("version missing", GOOD.replace("|2.5.1", ""), "version", [K, NA]),
]


def check(name: str) -> str | None:
    """Run one case. Returns what went wrong, or None."""
    from bedside.hl7 import Hl7Error, parse
    for n, raw, want in ERRORS:
        if n == name:
            try:
                parse(raw)
            except Hl7Error as e:
                return None if want in str(e) else f"wrong error: {e}"
            except Exception as e:
                return f"crashed: {type(e).__name__}"
            return "accepted"
    for n, raw, want, values in KEEPS:
        if n == name:
            try:
                m = parse(raw)
            except Exception as e:
                return f"{type(e).__name__}: {e}"
            if (want is None and m.warnings) or (want and not any(want in w for w in m.warnings)):
                return f"warnings were {m.warnings}"
            got = [(r.code, (r.value, r.unit, r.status)) for r in m.results]
            return None if got == values else f"read {got}"
    return "no such case"


NAMES = [c[0] for c in ERRORS + KEEPS]
