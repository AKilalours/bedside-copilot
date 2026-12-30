"""Write a chart as HL7 v2.5.1 messages: ADT^A01, ADT^A02, ADT^A03 and ORU^R01.

Also records where each fact sits, as "<message control id>/<segment>-<set id>"."""

import datetime as dt

from .catalog import CULTURES, DX, LABS

PANELS = {"BMP": ("51990-0", "Basic metabolic panel"), "CBC": ("58410-2", "CBC panel"),
          "CHEM": ("LAB-CHEM", "Chemistry"), "ABG": ("24336-0", "Arterial blood gas panel")}
ESCAPE = str.maketrans({"\\": "\\E\\", "|": "\\F\\", "^": "\\S\\", "&": "\\T\\", "~": "\\R\\"})


def esc(text) -> str:
    return str(text).translate(ESCAPE)


def ts(t: dt.datetime) -> str:
    return t.strftime("%Y%m%d%H%M%S%z")


def num(v) -> str:
    return f"{v:g}" if isinstance(v, float) else str(v)


class Writer:
    def __init__(self, chart: dict):
        self.c, self.out, self.src = chart, [], {}
        sh = chart["shell"]
        born = chart["hl7"].get("birth_date", sh["birth_date"]).replace("-", "")
        sex = {"male": "M", "female": "F"}.get(sh["gender"], "U")
        self.pid = (f"PID|1||{chart['mrn']}^^^HOSP_A^MR||{esc(sh['family'].upper())}^{esc(sh['given'].upper())}"
                    f"^^^^^L||{born}|{sex}|||^^{esc(sh['city'])}^{sh['state']}^^USA")

    def pv1(self, now: dict, prior: dict | None = None, discharge=None) -> str:
        c = self.c
        f = [""] * 46
        f[0], f[1], f[2] = "PV1", "1", "I"
        f[3] = f"{now['unit']}^^{now['bed']}^HOSP_A"
        if prior:
            f[6] = f"{prior['unit']}^^{prior['bed']}^HOSP_A"
        title, given, family = (c["shell"]["attending"].split(" ", 2) + ["", ""])[:3]
        f[7] = f"^{esc(family)}^{esc(given)}^^^{esc(title)}"
        f[19], f[44] = c["visit"], ts(c["admit"])
        if discharge:
            f[36], f[45] = c["disposition"][0], ts(discharge)
        return "|".join(f).rstrip("|")

    def send(self, kind: str, event: str, when: dt.datetime, body: list[str]) -> str:
        cid = self.next_id()
        struct = {"A01": "ADT_A01", "A02": "ADT_A02", "A03": "ADT_A03", "R01": "ORU_R01"}[event]
        msh = (f"MSH|^~\\&|{'LAB' if kind == 'ORU' else 'ADT'}|HOSP_A|COPILOT|HOSP_A|{ts(when)}||"
               f"{kind}^{event}^{struct}|{cid}|T|2.5.1")
        head = [msh] + ([f"EVN||{ts(when)}"] if kind == "ADT" else [])
        self.out.append({"id": cid, "kind": kind, "event": event, "t": when,
                         "text": "\r".join(head + body) + "\r"})
        return cid

    def next_id(self) -> str:
        return f"{self.c['id'].replace('-', '')}M{len(self.out) + 1:02d}"

    def note(self, key: str, segment: str) -> None:
        self.src.setdefault(key, []).append(f"{self.next_id()}/{segment}")

    def dg1(self, n: int, code: str, t: dt.datetime, kind: str, priority="") -> str:
        return f"DG1|{n}||{code}^{esc(DX[code][0])}^I10||{ts(t)}|{kind}|||||||||{priority}".rstrip("|")

    def admit(self):
        c = self.c
        self.note("admit", "PV1-1")
        self.send("ADT", "A01", c["admit"], [self.pid, self.pv1(c["units"][0]),
                                             self.dg1(1, c["reason"], c["admit"], "A")])

    def transfer(self, i: int):
        u = self.c["units"]
        self.note(f"unit{i}", "PV1-1")
        self.send("ADT", "A02", u[i]["t"], [self.pid, self.pv1(u[i], prior=u[i - 1])])

    def discharge(self):
        c = self.c
        self.note("discharge", "PV1-1")
        rows = []
        for n, d in enumerate(c["dx"], 1):
            self.note(d["id"], f"DG1-{n}")
            rows.append(self.dg1(n, d["code"], d["t"], "F", "1" if d["principal"] else "2"))
        self.send("ADT", "A03", c["discharge"], [self.pid, self.pv1(c["units"][-1], discharge=c["discharge"]),
                                                 *rows])

    def results(self, rows: list[dict], sent: dt.datetime, status="F"):
        unit = [u for u in self.c["units"] if u["t"] <= rows[0]["t"]][-1]
        body, n, group = [self.pid, self.pv1(unit)], 0, 0
        for panel in PANELS:
            part = [o for o in rows if o["kind"] == "lab" and LABS[o["key"]].panel == panel]
            if part:
                group += 1
                body.append(self.obr(group, *PANELS[panel], part[0]["t"], sent, status))
                for o in part:
                    n += 1
                    if status == "C" or "first_sent" not in o:
                        self.note(o["id"], f"OBX-{n}")
                    body.append(self.obx(n, o, status))
        for o in rows:
            if o["kind"] == "micro":
                group, n = group + 1, n + 1
                code, name = CULTURES[o["key"]]
                body.append(self.obr(group, code, name, o["t"], sent, status))
                self.note(o["id"], f"OBX-{n}")
                body.append(f"OBX|{n}|ST|{code}^{name}^LN||{esc(o['value'])}|||A|||{status}|||{ts(o['t'])}")
        self.send("ORU", "R01", sent, body)

    def obr(self, n, code, name, drawn, sent, status):
        system = "LN" if code[0].isdigit() else "L"
        f = [""] * 26
        f[0], f[1], f[4], f[7], f[22], f[25] = "OBR", str(n), f"{code}^{name}^{system}", ts(drawn), ts(sent), status
        return "|".join(f)

    def obx(self, n, o, status):
        lab = LABS[o["key"]]
        v = o["value"] if status == "C" else o.get("first_sent", o["value"])
        flag = "L" if lab.low is not None and v < lab.low else "H" if lab.high is not None and v > lab.high else ""
        ref = f"{num(lab.low)}-{num(lab.high)}" if lab.high is not None else f">{num(lab.low)}"
        return (f"OBX|{n}|NM|{lab.loinc}^{lab.name}^LN^{o['key']}^{lab.name.upper()}^L||{num(v)}|"
                f"{lab.hl7_unit or lab.unit}|{ref}|{flag}|||{status}|||{ts(o['t'])}")


def messages(chart: dict) -> tuple[list[dict], dict]:
    """Messages in the order they would arrive, plus the source location of each fact."""
    w = Writer(chart)
    events = [(chart["admit"], w.admit, ()), (chart["discharge"], w.discharge, ())]
    events += [(u["t"], w.transfer, (i,)) for i, u in enumerate(chart["units"]) if i]
    sendable = [o for o in chart["obs"] if o["kind"] in ("lab", "micro") and not o.get("prior")
                and not o.get("skip_hl7")]
    by_draw = {}
    for o in sendable:
        by_draw.setdefault(o.get("reported") or o["t"], []).append(o)
        if "first_sent" in o:
            events.append((o["t"] + dt.timedelta(minutes=150), w.results,
                           ([o], o["t"] + dt.timedelta(minutes=150), "C")))
    for t, rows in by_draw.items():
        sent = t if "reported" in rows[0] else t + dt.timedelta(minutes=45)
        events.append((sent, w.results, (rows, sent)))
    for _, fn, args in sorted(events, key=lambda e: e[0]):
        fn(*args)
    return w.out, w.src
