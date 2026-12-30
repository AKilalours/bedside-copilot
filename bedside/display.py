"""How values and times are written on screen, in notes and in queries."""

from datetime import datetime

from .model import Result


def show_time(t: datetime | None) -> str:
    return f"{t:%b} {t.day}, {t:%H:%M}" if t else "time unknown"


def show_value(r: Result) -> str:
    v = f"{r.value:g}" if isinstance(r.value, float) else str(r.value)
    unit = {"[pH]": "", "10*3/uL": "K/uL", "mm[Hg]": "mmHg", "mL/min/{1.73_m2}": "mL/min/1.73 m2", "Cel": "°C",
            "m[IU]/L": "mIU/L", "/min": "per minute"}.get(r.unit, r.unit)
    return f"{r.comparator}{v}{'' if unit in ('', '%') else ' '}{unit}"


def level(r: Result) -> str:
    """Compared with the reference range the lab sent. No range, no judgment."""
    if not isinstance(r.value, float):
        return ""
    if r.low is not None and r.value < r.low:
        return "low"
    return "high" if r.high is not None and r.value > r.high else ""
